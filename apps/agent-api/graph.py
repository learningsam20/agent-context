"""LangGraph-style agent pipeline (authz → retrieve → generate → cite)."""

from __future__ import annotations

from typing import Any, TypedDict

import httpx

from agent_context.acl import (
    Principal,
    accessible_agents,
    accessible_mcp,
    accessible_skills,
    load_acl,
)
from agent_context.auth import exchange_obo
from agent_context.cloud import get_provider
from agent_context.guardrails import check_input
from agent_context.index import citations
from agent_context.pii import redact
from agent_context.settings import Settings
from agent_context import tracing as lf


class AgentState(TypedDict, total=False):
    message: str
    principal: Principal
    obo_token: str
    memories: list[dict[str, Any]]
    chunks: list[Any]
    sample_api_data: dict[str, Any]
    answer: str
    references: list[dict[str, Any]]
    refused: bool
    error: str | None
    skills: list[dict[str, Any]]
    agents: list[dict[str, Any]]
    mcp_tools: list[dict[str, Any]]


def _llm_generate(settings: Settings, system: str, user: str) -> tuple[str | None, dict[str, Any]]:
    meta: dict[str, Any] = {"model": settings.openrouter_chat_model, "provider": "openrouter"}
    if not settings.openrouter_api_key:
        meta["skipped"] = "no_api_key"
        return None, meta
    headers = {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.openrouter_chat_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    try:
        with httpx.Client(timeout=60.0) as client:
            resp = client.post(
                f"{settings.openrouter_base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            meta["http_status"] = resp.status_code
            if resp.status_code >= 400:
                meta["error"] = resp.text[:300]
                return None, meta
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            meta["usage"] = data.get("usage")
            return content, meta
    except Exception as exc:
        meta["error"] = str(exc)
        return None, meta


def _grounded_fallback(chunks: list[Any], message: str) -> str:
    del message
    return (
        "Here is what your accessible knowledge says:\n\n"
        + "\n\n".join(f"**{c.title}** (score={c.score}): {c.text[:500].strip()}" for c in chunks)
    )


def _format_memories(memories: list[dict[str, Any]]) -> str:
    if not memories:
        return "(no stored memories for this user)"
    lines = []
    for mem in memories:
        lines.append(
            f"- [{mem.get('type') or 'memory'}|{mem.get('key')}] {mem.get('value') or mem.get('content') or ''}"
        )
    return "\n".join(lines)


def _parse_json_object(text: str | None) -> dict[str, Any] | None:
    if not text:
        return None
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:].strip()
    try:
        import json

        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except Exception:
        start, end = raw.find("{"), raw.rfind("}")
        if start >= 0 and end > start:
            try:
                import json

                data = json.loads(raw[start : end + 1])
                return data if isinstance(data, dict) else None
            except Exception:
                return None
    return None


def _plan_intent(
    settings: Settings,
    *,
    prompt: str,
    memories: list[dict[str, Any]],
    chunks: list[Any],
    skills: list[dict[str, Any]],
    tool_ids: list[str],
) -> dict[str, Any]:
    """LLM intent planner — no keyword routing.

    Returns which memory / knowledge / tools / skills should fulfill the turn.
    """
    mem_preview = [
        {
            "type": m.get("type"),
            "key": m.get("key"),
            "preview": str(m.get("value") or m.get("content") or "")[:120],
        }
        for m in memories[:8]
    ]
    chunk_preview = [
        {
            "source_id": getattr(c, "source_id", None),
            "title": getattr(c, "title", None),
            "kb_or_policy_id": getattr(c, "kb_or_policy_id", None),
        }
        for c in chunks[:6]
    ]
    skill_preview = [
        {"id": s.get("id"), "description": s.get("description") or ""} for s in skills
    ]
    system = (
        "You are the planning node for an enterprise agent. "
        "Decide how to answer using ONLY the candidate context listed. "
        "Prefer user memory (short-term/episodic/long-term/factual/procedural) when the "
        "question is about prior conversation, preferences, or remembered facts. "
        "Prefer knowledge/policy chunks for runbooks, policies, and docs. "
        "Select tools for live sample-API status (deployments/incidents/budgets). "
        "Select skills when a role-gated skill's description matches the task. "
        "You may combine sources. Respond with JSON only."
    )
    user = (
        f"Question: {prompt}\n\n"
        f"Candidate memories: {mem_preview}\n"
        f"Candidate knowledge: {chunk_preview}\n"
        f"Available skills: {skill_preview}\n"
        f"Available tools: {tool_ids}\n\n"
        "Return JSON: {\n"
        '  "intent": string,\n'
        '  "use_memory": boolean,\n'
        '  "memory_types": string[],\n'
        '  "use_knowledge": boolean,\n'
        '  "tools": string[],\n'
        '  "skills": string[],\n'
        '  "primary": "memory"|"knowledge"|"tools"|"skills"|"mixed"|"none"\n'
        "}"
    )
    with lf.observation(name="plan.intent", as_type="span", input={"prompt": prompt[:200]}) as sp:
        llm, meta = _llm_generate(settings, system, user)
        plan = _parse_json_object(llm) or {}
        # Clamp to allowed catalogs
        allowed_skills = {s.get("id") for s in skills}
        allowed_tools = set(tool_ids)
        allowed_mem_types = {
            "short-term",
            "episodic",
            "long-term",
            "factual",
            "procedural",
        }
        use_memory = bool(plan.get("use_memory")) if plan else bool(memories)
        use_knowledge = bool(plan.get("use_knowledge")) if plan else bool(chunks)
        mem_types = [
            t
            for t in (plan.get("memory_types") or [])
            if t in allowed_mem_types
        ]
        if use_memory and not mem_types:
            mem_types = sorted(
                {str(m.get("type") or "short-term") for m in memories if m.get("type")}
                or {"short-term", "episodic"}
            )
        tools_sel = [t for t in (plan.get("tools") or []) if t in allowed_tools]
        skills_sel = [s for s in (plan.get("skills") or []) if s in allowed_skills]
        primary = str(plan.get("primary") or "").lower()
        if primary not in ("memory", "knowledge", "tools", "skills", "mixed", "none"):
            if use_memory and not use_knowledge and not tools_sel and not skills_sel:
                primary = "memory"
            elif use_knowledge and not use_memory and not tools_sel and not skills_sel:
                primary = "knowledge"
            elif tools_sel and not use_memory and not use_knowledge:
                primary = "tools"
            elif skills_sel and not use_memory and not use_knowledge:
                primary = "skills"
            elif use_memory or use_knowledge or tools_sel or skills_sel:
                primary = "mixed"
            else:
                primary = "none"
        # No LLM / empty plan: gather broadly from what exists (still no keywords).
        if not plan:
            use_memory = bool(memories)
            use_knowledge = bool(chunks)
            tools_sel = []
            skills_sel = []
            primary = "memory" if use_memory and not use_knowledge else (
                "knowledge" if use_knowledge else "none"
            )
        out = {
            "intent": plan.get("intent") or meta.get("skipped") or "plan",
            "use_memory": use_memory and bool(memories),
            "memory_types": mem_types,
            "use_knowledge": use_knowledge and bool(chunks),
            "tools": tools_sel,
            "skills": skills_sel,
            "primary": primary,
            "planner": meta,
        }
        # Recover when the LLM prefers empty memory and drops available knowledge/tools.
        if not (
            out["use_memory"] or out["use_knowledge"] or out["tools"] or out["skills"]
        ):
            if chunks:
                out["use_knowledge"] = True
                out["primary"] = "knowledge"
            elif memories:
                out["use_memory"] = True
                out["memory_types"] = mem_types or ["short-term", "episodic"]
                out["primary"] = "memory"
            elif tool_ids:
                out["tools"] = list(tool_ids)[:1]
                out["primary"] = "tools"
        sp.update(output=out)
        return out


def _tool_ids_for_role(principal: Principal) -> list[str]:
    ids: list[str] = []
    if "Engineer" in principal.roles:
        ids.append("deployments")
    if "Manager" in principal.roles:
        ids.append("budgets")
    ids.append("incidents")
    return ids


def _fetch_tools(
    settings: Settings,
    *,
    obo: str,
    selected: list[str],
) -> dict[str, Any]:
    if not selected:
        return {}
    data: dict[str, Any] = {}
    headers = {"Authorization": f"Bearer {obo}"}
    paths = {
        "deployments": "/api/v1/deployments",
        "budgets": "/api/v1/budgets",
        "incidents": "/api/v1/incidents",
    }
    try:
        with httpx.Client(timeout=10.0) as client:
            for name in selected:
                path = paths.get(name)
                if not path:
                    continue
                with lf.observation(
                    name=f"tool.sample_api.{name}",
                    as_type="span",
                    metadata={"kind": "tool"},
                ) as sp:
                    r = client.get(f"{settings.sample_api_url}{path}", headers=headers)
                    if r.status_code == 200:
                        data[name] = r.json()
                    sp.update(output={"http_status": r.status_code})
    except Exception as exc:
        data["error"] = str(exc)
    return data


def _run_skills(
    selected: list[str],
    *,
    skills: list[dict[str, Any]],
    tool_data: dict[str, Any],
    chunks: list[Any],
) -> list[dict[str, Any]]:
    """Execute selected skills as thin, role-already-gated helpers."""
    by_id = {s.get("id"): s for s in skills}
    used: list[dict[str, Any]] = []
    for sid in selected:
        meta = by_id.get(sid) or {"id": sid}
        detail = meta.get("description") or sid
        if sid == "skill-deploy-helper":
            dep = tool_data.get("deployments")
            detail = (
                f"Deploy helper using live deployments ({len(dep) if isinstance(dep, list) else 0} item(s))"
                if dep is not None
                else "Deploy/rollback checklist skill"
            )
            # Prefer runbook chunks if present
            for c in chunks:
                if "rollback" in str(getattr(c, "source_id", "")).lower() or "rollback" in str(
                    getattr(c, "title", "")
                ).lower():
                    detail += f"; grounded on {getattr(c, 'source_id', '')}"
                    break
        elif sid == "skill-cost-summary":
            bud = tool_data.get("budgets")
            detail = (
                f"Cost summary using budgets payload ({len(bud) if isinstance(bud, dict) else 'n/a'} fields)"
                if bud is not None
                else "Cost summary skill"
            )
        elif sid == "skill-incident-bridge":
            inc = tool_data.get("incidents")
            detail = (
                f"Incident bridge using incidents ({len(inc) if isinstance(inc, list) else 0} item(s))"
                if inc is not None
                else "Incident bridge skill"
            )
        used.append({"id": sid, "detail": detail})
    return used


def _build_sources(
    *,
    memories: list[dict[str, Any]] | None = None,
    references: list[dict[str, Any]] | None = None,
    sample_api_data: dict[str, Any] | None = None,
    skills_used: list[dict[str, Any]] | None = None,
    primary: str = "none",
    include_memory: bool = False,
    include_knowledge: bool = False,
    include_tools: bool = False,
    include_skills: bool = False,
) -> dict[str, Any]:
    """Provenance for what the answer was based on (planner-selected only)."""
    mem_items: list[dict[str, Any]] = []
    if include_memory or primary in ("memory", "mixed"):
        for mem in memories or []:
            preview = str(mem.get("value") or mem.get("content") or "").strip()
            if not preview:
                continue
            mem_items.append(
                {
                    "key": mem.get("key") or "memory",
                    "type": mem.get("type") or "memory",
                    "preview": preview[:180],
                }
            )

    knowledge = [
        {
            "source_id": r.get("source_id"),
            "title": r.get("title") or r.get("source_id"),
            "uri": r.get("uri"),
            "snippet": r.get("snippet"),
            "score": r.get("score"),
        }
        for r in (references or [])
    ]
    if not (include_knowledge or primary in ("knowledge", "mixed")):
        knowledge = []

    tools: list[dict[str, Any]] = []
    if include_tools or primary in ("tools", "mixed"):
        for name, payload in (sample_api_data or {}).items():
            if name == "error":
                continue
            if isinstance(payload, list):
                detail = f"{len(payload)} item(s)"
            elif isinstance(payload, dict):
                detail = f"{len(payload)} field(s)"
            else:
                detail = "used"
            tools.append({"name": name, "detail": detail})

    skill_items = list(skills_used or []) if (include_skills or primary in ("skills", "mixed")) else []

    kinds: list[str] = []
    if mem_items:
        kinds.append("memory")
    if knowledge:
        kinds.append("knowledge")
    if tools:
        kinds.append("tools")
    if skill_items:
        kinds.append("skills")

    primary_out = primary if primary in ("memory", "knowledge", "tools", "skills", "mixed", "none") else "none"
    if primary_out == "none" and kinds:
        primary_out = kinds[0]

    return {
        "primary": primary_out,
        "kinds": kinds,
        "memory": mem_items[:8] if "memory" in kinds else [],
        "knowledge": knowledge if "knowledge" in kinds else [],
        "tools": tools if "tools" in kinds else [],
        "skills": skill_items if "skills" in kinds else [],
    }


def run_agent(
    settings: Settings,
    principal: Principal,
    message: str,
    *,
    thread_id: str | None = None,
) -> dict[str, Any]:
    lf.configure(settings)
    session_id = thread_id or f"thr_{principal.user_id}"

    with lf.observation(
        name="chat",
        as_type="span",
        session_id=session_id,
        user_id=principal.user_id,
        metadata={"username": principal.username, "roles": principal.roles, "cloud": settings.cloud_target},
        input={"message": message},
    ) as root:
        try:
            root.update_trace(
                session_id=session_id,
                user_id=principal.user_id,
                metadata={"username": principal.username, "roles": principal.roles},
                input={"message": message},
            )
        except Exception:
            pass

        with lf.observation(name="guardrails.check_input", as_type="span", input={"len": len(message)}) as sp:
            ok, reason = check_input(message)
            sp.update(output={"ok": ok, "reason": None if ok else reason})

        if settings.guardrails_enabled and not ok:
            out = {
                "answer": reason,
                "references": [],
                "sources": _build_sources(primary="none"),
                "refused": True,
                "user_id": principal.user_id,
                "roles": principal.roles,
                "skills": [],
                "agents": [],
                "mcp_tools": [],
                "thread_id": session_id,
            }
            root.update(output=out)
            lf.flush()
            return out

        prompt = redact(message) if settings.pii_redact_prompt else message

        try:
            with lf.observation(name="auth.obo_exchange", as_type="span") as sp:
                obo = exchange_obo(settings, principal.token or "")
                sp.update(output={"audience": settings.obo_audience})
        except Exception as exc:
            out = {
                "answer": "OBO exchange failed; cannot access protected resources.",
                "references": [],
                "refused": True,
                "error": str(exc),
                "user_id": principal.user_id,
                "roles": principal.roles,
                "thread_id": session_id,
            }
            root.update(output=out, level="ERROR")
            lf.flush()
            return out

        principal.obo_token = obo
        provider = get_provider(settings)
        acl = load_acl(settings.acl_path)

        with lf.observation(name="acl.resolve", as_type="span", input={"roles": principal.roles}) as sp:
            skills = accessible_skills(acl, principal)
            agents = accessible_agents(acl, principal)
            mcp_tools = accessible_mcp(acl, principal)
            sp.update(
                output={
                    "skills": [s.get("id") for s in skills],
                    "agents": [a.get("id") for a in agents],
                    "mcp_tools": [m.get("id") for m in mcp_tools],
                }
            )

        memory_error = None
        memories: list[dict[str, Any]] = []
        try:
            mem = provider.memory()
        except Exception as exc:
            mem = None
            memory_error = f"memory.init failed: {exc}"

        with lf.observation(name="memory.read", as_type="span", input={"user_id": principal.user_id}) as sp:
            if mem is None:
                sp.update(output={"count": 0, "error": memory_error}, level="WARNING", status_message=memory_error)
            else:
                try:
                    memories = mem.read(user_id=principal.user_id, limit=8)
                    sp.update(
                        output={
                            "count": len(memories),
                            "keys": [m.get("key") for m in memories],
                            "types": [m.get("type") for m in memories],
                        }
                    )
                except Exception as exc:
                    memories = []
                    memory_error = f"memory.read failed: {exc}"
                    try:
                        sp.update(
                            output={"count": 0, "error": memory_error},
                            level="ERROR",
                            status_message=memory_error,
                        )
                    except Exception:
                        pass

        with lf.observation(name="retrieve.foundry_iq", as_type="span", input={"query": prompt[:200]}) as sp:
            chunks = [
                c
                for c in provider.search(principal, prompt, top_k=6)
                if getattr(c, "text", None) and str(c.text).strip() not in ("", "[]", "{}", "null")
            ]
            sp.update(
                output={
                    "count": len(chunks),
                    "titles": [getattr(c, "title", "") for c in chunks],
                    "kb_ids": [getattr(c, "kb_or_policy_id", "") for c in chunks],
                }
            )

        # Intent plan (LLM) — never keyword-route.
        available_tools = _tool_ids_for_role(principal)
        plan = _plan_intent(
            settings,
            prompt=prompt,
            memories=memories,
            chunks=chunks,
            skills=skills,
            tool_ids=available_tools,
        )

        # Filter memories to planner-selected types when specified.
        planned_types = set(plan.get("memory_types") or [])
        planned_memories = (
            [m for m in memories if (m.get("type") in planned_types)]
            if plan.get("use_memory") and planned_types
            else (memories if plan.get("use_memory") else [])
        )
        planned_chunks = chunks if plan.get("use_knowledge") else []

        # Skills may imply tools (deploy helper → deployments, etc.)
        tool_sel = list(plan.get("tools") or [])
        skill_sel = list(plan.get("skills") or [])
        if "skill-deploy-helper" in skill_sel and "deployments" in available_tools and "deployments" not in tool_sel:
            tool_sel.append("deployments")
        if "skill-cost-summary" in skill_sel and "budgets" in available_tools and "budgets" not in tool_sel:
            tool_sel.append("budgets")
        if "skill-incident-bridge" in skill_sel and "incidents" in available_tools and "incidents" not in tool_sel:
            tool_sel.append("incidents")

        # Last-chance recovery: never refuse while ACL-visible gather results exist.
        if not (planned_memories or planned_chunks or tool_sel or skill_sel):
            if chunks:
                planned_chunks = chunks
                plan["use_knowledge"] = True
                if plan.get("primary") in (None, "", "none", "memory"):
                    plan["primary"] = "knowledge"
            elif memories:
                planned_memories = memories
                plan["use_memory"] = True
                if plan.get("primary") in (None, "", "none"):
                    plan["primary"] = "memory"

        sample_api_data = _fetch_tools(settings, obo=obo, selected=tool_sel)
        skills_used = _run_skills(
            skill_sel,
            skills=skills,
            tool_data=sample_api_data,
            chunks=planned_chunks,
        )

        mem_block = _format_memories(planned_memories)
        refs = citations(planned_chunks) if planned_chunks else []
        has_evidence = bool(planned_memories or planned_chunks or sample_api_data or skills_used)

        if not has_evidence:
            answer = (
                "No accessible memory, knowledge, tools, or skills can fulfill this request "
                "for your user/role after ACL filtering. I will not invent an ungrounded answer."
            )
            refused = True
        else:
            context = "\n\n".join(
                f"[{c.source_id}] {c.title}\n{c.text}" for c in planned_chunks
            ) or "(no knowledge selected)"
            skill_block = (
                "\n".join(f"- {s.get('id')}: {s.get('detail')}" for s in skills_used)
                or "(no skills selected)"
            )
            system = (
                "You are an enterprise assistant. Answer using ONLY the planner-selected "
                "evidence below (memories, knowledge, tool payloads, skills). "
                "Cite knowledge source_ids when used. If evidence is insufficient, say so. "
                "Respect RBAC — do not invent inaccessible content."
            )
            user_prompt = (
                f"Planner intent: {plan.get('intent')}\n"
                f"Primary: {plan.get('primary')}\n\n"
                f"Memories:\n{mem_block}\n\n"
                f"Knowledge:\n{context}\n\n"
                f"Tool data:\n{sample_api_data}\n\n"
                f"Skills used:\n{skill_block}\n\n"
                f"Question: {prompt}"
            )
            with lf.observation(
                name="llm.openrouter",
                as_type="generation",
                model=settings.openrouter_chat_model,
                input={
                    "primary": plan.get("primary"),
                    "mem": len(planned_memories),
                    "knowledge": len(planned_chunks),
                    "tools": tool_sel,
                    "skills": skill_sel,
                },
            ) as sp:
                llm, meta = _llm_generate(settings, system, user_prompt)
                sp.update(output={"text": (llm or "")[:500], "fallback": not bool(llm), **meta})
            if llm:
                answer = llm
            elif planned_chunks:
                answer = _grounded_fallback(planned_chunks, prompt)
            elif planned_memories:
                answer = "From your stored memories:\n" + mem_block
            else:
                answer = f"Selected tools/skills produced:\n{sample_api_data}\n{skill_block}"
            refused = False

        if settings.pii_redact_response:
            answer = redact(answer)

        # Always persist turn memory for continuity (short-term + episodic).
        if mem is not None:
            try:
                with lf.observation(name="memory.write", as_type="span") as sp:
                    mem.write(
                        scope="user",
                        memory_type="short-term",
                        key="last_turn",
                        value=f"Q: {prompt[:200]} | A: {answer[:200]}",
                        user_id=principal.user_id,
                    )
                    mem.write(
                        scope="user",
                        memory_type="episodic",
                        key="last_question",
                        value=prompt[:500],
                        user_id=principal.user_id,
                    )
                    sp.update(output={"keys": ["last_turn", "last_question"]})
            except Exception as exc:
                memory_error = str(exc)

        sources = _build_sources(
            memories=planned_memories,
            references=refs,
            sample_api_data={k: v for k, v in sample_api_data.items() if k != "error"},
            skills_used=skills_used,
            primary=str(plan.get("primary") or "none"),
            include_memory=bool(plan.get("use_memory") and planned_memories),
            include_knowledge=bool(plan.get("use_knowledge") and refs),
            include_tools=bool(tool_sel),
            include_skills=bool(skills_used),
        )
        out = {
            "answer": answer,
            "references": refs,
            "sources": sources,
            "plan": {
                "intent": plan.get("intent"),
                "primary": plan.get("primary"),
                "use_memory": plan.get("use_memory"),
                "use_knowledge": plan.get("use_knowledge"),
                "tools": tool_sel,
                "skills": skill_sel,
            },
            "refused": refused,
            "user_id": principal.user_id,
            "roles": principal.roles,
            "skills": skills,
            "agents": agents,
            "mcp_tools": mcp_tools,
            "memories_used": len(planned_memories),
            "memory_error": memory_error,
            "sample_api_data": sample_api_data,
            "cloud": provider.info(),
            "thread_id": session_id,
        }
        root.update(
            output={
                "answer": answer,
                "refused": refused,
                "references": refs,
                "sources": sources,
                "plan": out["plan"],
                "memories_used": out.get("memories_used"),
            }
        )
        lf.flush()
        return out

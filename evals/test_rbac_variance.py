#!/usr/bin/env python3
"""Eval: RBAC / grounding variance across Engineer vs Manager."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "shared"))

from agent_context.acl import Principal, accessible_kbs, accessible_policies, load_acl
from agent_context.auth import issue_local_token
from agent_context.index import build_index, search
from agent_context.settings import get_settings


def principal(user_id: str, username: str, roles: list[str]) -> Principal:
    return Principal(user_id=user_id, username=username, roles=roles)


def main() -> int:
    settings = get_settings()
    build_index(settings)
    acl = load_acl(settings.acl_path)
    eng = principal("engineer-001", "engineer", ["Engineer"])
    mgr = principal("manager-001", "manager", ["Manager"])

    failures: list[str] = []

    eng_kbs = {k["id"] for k in accessible_kbs(acl, eng)}
    mgr_kbs = {k["id"] for k in accessible_kbs(acl, mgr)}

    if "kb-eng-private-notes" not in eng_kbs:
        failures.append("engineer missing private notes KB")
    if "kb-eng-private-notes" in mgr_kbs:
        failures.append("manager must not see private engineer KB")
    if "kb-mgr-finance" in eng_kbs:
        failures.append("engineer must not see finance KB (intersection)")
    if "kb-mgr-finance" not in mgr_kbs:
        failures.append("manager missing finance KB")
    if "kb-mgr-only-hr" in eng_kbs:
        failures.append("engineer must not see HR KB")
    if "kb-shared-product" not in eng_kbs or "kb-shared-product" not in mgr_kbs:
        failures.append("shared product KB must be visible to both")
    if "kb-dual-grant-demo" not in eng_kbs or "kb-dual-grant-demo" not in mgr_kbs:
        failures.append("dual-grant KB should be visible to Engineer role and manager-001")

    eng_pol = {p["id"] for p in accessible_policies(acl, eng)}
    mgr_pol = {p["id"] for p in accessible_policies(acl, mgr)}
    if "pol-oncall" not in eng_pol or "pol-oncall" in mgr_pol:
        failures.append("on-call policy should be Engineer-only")
    if "pol-budget" not in mgr_pol or "pol-budget" in eng_pol:
        failures.append("budget policy should be Manager-only")

    # Retrieval variance
    eng_hits = search(settings, eng, "Q1 P&L margin gross", top_k=5)
    if any("mgr-finance" in h.kb_or_policy_id or "P&L" in h.title for h in eng_hits):
        # title may not include; check kb id
        if any(h.kb_or_policy_id == "kb-mgr-finance" for h in eng_hits):
            failures.append("engineer retrieved finance chunks")

    mgr_hits = search(settings, mgr, "Q1 P&L margin gross", top_k=5)
    if not any(h.kb_or_policy_id == "kb-mgr-finance" for h in mgr_hits):
        failures.append("manager failed to retrieve finance chunks")

    private = search(settings, mgr, "personal onboarding mentors VPN", top_k=5)
    if any(h.kb_or_policy_id == "kb-eng-private-notes" for h in private):
        failures.append("manager retrieved engineer private notes")

    # Login tokens
    et = issue_local_token(settings, "engineer", "engineer-pass")
    mt = issue_local_token(settings, "manager", "manager-pass")
    if "Engineer" not in et["roles"] or "Manager" not in mt["roles"]:
        failures.append("login roles incorrect")

    if failures:
        print("FAIL")
        for f in failures:
            print(" -", f)
        return 1
    print("PASS: RBAC variance evals ok")
    print(f"  engineer KBs: {sorted(eng_kbs)}")
    print(f"  manager KBs:  {sorted(mgr_kbs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

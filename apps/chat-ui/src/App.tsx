import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AccessItem,
  AccessSnapshot,
  AnswerSources,
  Health,
  Observation,
  Ref,
  SessionDetail,
  SessionRow,
  accessSnapshot,
  chat,
  fetchHealth,
  getSession,
  listSessions,
  login,
} from "./api";

type Session = {
  token: string;
  userId: string;
  username: string;
  roles: string[];
  threadId: string;
};

type Msg = {
  role: "user" | "assistant";
  text: string;
  refused?: boolean;
  references?: Ref[];
  sources?: AnswerSources;
  at?: string;
  actor?: string;
};

const USERS = [
  { key: "engineer", label: "Engineer", username: "engineer", password: "engineer-pass", cls: "engineer" },
  { key: "manager", label: "Manager", username: "manager", password: "manager-pass", cls: "manager" },
] as const;

const CURRENT = "__current__";

function newThread() {
  return `thr_${crypto.randomUUID()}`;
}

function sessionIdOf(s: SessionRow) {
  return String(s.id || s.sessionId || "");
}

function fmtTime(v?: string) {
  if (!v) return "";
  try {
    return new Date(v).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return v;
  }
}

function fmtMsgTime(v?: string) {
  if (!v) return "";
  try {
    return new Date(v).toLocaleString(undefined, {
      hour: "2-digit",
      minute: "2-digit",
      month: "short",
      day: "numeric",
    });
  } catch {
    return v;
  }
}

function nowIso() {
  return new Date().toISOString();
}

function shortId(id: string) {
  if (id.length <= 22) return id;
  return `${id.slice(0, 10)}…${id.slice(-6)}`;
}

function obsKind(o: Observation) {
  const metaKind = o.metadata?.kind;
  if (typeof metaKind === "string") return metaKind;
  return o.type || "span";
}

function asRecord(v: unknown): Record<string, unknown> | null {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

function pickText(...candidates: unknown[]): string | null {
  for (const c of candidates) {
    if (typeof c === "string" && c.trim()) return c;
  }
  return null;
}

/** Rebuild chat turns from LangSmith root-run input/output. */
function messagesFromTraces(detail: SessionDetail | null): Msg[] {
  const traces = [...(detail?.traces || [])].sort((a, b) =>
    String(a.timestamp || "").localeCompare(String(b.timestamp || ""))
  );
  const msgs: Msg[] = [];
  for (const t of traces) {
    const input = asRecord(t.input);
    const output = asRecord(t.output);
    const userText = pickText(
      input?.message,
      input?.input,
      asRecord(input?.input)?.message,
      typeof t.input === "string" ? t.input : null
    );
    const ts = t.timestamp || undefined;
    if (userText) {
      msgs.push({ role: "user", text: userText, at: ts, actor: "You" });
    }
    const answer = pickText(
      output?.answer,
      output?.text,
      output?.output,
      typeof t.output === "string" ? t.output : null
    );
    if (answer) {
      const refs = Array.isArray(output?.references) ? (output!.references as Ref[]) : undefined;
      const rawSources = asRecord(output?.sources) as AnswerSources | null;
      const memoriesUsed =
        typeof output?.memories_used === "number" ? (output.memories_used as number) : undefined;
      msgs.push({
        role: "assistant",
        text: answer,
        refused: Boolean(output?.refused),
        references: refs,
        sources: rawSources || sourcesFromLegacy(refs, memoriesUsed),
        at: ts,
        actor: "Agent",
      });
    }
  }
  return msgs;
}

function sourcesFromLegacy(refs?: Ref[], memoriesUsed?: number): AnswerSources | undefined {
  const knowledge = (refs || []).map((r) => ({
    source_id: r.source_id,
    title: r.title,
    uri: r.uri,
    snippet: r.snippet,
    score: r.score,
  }));
  const kinds: string[] = [];
  if (memoriesUsed && memoriesUsed > 0) kinds.push("memory");
  if (knowledge.length) kinds.push("knowledge");
  if (!kinds.length) return undefined;
  return {
    primary: knowledge.length ? "knowledge" : "memory",
    kinds,
    memory: [],
    knowledge,
    tools: [],
  };
}

function AnswerSourcesPanel({ sources }: { sources?: AnswerSources }) {
  if (!sources) return null;
  const kinds = sources.kinds || [];
  const hasDetail =
    (sources.memory && sources.memory.length > 0) ||
    (sources.knowledge && sources.knowledge.length > 0) ||
    (sources.tools && sources.tools.length > 0) ||
    (sources.skills && sources.skills.length > 0);
  if (!kinds.length && !hasDetail) return null;

  const labels: Record<string, string> = {
    memory: "Memory",
    knowledge: "Knowledge",
    tools: "Tools",
    skills: "Skills",
  };

  return (
    <details className="src-panel">
      <summary className="src-summary" title="Answer sources">
        <span className="src-icon" aria-hidden>
          ⌗
        </span>
        <span className="src-kinds">
          {kinds.length
            ? kinds.map((k) => (
                <span key={k} className={`src-chip ${k}`}>
                  {labels[k] || k}
                </span>
              ))
            : <span className="src-chip">Sources</span>}
        </span>
      </summary>
      <div className="src-body">
        {sources.memory && sources.memory.length > 0 && (
          <div className="src-block">
            <div className="src-block-title">Memory</div>
            <ul>
              {sources.memory.map((m, i) => (
                <li key={`${m.key}-${i}`}>
                  <strong>{m.type || "memory"}</strong>
                  {m.key ? <span className="src-key"> · {m.key}</span> : null}
                  {m.preview ? <div className="src-preview">{m.preview}</div> : null}
                </li>
              ))}
            </ul>
          </div>
        )}
        {sources.knowledge && sources.knowledge.length > 0 && (
          <div className="src-block">
            <div className="src-block-title">Knowledge</div>
            <ul>
              {sources.knowledge.map((k, i) => (
                <li key={`${k.source_id}-${i}`}>
                  <strong>{k.title || k.source_id}</strong>
                  {k.score != null && (
                    <span className="src-key"> · {Number(k.score).toFixed?.(2) ?? k.score}</span>
                  )}
                  {k.snippet ? <div className="src-preview">{k.snippet}</div> : null}
                </li>
              ))}
            </ul>
          </div>
        )}
        {sources.tools && sources.tools.length > 0 && (
          <div className="src-block">
            <div className="src-block-title">Tools</div>
            <ul>
              {sources.tools.map((t, i) => (
                <li key={`${t.name}-${i}`}>
                  <strong>{t.name}</strong>
                  {t.detail ? <span className="src-key"> · {t.detail}</span> : null}
                </li>
              ))}
            </ul>
          </div>
        )}
        {sources.skills && sources.skills.length > 0 && (
          <div className="src-block">
            <div className="src-block-title">Skills</div>
            <ul>
              {sources.skills.map((s, i) => (
                <li key={`${s.id}-${i}`}>
                  <strong>{s.id}</strong>
                  {s.detail ? <span className="src-key"> · {s.detail}</span> : null}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </details>
  );
}

function preferMessages(local: Msg[] | undefined, fromTraces: Msg[]): Msg[] {
  if (fromTraces.length === 0) return local || [];
  if (!local || local.length === 0) return fromTraces;
  // Prefer whichever has more real user turns (local may include a welcome banner).
  const localUsers = local.filter((m) => m.role === "user").length;
  const traceUsers = fromTraces.filter((m) => m.role === "user").length;
  if (traceUsers >= localUsers) return fromTraces;
  return local;
}

function AssetGroup({ title, items }: { title: string; items: AccessItem[] }) {
  if (!items.length) return null;
  const allowed = items.filter((i) => i.allowed !== false).length;
  return (
    <div className="asset-group">
      <div className="asset-group-head">
        <span>{title}</span>
        <span className="asset-count">
          {allowed}/{items.length}
        </span>
      </div>
      <ul className="asset-list">
        {items.map((item) => {
          const ok = item.allowed !== false;
          return (
            <li
              key={item.id}
              className={ok ? "asset ok" : "asset denied"}
              title={item.description || item.id}
            >
              <span className="asset-mark" aria-hidden>
                {ok ? "●" : "○"}
              </span>
              <span className="asset-label">{item.title || item.id}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function MarkdownBody({ text }: { text: string }) {
  return (
    <div className="md">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown>
    </div>
  );
}

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [activeKey, setActiveKey] = useState<(typeof USERS)[number]["key"]>("engineer");
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [snap, setSnap] = useState<AccessSnapshot | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [langsmithUrl, setLangsmithUrl] = useState("https://smith.langchain.com");
  const [langsmithEnabled, setLangsmithEnabled] = useState(false);
  const [selectedSessionId, setSelectedSessionId] = useState<string>(CURRENT);
  const [sessionDetail, setSessionDetail] = useState<SessionDetail | null>(null);
  const [traceBusy, setTraceBusy] = useState(false);
  const [tracesOpen, setTracesOpen] = useState(false);
  const messageCache = useRef<Record<string, Msg[]>>({});

  const activeUser = useMemo(
    () => USERS.find((u) => u.key === activeKey)!,
    [activeKey]
  );

  const cacheMessages = useCallback((threadId: string, msgs: Msg[]) => {
    messageCache.current[threadId] = msgs;
  }, []);

  const loadSnapshot = useCallback(async (token: string) => {
    const s = await accessSnapshot(token);
    setSnap(s);
  }, []);

  const refreshSessions = useCallback(async (token: string) => {
    try {
      const data = await listSessions(token);
      setSessions(data.sessions || []);
      setLangsmithEnabled(Boolean(data.enabled));
      if (data.langsmith_url) setLangsmithUrl(data.langsmith_url);
    } catch {
      setSessions([]);
      setLangsmithEnabled(false);
    }
  }, []);

  const loadSessionView = useCallback(
    async (token: string, sid: string, opts?: { restoreChat?: boolean }) => {
      setTraceBusy(true);
      try {
        const detail = await getSession(token, sid);
        setSessionDetail(detail);
        if (opts?.restoreChat !== false) {
          const rebuilt = messagesFromTraces(detail);
          const next = preferMessages(messageCache.current[sid], rebuilt);
          if (next.length) {
            setMessages(next);
            cacheMessages(sid, next);
          } else {
            setMessages([
              {
                role: "assistant",
                text: "_No chat turns recorded for this session yet._",
                at: nowIso(),
                actor: "Agent",
              },
            ]);
          }
        }
        return detail;
      } catch (e) {
        const err = e instanceof Error ? e.message : String(e);
        setSessionDetail({ session_id: sid, traces: [], error: err });
        if (opts?.restoreChat !== false) {
          const cached = messageCache.current[sid];
          if (cached?.length) setMessages(cached);
        }
        return null;
      } finally {
        setTraceBusy(false);
      }
    },
    [cacheMessages]
  );

  const onSelectSession = useCallback(
    async (value: string) => {
      if (!session) return;
      // Persist the conversation we are leaving.
      cacheMessages(session.threadId, messages);

      const sid = value === CURRENT ? session.threadId : value;
      setSelectedSessionId(value === CURRENT || sid === session.threadId ? CURRENT : sid);

      if (sid !== session.threadId) {
        setSession((prev) => (prev ? { ...prev, threadId: sid } : prev));
      }

      setTracesOpen(true);
      await loadSessionView(session.token, sid, { restoreChat: true });
    },
    [session, messages, cacheMessages, loadSessionView]
  );

  const switchUser = useCallback(
    async (key: (typeof USERS)[number]["key"]) => {
      const u = USERS.find((x) => x.key === key)!;
      setError(null);
      setBusy(true);
      try {
        const tok = await login(u.username, u.password);
        const threadId = newThread();
        setSession({
          token: tok.access_token,
          userId: tok.user_id,
          username: tok.username,
          roles: tok.roles,
          threadId,
        });
        setActiveKey(key);
        setSelectedSessionId(CURRENT);
        setSessionDetail(null);
        setTracesOpen(false);
        messageCache.current = {};
        const welcome: Msg[] = [
          {
            role: "assistant",
            text: `Signed in as **${tok.username}**. Ask about policies, runbooks, finance, or HR to see ACL variance.`,
            at: nowIso(),
            actor: "Agent",
          },
        ];
        setMessages(welcome);
        cacheMessages(threadId, welcome);
        await loadSnapshot(tok.access_token);
        await refreshSessions(tok.access_token);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        setBusy(false);
      }
    },
    [loadSnapshot, refreshSessions, cacheMessages]
  );

  useEffect(() => {
    void switchUser("engineer");
  }, [switchUser]);

  useEffect(() => {
    void fetchHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  async function onSend(e: FormEvent) {
    e.preventDefault();
    if (!session || !input.trim() || busy) return;
    const text = input.trim();
    setInput("");
    setMessages((m) => {
      const next = [
        ...m,
        {
          role: "user" as const,
          text,
          at: nowIso(),
          actor: session.username,
        },
      ];
      cacheMessages(session.threadId, next);
      return next;
    });
    setBusy(true);
    setError(null);
    try {
      const res = await chat(session.token, text, session.threadId);
      setMessages((m) => {
        const next = [
          ...m,
          {
            role: "assistant" as const,
            text: res.answer,
            refused: res.refused,
            references: res.references,
            sources:
              res.sources ||
              sourcesFromLegacy(res.references, (res as { memories_used?: number }).memories_used),
            at: nowIso(),
            actor: "Agent",
          },
        ];
        cacheMessages(session.threadId, next);
        return next;
      });
      setSelectedSessionId(CURRENT);
      await loadSnapshot(session.token);
      await refreshSessions(session.token);
      await loadSessionView(session.token, session.threadId, { restoreChat: false });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const sessionOptions = useMemo(() => {
    const rows: { value: string; label: string }[] = [
      {
        value: CURRENT,
        label: session
          ? `Current · ${shortId(session.threadId)} · now`
          : "Current session",
      },
    ];
    for (const s of sessions) {
      const sid = sessionIdOf(s);
      if (!sid || (session && sid === session.threadId)) continue;
      rows.push({
        value: sid,
        label: `${shortId(sid)} · ${fmtTime(s.updatedAt || s.createdAt)}`,
      });
    }
    return rows;
  }, [session, sessions]);

  const cloudLabel = health?.cloud_target
    ? `${health.cloud_target}${health.cloud?.mode ? ` · ${health.cloud.mode}` : ""}`
    : null;

  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-brand">
          <h1 className="brand">Agent Context Playground</h1>
          {cloudLabel && <span className="pill cloud">{cloudLabel}</span>}
        </div>
      </header>

      <div className="toolbar">
        <div className="user-switch" role="group" aria-label="Role">
          {USERS.map((u) => (
            <button
              key={u.key}
              type="button"
              className={`${u.cls}${activeKey === u.key ? " active" : ""}`}
              disabled={busy}
              onClick={() => void switchUser(u.key)}
            >
              {u.label}
            </button>
          ))}
        </div>

        {session && (
          <div className={`identity ${activeUser.cls}`} title={`${session.username} (${session.roles.join(", ")})`}>
            <span className="identity-meta">{session.userId}</span>
          </div>
        )}

        <div className="toolbar-right">
          <label className="session-select">
            <span className="sr-only">Session</span>
            <select
              value={selectedSessionId}
              disabled={!session || busy}
              onChange={(e) => void onSelectSession(e.target.value)}
            >
              {sessionOptions.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
          <button
            className="ghost"
            type="button"
            disabled={busy}
            onClick={() => void switchUser(activeKey)}
          >
            New session
          </button>
        </div>
      </div>

      {error && <div className="error">{error}</div>}

      <div className="layout">
        <aside className="panel acl">
          <h2>Access</h2>
          {!snap && <p className="meta">Loading…</p>}
          {snap && (
            <>
              <p className="acl-hint">
                <span className="asset ok compact">● allowed</span>
                <span className="asset denied compact">○ denied</span>
              </p>
              <AssetGroup title="Knowledge" items={snap.knowledge_bases} />
              <AssetGroup title="Policies" items={snap.policies} />
              <AssetGroup
                title="Skills / MCP"
                items={[...(snap.skills || []), ...(snap.mcp_tools || [])]}
              />
            </>
          )}
        </aside>

        <section className="chat">
          <div className="messages">
            {messages.map((m, i) => (
              <div
                key={i}
                className={`bubble ${m.role}${m.refused ? " refused" : ""}`}
              >
                <div className="bubble-meta">
                  <span className="bubble-actor">
                    {m.actor || (m.role === "user" ? session?.username || "You" : "Agent")}
                  </span>
                  {m.at && <time dateTime={m.at}>{fmtMsgTime(m.at)}</time>}
                </div>
                {m.role === "assistant" ? <MarkdownBody text={m.text} /> : m.text}
                {m.role === "assistant" && (
                  <AnswerSourcesPanel sources={m.sources || sourcesFromLegacy(m.references)} />
                )}
              </div>
            ))}
          </div>
          <form className="composer" onSubmit={onSend}>
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={
                activeUser.key === "engineer"
                  ? "Try: How do I rollback checkout? What is the Q1 P&L?"
                  : "Try: What is the Q1 P&L? What is the on-call ack time?"
              }
              disabled={!session || busy}
            />
            <button type="submit" disabled={!session || busy || !input.trim()}>
              {busy ? "…" : "Send"}
            </button>
          </form>
        </section>

        <aside className="panel traces">
          <button
            type="button"
            className="traces-toggle"
            onClick={() => setTracesOpen((v) => !v)}
            aria-expanded={tracesOpen}
          >
            <span>Traces</span>
            <span className="meta">
              {traceBusy
                ? "loading…"
                : `${(sessionDetail?.traces || []).length} run${(sessionDetail?.traces || []).length === 1 ? "" : "s"}`}
              {" · "}
              {tracesOpen ? "hide" : "show"}
            </span>
          </button>

          {tracesOpen && (
            <div className="traces-body">
              {!langsmithEnabled && (
                <p className="meta">Tracing is not configured.</p>
              )}
              {sessionDetail?.error && <p className="error">{sessionDetail.error}</p>}
              {(sessionDetail?.langsmith_url || langsmithUrl) && langsmithEnabled && (
                <p className="meta">
                  <a
                    href={sessionDetail?.langsmith_url || langsmithUrl}
                    target="_blank"
                    rel="noreferrer"
                  >
                    View trace details ↗
                  </a>
                </p>
              )}
              <div className="trace-list">
                {(sessionDetail?.traces || []).map((t) => (
                  <details key={t.id || String(t.timestamp)} className="trace-card" open={false}>
                    <summary className="trace-head">
                      <strong>{t.name || "chat"}</strong>
                      <span>
                        {fmtTime(t.timestamp)}
                        {t.latency != null ? ` · ${t.latency}s` : ""}
                      </span>
                    </summary>
                    <div className="span-list">
                      {(t.observations || [])
                        .slice()
                        .sort((a, b) =>
                          String(a.startTime || "").localeCompare(String(b.startTime || ""))
                        )
                        .map((o) => (
                          <details key={o.id || `${o.name}-${o.startTime}`} className="span">
                            <summary>
                              <span className={`kind ${obsKind(o)}`}>{obsKind(o)}</span>{" "}
                              {o.name || "span"}
                              {o.model ? ` · ${o.model}` : ""}
                            </summary>
                            <pre>
                              {JSON.stringify(
                                { input: o.input, output: o.output, metadata: o.metadata },
                                null,
                                2
                              )}
                            </pre>
                          </details>
                        ))}
                      {(!t.observations || t.observations.length === 0) && (
                        <p className="meta">No nested spans yet.</p>
                      )}
                    </div>
                  </details>
                ))}
                {langsmithEnabled &&
                  sessionDetail &&
                  (sessionDetail.traces || []).length === 0 &&
                  !traceBusy && (
                    <p className="meta">No traces yet — send a message.</p>
                  )}
              </div>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}

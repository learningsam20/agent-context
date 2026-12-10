const AGENT_API = import.meta.env.VITE_AGENT_API_URL || "http://localhost:5787";

export type Ref = {
  source_id: string;
  title: string;
  uri: string;
  snippet: string;
  score: number;
};

export type AnswerSources = {
  primary?: "memory" | "knowledge" | "tools" | "skills" | "mixed" | "none" | string;
  kinds?: string[];
  memory?: { key?: string; type?: string; preview?: string }[];
  knowledge?: {
    source_id?: string;
    title?: string;
    uri?: string;
    snippet?: string;
    score?: number;
  }[];
  tools?: { name?: string; detail?: string }[];
  skills?: { id?: string; detail?: string }[];
};

export type AccessItem = {
  id: string;
  title?: string;
  description?: string;
  allowed?: boolean;
};

export type AccessSnapshot = {
  user_id: string;
  roles: string[];
  policies: AccessItem[];
  knowledge_bases: AccessItem[];
  skills: AccessItem[];
  agents: AccessItem[];
  mcp_tools: AccessItem[];
};

export type ChatResponse = {
  answer: string;
  references: Ref[];
  sources?: AnswerSources;
  refused: boolean;
  user_id: string;
  roles: string[];
  skills: { id: string }[];
  agents: { id: string }[];
  mcp_tools: { id: string }[];
  thread_id?: string | null;
  cloud?: { provider?: string; mode?: string; search?: string; vault?: string };
};

export type Health = {
  status: string;
  cloud_target?: string;
  cloud?: { provider?: string; mode?: string; search?: string; vault?: string };
};

export async function fetchHealth() {
  const res = await fetch(`${AGENT_API}/health`);
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<Health>;
}

export async function login(username: string, password: string) {
  const res = await fetch(`${AGENT_API}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<{
    access_token: string;
    user_id: string;
    username: string;
    roles: string[];
  }>;
}

export async function accessSnapshot(token: string) {
  const res = await fetch(`${AGENT_API}/access/snapshot`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<AccessSnapshot>;
}

export async function chat(token: string, message: string, threadId: string) {
  const res = await fetch(`${AGENT_API}/copilotkit/chat`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ message, thread_id: threadId }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<ChatResponse>;
}

export type SessionRow = {
  id?: string;
  sessionId?: string;
  createdAt?: string;
  updatedAt?: string;
  userId?: string;
  [key: string]: unknown;
};

export type SessionList = {
  sessions: SessionRow[];
  langsmith_url?: string;
  project?: string;
  enabled?: boolean;
};

export type Observation = {
  id?: string;
  name?: string;
  type?: string;
  startTime?: string;
  endTime?: string;
  input?: unknown;
  output?: unknown;
  metadata?: Record<string, unknown>;
  model?: string;
  level?: string;
  statusMessage?: string;
};

export type TraceDetail = {
  id?: string;
  name?: string;
  timestamp?: string;
  input?: unknown;
  output?: unknown;
  metadata?: Record<string, unknown>;
  observations?: Observation[];
  latency?: number;
};

export type SessionDetail = {
  session_id: string;
  traces: TraceDetail[];
  langsmith_url?: string;
  error?: string;
};

export async function listSessions(token: string) {
  const res = await fetch(`${AGENT_API}/sessions`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<SessionList>;
}

export async function getSession(token: string, sessionId: string) {
  const res = await fetch(`${AGENT_API}/sessions/${encodeURIComponent(sessionId)}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<SessionDetail>;
}

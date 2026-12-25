import type { components } from "./openapi";

// Generated from the API by `npm run types`. Do not write response types by hand.
type Schemas = components["schemas"];
export type AiJob = keyof Schemas["AiJobs"];
export type AiProvider = Schemas["AiProvider"];
export type Settings = Schemas["Settings"];
export type ConnectionCheckResult = Schemas["ConnectionCheckResult"];
export type KeyTestResult = Schemas["KeyTestResult"];
export type Connectors = Schemas["ConnectorStatus"];
export type PrivateAnswer = Schemas["PrivateAnswer"];
export type SignIn = Schemas["SignIn"];
export type Agent = Schemas["Agent"];
export type AgentWithToken = Schemas["AgentWithToken"];
export type Action = Schemas["Action"];
export type Task = Schemas["Task"];
export type Outcome = Schemas["Outcome"];
export type Outcomes = Schemas["Outcomes"];
export type Crew = Schemas["Crew"];
export type Specialist = Schemas["Specialist"];
export type Person = Schemas["Person"];
export type ToolServer = Schemas["ToolServer"];
export type ServerTool = Schemas["ServerTool"];
export type AgentTurn = Schemas["AgentTurn"];
export type Message = Schemas["Message"];
export type Proactive = Schemas["Proactive"];
export type ProactiveReplay = Schemas["ProactiveReplay"];
export type KnowledgeBase = Schemas["KnowledgeBase"];
export type Document = Schemas["Document"];
export type SessionItem = Schemas["SessionItem"];
export type Session = Schemas["Session"];
export type TranscriptDownload = Schemas["TranscriptDownload"];

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, method = "GET", data?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  let body: BodyInit | undefined;
  if (data instanceof File) {
    headers["Content-Type"] = "application/octet-stream";
    headers["OpenMeet-Filename"] = encodeURIComponent(data.name);
    body = data;
  } else if (data !== undefined) {
    body = JSON.stringify(data);
  }
  const result = await fetch(`/api/workspace/${path}`, { method, headers, body });
  const raw = await result.text();
  let payload: unknown = null;
  if (raw) {
    try {
      payload = JSON.parse(raw);
    } catch {
      payload = null;
    }
  }
  if (!result.ok) {
    const detail =
      payload &&
      typeof payload === "object" &&
      "detail" in payload &&
      typeof (payload as { detail: unknown }).detail === "string"
        ? (payload as { detail: string }).detail
        : raw.trim().slice(0, 200) || `Request failed (HTTP ${result.status}).`;
    throw new ApiError(detail, result.status);
  }
  return (payload ?? {}) as T;
}

export type Settings = {
  recall_configured: boolean;
  openai_configured: boolean;
  recall_region: string;
  can_save: boolean;
  database_configured: boolean;
  knowledge_available: boolean;
};
export type KnowledgeBase = {
  id: string; name: string; document_count: number; ready_count: number; pending_count: number;
  allow_spoken_answers: boolean;
};
export type Document = { id: string; filename: string; status: string; error: string | null };
export type Source = { id: string; filename: string; page: number | null };
export type Summary = {
  overview: string;
  decisions: string[];
  action_items: { task: string; owner: string | null; due: string | null }[];
};

export class ApiError extends Error {
  constructor(message: string, public status: number) {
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
  const payload = await result.json();
  if (!result.ok) {
    throw new ApiError(typeof payload.detail === "string" ? payload.detail : "Check the input and try again.", result.status);
  }
  return payload as T;
}

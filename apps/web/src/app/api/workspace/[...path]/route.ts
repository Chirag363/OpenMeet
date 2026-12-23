import { NextRequest, NextResponse } from "next/server";

const cookieName = "openmeet_operator";
const backend = process.env.OPENMEET_BACKEND_URL || "http://127.0.0.1:8000";
const id = "[\\da-f]{8}(?:-[\\da-f]{4}){3}-[\\da-f]{12}";
const sessionPath = new RegExp(`^sessions/${id}(?:/(?:stop|recover|release-join|share|transcript|summary/retry))?$`, "i");
const knowledgePath = new RegExp(`^knowledge(?:/${id}(?:/documents(?:/${id}(?:/retry)?)?)?)?$`, "i");
const linkPath = /^connectors\/link\/[a-z]+$/;
const uploadPath = new RegExp(`^knowledge/${id}/documents$`, "i");
type Context = { params: Promise<{ path: string[] }> };

function response(data: unknown, status = 200) {
  return NextResponse.json(data, { status, headers: { "Cache-Control": "no-store" } });
}

async function safeJsonFromUpstream(result: Response): Promise<unknown> {
  const raw = await result.text();
  if (!raw) {
    return result.ok
      ? {}
      : { detail: `OpenMeet API returned an empty error response (HTTP ${result.status}).` };
  }
  try {
    return JSON.parse(raw);
  } catch {
    const snippet = raw.replace(/\s+/g, " ").trim().slice(0, 200);
    return {
      detail: snippet || `OpenMeet API returned an unexpected non-JSON response (HTTP ${result.status}).`,
    };
  }
}

function setSession(request: NextRequest, result: NextResponse, token: string) {
  result.cookies.set(cookieName, token, {
    httpOnly: true,
    sameSite: "strict",
    secure: request.nextUrl.protocol === "https:" || process.env.OPENMEET_DASHBOARD_HTTPS === "1",
    maxAge: token ? 8 * 60 * 60 : 0,
    path: "/api/workspace",
  });
}

async function requestBackend(path: string, method: string, token: string, body?: BodyInit, filename?: string) {
  return fetch(new URL(`/transport/${path}`, backend), {
    method,
    cache: "no-store",
    redirect: "error",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": filename ? "application/octet-stream" : "application/json",
      ...(filename ? { "OpenMeet-Filename": filename } : {}),
    },
    body,
    signal: AbortSignal.timeout(38_000),
  });
}

async function limitedBody(request: NextRequest, limit: number): Promise<ArrayBuffer | null> {
  if (!request.body) return new ArrayBuffer(0);
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > limit) {
        await reader.cancel();
        return null;
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const body = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.length;
  }
  return body.buffer;
}

async function handle(request: NextRequest, context: Context) {
  const { path: segments } = await context.params;
  const path = segments.join("/");
  const method = request.method;
  if (method !== "GET") {
    const host = request.headers.get("host");
    const origin = request.headers.get("origin");
    if (!host || (origin !== `https://${host}` && origin !== `http://${host}`)) {
      return response({ detail: "Invalid request origin" }, 403);
    }
  }

  try {
    if (path === "login" && method === "POST") {
      const bytes = await limitedBody(request, 1024);
      if (!bytes) return response({ detail: "Request is too large" }, 413);
      let payload;
      try { payload = JSON.parse(new TextDecoder().decode(bytes)); } catch { payload = null; }
      const token = payload?.token;
      if (typeof token !== "string" || !/^[!-~]{1,256}$/.test(token)) {
        return response({ detail: "Enter the operator token" }, 400);
      }
      const result = await requestBackend("settings", "GET", token);
      const data = await safeJsonFromUpstream(result);
      const session = response(data, result.status);
      if (result.ok) setSession(request, session, token);
      return session;
    }
    if (path === "logout" && method === "POST") {
      const loggedOut = response({ ok: true });
      setSession(request, loggedOut, "");
      return loggedOut;
    }

    if (!["settings", "settings/check", "settings/test", "sessions", "connectors", "connectors/ask"].includes(path) && !sessionPath.test(path) && !knowledgePath.test(path) && !linkPath.test(path)) {
      return response({ detail: "Unknown dashboard endpoint" }, 404);
    }
    const token = request.cookies.get(cookieName)?.value;
    if (!token) return response({ detail: "Sign in to OpenMeet" }, 401);
    const uploading = method === "POST" && uploadPath.test(path);
    const filename = uploading ? request.headers.get("openmeet-filename") : null;
    if (uploading && !filename) return response({ detail: "Select a file to upload" }, 422);
    const hasBody = method === "PUT" || (["knowledge", "settings/test", "connectors/ask"].includes(path) || linkPath.test(path)) && method === "POST" || uploading;
    const bytes = hasBody ? await limitedBody(request, uploading ? 5 * 1024 * 1024 : 8192) : undefined;
    if (bytes === null) return response({ detail: "Request is too large" }, 413);
    const result = await requestBackend(
      path, method, token, bytes && !uploading ? new TextDecoder().decode(bytes) : bytes, filename ?? undefined,
    );
    return response(await safeJsonFromUpstream(result), result.status);
  } catch {
    return response({ detail: "The OpenMeet backend did not respond. Check that it is running." }, 502);
  }
}

export const GET = handle;
export const POST = handle;
export const PUT = handle;
export const DELETE = handle;

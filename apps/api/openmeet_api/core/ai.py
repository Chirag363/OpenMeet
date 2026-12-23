"""AI provider catalog, and the one chat call every provider shares."""

from dataclasses import dataclass, field

import httpx


@dataclass(frozen=True)
class Provider:
    label: str
    base_url: str  # OpenAI-compatible root; chat is POST {base_url}/chat/completions
    env: str
    chat: str
    speech: str = ""  # Blank: the provider has no voice OpenMeet can use.
    embedding: str = ""
    effort: str = ""  # Keeps models that always reason quick enough for a live call.


# Order matters: "Automatic" uses the first provider that has a key.
PROVIDERS = {
    "openai": Provider("OpenAI", "https://api.openai.com/v1", "OPENAI_API_KEY",
                       "gpt-5.4-mini", "gpt-realtime-2.1-mini", "text-embedding-3-small"),
    "gemini": Provider("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY",
                       "gemini-3.5-flash-lite", "gemini-3.8-flash-lite-tts", "gemini-embedding-2", effort="low"),
    "anthropic": Provider("Anthropic Claude", "https://api.anthropic.com/v1", "ANTHROPIC_API_KEY", "claude-haiku-5-5"),
    "meta": Provider("Meta Muse", "https://api.meta.ai/v1", "META_API_KEY", "muse-spark-1.3", effort="low"),
    "opencode": Provider("OpenCode", "https://opencode.ai/inference/openai/v1", "OPENCODE_API_KEY", "deepseek-v4.1-flash"),
    "custom": Provider("OpenAI-compatible", "", "", ""),
}


@dataclass(frozen=True)
class Endpoint:
    """A provider, model, and key resolved for one job."""

    provider: str
    model: str
    key: str = field(default="", repr=False)
    base_url: str = ""


@dataclass(frozen=True)
class AI:
    chat: Endpoint
    speech: Endpoint | None = None
    embedding: Endpoint | None = None


async def complete(
    client: httpx.AsyncClient, endpoint: Endpoint, system: str, user: str, *,
    max_tokens: int, timeout: float, schema: dict | None = None,
) -> str:
    body: dict = {
        "model": endpoint.model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_completion_tokens": max_tokens,
    }
    if effort := PROVIDERS[endpoint.provider].effort:
        body["reasoning_effort"] = effort
    if schema:
        body["response_format"] = {
            "type": "json_schema", "json_schema": {"name": "result", "strict": True, "schema": schema},
        }
    response = await client.post(
        f"{endpoint.base_url}/chat/completions",
        headers={"Authorization": f"Bearer {endpoint.key}"} if endpoint.key else {},
        json=body, timeout=timeout,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"].get("content") or ""


def explain(error: Exception) -> str:
    """A short, operator-facing reason for a failed provider call."""
    if isinstance(error, httpx.HTTPStatusError):
        try:
            data = error.response.json()
            data = data[0] if isinstance(data, list) else data
            message = data["error"]["message"] if isinstance(data["error"], dict) else data["error"]
        except (ValueError, KeyError, TypeError, IndexError):
            message = error.response.reason_phrase
        return f"HTTP {error.response.status_code}: {' '.join(str(message).split())[:200]}"
    if isinstance(error, (TimeoutError, httpx.TimeoutException)):
        return "The provider took too long to respond"
    if isinstance(error, httpx.RequestError):
        return "Could not reach the provider"
    return str(error)[:200] if isinstance(error, ValueError) else type(error).__name__

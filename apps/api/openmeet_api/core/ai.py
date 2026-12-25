"""AI provider catalog, and the one chat call every provider shares."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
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


MAX_TOOL_ROUNDS = 4
# Providers list everything they serve. A model whose name has one of these cannot write a chat answer.
NOT_CHAT = ("embed", "tts", "whisper", "transcribe", "audio", "realtime", "image", "dall-e", "imagen", "veo", "sora",
            "moderation", "aqa", "live")


async def _chat(client: httpx.AsyncClient, endpoint: Endpoint, body: dict, timeout: float, waits: Sequence[float]) -> dict:
    for wait in (*waits, None):
        try:
            response = await client.post(
                f"{endpoint.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {endpoint.key}"} if endpoint.key else {},
                json=body, timeout=timeout,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as error:
            status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else 503
            if wait is None or (status < 500 and status != 429):
                raise
            await asyncio.sleep(wait)


async def complete(
    client: httpx.AsyncClient, endpoint: Endpoint, system: str, user: str, *,
    max_tokens: int, timeout: float, schema: dict | None = None, toolbox=None, rounds: int = MAX_TOOL_ROUNDS,
    waits: Sequence[float] = (), checkpoint: Callable[[list], Awaitable[bool]] | None = None,
) -> str:
    """One chat reply. With a toolbox, the model may call its tools a few times first.

    For longer work, `waits` are the pauses before asking a busy provider again, and `checkpoint` runs before each round.
    It may add messages, and returns False when the next reply has to be the last."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    body: dict = {"model": endpoint.model, "messages": messages, "max_completion_tokens": max_tokens}
    if effort := PROVIDERS[endpoint.provider].effort:
        body["reasoning_effort"] = effort
    if schema:
        body["response_format"] = {
            "type": "json_schema", "json_schema": {"name": "result", "strict": True, "schema": schema},
        }
    for remaining in range(rounds if toolbox else 0, -1, -1):
        if checkpoint and not await checkpoint(messages):
            remaining = 0
        body.pop("tools", None)
        if remaining:
            body["tools"] = toolbox.definitions
        try:
            data = await _chat(client, endpoint, body, timeout, waits)
        except httpx.HTTPStatusError as error:
            # Some local models refuse a request that has tools, so ask once more without them.
            if error.response.status_code != 400 or endpoint.provider != "custom" or len(messages) > 2 or not body.pop("tools", None):
                raise
            remaining, data = 0, await _chat(client, endpoint, body, timeout, waits)
        if toolbox:
            toolbox.tokens += (data.get("usage") or {}).get("total_tokens") or 0
        message = data["choices"][0]["message"]
        calls = message.get("tool_calls")
        if not calls or not remaining:
            break
        # Send the message back untouched: some models attach a signature to each call and check it.
        messages.append(message)
        for call in calls:
            messages.append({
                "role": "tool", "tool_call_id": call["id"],
                "content": await toolbox.run(call["function"]["name"], call["function"]["arguments"]),
            })
    return message.get("content") or ""


async def chat_models(client: httpx.AsyncClient, endpoint: Endpoint) -> list[str]:
    headers = {"Authorization": f"Bearer {endpoint.key}"} if endpoint.key else {}
    if endpoint.provider == "anthropic":  # Its model list is not part of the OpenAI-compatible API.
        headers = {"x-api-key": endpoint.key, "anthropic-version": "2023-06-01"}
    response = await client.get(f"{endpoint.base_url}/models", headers=headers, timeout=10)
    response.raise_for_status()
    names = {item["id"].removeprefix("models/") for item in response.json()["data"]}
    return sorted(name for name in names if not any(word in name.lower() for word in NOT_CHAT))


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

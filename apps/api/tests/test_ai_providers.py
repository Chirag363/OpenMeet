import asyncio
import base64
import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from openmeet_api.core.ai import Endpoint, complete
from openmeet_api.core.config import TransportSettings
from openmeet_api.core.credentials import CredentialStore, ProviderKeys
from openmeet_api.features.agent.speech import synthesize, to_wav
from openmeet_api.features.knowledge.embeddings import embed
from openmeet_api.features.meetings.screens import STATIC
from openmeet_api.main import create_app, reconcile_meetings
from openmeet_api.transports.base import Status


OPERATOR = {"Authorization": "Bearer operator-example"}


def settings(**changes):
    values = {"public_url": "https://openmeet.example", "region": "us-west-2", "admin_token": "operator-example",
              "api_key": "recall-env-key", "webhook_key": b"env webhook key",
              "encryption_key": Fernet.generate_key().decode()}
    return TransportSettings(**(values | changes))


def call(handler, operation):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await operation(client)
    return asyncio.run(run())


def test_a_gemini_key_alone_enables_every_job(tmp_path):
    keys = CredentialStore(settings(), tmp_path / "keys.bin")
    assert keys.ai is None
    keys.save(ProviderKeys(gemini_key="gemini-key"))
    assert [job.provider for job in (keys.ai.chat, keys.ai.speech, keys.ai.embedding)] == ["gemini"] * 3
    assert keys.recall_api_key == "recall-env-key"


def test_jobs_can_use_different_providers(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENMEET_CHAT_MODEL", "gpt-only-model")
    keys = CredentialStore(settings(ai_keys={"openai": "env-openai"}), tmp_path / "keys.bin")
    assert keys.ai.chat.model == "gpt-only-model"
    keys.save(ProviderKeys(anthropic_key="claude-key", gemini_key="gemini-key",
                           chat_provider="anthropic", speech_provider="gemini"))
    ai = keys.ai
    assert (ai.chat.provider, ai.chat.key, ai.chat.model) == ("anthropic", "claude-key", "claude-haiku-5-5")
    assert (ai.speech.provider, ai.embedding.provider) == ("gemini", "openai")


def test_text_only_provider_has_no_voice(tmp_path):
    keys = CredentialStore(settings(ai_keys={"anthropic": "claude-key"}), tmp_path / "keys.bin")
    assert keys.ai.chat.provider == "anthropic"
    assert keys.ai.speech is None and keys.embedding is None


def test_custom_provider_needs_no_key(tmp_path):
    keys = CredentialStore(settings(), tmp_path / "keys.bin")
    keys.save(ProviderKeys(chat_provider="custom", chat_model="llama", custom_base_url="http://ollama:11434/v1/"))
    assert keys.ai.chat == Endpoint("custom", "llama", "", "http://ollama:11434/v1")


@pytest.mark.parametrize("values", [
    {"speech_provider": "anthropic"}, {"embedding_provider": "custom"}, {"chat_provider": "unknown"},
    {"chat_provider": "custom"}, {"custom_base_url": "file:///etc/passwd"}, {"gemini_key": "has space"},
])
def test_unsupported_choices_are_rejected(values):
    with pytest.raises(ValueError):
        ProviderKeys(**values)


def test_saving_one_key_keeps_the_others(tmp_path):
    path, config = tmp_path / "keys.bin", settings()
    with TestClient(create_app(config, credential_path=path)) as client:
        def save(**values):
            return client.put("/transport/settings", headers=OPERATOR, json=values)

        assert save(openai_key="openai-key", chat_model="gpt-custom").status_code == 200
        saved = save(openai_key="", gemini_key="gemini-key", chat_provider="gemini", chat_model="")
        assert saved.json()["ai"]["chat"] == {"provider": "gemini", "model": "gemini-3.5-flash-lite"}
        assert "gemini-key" not in saved.text and "openai-key" not in saved.text
        assert save(chat_provider="custom").status_code == 422
    keys = CredentialStore(config, path)
    assert keys.ai_key("openai") == "openai-key" and keys.ai_key("gemini") == "gemini-key"


def test_gemini_voice_is_not_stored_and_returns_wav():
    pcm = b"\1\0" * 8

    def respond(request):
        assert request.url == "https://generativelanguage.googleapis.com/v1beta/interactions"
        assert request.headers["x-goog-api-key"] == "gemini-key"
        body = json.loads(request.content)
        assert body["store"] is False
        assert body["input"][0]["content"][0]["text"] == "Release Friday."
        return httpx.Response(200, json={"steps": [
            {"type": "user_input", "content": [{"type": "text", "text": "Release Friday."}]},
            {"type": "model_output", "content": [{"type": "audio", "data": base64.b64encode(pcm).decode()}]},
        ]})

    endpoint = Endpoint("gemini", "gemini-3.8-flash-lite-tts", "gemini-key")
    assert call(respond, lambda client: synthesize(client, endpoint, "Release Friday.")) == to_wav(pcm)
    with pytest.raises(ValueError):
        call(lambda _: httpx.Response(200, json={"steps": []}), lambda client: synthesize(client, endpoint, "Hi"))


def test_gemini_voice_uses_the_sister_model_when_the_daily_limit_is_reached():
    asked = []

    def respond(request):
        asked.append(json.loads(request.content)["model"])
        if len(asked) == 1:
            return httpx.Response(429)
        return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [
            {"type": "audio", "data": base64.b64encode(b"\1\0").decode()}]}]})

    endpoint = Endpoint("gemini", "gemini-3.8-flash-lite-tts", "k")
    assert call(respond, lambda client: synthesize(client, endpoint, "Hi")).startswith(b"RIFF")
    assert asked == ["gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"]
    with pytest.raises(httpx.HTTPStatusError):
        call(lambda _: httpx.Response(429), lambda client: synthesize(client, endpoint, "Hi"))


def test_gemini_embeds_each_text_separately():
    def respond(request):
        items = json.loads(request.content)["requests"]
        assert request.url.path.endswith("/models/gemini-embedding-2:batchEmbedContents")
        assert [item["content"]["parts"][0]["text"] for item in items] == ["title: none | text: a", "title: none | text: b"]
        assert all(item["outputDimensionality"] == 1536 for item in items)
        return httpx.Response(200, json={"embeddings": [{"values": [0.1] * 1536}, {"values": [0.2] * 1536}]})

    endpoint = Endpoint("gemini", "gemini-embedding-2", "gemini-key")
    first, second = call(respond, lambda client: embed(client, endpoint, ["a", "b"]))
    assert (first[0], second[0]) == (0.1, 0.2)


def test_reasoning_effort_is_only_sent_where_supported():
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ready"}}]})

    for provider in ("gemini", "anthropic"):
        endpoint = Endpoint(provider, "model", "key", "https://provider.example")
        assert call(respond, lambda client: complete(client, endpoint, "s", "u", max_tokens=5, timeout=1)) == "ready"
    assert sent[0]["reasoning_effort"] == "low" and "reasoning_effort" not in sent[1]


def mocked(tmp_path, handler, **changes):
    client = TestClient(create_app(settings(**changes), credential_path=tmp_path / "k"))
    client.__enter__()
    client.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


def test_check_reports_why_a_provider_failed(tmp_path):
    client = mocked(tmp_path, lambda request: (
        httpx.Response(401, json={"error": {"message": "invalid x-api-key"}}) if "anthropic" in request.url.host
        else httpx.Response(200, text="Example Domain")), ai_keys={"anthropic": "bad"})
    result = client.post("/transport/settings/check", headers=OPERATOR).json()
    client.__exit__(None, None, None)
    assert (result["recall"], result["public_url"], result["text_model"]) == (True, False, False)
    assert result["errors"]["text_model"] == "HTTP 401: invalid x-api-key"
    assert "does not lead to this OpenMeet server" in result["errors"]["public_url"]


def test_join_is_refused_when_the_public_url_is_not_openmeet(tmp_path):
    seen = []

    def respond(request):
        seen.append(request.url.host)
        return httpx.Response(200, text="Example Domain")

    client = mocked(tmp_path, respond)
    result = client.put(f"/transport/sessions/{uuid4()}", headers=OPERATOR,
                        json={"meeting_url": "https://meet.google.com/abc-defg-hij"})
    client.__exit__(None, None, None)
    assert result.status_code == 409 and "Recall cannot reach OpenMeet" in result.json()["detail"]
    assert seen == ["openmeet.example"]  # No bot was created.


def test_public_url_check_survives_slow_local_dns(tmp_path):
    script = (STATIC / "meeting-agent.js").read_bytes()
    known = {"value": True}

    def respond(request):
        if request.url.host == "openmeet.example":
            raise httpx.ConnectError("Name or service not known")
        if request.url.host == "1.1.1.1":
            return httpx.Response(200, json={"Answer": [{"type": 1, "data": "192.0.2.7"}] if known["value"] else []})
        if request.url.host == "192.0.2.7":
            assert request.headers["Host"] == request.extensions["sni_hostname"] == "openmeet.example"
            return httpx.Response(200, content=script)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ready"}}]})

    client = mocked(tmp_path, respond, ai_keys={"anthropic": "k"})
    assert client.post("/transport/settings/check", headers=OPERATOR).json()["public_url"] is True
    known["value"] = False
    assert "not reachable" in client.post("/transport/settings/check", headers=OPERATOR).json()["errors"]["public_url"]
    client.__exit__(None, None, None)


def test_one_key_can_be_tested_without_saving(tmp_path):
    def respond(request):
        if request.headers["Authorization"] != "Bearer good":
            return httpx.Response(400, json=[{"error": {"message": "API key not valid."}}])
        return httpx.Response(200, json={"choices": [{"message": {"content": "ready"}}]})

    client = mocked(tmp_path, respond)

    def check(**body):
        return client.post("/transport/settings/test", headers=OPERATOR, json=body).json()

    assert check(provider="gemini", key="good")["ok"]
    assert check(provider="gemini", key="wrong") == {"ok": False, "detail": "HTTP 400: API key not valid."}
    assert check(provider="gemini") == {"ok": False, "detail": "Enter a key to test"}
    assert client.app.state.credentials.ai is None
    assert client.post("/transport/settings/test", json={"provider": "gemini"}).status_code == 401
    client.__exit__(None, None, None)


def test_status_updates_without_a_lifecycle_webhook(monkeypatch):
    session = SimpleNamespace(status=Status.JOINING)

    class Probe:
        active = session

        async def recover(self, item):
            item.status = Status.LISTENING
            return item

    updates = []
    sleeps = iter([None, asyncio.CancelledError()])

    async def sleep(_):
        if error := next(sleeps):
            raise error

    monkeypatch.setattr("openmeet_api.main.asyncio.sleep", sleep)
    floor = SimpleNamespace(update=lambda item: updates.append(item.status))

    async def stay(_):
        return False

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(reconcile_meetings(Probe(), floor, SimpleNamespace(leave_if_empty=stay)))
    assert updates == [Status.LISTENING]

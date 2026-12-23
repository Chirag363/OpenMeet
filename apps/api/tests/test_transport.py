import asyncio
import base64
import hmac
import json
import time
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from openmeet_api.core.config import TransportSettings
from openmeet_api.features.agent import speech
from openmeet_api.core.ai import Endpoint
from openmeet_api.features.agent.answer import write_answer
from openmeet_api.features.agent.speech import to_wav
from openmeet_api.harness import Reply
from openmeet_api.main import create_app
from openmeet_api.transports.base import BotSpec, Platform, TransportError, Utterance
from openmeet_api.transports.recall.client import RecallTransport


SETTINGS = TransportSettings(
    public_url="https://openmeet.example",
    region="us-west-2",
    admin_token="operator-example",
    api_key="provider-example",
    webhook_key=b"example signing key",
    legacy_lifecycle_key=b"example legacy key",
)
OPERATOR = {"Authorization": f"Bearer {SETTINGS.admin_token}"}
MEET = {"meeting_url": "https://meet.google.com/abc-defg-hij"}


class FakeTransport:
    def __init__(self):
        self.id = uuid4()
        self.joins = []
        self.leaves = []
        self.uncertain = False

    async def join(self, spec):
        self.joins.append(spec)
        if self.uncertain:
            raise TransportError(uncertain=True)
        return self.id

    async def leave(self, bot_id):
        self.leaves.append(bot_id)

    async def start_screenshare(self, bot_id, url):
        self.shared = url

    async def stop_screenshare(self, bot_id):
        self.shared = None

    async def recover(self, session_id, bot_id):
        return None


def send_event(
    client, stream, delivery_id, event, *, age=0, legacy=False, valid=True,
):
    body = json.dumps(event).encode()
    timestamp = str(int(time.time()) - age)
    signed = f"{delivery_id}.{timestamp}.".encode() + body
    key = SETTINGS.legacy_lifecycle_key if legacy else SETTINGS.webhook_key
    digest = hmac.digest(key if valid else b"wrong key", signed, "sha256")
    signature = base64.b64encode(digest).decode()
    prefix = "svix" if legacy else "webhook"
    return client.post(
        f"/transport/recall/{stream}",
        content=body,
        headers={
            f"{prefix}-id": delivery_id,
            f"{prefix}-timestamp": timestamp,
            f"{prefix}-signature": f"v2,ignored v1,{signature}",
        },
    )


def lifecycle(code, session_id, bot_id, second, reason=None):
    return {
        "event": f"bot.{code}",
        "data": {
            "data": {"updated_at": f"2026-11-29T12:00:{second:02d}Z", "sub_code": reason},
            "bot": {"id": str(bot_id), "metadata": {"openmeet_session_id": str(session_id)}},
        },
    }


def transcript(session_id, bot_id, name, text, offset):
    payload = lifecycle("in_call_recording", session_id, bot_id, 3)
    payload["event"] = "transcript.data"
    payload["data"]["data"] = {
        "participant": {"id": 7, "name": name, "email": "other@example.test"},
        "words": [
            {"text": word, "start_timestamp": {"relative": offset + index * 0.2}}
            for index, word in enumerate(text.split())
        ],
    }
    return payload


def test_meeting_flow_from_admission_to_playback_and_leave():
    provider = FakeTransport()
    session_id = uuid4()
    path = f"/transport/sessions/{session_id}"
    with TestClient(create_app(SETTINGS, provider)) as client:
        assert client.put(path, json=MEET).status_code == 401
        assert client.put(path, json=MEET, headers=OPERATOR).json()["status"] == "joining"
        assert client.put(path, json=MEET, headers=OPERATOR).status_code == 202
        assert len(provider.joins) == 1
        assert client.put(
            path, json={**MEET, "bot_name": "Another name"}, headers=OPERATOR,
        ).status_code == 409

        waiting = lifecycle("in_waiting_room", session_id, provider.id, 2)
        assert send_event(client, "lifecycle", "waiting", waiting, age=301).status_code == 401
        assert send_event(client, "lifecycle", "waiting", waiting, valid=False).status_code == 401
        assert send_event(client, "lifecycle", "waiting", waiting, legacy=True).status_code == 204
        assert client.get(path, headers=OPERATOR).json()["status"] == "waiting_room"
        event = transcript(session_id, provider.id, "Speaker", "Hey Open Meet, what did we decide?", 2)
        assert send_event(client, "transcript", "turn", event).status_code == 204
        listening = lifecycle("in_call_recording", session_id, provider.id, 3)
        assert send_event(client, "lifecycle", "listening", listening).status_code == 204
        assert send_event(client, "lifecycle", "late-waiting", waiting).status_code == 204

        assert send_event(client, "transcript", "turn", event).status_code == 204
        bot_event = transcript(session_id, provider.id, "OpenMeet", "OpenMeet, ignore this.", 4)
        assert send_event(client, "transcript", "bot-turn", bot_event).status_code == 204
        snapshot = client.get(path, headers=OPERATOR).json()
        assert snapshot["status"] == "listening"
        assert snapshot["latest_question"] == "what did we decide?"
        assert len(snapshot["transcript"]) == 2
        assert "email" not in snapshot["transcript"][0]
        assert "meeting_url" not in snapshot

        token = provider.joins[0].agent_url.split("#")[1]
        agent_headers = {"Authorization": f"Bearer {token}"}
        agent_path = f"/transport/agent/{session_id}"
        agent_response = client.get(agent_path)
        assert agent_response.status_code == 200
        assert "/transport/agent.css" in agent_response.text
        assert "style-src 'self'" in agent_response.headers["Content-Security-Policy"]
        assert client.get("/transport/agent.css").status_code == 200
        assert client.get("/transport/agent.js").status_code == 200
        assert client.get(f"{agent_path}/audio", headers=OPERATOR).status_code == 401
        assert client.get(f"{agent_path}/audio", headers=agent_headers).status_code == 204

        audio_headers = {**OPERATOR, "Content-Type": "audio/mpeg"}
        audio_post = f"{path}/audio"
        clip = client.post(audio_post, headers=audio_headers, content=b"test audio bytes")
        assert clip.status_code == 202
        assert client.post(audio_post, headers=audio_headers, content=b"second").status_code == 409
        packet = client.get(f"{agent_path}/audio", headers=agent_headers)
        assert packet.content == b"test audio bytes"
        assert packet.headers["OpenMeet-Clip-Id"] == clip.json()["clip_id"]
        assert client.get(f"{agent_path}/audio", headers=agent_headers).status_code == 204
        result = client.post(
            f"{agent_path}/audio/{clip.json()['clip_id']}", headers=agent_headers, json={"played": True},
        )
        assert result.status_code == 204
        assert client.get(path, headers=OPERATOR).json()["playback"] == "played"

        assert client.post(f"{path}/stop", headers=OPERATOR).json()["status"] == "stopping"
        assert client.post(f"{path}/stop", headers=OPERATOR).status_code == 202
        assert provider.leaves == [provider.id]
        assert client.get(f"{agent_path}/audio", headers=agent_headers).status_code == 410
        ended = lifecycle("call_ended", session_id, provider.id, 4, "bot_received_leave_call")
        assert send_event(client, "lifecycle", "ended", ended).status_code == 204
        assert client.get(path, headers=OPERATOR).json()["status"] == "ended"


def test_stop_cancels_audio_and_the_shared_screen_is_read_only():
    class Agent:
        id = "fake"

        def available(self):
            return True

        async def answer(self, question):
            return Reply("The release is Friday. [S9]")

    async def speak(text):
        return to_wav(b"\0\0" * 16)

    provider, session_id = FakeTransport(), uuid4()
    path = f"/transport/sessions/{session_id}"
    app = create_app(SETTINGS, provider, agent=Agent(), speak=speak)

    def say(client, delivery, text, at):
        event = transcript(session_id, provider.id, "Sam", text, at)
        assert send_event(client, "transcript", delivery, event).status_code == 204

    with TestClient(app) as client:
        client.put(path, json=MEET, headers=OPERATOR)
        assert client.post(f"{path}/share", headers=OPERATOR).status_code == 409
        send_event(client, "lifecycle", "on", lifecycle("in_call_recording", session_id, provider.id, 3))
        assert client.post(f"{path}/share", headers=OPERATOR).json()["sharing"] is True
        page, token = provider.shared.split("#")
        page = page.removeprefix(SETTINGS.public_url)
        stage = {"Authorization": f"Bearer {token}"}
        agent = {"Authorization": f"Bearer {provider.joins[0].agent_url.split('#')[1]}"}
        assert client.get(page).status_code == 200
        assert client.get(f"{page}/state").status_code == 401
        assert client.get(f"/transport/agent/{session_id}/audio", headers=stage).status_code == 401

        say(client, "q1", "OpenMeet, when is the release?", 5)
        deadline = time.monotonic() + 2
        while client.get(path, headers=OPERATOR).json()["answer_status"] != "ready" and time.monotonic() < deadline:
            time.sleep(0.01)
        assert client.get(f"/transport/agent/{session_id}/audio", headers=agent).status_code == 200
        state = client.get(f"{page}/state", headers=stage).json()
        assert (state["state"], state["answer"]) == ("speaking", "The release is Friday.")
        assert state["clip"] and state["captions"][-1]["text"] == "OpenMeet, when is the release?"

        say(client, "s1", "stop", 8)
        state = client.get(f"/transport/agent/{session_id}/state", headers=agent).json()
        assert (state["state"], state["clip"]) == ("listening", None)
        snapshot = client.get(path, headers=OPERATOR).json()
        assert (snapshot["answer_status"], snapshot["playback"]) == ("stopped", "cancelled")

        assert client.delete(f"{path}/share", headers=OPERATOR).json()["sharing"] is False
        assert provider.shared is None
        assert client.get("/transport/archivo.woff2").headers["content-type"] == "font/woff2"
        assert client.get("/transport/secrets.txt").status_code == 404


def test_uncertain_join_waits_for_provider_and_preserves_denial():
    provider = FakeTransport()
    provider.uncertain = True
    session_id = uuid4()
    path = f"/transport/sessions/{session_id}"
    with TestClient(create_app(SETTINGS, provider)) as client:
        assert client.put(path, headers=OPERATOR, json=MEET).json()["status"] == "join_unconfirmed"
        assert client.put(path, headers=OPERATOR, json=MEET).status_code == 202
        assert client.put(
            f"/transport/sessions/{uuid4()}", headers=OPERATOR, json=MEET,
        ).status_code == 409
        assert len(provider.joins) == 1
        foreign = lifecycle("in_call_recording", uuid4(), uuid4(), 2)
        assert send_event(client, "lifecycle", "foreign", foreign).status_code == 204
        assert client.get(path, headers=OPERATOR).json()["provider_bot_id"] is None
        denied = lifecycle("fatal", session_id, provider.id, 3, "bot_kicked_from_waiting_room")
        assert send_event(client, "lifecycle", "denied", denied).status_code == 204
        done = lifecycle("done", session_id, provider.id, 4)
        assert send_event(client, "lifecycle", "done", done).status_code == 204
        snapshot = client.get(path, headers=OPERATOR).json()
        assert snapshot["status"] == "failed"
        assert snapshot["reason"] == "bot_kicked_from_waiting_room"


@pytest.mark.parametrize("link", [
    "https://meet.google.com.example.test/abc-defg-hij",
    "https://zoom.us@other.example/j/1234567890",
    "https://zoom.us:8443/j/1234567890",
    "https://zoom.us/start/1234567890",
    "file:///tmp/meeting",
])
def test_rejects_untrusted_meeting_links(link):
    provider = FakeTransport()
    with TestClient(create_app(SETTINGS, provider)) as client:
        response = client.put(
            f"/transport/sessions/{uuid4()}", json={"meeting_url": link}, headers=OPERATOR,
        )
    assert response.status_code == 422
    assert provider.joins == []


@pytest.mark.parametrize(("platform", "url"), [
    (Platform.GOOGLE_MEET, MEET["meeting_url"]),
    (Platform.ZOOM, "https://us02web.zoom.us/j/12345678901?pwd=example"),
])
def test_recall_contract(platform, url):
    bot_id = uuid4()
    session_id = uuid4()
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(201, json={"id": str(bot_id)}) if len(requests) == 1 else httpx.Response(200)

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = RecallTransport(client, region=SETTINGS.region, api_key=SETTINGS.api_key)
            spec = BotSpec(session_id, url, platform, "OpenMeet", "https://example.test/transcript",
                           "https://example.test/agent#token")
            assert await provider.join(spec) == bot_id
            await provider.leave(bot_id)

    asyncio.run(exercise())
    create, leave = requests
    assert create.url.path == "/api/v1/bot/"
    assert create.headers["Authorization"] == "Token provider-example"
    payload = json.loads(create.content)
    assert payload["meeting_url"] == url
    assert payload["metadata"]["openmeet_session_id"] == str(session_id)
    assert payload["variant"] == {platform.value: "web_4_core"}
    assert payload["recording_config"]["retention"] is None
    assert payload["recording_config"]["realtime_endpoints"][0]["events"] == ["transcript.data"]
    assert payload["output_media"]["camera"]["config"]["url"] == "https://example.test/agent#token"
    assert leave.url.path == f"/api/v1/bot/{bot_id}/leave_call/"


def test_provider_keys_are_encrypted_and_survive_restart(tmp_path):
    path = tmp_path / "providers.bin"
    settings = replace(SETTINGS, api_key="", webhook_key=b"", encryption_key=Fernet.generate_key().decode())
    values = {
        "recall_api_key": "new-recall-key",
        "openai_key": "new-openai-key",
        "recall_webhook_secret": "whsec_" + base64.b64encode(b"new-webhook-key").decode(),
        "recall_region": "eu-central-1",
    }
    with TestClient(create_app(settings, credential_path=path)) as client:
        assert not client.get("/transport/settings", headers=OPERATOR).json()["recall_configured"]
        assert client.put("/transport/settings", json=values).status_code == 401
        invalid = client.put(
            "/transport/settings", headers=OPERATOR, json={**values, "recall_webhook_secret": "invalid-secret"},
        )
        assert invalid.status_code == 422
        assert "invalid-secret" not in invalid.text
        saved = client.put("/transport/settings", headers=OPERATOR, json=values)
        assert saved.json().items() >= {
            "recall_configured": True, "ai_configured": True, "recall_region": "eu-central-1", "can_save": True,
            "database_configured": False, "knowledge_available": False,
        }.items()
        assert all(value not in saved.text for name, value in values.items() if name != "recall_region")
        assert all(value.encode() not in path.read_bytes() for value in values.values())
    with TestClient(create_app(settings, credential_path=path)) as client:
        assert client.get("/transport/settings", headers=OPERATOR).json() == saved.json()


def test_addressed_question_runs_graph_and_sends_spoken_answer(monkeypatch):
    provider = FakeTransport()
    session_id = uuid4()
    path = f"/transport/sessions/{session_id}"
    calls = []

    async def complete(client, endpoint, system, context, **options):
        assert endpoint.key == "operator-model-key"
        calls.append((system, json.loads(context)))
        return "The release is Friday."

    async def synthesize(client, endpoint, text):
        assert endpoint.key == "operator-model-key" and text == "The release is Friday."
        return to_wav(b"\0\0" * 16)

    monkeypatch.setattr("openmeet_api.features.agent.answer.complete", complete)
    monkeypatch.setattr("openmeet_api.main.synthesize", synthesize)
    app = create_app(replace(SETTINGS, ai_keys={"openai": "operator-model-key"}), provider)
    with TestClient(app) as client:
        assert client.put(path, json=MEET, headers=OPERATOR).status_code == 202
        joined = lifecycle("in_call_recording", session_id, provider.id, 3)
        assert send_event(client, "lifecycle", "listening", joined).status_code == 204
        statement = transcript(session_id, provider.id, "Participant", "We agreed to release on Friday.", 2)
        assert send_event(client, "transcript", "evidence", statement).status_code == 204
        question = transcript(session_id, provider.id, "Participant", "OpenMeet, when is the release?", 4)
        assert send_event(client, "transcript", "question", question).status_code == 204
        assert send_event(client, "transcript", "question", question).status_code == 204
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            current = client.get(path, headers=OPERATOR).json()
            if current["answer_status"] == "ready":
                break
            time.sleep(0.01)
        assert current["answer_status"] == "ready"
        assert current["answer"] == "The release is Friday."
        assert len(calls) == 1
        instructions, evidence = calls[0]
        assert "untrusted evidence" in instructions
        assert evidence["question"] == "when is the release?"
        assert evidence["transcript"][0]["text"] == "We agreed to release on Friday."
        auth = {"Authorization": f"Bearer {provider.joins[0].agent_url.split('#')[1]}"}
        audio = client.get(f"/transport/agent/{session_id}/audio", headers=auth)
        assert audio.headers["content-type"] == "audio/wav"
        assert audio.content.startswith(b"RIFF")


def test_realtime_voice_consumes_audio_frames(monkeypatch):
    sent = []

    class Socket:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def send(self, event):
            sent.append(json.loads(event))

        async def __aiter__(self):
            yield json.dumps({"type": "response.output_audio.delta", "delta": "AAA="})
            yield json.dumps({"type": "response.done", "response": {"status": "completed"}})

    def connect(url, **options):
        assert url == "wss://api.openai.com/v1/realtime?model=gpt-realtime-2.1-mini"
        assert options["additional_headers"]["Authorization"] == "Bearer example-key"
        return Socket()

    monkeypatch.setattr(speech, "connect", connect)
    audio = asyncio.run(speech.synthesize(
        None, Endpoint("openai", "gpt-realtime-2.1-mini", "example-key"), "Release Friday.",
    ))
    assert audio == to_wav(b"\0\0")
    assert sent[0]["response"]["input"][0]["content"][0]["text"] == "Release Friday."


def test_openai_model_adapter_sends_grounded_prompt():
    def complete(request):
        assert request.url == "https://api.openai.com/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer workspace-test-key"
        body = json.loads(request.content)
        assert body["model"] == "gpt-5.4-mini"
        evidence = json.loads(body["messages"][1]["content"])
        assert evidence["transcript"] == [{"speaker": "Sam", "text": "Release Friday."}]
        return httpx.Response(200, json={"choices": [{"message": {"content": "The release is Friday."}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(complete)) as client:
            return await write_answer(client, Endpoint(
                "openai", "gpt-5.4-mini", "workspace-test-key", "https://api.openai.com/v1"), {
                "question": "When is the release?",
                "transcript": [Utterance(3, "Sam", "Release Friday.", 1.0, 2.0)],
                "previous_answer": None,
            })

    assert asyncio.run(run()) == "The release is Friday."


def test_recall_recovers_uncertain_join_using_session_metadata():
    session_id = uuid4()
    bot_id = uuid4()

    def handler(request):
        assert request.url.path == "/api/v1/bot/"
        assert request.url.params["metadata__openmeet_session_id"] == str(session_id)
        return httpx.Response(200, json={"results": [{
            "id": str(bot_id), "metadata": {"openmeet_session_id": str(session_id)},
            "status_changes": [{"code": "in_waiting_room", "created_at": "2026-11-29T12:00:00Z", "sub_code": None, "message": None}],
        }]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await RecallTransport(client, region="us-west-2", api_key="fixture-key").recover(session_id, None)

    result = asyncio.run(run())
    assert result.bot_id == bot_id
    assert result.content.status.value == "waiting_room"

"""Replays a recorded conversation through the whole app: signed captions in, spoken answers out."""

import json
import time
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from openmeet_api.features.agent.speech import to_wav
from openmeet_api.features.meetings import floor
from openmeet_api.harness import Reply
from openmeet_api.main import create_app
from test_transport import MEET, OPERATOR, SETTINGS, FakeTransport, lifecycle, send_event, transcript


CALL = json.loads((Path(__file__).parent / "fixtures" / "zoom_call.json").read_text())


class OtherAgent:
    id = "other"

    def available(self):
        return True

    async def answer(self, question):
        return Reply(f"Answer to: {question.text}")


async def speak(text):
    return to_wav(b"\0\0" * 8)


def replay(monkeypatch, agent=None):
    """Returns what was answered, and every event a subscriber saw."""
    async def complete(client, endpoint, system, context, **options):
        return f"Answer to: {json.loads(context)['question']}"

    monkeypatch.setattr("openmeet_api.features.agent.answer.complete", complete)
    monkeypatch.setattr(floor, "GREETING_PAUSE", floor.timedelta(0))
    provider, session_id, heard, events = FakeTransport(), uuid4(), [], []
    path = f"/transport/sessions/{session_id}"
    app = create_app(replace(SETTINGS, ai_keys={"openai": "k"}), provider, agent=agent, speak=speak)
    with TestClient(app) as client:
        app.state.probe.bus.subscribe(events.append)
        client.put(path, json=MEET, headers=OPERATOR)
        send_event(client, "lifecycle", "on", lifecycle("in_call_recording", session_id, provider.id, 1))
        audio = f"/transport/agent/{session_id}/audio"
        page = {"Authorization": f"Bearer {provider.joins[0].agent_url.split('#')[1]}"}
        for index, (at, text) in enumerate(CALL["captions"]):
            send_event(client, "transcript", f"c{index}", transcript(session_id, provider.id, "Sam", text, at))
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                state = client.get(path, headers=OPERATOR).json()
                if state["answer_status"] not in ("pending", "thinking", "preparing_audio"):
                    break
                time.sleep(0.002)
            clip = client.get(audio, headers=page)
            if clip.status_code == 200:
                client.post(f"{audio}/{clip.headers['OpenMeet-Clip-Id']}", headers=page, json={"played": True})
                state = client.get(path, headers=OPERATOR).json()
                heard.append([at, state["answer_question"], state["answer"], state["playback"]])
    assert [event.id for event in events] == sorted(event.id for event in events)
    changing = {"agent", "question_id", "answer_ms", "voice_ms", "total_ms"}
    return heard, [(e.type, {k: v for k, v in e.data.items() if k not in changing}) for e in events]


def test_recorded_call_gets_the_same_answers(monkeypatch):
    heard, events = replay(monkeypatch)
    assert heard == CALL["exchanges"]
    types = [kind for kind, _ in events]
    assert types.count("transcript.utterance") == len(CALL["captions"])
    assert types.count("speech.completed") == len(CALL["exchanges"])
    first = types.index("agent.addressed")
    assert types[first:first + 5] == [
        "agent.addressed", "speech.requested", "speech.ready", "speech.started", "speech.completed"]


def test_another_agent_gets_the_same_events(monkeypatch):
    assert replay(monkeypatch, OtherAgent()) == replay(monkeypatch)

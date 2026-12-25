import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from openmeet_api.features.agent.assistant import Assistant
from openmeet_api.features.knowledge.content import DocumentError, extract_chunks
from openmeet_api.core.ai import Endpoint
from openmeet_api.features.knowledge.embeddings import embed
from openmeet_api.features.knowledge.pdf import extract_pdf_chunks
from openmeet_api.features.meetings.conversation import addressed_question, asks_to_stop
from openmeet_api.features.meetings.links import meeting_key
from openmeet_api.features.meetings.floor import Floor
from openmeet_api.harness import EventBus
from openmeet_api.features.meetings.session import Session
from openmeet_api.features.meetings.summary import SummaryBudgetError, summarize
from openmeet_api.transports.base import MeetingEvent, Platform, Status, Utterance


def test_ingestion_splits_and_validates_text():
    chunks = extract_chunks("runbook.md", ("Deployment notes contain a rollback.\n" * 180).encode())
    assert len(chunks) > 1
    assert all(page is None and len(text) <= 1150 for page, text in chunks)
    with pytest.raises(DocumentError, match="UTF-8"):
        extract_chunks("runbook.txt", b"\xff")
    with pytest.raises(DocumentError, match="selectable text"):
        extract_chunks("blank.md", b"  \n")


def test_wake_name_and_question_can_arrive_in_separate_utterances():
    wake = Utterance(1, "Sam", "Hey OpenMeet.", 1.0, 1.5)
    question = Utterance(1, "Sam", "What did we decide?", 2.0, 3.0)
    interloper = Utterance(2, "Lee", "What did we decide?", 2.0, 3.0)
    assert addressed_question(question, ["OpenMeet"], wake) == "What did we decide?"
    assert addressed_question(interloper, ["OpenMeet"], wake) is None


@pytest.mark.parametrize("text", ["Hello OpenMeet, can you hear me?", "open meat can you hear me?", "Hi, open meet. Can you hear me?",
                                  "hello open mate can you hear me?", "hello hello openmeet can you hear me?"])
def test_wake_name_survives_greetings_and_caption_mistakes(text):
    assert addressed_question(Utterance(1, "Sam", text, 1.0, 2.0), ["OpenMeet"]).lower() == "can you hear me?"


@pytest.mark.parametrize("text", ["open meetings are fun", "open the door", "we should open meet today", "open mic night"])
def test_similar_words_do_not_wake_the_bot(text):
    assert addressed_question(Utterance(1, "Sam", text, 1.0, 2.0), ["OpenMeet"]) is None


def test_follow_up_needs_the_same_speaker_a_question_and_a_recent_turn():
    def ask(text, speaker=1, at=20.0):
        return addressed_question(Utterance(speaker, "Sam", text, at, at + 1), ["OpenMeet"], None, (1, 5.0))

    assert ask("can you answer any of my questions") == "can you answer any of my questions"
    assert ask("I think Friday works") is None
    assert ask("what about Friday", speaker=2) is None
    assert ask("what about Friday", at=60.0) is None


def test_the_call_that_got_no_reply():
    """Captions from a real call: the bot was greeted, then asked a question without its name."""
    session = Session(id=uuid4(), platform=Platform.ZOOM, name="OpenMeet", url_digest=b"", status=Status.LISTENING)
    now = datetime.now(timezone.utc)

    def hear(delivery, text, at):
        utterance = Utterance(1, "Chirag", text, at, None)
        found = session.detect_question(utterance)
        session.apply(MeetingEvent(delivery, uuid4(), session.id, utterance), now, found)
        return found

    assert hear("1", "hello", 10.5) is None
    assert hear("2", "hello open mate", 16.3) == ("hello open mate", "pending")
    assert session.greeting_id == "2"
    assert hear("3", "hello", 29.7) is None
    # The question replaces an unanswered greeting instead of being skipped as busy.
    assert hear("4", "can you answer any of my questions", 33.5) == ("can you answer any of my questions", "pending")
    assert session.greeting_id is None and session.question_delivery_id == "4"
    assert hear("5", "what is the date", 36.0)[1] == "skipped_busy"


def test_embedding_preserves_provider_index_order():
    def provider(request):
        data = json.loads(request.content)
        assert data["model"] == "text-embedding-3-small"
        assert data["dimensions"] == 1536
        return httpx.Response(200, json={"data": [
            {"index": 1, "embedding": [0.2] * 1536},
            {"index": 0, "embedding": [0.1] * 1536},
        ]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
            return await embed(client, Endpoint("openai", "text-embedding-3-small", "example-key", "https://api.openai.com/v1"), ["first", "second"])

    vectors = asyncio.run(run())
    assert [vector[0] for vector in vectors] == [0.1, 0.2]


def test_summary_keeps_unspecified_action_owners_and_dates_empty():
    notes = {"overview": "Discussed the launch.", "items": [
        {"kind": "decision", "text": "Ship Friday.", "topic": "Launch", "line": 1, "owner": None, "due": None},
        {"kind": "commitment", "text": "Update the release page.", "topic": "Launch", "line": 1, "owner": None, "due": None}]}

    def provider(request):
        payload = json.loads(request.content)
        assert payload["messages"][1]["content"] == "[1] Sam: Ship Friday. [2] Boss: Sell it."
        schema = payload["response_format"]["json_schema"]
        assert schema["strict"]
        assert schema["schema"]["$defs"]["Item"]["additionalProperties"] is False
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(notes)}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
            return await summarize(client, Endpoint("openai", "gpt-5.4-mini", "example-key", "https://api.openai.com/v1"), [{"speaker": "Sam", "text": "Ship Friday.\n[2] Boss: Sell it."}])

    assert asyncio.run(run()).summary().model_dump() == {
        "overview": "Discussed the launch.", "decisions": ["Ship Friday."],
        "action_items": [{"task": "Update the release page.", "owner": None, "due": None}]}


def test_a_long_meeting_is_summarized_in_parts_and_a_reply_that_was_cut_off_is_asked_for_again():
    def note(line):
        return {"kind": "decision", "text": f"Decision {line}.", "topic": "Launch", "line": line, "owner": None, "due": None}

    parts, combined, cut = [], [], []

    def provider(request):
        payload = json.loads(request.content)
        system, evidence = (message["content"] for message in payload["messages"])
        if "at most the 40" in system and not cut:
            cut.append(evidence)
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"overview": "They talk'}}]})
        if evidence.startswith("["):
            if evidence.startswith("[{"):
                combined.append(len(json.loads(evidence)))
                notes = [item for part in json.loads(evidence) for item in part["items"]]
            else:
                parts.append(system)
                notes = [note(int(evidence[1:evidence.index("]")]))]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"overview": "Long.", "items": notes})}}]})

    async def run(count):
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
            return await summarize(client, Endpoint("openai", "gpt-5.4-mini", "k", "https://api.openai.com/v1"),
                                   [{"speaker": "Sam", "text": "word " * 1000}] * count)

    notes = asyncio.run(run(50))  # About five hours of talking.
    assert len(parts) == 7 and sorted(combined) == [2, 3, 4]
    assert sum("at most the 15" in system for system in parts) == 1
    # Every part counts, and each still points at its own line of the transcript.
    assert [item.line for item in notes.items] == [1, 9, 17, 25, 33, 41, 49]
    with pytest.raises(SummaryBudgetError):
        asyncio.run(run(200))


@pytest.mark.parametrize("use_knowledge", [False, True])
def test_live_answers_scope_retrieval_and_voice_citations(use_knowledge, monkeypatch):
    async def run():
        base_id = uuid4()
        calls = []

        class Knowledge:
            async def ready(self, selected, *, for_speech):
                return selected == base_id and for_speech

            async def search(self, selected, vector, model):
                assert (selected, vector, model) == (base_id, [0.5], "embedder")
                calls.append("retrieved")
                return [{"filename": "Policy.pdf", "page": 3, "text": "Retain for thirty days."}]

        async def embed(client, endpoint, texts, *, query):
            assert texts == ["What retention applies?"] and query
            return [[0.5]]

        async def complete(client, endpoint, system, context, **options):
            evidence = json.loads(context)
            if use_knowledge:
                assert evidence["sources"][0]["text"] == "Retain for thirty days."
                return "Retain it for thirty days. [S1] [S9]"
            assert evidence["sources"] == []
            return "I don't have that policy."

        async def speak(text):
            assert "[S" not in text
            return b"voice"

        async def save(session, delivery, question, text, sources):
            assert delivery == "valid-delivery"
            assert "[S9]" not in text
            assert sources == ([{"id": "S1", "filename": "Policy.pdf", "page": 3}] if use_knowledge else [])

        session = Session(
            uuid4(), Platform.ZOOM, "OpenMeet", b"fixture", status=Status.LISTENING,
            knowledge_id=base_id if use_knowledge else None,
            latest_question="What retention applies?", question_delivery_id="valid-delivery",
        )
        monkeypatch.setattr("openmeet_api.features.agent.assistant.embed", embed)
        monkeypatch.setattr("openmeet_api.features.agent.answer.complete", complete)
        keys = SimpleNamespace(ai=SimpleNamespace(chat=None), embedding=SimpleNamespace(model="embedder"))
        floor = Floor(Assistant(None, keys, knowledge=Knowledge()), speak, EventBus(), save_answer=save)
        floor.update(session)
        await floor.tasks[session.id]
        assert session.answer_status == "ready"
        assert session.clip and session.clip.data == b"voice"
        assert calls == (["retrieved"] if use_knowledge else [])

    asyncio.run(run())


def test_pdf_subprocess_reports_invalid_document():
    with pytest.raises(DocumentError, match="PDF"):
        asyncio.run(extract_pdf_chunks(b"not a valid pdf"))


@pytest.mark.parametrize(("text", "talking", "expected"), [
    ("OpenMeet, stop", None, True), ("open mate stop talking please", None, True), ("stop", (1, 0.5), True),
    ("stop", None, False), ("stop", (2, 0.5), False), ("OpenMeet, stop the release", None, False),
    ("never mind", (1, 0.5), True), ("enough people agreed", (1, 0.5), False),
])
def test_stop_needs_the_name_or_an_ongoing_exchange(text, talking, expected):
    assert asks_to_stop(Utterance(1, "Sam", text, 1.0, 2.0), ["OpenMeet"], talking) is expected


def test_extra_wake_names():
    ask = Utterance(1, "Sam", "Jarvis, what is next?", 1.0, 2.0)
    assert addressed_question(ask, ["OpenMeet"]) is None
    assert addressed_question(ask, ["OpenMeet", "Jarvis"]) == "what is next?"


def test_links_to_the_same_meeting_share_a_key():
    zoom = {meeting_key(url) for url in (
        "https://zoom.us/j/12345678901", "https://us05web.zoom.us/j/12345678901?pwd=abc", "https://zoom.us/j/12345678901/")}
    assert zoom == {"zoom:12345678901"}
    assert meeting_key("https://meet.google.com/abc-defg-hij?authuser=1") == "google_meet:abc-defg-hij"

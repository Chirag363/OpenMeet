"""What the API returns. The console's TypeScript types are generated from these.

After changing one, run `uv run python -m openmeet_api.contracts` here and `npm run types` in apps/web.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Literal, NotRequired, TypedDict
from uuid import UUID

from openmeet_api.features.meetings.summary import MeetingSummary
from openmeet_api.features.outcomes.store import Kind as OutcomeKind, State as OutcomeState
from openmeet_api.features.tasks.store import NoteKind, TaskStatus
from openmeet_api.gateway.policy import Risk, Visibility
from openmeet_api.harness import TurnKind, TurnStatus
from openmeet_api.transports.base import Platform, Status


OPENAPI = Path(__file__).parent / "../../../packages/contracts/openapi.json"  # Not in the Docker image.


class AiProvider(TypedDict):
    """An empty default model means the provider cannot do that job."""

    id: str
    label: str
    configured: bool
    chat: str
    speech: str
    embedding: str


class AiModel(TypedDict):
    provider: str
    model: str


class AiJobs(TypedDict):
    chat: AiModel | None
    speech: AiModel | None
    embedding: AiModel | None


class AiChoices(TypedDict):
    chat_provider: str
    chat_model: str
    speech_provider: str
    embedding_provider: str
    custom_base_url: str
    wake_names: str


class Settings(TypedDict):
    recall_configured: bool
    recall_region: str
    public_url: str
    can_save: bool
    database_configured: bool
    knowledge_available: bool
    ai_configured: bool
    speech_configured: bool
    embedding_configured: bool
    ai: AiJobs
    choices: AiChoices
    providers: list[AiProvider]


class SignedIn(TypedDict):
    token: str
    expires_at: datetime


class SignIn(TypedDict):
    id: UUID
    device: str
    created_at: datetime
    expires_at: datetime
    current: bool


class KeyTestResult(TypedDict):
    ok: bool
    detail: str


class ConnectionCheckResult(TypedDict):
    public_url: bool
    recall: NotRequired[bool]
    text_model: NotRequired[bool]
    speech_model: NotRequired[bool]
    embedding_model: NotRequired[bool]
    errors: dict[str, str]


class SessionItem(TypedDict):
    id: UUID
    platform: Platform
    name: str
    status: Status
    created_at: NotRequired[datetime]


class TranscriptTurn(TypedDict):
    speaker_id: int
    speaker: str | None
    text: str
    start_seconds: float
    end_seconds: float | None


class AnswerSource(TypedDict):
    id: str
    filename: str
    page: int | None


class AttachedAgent(TypedDict):
    id: str
    name: str
    owner: str


class AgentTurn(TypedDict):
    id: UUID
    agent: str
    owner: str
    question: str | None
    text: str
    sources: list[AnswerSource]
    status: TurnStatus
    kind: TurnKind
    title: str
    created_at: datetime
    expires_at: datetime


class Handover(TypedDict):
    agent_id: str
    person: str
    brief: str
    approve: bool


class Message(TypedDict):
    id: UUID
    agent_id: str
    agent: str
    from_operator: bool
    text: str
    created_at: datetime


class Proactive(TypedDict):
    """The setting, and what became of the notes so far."""

    level: Literal["off", "private", "ask"]
    notes: int
    shared: int
    dismissed: int
    offers: int


class ReplayedNote(TypedDict):
    at: float
    topic: str
    text: str
    sources: list[AnswerSource]
    said_at: float | None
    interrupts: bool


class ProactiveReplay(TypedDict):
    notes: list[ReplayedNote]
    complete: bool


class Action(TypedDict):
    """Something that changes another app. `fields` is exactly what is sent once it is approved."""

    id: UUID
    meeting_id: UUID | None
    agent: str
    kind: Literal["issue", "message", "tool"]
    app: str
    fields: dict[str, str]
    note: str
    question: str | None
    status: Literal["awaiting_approval", "running", "done", "failed", "unconfirmed", "rejected"]
    result: str
    link: str
    created_at: datetime


class TaskNote(TypedDict):
    at: datetime
    kind: NoteKind
    text: str


class Task(TypedDict):
    """Work in the background. `runner` is who does it: OpenMeet, the coding service, or an outside agent."""

    id: UUID
    meeting_id: UUID | None
    runner: Literal["openmeet", "code", "agent"]
    agent: str
    temporary: bool
    title: str
    request: str
    asked_by: str
    in_call: bool
    private: bool
    status: TaskStatus
    log: list[TaskNote]
    result: str
    link: str
    preview: str
    tokens: int
    drafts: int
    created_at: datetime
    updated_at: datetime


class Specialist(TypedDict):
    id: UUID
    kind: Literal["tools", "code", "temporary"]
    name: str
    purpose: str
    instructions: str
    tools: list[str]
    repository: str
    minutes: int
    max_tokens: int
    enabled: bool


class Crew(TypedDict):
    """Whom the main agent can give work to, and whether the coding service is running."""

    specialists: list[Specialist]
    coder_ready: bool


class Mention(TypedDict):
    """The same matter in another meeting."""

    id: UUID
    meeting_id: UUID
    met_at: datetime
    kind: OutcomeKind
    text: str
    said_by: str
    at_seconds: float | None


class Outcome(Mention):
    """A decision, commitment, open question, or risk. Who said it and when come from the captions."""

    platform: Platform
    topic: str
    quote: str
    owner: str
    due: str
    status: OutcomeState
    note: str
    closed_in: UUID | None
    checked_at: datetime | None
    link: str
    ticket: str
    action_status: str | None
    task: str | None
    earlier: list[Mention]
    later: Mention | None


class Outcomes(TypedDict):
    items: list[Outcome]
    can_draft: bool
    can_look: bool
    everyone: bool


class RunnerTask(TypedDict):
    """What the coding service needs for one task."""

    id: UUID
    title: str
    request: str
    instructions: str
    repository: str
    minutes: int
    captions: list[dict[str, str]]
    log: list[TaskNote]
    approved: bool
    state: dict[str, str | int | None]


class RunnerNews(TypedDict):
    status: str
    news: list[TaskNote]


class Person(TypedDict):
    id: UUID
    name: str
    aliases: str
    email: str
    github: str
    slack: str


class ServerTool(TypedDict):
    name: str
    description: str
    effect: Literal["off", "read_only", "sensitive_write"]
    visibility: Visibility
    says_read_only: bool


class ToolServer(TypedDict):
    id: UUID
    name: str
    address: str
    tools: list[ServerTool]


class Agent(TypedDict):
    id: UUID
    name: str
    owner: str
    risk: Risk
    visibility: Visibility
    takes_tasks: bool
    created_at: datetime
    last_used_at: datetime | None


class AgentWithToken(TypedDict):
    """The token is shown once. Only its digest is stored."""

    agent: Agent
    token: str


class Session(SessionItem):
    knowledge_id: UUID | None
    reason: str | None
    provider_bot_id: UUID | None
    agent_ready: bool
    leave_accepted: bool
    can_release_join: bool
    playback: str | None
    latest_question: str | None
    skipped_question: str | None
    answer_question: str | None
    answer: str | None
    answer_status: str | None
    answer_sources: list[AnswerSource]
    answer_by: str
    answer_ms: int | None
    agents: list[AttachedAgent]
    turns: list[AgentTurn]
    handover: Handover | None
    sharing: bool
    transcript: list[TranscriptTurn]
    summary: NotRequired[MeetingSummary | None]
    summary_status: NotRequired[str | None]
    summary_error: NotRequired[str | None]


class TranscriptDownload(TypedDict):
    name: str
    platform: Platform
    transcript: list[TranscriptTurn]


class QueuedClip(TypedDict):
    clip_id: UUID
    status: str


class Deleted(TypedDict):
    deleted: bool


class Queued(TypedDict):
    queued: bool


class SpokenAnswers(TypedDict):
    allow_spoken_answers: bool


class NewKnowledgeBase(SpokenAnswers):
    id: UUID
    name: str


class KnowledgeBase(NewKnowledgeBase):
    document_count: int
    ready_count: int
    pending_count: int


class NewDocument(TypedDict):
    id: UUID


class Document(NewDocument):
    filename: str
    status: str
    error: str | None


class TregStatus(TypedDict):
    configured: bool
    in_meetings: bool


class ConnectedApp(TypedDict):
    id: str
    label: str
    enabled: bool
    connected: bool


class ComposioStatus(TregStatus):
    everyone: bool
    error: str | None
    apps: list[ConnectedApp]
    places: dict[str, str]
    jira_issue_type: str


class ConnectorStatus(TypedDict):
    treg: TregStatus
    composio: ComposioStatus


class ConnectorLink(TypedDict):
    url: str


class PrivateAnswer(TypedDict):
    answer: str
    used: list[str]


def openapi() -> str:
    from openmeet_api.main import app

    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    OPENAPI.parent.mkdir(parents=True, exist_ok=True)
    OPENAPI.write_text(openapi())

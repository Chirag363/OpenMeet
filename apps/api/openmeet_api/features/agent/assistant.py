from typing import TYPE_CHECKING
from uuid import UUID

import httpx

from openmeet_api.core.credentials import CredentialStore
from openmeet_api.features.actions.actions import Actions, Asker
from openmeet_api.features.actions.toolbox import equip
from openmeet_api.features.agent.answer import write_answer
from openmeet_api.features.connectors.tools import Connectors, HandOver, Toolbox
from openmeet_api.features.knowledge.embeddings import embed
from openmeet_api.features.knowledge.store import KnowledgeStore
from openmeet_api.harness import AgentFailure, Question, Reply, Source, citation

if TYPE_CHECKING:
    from openmeet_api.features.outcomes.outcomes import Outcomes
    from openmeet_api.features.tasks.tasks import Tasks


class Assistant:
    """OpenMeet's own agent: answers from the conversation, the attached knowledge base, and any connectors.
    It can draft work for the operator to approve, or leave it to an agent in the call that takes it."""

    id = "openmeet"
    name = "OpenMeet"
    owner = ""

    def __init__(self, client: httpx.AsyncClient, keys: CredentialStore | None,
                 connectors: Connectors | None = None, knowledge: KnowledgeStore | None = None,
                 actions: Actions | None = None, tasks: "Tasks | None" = None,
                 outcomes: "Outcomes | None" = None):
        self.client = client
        self.keys = keys
        self.connectors = connectors
        self.knowledge = knowledge
        self.actions = actions
        self.tasks = tasks
        self.outcomes = outcomes

    def available(self) -> bool:
        return self.keys is not None and self.keys.ai is not None

    async def answer(self, question: Question, *, in_meeting: bool = True) -> Reply:
        try:
            documents, found = await self.documents(question.text, question.knowledge_id)
        except Exception as error:
            raise AgentFailure("retrieval_failed") from error
        toolbox, work, absent = None, [], question.stand_in
        if self.connectors and not absent:  # A stand-in says only what it was told, so it looks nothing up.
            toolbox = await equip(
                Toolbox(self.connectors, in_meeting=in_meeting), self.actions,
                Asker(self.id, self.name, question.meeting_id, question.text), question.helpers)
            if self.tasks:
                work = await self.tasks.offer(toolbox, question, in_call=in_meeting)
            if self.outcomes:
                await self.outcomes.offer(toolbox, question)
        try:
            text = await write_answer(self.client, self.keys.ai.chat, {
                "question": question.text,
                "transcript": question.transcript,
                # A previous answer may cite documents that are no longer available for this call.
                "previous_answer": None if question.knowledge_id and not found else question.previous_answer,
                "sources": found, "tasks": work,
            } | ({"brief": absent.brief} if absent else {}), toolbox, absent.person if absent else "")
        except HandOver as work:
            return Reply("", pass_to=work.agent_id)
        return Reply(
            text, cited_sources(text, documents, toolbox), private=toolbox is not None and toolbox.private)

    async def documents(self, text: str, knowledge_id: UUID | None) -> tuple[dict[str, Source], list[dict]]:
        """The parts of the knowledge base that fit: as sources to show, and as text for the model."""
        endpoint = self.keys.embedding
        if knowledge_id is None or endpoint is None or self.knowledge is None or not await self.knowledge.ready(
                knowledge_id, for_speech=True):
            return {}, []
        vector, = await embed(self.client, endpoint, [text[:2000]], query=True)
        found = await self.knowledge.search(knowledge_id, vector, endpoint.model)
        return (
            {f"S{index}": Source(f"S{index}", item["filename"], item["page"]) for index, item in enumerate(found, 1)},
            [{"id": f"S{index}", "filename": item["filename"], "page": item["page"], "text": item["text"]}
             for index, item in enumerate(found, 1)],
        )


def cited_sources(text: str, documents: dict[str, Source], toolbox: Toolbox | None) -> tuple[Source, ...]:
    """The documents the text cites, and the apps that were used for it."""
    cited = set(citation.findall(text))
    return (*(source for key, source in documents.items() if key in cited),
            *(Source(name, name) for name in (toolbox.used if toolbox else ())))

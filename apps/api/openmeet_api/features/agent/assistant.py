import httpx

from openmeet_api.core.credentials import CredentialStore
from openmeet_api.features.actions.actions import Actions, Asker
from openmeet_api.features.actions.toolbox import equip
from openmeet_api.features.agent.answer import write_answer
from openmeet_api.features.connectors.tools import Connectors, HandOver, Toolbox
from openmeet_api.features.knowledge.embeddings import embed
from openmeet_api.features.knowledge.store import KnowledgeStore
from openmeet_api.harness import AgentFailure, Question, Reply, Source, citation


class Assistant:
    """OpenMeet's own agent: answers from the conversation, the attached knowledge base, and any connectors.
    It can draft work for the operator to approve, or leave it to an agent in the call that takes it."""

    id = "openmeet"
    name = "OpenMeet"
    owner = ""

    def __init__(self, client: httpx.AsyncClient, keys: CredentialStore | None,
                 connectors: Connectors | None = None, knowledge: KnowledgeStore | None = None,
                 actions: Actions | None = None):
        self.client = client
        self.keys = keys
        self.connectors = connectors
        self.knowledge = knowledge
        self.actions = actions

    def available(self) -> bool:
        return self.keys is not None and self.keys.ai is not None

    async def answer(self, question: Question, *, in_meeting: bool = True) -> Reply:
        found = []
        if question.knowledge_id:
            try:
                found = await self._search(question)
            except Exception as error:
                raise AgentFailure("retrieval_failed") from error
        documents = {
            f"S{index}": Source(f"S{index}", item["filename"], item["page"]) for index, item in enumerate(found, 1)
        }
        toolbox = None
        if self.connectors:
            toolbox = await equip(
                Toolbox(self.connectors, in_meeting=in_meeting), self.actions,
                Asker(self.id, self.name, question.meeting_id, question.text), question.helpers)
        try:
            text = await write_answer(self.client, self.keys.ai.chat, {
                "question": question.text,
                "transcript": question.transcript,
                # A previous answer may cite documents that are no longer available for this call.
                "previous_answer": None if question.knowledge_id and not found else question.previous_answer,
                "sources": [
                    {"id": key, "filename": item["filename"], "page": item["page"], "text": item["text"]}
                    for key, item in zip(documents, found)
                ],
            }, toolbox)
        except HandOver as work:
            return Reply("", pass_to=work.agent_id)
        cited = set(citation.findall(text))
        used = [Source(name, name) for name in toolbox.used] if toolbox else []
        return Reply(
            text, (*(source for key, source in documents.items() if key in cited), *used),
            private=toolbox is not None and toolbox.private)

    async def _search(self, question: Question) -> list[dict]:
        endpoint = self.keys.embedding
        if endpoint is None or self.knowledge is None or not await self.knowledge.ready(
                question.knowledge_id, for_speech=True):
            return []
        vector, = await embed(self.client, endpoint, [question.text[:2000]], query=True)
        return await self.knowledge.search(question.knowledge_id, vector, endpoint.model)

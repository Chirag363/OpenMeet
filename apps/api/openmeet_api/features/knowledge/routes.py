from pathlib import Path
from typing import Annotated
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, StrictBool, StringConstraints

from openmeet_api import contracts
from openmeet_api.features.knowledge.content import FORMATS, MAX_UPLOAD
from openmeet_api.features.knowledge.store import KnowledgeStore
from openmeet_api.features.meetings.routes import admin, bounded_body, security


def store(request: Request) -> KnowledgeStore:
    knowledge = request.app.state.knowledge
    if knowledge is None:
        raise HTTPException(503, "Enable PostgreSQL with pgvector to use knowledge bases")
    return knowledge


router = APIRouter(prefix="/transport/knowledge", dependencies=[Depends(admin)])
Database = Annotated[KnowledgeStore, Depends(store)]


class BaseInput(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    allow_spoken_answers: StrictBool = False


class SpokenAnswersInput(BaseModel):
    allow_spoken_answers: StrictBool


@router.get("")
async def list_bases(response: Response, database: Database) -> list[contracts.KnowledgeBase]:
    response.headers.update(security)
    return await database.list_bases()


@router.post("", status_code=201)
async def create_base(body: BaseInput, response: Response, database: Database) -> contracts.NewKnowledgeBase:
    response.headers.update(security)
    return await database.create_base(body.name, body.allow_spoken_answers)


@router.put("/{knowledge_id}")
async def set_spoken_answers(
    knowledge_id: UUID, body: SpokenAnswersInput, response: Response, database: Database,
) -> contracts.SpokenAnswers:
    updated = await database.set_spoken_answers(knowledge_id, body.allow_spoken_answers)
    if updated is None:
        raise HTTPException(409, "End the meeting before changing this knowledge base's spoken access")
    if not updated:
        raise HTTPException(404, "Knowledge base is unavailable")
    response.headers.update(security)
    return {"allow_spoken_answers": body.allow_spoken_answers}


@router.delete("/{knowledge_id}")
async def delete_base(knowledge_id: UUID, response: Response, database: Database) -> contracts.Deleted:
    deleted = await database.delete_base(knowledge_id)
    if deleted is None:
        raise HTTPException(409, "End the meeting before deleting its knowledge base")
    if not deleted:
        raise HTTPException(404, "Knowledge base is unavailable")
    response.headers.update(security)
    return {"deleted": True}


@router.get("/{knowledge_id}/documents")
async def documents(knowledge_id: UUID, response: Response, database: Database) -> list[contracts.Document]:
    response.headers.update(security)
    return await database.documents(knowledge_id)


@router.post("/{knowledge_id}/documents", status_code=202)
async def upload(knowledge_id: UUID, request: Request, response: Response, database: Database) -> contracts.NewDocument:
    filename = unquote(request.headers.get("openmeet-filename", ""))
    if (
        len(filename) > 180 or "/" in filename or "\\" in filename
        or any(ord(char) < 32 or ord(char) == 127 for char in filename)
        or Path(filename).suffix.lower() not in FORMATS
    ):
        raise HTTPException(422, "Upload a PDF, Markdown, or UTF-8 text file")
    contents = await bounded_body(request, MAX_UPLOAD)
    if not contents:
        raise HTTPException(422, "Select a nonempty file")
    uploaded = await database.upload(knowledge_id, filename, contents)
    if uploaded is None:
        raise HTTPException(404, "Knowledge base is unavailable")
    response.headers.update(security)
    return uploaded


@router.delete("/{knowledge_id}/documents/{document_id}")
async def delete_document(knowledge_id: UUID, document_id: UUID, response: Response, database: Database) -> contracts.Deleted:
    if not await database.delete_document(knowledge_id, document_id):
        raise HTTPException(404, "Document is unavailable")
    response.headers.update(security)
    return {"deleted": True}


@router.post("/{knowledge_id}/documents/{document_id}/retry", status_code=202)
async def retry_document(knowledge_id: UUID, document_id: UUID, response: Response, database: Database) -> contracts.Queued:
    if not await database.retry(knowledge_id, document_id):
        raise HTTPException(409, "Retry is available after indexing fails")
    response.headers.update(security)
    return {"queued": True}

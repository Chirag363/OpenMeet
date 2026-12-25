from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from openmeet_api import contracts
from openmeet_api.core.ai import explain
from openmeet_api.features.actions.actions import Rejected
from openmeet_api.features.meetings.routes import admin, security
from openmeet_api.features.outcomes.outcomes import Outcomes, Refused
from openmeet_api.features.outcomes.store import Kind, State


def outcomes(request: Request, response: Response) -> Outcomes:
    response.headers.update(security)
    if request.app.state.outcomes is None:
        raise HTTPException(503, "Enable PostgreSQL to keep decisions and commitments")
    return request.app.state.outcomes


router = APIRouter(prefix="/transport/outcomes", dependencies=[Depends(admin)])
Service = Annotated[Outcomes, Depends(outcomes)]


Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: State | None = None
    # Corrects what the model wrote down. Who said it, when, and the quote stay as they were in the call.
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] | None = None
    owner: Short | None = None
    due: Short | None = None
    link: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500, pattern=r"^(https?://\S+)?$")] | None = None

    @model_validator(mode="after")
    def something(self):
        if not self.model_dump(exclude_none=True):
            raise ValueError("Say what should change")
        return self


async def _done(operation) -> dict:
    try:
        return await operation
    except (Refused, Rejected) as error:
        raise HTTPException(409, str(error)) from None
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise HTTPException(502, explain(error)) from None


@router.get("")
async def list_outcomes(service: Service, meeting_id: UUID | None = None, kind: Kind | None = None,
                        q: Annotated[str, StringConstraints(max_length=200)] = "") -> contracts.Outcomes:
    """One meeting's, or the latest word on each matter across all meetings."""
    return {"items": await service.store.all(meeting_id=meeting_id, kind=kind, words=q), "can_draft": service.can_draft,
            "can_look": service.can_look, "everyone": service.state.credentials.saved.past_everyone}


@router.post("/{outcome_id}")
async def change_outcome(outcome_id: UUID, body: Change, service: Service) -> contracts.Outcome:
    return await _done(service.change(outcome_id, **body.model_dump(exclude_none=True)))


@router.post("/{outcome_id}/check")
async def check_outcome(outcome_id: UUID, service: Service) -> contracts.Outcome:
    """Ask the app now whether the linked ticket is finished."""
    return await _done(service.check(outcome_id))


@router.post("/{outcome_id}/look")
async def look_for_work(outcome_id: UUID, service: Service) -> contracts.Outcome:
    """Search the connected apps for the ticket or pull request that does this."""
    return await _done(service.look(outcome_id))


@router.post("/{outcome_id}/ticket")
async def draft_ticket(outcome_id: UUID, service: Service) -> contracts.Outcome:
    return await _done(service.draft(outcome_id))


@router.delete("/{outcome_id}")
async def remove_outcome(outcome_id: UUID, service: Service) -> contracts.Deleted:
    if not await service.store.delete(outcome_id):
        raise HTTPException(404, "Unknown item")
    return {"deleted": True}

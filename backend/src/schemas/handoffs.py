from typing import Literal

from pydantic import Field

from schemas.planning import HandoffTicketResponse, PlanningModel


class HandoffAction(PlanningModel):
    expected_revision: int = Field(gt=0)


class HandoffFeedTicket(HandoffTicketResponse):
    direction: Literal['incoming', 'outgoing']
    receipt_applicable: bool
    receipt_quantity: int | None
    difference_quantity: int | None
    issued_actor: str
    issued_at: str | None
    issue_note: str
    receipt_actor: str | None
    receipt_at: str | None
    receipt_note: str | None


class HandoffFeedEnvelope(PlanningModel):
    data: list[HandoffFeedTicket]
    total: int

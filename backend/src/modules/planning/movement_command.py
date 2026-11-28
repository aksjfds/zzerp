"""Server-only execution metadata resolved from a grinding assignment."""
from typing import Literal

from schemas.planning import DepartmentMovementCreate


class MovementCommand(DepartmentMovementCreate):
    worker_id: int | None = None
    process_id: int | None = None
    document_type: Literal['normal', 'piecework'] = 'normal'

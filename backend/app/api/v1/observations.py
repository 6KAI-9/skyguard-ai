"""Ingest — single or batch in, inference verdicts out (§15.1).

The mock echoes the canonical verdict once per accepted observation, rebased
onto the submitted station and timestamp. That is enough for a frontend to build
the ingest path against, and it is honest about what it is: no engine exists
until P6, and a mock that returned varied scores would look like inference and
be indistinguishable from a bug once inference is real.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.v1 import fixtures
from app.schemas.inference import InferenceVerdict
from app.schemas.observations import IngestRequest, IngestResponse

router = APIRouter(prefix="/observations", tags=["observations"])


@router.post(
    "",
    response_model=IngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest single or batch, returns inference verdicts",
)
async def ingest(payload: IngestRequest) -> IngestResponse:
    """202 rather than 201: the verdicts are provisional until the engine exists.

    The status code is part of the frozen contract, so it is chosen now with the
    end state in mind. Ingest will stay asynchronous when it is real — a batch of
    a thousand rows is not a synchronous create — and a client written against
    201 today would have to change.
    """
    verdicts: list[InferenceVerdict] = [
        fixtures.CANONICAL_VERDICT.model_copy(
            update={"station_id": obs.station_id, "timestamp": obs.observed_at}
        )
        for obs in payload.observations
    ]

    return IngestResponse(verdicts=verdicts, accepted=len(verdicts), rejected=[])

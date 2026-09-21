"""Ingest — single or batch in, inference verdicts out (§15.1).

P7.4b replaced this handler's body. It used to echo the canonical fixture
verdict once per submitted row, rebased onto the station and timestamp, which
was the honest Day-2 answer: no engine existed, and a mock returning varied
scores would have looked like inference and been indistinguishable from a bug
once inference was real.

The signature has not moved — it is the frozen contract — and neither has the
status code. Everything underneath it has.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.api.deps import RuntimeDep, SessionDep
from app.schemas.observations import IngestRequest, IngestResponse
from app.services.ingest import NoModelLoadedError

# Aliased, and the handler below keeps the plain name `ingest`, because FastAPI
# derives `operationId` from the handler's function name and the frozen contract
# publishes it as `ingest_api_v1_observations_post`. That string is the method
# name every generated client gets, so renaming the handler for local tidiness
# would rename a method in P8's client. The collision is real -- the service
# function is also called `ingest` -- but an alias costs one line and the freeze
# costs a regeneration nobody asked for. Do not "clean this up" (section 15.1).
from app.services.ingest import ingest as ingest_rows
from app.services.live import publish_outcome

router = APIRouter(prefix="/observations", tags=["observations"])


@router.post(
    "",
    response_model=IngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest single or batch, returns inference verdicts",
)
async def ingest(
    payload: IngestRequest, session: SessionDep, runtime: RuntimeDep
) -> IngestResponse:
    """202 rather than 201: the verdicts describe readings, not created resources.

    The status code is part of the frozen contract and was chosen on Day 2 with
    this end state in mind. Ingest stays asynchronous now that it is real — a
    batch of a thousand rows is not a synchronous create — and a client written
    against 201 would have had to change.

    A row that cannot be scored is reported in `rejected` with the reason, and
    its raw reading is still stored: `IngestResponse` has no third state for
    "kept but not scored", and adding one would move the freeze.
    """
    try:
        outcome = await ingest_rows(session, payload.observations, bundle=runtime.bundle)
    except NoModelLoadedError as error:
        # 503 rather than an empty 202. A client cannot tell "nothing was wrong
        # with your rows" from "this service has no model" by looking at an
        # empty list, and readiness is already reporting the same fact.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error

    # After the commit inside `ingest_rows`, never before: a live client must not
    # see a verdict that was rolled back (ADR-0063).
    await publish_outcome(
        runtime.live,
        session,
        verdicts=outcome.verdicts,
        alert_changes=outcome.alert_changes,
    )

    return IngestResponse(
        verdicts=outcome.verdicts,
        accepted=outcome.accepted,
        rejected=outcome.rejected,
    )

"""Model registry status and the versioned readiness view (§15.1).

`/api/v1/health` here is **readiness**, and is part of the frozen contract.
`/health` on the app root is **liveness**, and is not. §15.1 flags the naming
trap in its own route table; keeping them in different modules is one more way
of not collapsing them by accident.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import fixtures
from app.schemas.system import DependencyState, ModelStatus, Readiness

router = APIRouter(tags=["system"])


@router.get(
    "/models/status",
    response_model=ModelStatus,
    summary="Loaded model versions, training dates, metric snapshot",
)
async def model_status() -> ModelStatus:
    return fixtures.MODEL_STATUS


@router.get(
    "/health",
    response_model=Readiness,
    summary="Readiness: deployment health, not sensor health",
)
async def readiness() -> Readiness:
    """Whether this process can actually do its job right now.

    Distinct from `/health` at the app root, which answers only "is the process
    alive". The distinction earns its keep exactly when the database is down:
    liveness must still answer 200 so the orchestrator can tell a wedged process
    from a healthy one with a sick dependency, while readiness must say no.

    The mock reports the honest state of a Day-2 system: the process is up, and
    nothing is wired to it yet.
    """
    dependencies = [
        DependencyState(name="database", ready=False, detail="not wired until P6"),
        DependencyState(name="model_registry", ready=False, detail="no trained model until P3"),
    ]

    return Readiness(
        ready=all(dep.ready for dep in dependencies),
        checked_at=fixtures.FIXTURE_NOW,
        dependencies=dependencies,
    )

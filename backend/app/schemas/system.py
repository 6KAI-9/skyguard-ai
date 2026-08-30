"""Model registry status and the versioned readiness view.

Two routes that look like plumbing and are not:

`/models/status` is how the demo answers "which model produced this?" without
anyone taking it on trust. §14.6 forbids a hand-written metric in a document;
the same reasoning applies live — the metric snapshot here is a copy of what the
benchmark wrote, carrying the results file it came from, so a number on screen
can always be traced to a run.

`/api/v1/health` is the *readiness* view and is part of the frozen contract.
`/health`, outside `/api/v1`, is the container's liveness probe and is not.
§15.1 flags the naming trap directly — "deployment health, not sensor health" —
and the two must never be collapsed: liveness has to keep answering while the
database is down, which is precisely when readiness must not.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.inference import ContractModel


class ModelMetricSnapshot(ContractModel):
    """A metric copied programmatically from `benchmarks/results/*.json` (§14.6).

    `source` is required. A metric without the file it came from is exactly the
    unsourced number the provenance check exists to catch, and shipping one
    through the API would route around that gate.
    """

    name: str
    value: float
    source: str = Field(description="Path of the benchmarks/results/*.json file this came from")
    severity_band: str | None = Field(
        default=None,
        description="§14.3 requires metrics stratified by band; null means aggregate",
    )


class LoadedModel(ContractModel):
    name: str
    version: str
    trained_at: datetime | None = None
    station_id: str | None = Field(
        default=None,
        description="Per-station models name their station (§10.3); null for shared models",
    )
    metrics: list[ModelMetricSnapshot] = Field(default_factory=list)


class ModelStatus(ContractModel):
    """§15.1 `/models/status` — versions, training dates, metric snapshot."""

    models: list[LoadedModel]
    #: False when the engine is serving without a trained temporal model — the
    #: state the system is genuinely in until P3. Reported rather than hidden,
    #: because a dashboard that looks identical with and without a model is a
    #: dashboard that cannot tell you the model failed to load.
    temporal_model_loaded: bool


class DependencyState(ContractModel):
    name: str
    ready: bool
    detail: str | None = None


class Readiness(ContractModel):
    """§15.1 `GET /api/v1/health` — deployment readiness, never sensor health.

    `ready` is the conjunction of the dependencies, so a caller does not have to
    re-derive it and cannot derive it differently from the way the orchestrator
    does.
    """

    ready: bool
    checked_at: datetime
    dependencies: list[DependencyState]

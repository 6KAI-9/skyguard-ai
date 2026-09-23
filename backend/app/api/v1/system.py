"""Model registry status and the versioned readiness view (§15.1).

`/api/v1/health` here is **readiness**, and is part of the frozen contract.
`/health` on the app root is **liveness**, and is not. §15.1 flags the naming
trap in its own route table; keeping them in different modules is one more way
of not collapsing them by accident.

**P7.4a made both of these answer from reality.** Until then they served
constants, and the constants had gone stale in a way worth remembering: the
readiness detail said `model_registry: no trained model until P3` long after a
trained model existed and P3 had passed. A hardcoded status string does not rot
loudly — it keeps rendering, and it is believed. Both routes now derive their
answers from the engine and the bundle the lifespan actually loaded, so the only
way they can be wrong now is for the system itself to be wrong.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RuntimeDep, SessionDep
from app.schemas.system import DependencyState, LoadedModel, ModelStatus, Readiness
from app.services.runtime import Runtime

router = APIRouter(tags=["system"])

#: The channel whose presence answers `temporal_model_loaded`. Matched on the
#: channel's own `channel` identity (the `Channel` protocol's property) rather
#: than on its class, because the bundle is unpickled and what matters is what
#: it *is*, not which import produced it. It once read a `name` attribute that
#: no real channel has, and so reported no temporal model while one was
#: serving (ADR-0080). `EvidenceChannel` is a StrEnum, so the string compares.
_TEMPORAL_CHANNEL = "temporal"


@router.get(
    "/models/status",
    response_model=ModelStatus,
    summary="Loaded model versions, training dates, metric snapshot",
)
async def model_status(runtime: RuntimeDep) -> ModelStatus:
    """Which model produced this, answerable without anyone taking it on trust.

    One entry per fitted station, because §10.5 requires each channel's
    normalising reference to come from the station it scores — a single
    network-level row would describe a model this system does not have.

    **`metrics` is empty, and that is a statement rather than an omission.**
    §14.6 lets a metric reach a surface only as a programmatic copy from a named
    `benchmarks/results/*.json`, and *which* run is the published one is a
    decision nobody has made: the directory holds several. Emitting a plausible
    number here would route straight around the provenance gate. The follow-up
    is recorded in STATE.md; until it is answered, this route reports versions
    and says nothing about quality.
    """
    bundle = runtime.bundle
    if bundle is None:
        return ModelStatus(models=[], temporal_model_loaded=False)

    trained_at = bundle_written_at(runtime)

    models = [
        LoadedModel(
            name="skyguard-channels",
            version=bundle.version,
            trained_at=trained_at,
            station_id=station_id,
        )
        for station_id in sorted(bundle.stations)
    ]

    # The supervised layer is fitted on pooled `val` rows, so it is one model for
    # the network and carries no station (ADR-0030).
    if bundle.fusion is not None:
        models.append(
            LoadedModel(name="skyguard-fusion", version=bundle.version, trained_at=trained_at)
        )
    if bundle.calibrator is not None:
        models.append(
            LoadedModel(name="skyguard-calibrator", version=bundle.version, trained_at=trained_at)
        )

    return ModelStatus(models=models, temporal_model_loaded=_has_temporal(bundle))


def _has_temporal(bundle: object) -> bool:
    """Whether any station carries Channel C.

    Reported per bundle rather than per station because the field is a single
    boolean in the frozen contract. A bundle fitted on some stations but not
    others is a real possibility and a poor thing to hide, which is why the
    per-station rows above exist to be counted.
    """
    stations = getattr(bundle, "stations", {})
    return any(
        getattr(channel, "channel", None) == _TEMPORAL_CHANNEL
        for channels in stations.values()
        for channel in channels
    )


def bundle_written_at(runtime: Runtime) -> datetime | None:
    """When the loaded bundle was written, from its manifest's mtime.

    The manifest records the version and the library environment but not a
    training time, so this is the honest nearest thing: the instant the file
    landed. It is a fact about the artefact rather than a claim about the fit,
    and reporting `None` when the file cannot be stat'd is better than inventing
    a date for a field a dashboard will render as "trained at".
    """
    manifest = runtime.model_dir / "manifest.json"
    try:
        return datetime.fromtimestamp(manifest.stat().st_mtime, tz=UTC)
    except OSError:
        return None


@router.get(
    "/health",
    response_model=Readiness,
    summary="Readiness: deployment health, not sensor health",
)
async def readiness(runtime: RuntimeDep, session: SessionDep) -> Readiness:
    """Whether this process can actually do its job right now.

    Distinct from `/health` at the app root, which answers only "is the process
    alive". The distinction earns its keep exactly when the database is down:
    liveness must still answer 200 so the orchestrator can tell a wedged process
    from a healthy one with a sick dependency, while readiness must say no.

    `ready` is the conjunction of the dependencies, computed here so that a
    caller cannot derive it differently from the way the orchestrator does.
    """
    dependencies = [
        await _database_state(session),
        _model_registry_state(runtime),
    ]

    return Readiness(
        ready=all(dependency.ready for dependency in dependencies),
        checked_at=datetime.now(UTC),
        dependencies=dependencies,
    )


async def _database_state(session: AsyncSession) -> DependencyState:
    """Reachable *and* migrated, established by asking it something real.

    The query counts stations rather than selecting 1. `SELECT 1` proves only
    that a connection opened, which on SQLite is true of an empty file and on
    PostgreSQL is true of a server whose migration never ran — and a service
    that reported ready in that state would 500 on every subsequent request.
    Naming a table the schema defines makes the check fail exactly when the
    schema is absent.
    """
    try:
        stations = await session.scalar(text("SELECT count(*) FROM stations"))
    except Exception as error:
        return DependencyState(
            name="database",
            ready=False,
            detail=f"{type(error).__name__}: {error}",
        )

    return DependencyState(
        name="database",
        ready=True,
        # An empty registry is reported rather than treated as a failure: the
        # schema is present and the service can serve, it simply has no stations
        # until `make seed` has run.
        detail=f"schema present; {stations} station(s) registered",
    )


def _model_registry_state(runtime: Runtime) -> DependencyState:
    """The bundle the lifespan loaded, or the reason there is none."""
    if runtime.bundle is None:
        return DependencyState(
            name="model_registry",
            ready=False,
            detail=runtime.bundle_error or f"no bundle loaded from {runtime.model_dir}",
        )

    return DependencyState(
        name="model_registry",
        ready=True,
        detail=(
            f"bundle {runtime.bundle.version} loaded from {runtime.model_dir} "
            f"({len(runtime.bundle.stations)} station(s))"
        ),
    )

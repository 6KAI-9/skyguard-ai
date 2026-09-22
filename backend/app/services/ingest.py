"""Ingest: a reading in, a verdict out, and both written down.

This module exists because two shapes do not match. §15.1 defines ingest as
"single or batch" — one reading at a time is the normal case for a live stream.
`services.inference.infer` scores a **frame**: the rolling library reaches 168
hours back, every lag is defined by position, and `build_features` refuses a
gapped grid outright. A single row carries none of that.

So ingest stores the reading, rebuilds the window around it from the record it
already has, scores the window, and keeps the answer for the row that arrived.

**The decision this module exists to make is when *not* to answer.**
`inference.verdict.verdict_for` maps a null score to `0.0`, and `severity_for_score(0.0)`
is `NORMAL`. An unscorable row pushed through `infer` therefore comes back as a
well-formed payload asserting the reading is fine — indistinguishable from a
row the detector examined and cleared, and nothing raises. That is the same
failure as the readiness string ADR-0054 removed: a confident answer built from
nothing, believed because it is well-formed. The check has to happen *before*
`infer`, and it does, here.

**What "refused" means in the frozen contract.** `IngestResponse` has two
places to put a row: `verdicts` and `rejected`. There is no third state for
"stored but not scored", and adding one would move the freeze. So a row we
cannot score is reported in `rejected` with a reason that says so — and the raw
reading is still stored, because a reading we cannot score is still data
(ADR-0005). The reasons say "stored" explicitly, since the field name alone
would suggest the row was discarded.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories.health import store_health
from app.db.repositories.observations import (
    DuplicateObservationError,
    UnknownStationError,
    earliest_observation,
    load_window,
    store_observation,
)
from app.db.repositories.verdicts import store_verdict
from app.engine.features.rolling import (
    MINIMUM_WINDOW_COVERAGE,
    ROLLING_WINDOWS_HOURS,
    minimum_samples,
)
from app.engine.features.temporal import LAG_HOURS
from app.eval.harness import on_regular_hourly_grid
from app.schemas.inference import InferenceVerdict
from app.schemas.observations import ObservationIn, RejectedObservation
from app.services.alerting import apply_alerting
from app.services.inference import infer_window
from app.services.registry import ModelBundle

#: How much record a row needs behind it before it can be scored honestly.
#:
#: **Derived from the feature library, never written down as a number.** The
#: deepest reach in §10.3 is the 168-hour rolling window; the lags reach 24. If
#: someone adds a 336-hour window, this grows with it — otherwise every verdict
#: near the edge of the record would quietly lose a feature, and lose it in the
#: silent way: the column would be null, the channel would still score, and the
#: number would still look ordinary.
CONTEXT_HOURS = max(max(ROLLING_WINDOWS_HOURS), max(LAG_HOURS))


class NoModelLoadedError(Exception):
    """Asked to score with no bundle. The caller turns this into a 503.

    Returning an empty 202 would look like success to a client that cannot see
    the difference between "nothing was wrong with your rows" and "this service
    has no model". Readiness already reports this state; the ingest route must
    not contradict it.
    """


@dataclass(frozen=True)
class IngestOutcome:
    """What happened to a batch, in the order it was submitted."""

    verdicts: list[InferenceVerdict]
    accepted: int
    rejected: list[RejectedObservation]
    #: Alerts raised or closed by this batch, in the order it happened. Carried
    #: out of the transaction so they are published only once committed
    #: (ADR-0063).
    alert_changes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Stored:
    """One row that made it into `observations` and may yet be scored."""

    index: int
    observation_id: int
    observed_at: datetime


async def ingest(
    session: AsyncSession,
    observations: list[ObservationIn],
    *,
    bundle: ModelBundle | None,
) -> IngestOutcome:
    """Store every reading, score what can be scored, and say so for the rest."""
    if bundle is None:
        raise NoModelLoadedError("no model bundle is loaded; run `make train`")

    stored: dict[str, list[_Stored]] = defaultdict(list)
    rejected: list[RejectedObservation] = []

    for index, observation in enumerate(observations):
        try:
            observation_id = await store_observation(
                session,
                station_id=observation.station_id,
                observed_at=observation.observed_at,
                temperature_c=observation.temperature_c,
                pressure_hpa=observation.pressure_hpa,
                relative_humidity_pct=observation.relative_humidity_pct,
                pressure_reference=observation.pressure_reference.value,
                source=observation.source,
            )
        except DuplicateObservationError:
            rejected.append(
                _refusal(
                    index,
                    observation,
                    "already recorded for this station and instant; observations are "
                    "append-only (ADR-0005), so a repeated reading is not an update",
                )
            )
            continue
        except UnknownStationError:
            rejected.append(
                _refusal(
                    index,
                    observation,
                    f"unknown station {observation.station_id!r}; it is not in the "
                    "station registry, and guessing which station was meant is worse "
                    "than refusing",
                )
            )
            continue

        stored[observation.station_id].append(
            _Stored(index=index, observation_id=observation_id, observed_at=observation.observed_at)
        )

    verdicts: dict[int, InferenceVerdict] = {}
    alert_changes: list[str] = []
    for station_id, rows in stored.items():
        await _score_station(
            session,
            station_id=station_id,
            rows=rows,
            bundle=bundle,
            observations=observations,
            verdicts=verdicts,
            rejected=rejected,
            alert_changes=alert_changes,
        )

    await session.commit()

    return IngestOutcome(
        verdicts=[verdicts[index] for index in sorted(verdicts)],
        accepted=len(verdicts),
        rejected=sorted(rejected, key=lambda row: row.index),
        alert_changes=alert_changes,
    )


def _refusal(index: int, observation: ObservationIn, reason: str) -> RejectedObservation:
    return RejectedObservation(index=index, station_id=observation.station_id, reason=reason)


async def _score_station(
    session: AsyncSession,
    *,
    station_id: str,
    rows: list[_Stored],
    bundle: ModelBundle,
    observations: list[ObservationIn],
    verdicts: dict[int, InferenceVerdict],
    rejected: list[RejectedObservation],
    alert_changes: list[str],
) -> None:
    """Score one station's newly stored rows, or say why they cannot be."""
    if station_id not in bundle.stations:
        for row in rows:
            rejected.append(
                _refusal(
                    row.index,
                    observations[row.index],
                    f"stored, but not scored: the loaded bundle holds no fitted state for "
                    f"{station_id}. Every channel is fitted per station (section 10.5), so "
                    f"scoring it against another station's reference would produce numbers "
                    f"that look ordinary and mean nothing",
                )
            )
        return

    earliest_new = min(row.observed_at for row in rows)
    latest_new = max(row.observed_at for row in rows)
    required_from = earliest_new - timedelta(hours=CONTEXT_HOURS)

    begins = await earliest_observation(session, station_id)
    if begins is None or begins > required_from:
        available = 0 if begins is None else int((earliest_new - begins).total_seconds() // 3600)
        for row in rows:
            rejected.append(
                _refusal(
                    row.index,
                    observations[row.index],
                    f"stored, but not scored: {available}h of history precede this reading "
                    f"and {CONTEXT_HOURS}h are needed for the feature library to mean what "
                    f"it says. A score computed without them would be reported as NORMAL, "
                    f"which is a verdict this system has not earned",
                )
            )
        return

    window = await load_window(session, station_id=station_id, start=required_from, end=latest_new)

    # Reaching back far enough is not the same as having anything in between.
    # `earliest_observation` above only proves where the record *starts*; a
    # station that reported once and then went quiet for a week passes it, and
    # `on_regular_hourly_grid` will happily hand `infer` a window that is 97%
    # null rows. Every channel still scores, the fused score comes back near
    # zero, and the verdict is NORMAL — the same well-formed answer built from
    # nothing that this module exists to refuse.
    #
    # The floor is the feature library's own, not a number chosen here:
    # `MINIMUM_WINDOW_COVERAGE` is what §10.3 already requires before a rolling
    # statistic is allowed to describe the window it is named after. Applying it
    # to the window ingest reconstructs keeps one rule in one place, and it moves
    # if §10.3 moves.
    #
    # Row *presence* is what is counted, never per-variable nullness: a reported
    # hour with a dropped temperature is signal (MISSING, COMMUNICATION), and
    # folding it in here would refuse exactly the faults detection is for.
    span_hours = int((latest_new - required_from).total_seconds() // 3600) + 1
    required = minimum_samples(span_hours)
    if window.height < required:
        for row in rows:
            rejected.append(
                _refusal(
                    row.index,
                    observations[row.index],
                    f"stored, but not scored: the {span_hours}h window around this reading "
                    f"holds {window.height} reported hours and {required} are needed "
                    f"({MINIMUM_WINDOW_COVERAGE:.0%} coverage, section 10.3's own floor). The "
                    f"record reaches back far enough but is too sparse to score: the features "
                    f"would be computed over mostly absent data and the verdict would read "
                    f"NORMAL",
                )
            )
        return

    frame = on_regular_hourly_grid(window)

    scored = infer_window(frame, station_id=station_id, bundle=bundle)
    answers = {verdict.timestamp: verdict for verdict in scored.verdicts}

    # Observed order, not submission order: alerting counts the verdicts that
    # follow a flag (ADR-0062), so a batch sent newest-first must still be
    # alerted on oldest-first or a closure would count readings "after" a flag
    # that were in fact before it.
    for row in sorted(rows, key=lambda stored: stored.observed_at):
        verdict = answers.get(row.observed_at)
        if verdict is None:  # pragma: no cover - the grid spans every stored row
            continue
        verdicts[row.index] = verdict

        verdict_id = await store_verdict(
            session,
            observation_id=row.observation_id,
            verdict=verdict,
            model_version=bundle.version,
        )
        # ADR-0051's serving rule, reused rather than restated: the flag is read
        # off the damped score at the bundle's ungated operating point. Every
        # false-alarm number in `benchmarks/results/` describes that decision,
        # so alerting on anything else would not be the measured system. What
        # a run of flags becomes -- one alert per episode, closed on recovery --
        # is alerting's decision (ADR-0062), not detection's.
        if bundle.threshold is not None:
            changed = await apply_alerting(
                session,
                verdict_id=verdict_id,
                verdict=verdict,
                threshold=bundle.threshold,
                model_version=bundle.version,
            )
            if changed.raised is not None:
                alert_changes.append(changed.raised)
            alert_changes.extend(changed.closed)

    # §12.3's health is a property of the window just scored, so it is written
    # once per variable at the window's last instant -- never once per row,
    # which would store one report under several timestamps and hand the drift
    # fit copies of itself. Reached only after every refusal above has passed,
    # so a station with no health rows is one that was never assessed.
    await store_health(
        session, station_id=station_id, computed_at=latest_new, reports=scored.health
    )

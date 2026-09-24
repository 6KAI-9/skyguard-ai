"""The stream simulator: a recorded station replayed through ingest (ADR-0064).

§19's demo is a live stream and §3 forbids the internet in it, so the "live"
station is a recorded one — the committed station-year in `data/demo/` (§6.3),
sent a reading at a time through the same `ingest` a real station's readings go
through, and published to `/ws/live` by the same `publish_outcome` (ADR-0063).
Nothing here scores anything; it only decides *what to send next*.

**It backfills before it streams.** Only stations are seeded, so an empty
database holds no history, and ingest rightly refuses a reading with less than
`CONTEXT_HOURS` behind it. The first `CONTEXT_HOURS` readings of the file are
therefore stored directly, unscored — they are the record the stream is judged
against, not part of the stream.

**It resumes; it never replays.** Observations are append-only (ADR-0005), so
the simulator starts after the latest instant already stored for its station.

**It stops at the end of its file.** Wrapping around would resend instants
already recorded, which ingest refuses as duplicates.

The readings keep their recorded timestamps. A replay restamped to "now" would
put a 2024 reading's weather under a date it never happened on, and every
seasonal feature would be judging the wrong season.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.repositories.observations import (
    ENGINE_COLUMNS,
    DuplicateObservationError,
    latest_observed_at,
    store_observation,
)
from app.faultlab.injectors import FaultWindow, duration_for
from app.faultlab.injectors import inject as inject_fault
from app.schemas.common import FaultType, PressureReference, SeverityBand, Variable
from app.schemas.observations import ObservationIn
from app.services.ingest import CONTEXT_HOURS, IngestOutcome, ingest
from app.services.live import LiveHub, publish_outcome
from app.services.registry import ModelBundle

logger = logging.getLogger(__name__)

#: What `source` says on every row this module writes (§15.1's source list).
SOURCE = "simulator"

#: Seconds between replayed readings. A pace for watching, not a measurement:
#: one recorded hour every two seconds puts a day on screen in under a minute.
DEFAULT_INTERVAL_SECONDS = 2.0

#: The demo record is Meteostat's, which reports mean-sea-level pressure (§6.5).
DEFAULT_PRESSURE_REFERENCE = PressureReference.MSL


@dataclass(frozen=True)
class StreamConfig:
    """Where the replay comes from and how fast it goes."""

    source: Path
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS


def load_source(path: Path) -> pl.DataFrame:
    """One station's record, in the engine's columns, oldest first."""
    frame = pl.read_parquet(path).select(ENGINE_COLUMNS).sort("time")
    stations = frame["station_id"].unique().to_list()
    if len(stations) != 1:
        raise ValueError(
            f"{path} holds {len(stations)} stations; a replay streams exactly one station"
        )
    return frame


@dataclass(frozen=True)
class Injection:
    """Where an injected fault begins in the stream, and where it ends (None: never).

    `ordinal` counts injections into *this* stream, from one. It exists because
    nothing else about an injection is unique: the cursor does not move until
    the stream steps, so two injections fired between steps open at the same
    reading, and a caller that supplies no seed gets the same default for both.
    An acknowledgement that identifies an injection therefore has to count them.
    It resets when the stream does, which is the honest scope — the counter is
    process state, not a record.
    """

    starts_at: datetime
    ends_at: datetime | None
    ordinal: int


@dataclass(eq=False)
class StreamSimulator:
    """Replays `source` through ingest, one reading per `step`."""

    source: pl.DataFrame
    sessions: async_sessionmaker[AsyncSession]
    hub: LiveHub
    bundle: ModelBundle
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS
    pressure_reference: PressureReference = DEFAULT_PRESSURE_REFERENCE
    _cursor: int = field(default=0, init=False)
    _running: bool = field(default=False, init=False)
    _injections: int = field(default=0, init=False)

    @property
    def station_id(self) -> str:
        return str(self.source["station_id"][0])

    @property
    def running(self) -> bool:
        return self._running

    @property
    def exhausted(self) -> bool:
        return self._cursor >= self.source.height

    async def prepare(self) -> None:
        """Skip what is already stored, then backfill the context ingest needs."""
        async with self.sessions() as session:
            latest = await latest_observed_at(session, self.station_id)
            if latest is not None:
                self._cursor = self.source.filter(pl.col("time") <= latest).height

            backfill_end = min(CONTEXT_HOURS, self.source.height)
            for row in self.source[self._cursor : backfill_end].iter_rows(named=True):
                try:
                    await store_observation(
                        session,
                        station_id=self.station_id,
                        observed_at=row["time"],
                        temperature_c=row["temperature"],
                        pressure_hpa=row["pressure"],
                        relative_humidity_pct=row["humidity"],
                        pressure_reference=self.pressure_reference.value,
                        source=SOURCE,
                    )
                except DuplicateObservationError:
                    continue  # already recorded; the record, not the file, is the truth
            await session.commit()
        self._cursor = max(self._cursor, backfill_end)

    async def step(self) -> IngestOutcome | None:
        """Send the next reading through ingest and publish what it said.

        None once the file is exhausted.
        """
        if self.exhausted:
            return None
        row = self.source.row(self._cursor, named=True)
        # Claimed before the await below, not after it. Ingest yields to the
        # event loop, and an injection landing there reads `_cursor` as "the
        # next unsent reading": left unclaimed, it faulted and acknowledged a
        # reading that had already left unfaulted, so FaultLab reported a start
        # one reading early (BLOCKERS 2026-09-24, finding 4).
        self._cursor += 1
        observation = ObservationIn(
            station_id=self.station_id,
            observed_at=row["time"],
            temperature_c=row["temperature"],
            pressure_hpa=row["pressure"],
            relative_humidity_pct=row["humidity"],
            pressure_reference=self.pressure_reference,
            source=SOURCE,
        )
        async with self.sessions() as session:
            outcome = await ingest(session, [observation], bundle=self.bundle)
            await publish_outcome(
                self.hub,
                session,
                verdicts=outcome.verdicts,
                alert_changes=outcome.alert_changes,
            )
        return outcome

    def inject(
        self,
        *,
        fault_type: FaultType,
        variable: Variable | None,
        severity: SeverityBand,
        duration: timedelta | None,
        seed: int,
    ) -> Injection | None:
        """Fault the readings not yet sent, from the next one on (ADR-0065).

        §9.1's injector, sized by the station's `sigma_r` from the bundle — the
        scale the sealed suites were built with, so a live gross spike is the
        size of a benchmarked one. Readings already sent are never touched: the
        window opens at the cursor, and every injector leaves rows before its
        window alone. None when nothing is left to fault.
        """
        if self.exhausted:
            return None
        start: datetime = self.source["time"][self._cursor]
        span = duration or duration_for(fault_type, severity)
        window = FaultWindow(start=start, end=start + span)
        result = inject_fault(
            self.source,
            fault_type=fault_type,
            variable=variable,
            severity=severity,
            window=window,
            sigma_r=self.bundle.scales[self.station_id][(variable or Variable.TEMPERATURE).value],
            seed=seed,
        )
        if result.first_affected is None:
            return None
        self.source = result.frame
        self._injections += 1
        # A calibration offset is permanent (§9.1): it has no end to report.
        permanent = fault_type is FaultType.CALIBRATION_OFFSET
        return Injection(
            starts_at=result.first_affected,
            ends_at=None if permanent else window.end,
            ordinal=self._injections,
        )

    async def run(self) -> None:
        """Backfill, then stream at `interval_seconds` until the file ends.

        A failure stops the stream and is logged, never re-raised: this runs as a
        background task nobody awaits, and an exception left in it is seen by no
        one — the dashboard would simply freeze with no reason anywhere.
        """
        self._running = True
        try:
            await self.prepare()
            while await self.step() is not None:
                await asyncio.sleep(self.interval_seconds)
            logger.info("stream simulator for %s reached the end of its record", self.station_id)
        except Exception:
            logger.exception("stream simulator for %s stopped on an error", self.station_id)
        finally:
            self._running = False


def build_stream(
    config: StreamConfig | None,
    *,
    bundle: ModelBundle | None,
    sessions: async_sessionmaker[AsyncSession],
    hub: LiveHub,
) -> StreamSimulator | None:
    """A simulator ready to run, or None — with the reason logged when configured.

    A stream that ingest would refuse reading after reading is not a demo, so a
    configured simulator that cannot be scored is not started at all, and the
    log says why rather than the dashboard sitting quietly empty.
    """
    if config is None:
        return None
    if bundle is None:
        logger.warning("stream simulator not started: no model bundle is loaded")
        return None
    try:
        source = load_source(config.source)
    except (OSError, ValueError, pl.exceptions.PolarsError) as error:
        logger.error("stream simulator not started: cannot load %s: %s", config.source, error)
        return None
    simulator = StreamSimulator(
        source=source,
        sessions=sessions,
        hub=hub,
        bundle=bundle,
        interval_seconds=config.interval_seconds,
    )
    if simulator.station_id not in bundle.stations:
        logger.warning(
            "stream simulator not started: the bundle holds no fitted state for %s",
            simulator.station_id,
        )
        return None
    return simulator

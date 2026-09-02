"""Ground truth — the label rows every benchmark is scored against (§9.2).

§9.2 requires that "every injected fault carries a **full** label row", and
`docs/TEST_PLAN.md` states the consequence of the alternative: "a scenario that
emits no label is a bug."

The reason this module validates rather than trusts is that label errors are
invisible in the metric they corrupt, and they corrupt it in both directions. A
**missing** label turns a correct detection into a false alarm and depresses
precision. An **extra** label turns a miss into a hit and inflates recall.
Neither shows up as an error anywhere — the benchmark simply reports a number
that is wrong, confidently. So completeness is a gate (§9.4), not an
assumption.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import asdict, dataclass

import polars as pl

from app.faultlab.injectors import InjectionResult
from app.schemas.common import FaultType, SeverityBand, Variable

__all__ = [
    "LABEL_COLUMNS",
    "FaultLabel",
    "label_from_injection",
    "labels_to_frame",
    "verify_label_completeness",
]

#: §9.2's required fields, quoted verbatim and in its order. The gate checks
#: against this tuple, so adding a field to `FaultLabel` without adding it here
#: leaves it unverified.
LABEL_COLUMNS: tuple[str, ...] = (
    "station_id",
    "variable",
    "fault_type",
    "severity_band",
    "t_start",
    "t_end",
    "injected_magnitude",
    "scenario_id",
    "seed",
)

#: The one field permitted to be null, and only for COMMUNICATION, which
#: removes every variable at once so naming one would misstate its scope.
_NULLABLE_COLUMN = "variable"

_SCHEMA: dict[str, pl.DataType] = {
    "station_id": pl.String(),
    "variable": pl.String(),
    "fault_type": pl.String(),
    "severity_band": pl.String(),
    "t_start": pl.Datetime(time_unit="us", time_zone="UTC"),
    "t_end": pl.Datetime(time_unit="us", time_zone="UTC"),
    "injected_magnitude": pl.Float64(),
    "scenario_id": pl.String(),
    "seed": pl.Int64(),
}


@dataclass(frozen=True, slots=True)
class FaultLabel:
    """One injected fault, fully described.

    Validation happens in `__post_init__` rather than at write time so a bad
    label cannot exist even transiently — by the time a suite is being written
    out, the cheapest place to have caught it is long past.
    """

    station_id: str
    variable: Variable | None
    fault_type: FaultType
    severity_band: SeverityBand
    t_start: dt.datetime
    t_end: dt.datetime
    injected_magnitude: float
    scenario_id: str
    seed: int

    def __post_init__(self) -> None:
        for name, moment in (("t_start", self.t_start), ("t_end", self.t_end)):
            if moment.tzinfo is None:
                raise ValueError(
                    f"{name} has no timezone; §6.5 refuses naive datetimes because "
                    "India is UTC+05:30 and a wrong guess mislabels which "
                    "observations were faulted by five and a half hours"
                )
        if self.t_end < self.t_start:
            raise ValueError(f"t_end {self.t_end} precedes t_start {self.t_start}")

        if self.fault_type is FaultType.COMMUNICATION:
            if self.variable is not None:
                raise ValueError(
                    "COMMUNICATION removes every variable at once (§9.1); a label "
                    "naming one misstates the fault's scope"
                )
        elif self.variable is None:
            raise ValueError(
                f"{self.fault_type} acts on a single variable, so its label needs a variable named"
            )


def label_from_injection(
    result: InjectionResult,
    *,
    station_id: str,
    fault_type: FaultType,
    variable: Variable | None,
    severity: SeverityBand,
    scenario_id: str,
    seed: int,
) -> FaultLabel:
    """Build the label for one injection, from the rows it actually touched.

    The window comes from `result`, not from the window that was requested.
    The two diverge whenever the series has no sample at a window edge — a data
    gap, most often — and a label describing rows that were never faulted is
    ground truth that is simply wrong.

    Raises:
        ValueError: If the injection touched no rows at all. That is §9.2's
            "scenario that emits no label", and it is silent by nature: the
            window fell in a gap, nothing was faulted, and the suite would
            otherwise contain one fewer fault than its manifest claims.
    """
    if result.first_affected is None or result.last_affected is None:
        raise ValueError(
            f"injection for scenario {scenario_id} touched no rows — its window "
            "does not overlap any observation. §9.2: a scenario that emits no "
            "label is a bug, not an empty result"
        )
    return FaultLabel(
        station_id=station_id,
        variable=variable,
        fault_type=fault_type,
        severity_band=severity,
        t_start=result.first_affected,
        t_end=result.last_affected,
        injected_magnitude=result.injected_magnitude,
        scenario_id=scenario_id,
        seed=seed,
    )


def labels_to_frame(labels: Sequence[FaultLabel]) -> pl.DataFrame:
    """Render labels as the §9.2 columns, in §9.2's order.

    An empty sequence still produces the full typed schema, so a suite with no
    labels fails the completeness check — which says what is wrong — rather
    than a schema mismatch three steps downstream, which does not.
    """
    rows = [asdict(label) for label in labels]
    return pl.DataFrame(
        {
            column: [None if row[column] is None else _plain(row[column]) for row in rows]
            for column in LABEL_COLUMNS
        },
        schema=_SCHEMA,
    )


def _plain(value: object) -> object:
    """Unwrap a StrEnum to the string Polars should store."""
    return value.value if isinstance(value, FaultType | SeverityBand | Variable) else value


def verify_label_completeness(frame: pl.DataFrame) -> list[str]:
    """Check a label set against §9.2, returning one line per problem.

    Returns a list rather than raising so the gate can report every problem in
    one run. A gate that stops at the first fault makes fixing a suite an
    N-round trip.

    This deliberately re-checks what `FaultLabel.__post_init__` already
    enforces. Labels can reach a Parquet file by routes that never construct a
    `FaultLabel` — a hand-edit, a partial write, an older schema — and the gate
    exists to catch a bad row however it was produced.
    """
    problems: list[str] = []

    missing = [column for column in LABEL_COLUMNS if column not in frame.columns]
    problems.extend(f"missing required column '{column}' (§9.2)" for column in missing)
    if missing:
        return problems

    if frame.height == 0:
        return ["label set is empty — §9.2: a scenario that emits no label is a bug"]

    for column in LABEL_COLUMNS:
        if column == _NULLABLE_COLUMN:
            continue
        nulls = frame[column].null_count()
        if nulls:
            problems.append(f"column '{column}' has {nulls} null value(s); §9.2 requires it")

    wrongly_null = frame.filter(
        pl.col("variable").is_null() & (pl.col("fault_type") != FaultType.COMMUNICATION.value)
    )
    if wrongly_null.height:
        problems.append(
            f"{wrongly_null.height} label(s) have a null 'variable' on a "
            "single-variable fault type; only COMMUNICATION may omit it"
        )

    misscoped = frame.filter(
        pl.col("variable").is_not_null() & (pl.col("fault_type") == FaultType.COMMUNICATION.value)
    )
    if misscoped.height:
        problems.append(
            f"{misscoped.height} COMMUNICATION label(s) name a variable; the fault "
            "removes every variable at once, so naming one misstates its scope"
        )

    inverted = frame.filter(pl.col("t_end") < pl.col("t_start"))
    if inverted.height:
        problems.append(f"{inverted.height} label(s) have t_end before t_start")

    return problems

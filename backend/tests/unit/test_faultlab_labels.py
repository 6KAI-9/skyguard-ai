"""Tests for `app.faultlab.labels` — the ground truth every benchmark is scored against.

§9.2: "Every injected fault carries a **full** label row: `station_id`,
`variable`, `fault_type`, `severity_band`, `t_start`, `t_end`,
`injected_magnitude`, `scenario_id`, `seed`." `docs/TEST_PLAN.md` puts it more
bluntly still — "a scenario that emits no label is a bug."

The asymmetry worth keeping in mind while reading these: a *missing* label
makes a correct detection look like a false alarm, and an *extra* label makes a
miss look like a hit. Both corrupt the benchmark, in opposite directions, and
neither is visible in the metric it corrupts. That is why completeness is
checked by the gate rather than trusted.
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from app.faultlab.injectors import FaultWindow, inject
from app.faultlab.labels import (
    LABEL_COLUMNS,
    FaultLabel,
    label_from_injection,
    labels_to_frame,
    verify_label_completeness,
)
from app.schemas.common import FaultType, SeverityBand, Variable

START = dt.datetime(2024, 6, 1, tzinfo=dt.UTC)


def _label(**overrides: object) -> FaultLabel:
    base: dict[str, object] = {
        "station_id": "AWS-001",
        "variable": Variable.TEMPERATURE,
        "fault_type": FaultType.SPIKE,
        "severity_band": SeverityBand.MODERATE,
        "t_start": START,
        "t_end": START + dt.timedelta(hours=1),
        "injected_magnitude": 12.0,
        "scenario_id": "dev-spike-001",
        "seed": 1000,
    }
    return FaultLabel(**(base | overrides))  # type: ignore[arg-type]


def _clean_frame(hours: int = 72) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * hours,
            "time": [START + dt.timedelta(hours=h) for h in range(hours)],
            "temperature": [25.0] * hours,
            "pressure": [1010.0] * hours,
            "humidity": [60.0] * hours,
        }
    )


class TestLabelSchema:
    def test_carries_every_field_section_9_2_requires(self) -> None:
        """The nine names are quoted verbatim from §9.2. A label missing one is
        a label some later analysis cannot stratify by.
        """
        assert LABEL_COLUMNS == (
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

    def test_refuses_a_window_that_ends_before_it_starts(self) -> None:
        with pytest.raises(ValueError, match="t_end"):
            _label(t_end=START - dt.timedelta(hours=1))

    def test_refuses_a_naive_timestamp(self) -> None:
        """§6.5: naive datetimes are refused everywhere. A label five and a
        half hours out silently mismarks which observations were faulted.
        """
        with pytest.raises(ValueError, match="timezone"):
            # Deliberately naive — a naive datetime is precisely what this refuses.
            _label(t_start=dt.datetime(2024, 6, 1))  # noqa: DTZ001

    def test_requires_a_variable_for_a_single_variable_fault(self) -> None:
        with pytest.raises(ValueError, match="variable"):
            _label(variable=None)

    def test_requires_no_variable_for_communication(self) -> None:
        """COMMUNICATION removes every variable, so naming one is a claim about
        scope that the injection does not make.
        """
        with pytest.raises(ValueError, match="COMMUNICATION"):
            _label(fault_type=FaultType.COMMUNICATION, variable=Variable.TEMPERATURE)

    def test_accepts_communication_without_a_variable(self) -> None:
        label = _label(fault_type=FaultType.COMMUNICATION, variable=None)
        assert label.variable is None


class TestLabelFromInjection:
    def test_takes_its_window_from_the_rows_the_injector_actually_touched(self) -> None:
        """Not from the requested window. The two differ whenever the series
        does not have a sample at the window edge, and a label describing rows
        that were never faulted is ground truth that is simply wrong.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.SPIKE,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            window=FaultWindow(
                start=START + dt.timedelta(hours=24),
                end=START + dt.timedelta(hours=30),
            ),
            sigma_r=2.0,
            seed=1000,
        )
        label = label_from_injection(
            result,
            station_id="AWS-001",
            fault_type=FaultType.SPIKE,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            scenario_id="dev-spike-001",
            seed=1000,
        )
        assert label.t_start == START + dt.timedelta(hours=24)
        assert label.t_end == START + dt.timedelta(hours=24)

    def test_records_the_magnitude_the_injector_reports(self) -> None:
        """§9.1's `k` is an input; `injected_magnitude` is what was actually
        applied. Severity stratification is meaningless if this is the nominal
        value rather than the real one.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.SPIKE,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.GROSS,
            window=FaultWindow(
                start=START + dt.timedelta(hours=24),
                end=START + dt.timedelta(hours=25),
            ),
            sigma_r=2.0,
            seed=1000,
        )
        label = label_from_injection(
            result,
            station_id="AWS-001",
            fault_type=FaultType.SPIKE,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.GROSS,
            scenario_id="dev-spike-002",
            seed=1000,
        )
        assert label.injected_magnitude == pytest.approx(25 * 2.0)

    def test_refuses_an_injection_that_touched_nothing(self) -> None:
        """`docs/TEST_PLAN.md`: "a scenario that emits no label is a bug." The
        failure this prevents is a window falling in a data gap — the injection
        silently does nothing, no label is emitted, and the suite quietly
        contains one fewer fault than its manifest claims.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.SPIKE,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            window=FaultWindow(
                start=START + dt.timedelta(days=400),
                end=START + dt.timedelta(days=401),
            ),
            sigma_r=2.0,
            seed=1000,
        )
        with pytest.raises(ValueError, match="touched no rows"):
            label_from_injection(
                result,
                station_id="AWS-001",
                fault_type=FaultType.SPIKE,
                variable=Variable.TEMPERATURE,
                severity=SeverityBand.MODERATE,
                scenario_id="dev-spike-003",
                seed=1000,
            )


class TestLabelsToFrame:
    def test_emits_the_section_9_2_columns_in_order(self) -> None:
        frame = labels_to_frame([_label()])
        assert frame.columns == list(LABEL_COLUMNS)

    def test_stores_timestamps_as_timezone_aware_utc(self) -> None:
        frame = labels_to_frame([_label()])
        assert frame.schema["t_start"] == pl.Datetime(time_unit="us", time_zone="UTC")

    def test_an_empty_label_set_still_yields_the_right_schema(self) -> None:
        """A suite with no labels is a bug, but it must fail the gate's
        completeness check rather than a schema error three steps later.
        """
        frame = labels_to_frame([])
        assert frame.columns == list(LABEL_COLUMNS)
        assert frame.height == 0


class TestVerifyLabelCompleteness:
    def test_accepts_a_well_formed_label_set(self) -> None:
        assert verify_label_completeness(labels_to_frame([_label()])) == []

    def test_reports_a_missing_column(self) -> None:
        frame = labels_to_frame([_label()]).drop("seed")
        problems = verify_label_completeness(frame)
        assert any("seed" in problem for problem in problems)

    def test_reports_a_null_in_a_required_field(self) -> None:
        """`variable` is the one field allowed to be null, and only for
        COMMUNICATION. Everything else null means a label that cannot be
        stratified by the axis it is missing.
        """
        frame = labels_to_frame([_label()]).with_columns(
            pl.lit(None, dtype=pl.String).alias("scenario_id")
        )
        problems = verify_label_completeness(frame)
        assert any("scenario_id" in problem for problem in problems)

    def test_allows_a_null_variable_only_for_communication(self) -> None:
        communication = _label(fault_type=FaultType.COMMUNICATION, variable=None)
        assert verify_label_completeness(labels_to_frame([communication])) == []

    def test_reports_a_null_variable_on_a_single_variable_fault(self) -> None:
        """Constructed straight into the frame, bypassing `FaultLabel`'s own
        validation — the gate must catch a bad row however it was produced, not
        only the ones that came through the happy path.
        """
        frame = labels_to_frame([_label()]).with_columns(
            pl.lit(None, dtype=pl.String).alias("variable")
        )
        problems = verify_label_completeness(frame)
        assert any("variable" in problem for problem in problems)

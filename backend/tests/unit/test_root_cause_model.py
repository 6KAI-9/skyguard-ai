"""Tests for §12.1 stage 2, the supervised root-cause model (ADR-0045).

The protocol decides whether it ships; these tests decide only that it is the model the
protocol describes. The one that matters most is
`test_it_never_reads_station_identity_or_the_timestamp`: a model allowed to read which
station and which hour a row came from could learn FaultLab's schedule instead of the
fault, and every number measured on it would describe the schedule.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl
import pytest

from app.engine.root_cause_model import FAULT_CLASSES, RootCauseModel, model_columns

START = dt.datetime(2021, 1, 1, tzinfo=dt.UTC)


def _frame(rows: int, seed: int) -> tuple[pl.DataFrame, list[str]]:
    """Three classes separable on `signal`, plus a column of noise and a partly-null one."""
    rng = np.random.default_rng(seed)
    classes = np.array(["SPIKE", "FROZEN", "DRIFT"])[np.arange(rows) % 3]
    centre = {"SPIKE": 5.0, "FROZEN": 0.0, "DRIFT": -5.0}
    signal = np.array([centre[name] for name in classes]) + rng.normal(0.0, 0.5, size=rows)
    gappy: list[float | None] = [
        None if index % 5 == 0 else float(value)
        for index, value in enumerate(rng.normal(size=rows))
    ]
    frame = pl.DataFrame(
        {
            "station_id": ["AWS-001"] * rows,
            "time": [START + dt.timedelta(hours=hour) for hour in range(rows)],
            "signal": signal,
            "noise": rng.normal(size=rows),
            "gappy": gappy,
        },
        schema_overrides={"gappy": pl.Float64},
    )
    return frame, [str(name) for name in classes]


def test_the_classes_are_the_tree_outputs_without_unknown() -> None:
    assert len(FAULT_CLASSES) == 9
    assert "UNKNOWN" not in FAULT_CLASSES


def test_it_never_reads_station_identity_or_the_timestamp() -> None:
    frame, _ = _frame(30, seed=1)

    assert model_columns(frame) == ["signal", "noise", "gappy"]


def test_it_learns_a_separable_problem_and_answers_every_row() -> None:
    train, train_labels = _frame(600, seed=2)
    test, test_labels = _frame(300, seed=3)

    model = RootCauseModel()
    model.fit(train, train_labels)
    predicted = model.predict(test)

    assert predicted.dtype == pl.String
    assert predicted.null_count() == 0
    assert set(predicted.to_list()) <= set(FAULT_CLASSES)
    accuracy = np.mean(np.array(predicted.to_list()) == np.array(test_labels))
    assert accuracy > 0.95


def test_it_is_deterministic() -> None:
    train, labels = _frame(300, seed=4)
    test, _ = _frame(100, seed=5)

    first, second = RootCauseModel(), RootCauseModel()
    first.fit(train, labels)
    second.fit(train, labels)

    assert first.predict(test).to_list() == second.predict(test).to_list()


def test_the_one_registered_departure_from_defaults_is_balanced_class_weight() -> None:
    assert RootCauseModel().estimator_params()["class_weight"] == "balanced"


def test_it_refuses_unknown_as_a_training_label() -> None:
    frame, labels = _frame(30, seed=6)
    labels[0] = "UNKNOWN"

    with pytest.raises(ValueError, match="UNKNOWN"):
        RootCauseModel().fit(frame, labels)


def test_it_refuses_labels_that_do_not_match_the_rows() -> None:
    frame, labels = _frame(30, seed=7)

    with pytest.raises(ValueError, match="rows"):
        RootCauseModel().fit(frame, labels[:-1])


def test_predicting_before_fitting_is_an_error() -> None:
    frame, _ = _frame(30, seed=8)

    with pytest.raises(RuntimeError, match="fit"):
        RootCauseModel().predict(frame)


def test_predicting_without_a_trained_column_is_an_error() -> None:
    train, labels = _frame(90, seed=9)
    model = RootCauseModel()
    model.fit(train, labels)

    with pytest.raises(ValueError, match="noise"):
        model.predict(train.drop("noise"))

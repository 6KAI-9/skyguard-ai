"""ADR-0088 §3: the reference joins by time, keeps every row, and is never a model feature."""

from __future__ import annotations

import datetime as dt

import polars as pl

from app.engine.features import REFERENCE_COLUMN, feature_columns, with_reanalysis
from app.engine.root_cause_model import model_columns

UTC = dt.UTC
T = [dt.datetime(2024, 1, 1, h, tzinfo=UTC) for h in range(4)]


def _frame() -> pl.DataFrame:
    return pl.DataFrame(
        {"station_id": ["AWS-001"] * 4, "time": T, "pressure": [1010.0, None, 1012.0, 1013.0]}
    )


def test_the_reference_joins_by_time_and_keeps_rows_and_order() -> None:
    reference = pl.DataFrame({"time": [T[3], T[0]], REFERENCE_COLUMN: [1013.5, 1009.5]})

    joined = with_reanalysis(_frame(), reference)

    assert joined["time"].to_list() == T
    assert joined[REFERENCE_COLUMN].to_list() == [1009.5, None, None, 1013.5]
    assert joined["pressure"].to_list() == [1010.0, None, 1012.0, 1013.0]


def test_no_reference_is_a_null_column_not_an_error() -> None:
    joined = with_reanalysis(_frame(), None)

    assert joined[REFERENCE_COLUMN].null_count() == 4


def test_the_reference_is_not_a_model_feature() -> None:
    joined = with_reanalysis(_frame(), None)

    assert REFERENCE_COLUMN not in feature_columns(joined)
    assert REFERENCE_COLUMN not in model_columns(joined)

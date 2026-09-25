"""Channel F -- pressure against ERA5 reanalysis (§10.6, ADR-0088).

An isolated calibration offset keeps the daily shape, the variable's own dynamics and its
coherence with the other two, so nothing inside one station's record sees it (ADR-0085).
An independent estimate of the same atmosphere does: ERA5 mean-sea-level pressure at the
station's coordinates. The station's own bias against it is learned per UTC hour on the
clean record; what remains, smoothed over a trailing day, is the offset.
"""

from __future__ import annotations

import polars as pl

from app.engine.channels.base import ChannelOutput, saturate
from app.engine.features import REFERENCE_COLUMN
from app.schemas.common import EvidenceChannel

__all__ = ["ReanalysisChannel"]

WINDOW_HOURS = 24
MIN_WINDOW_SAMPLES = 12
BIAS_MIN_SAMPLES_PER_HOUR = 30
SCALE_QUANTILE = 0.999


class ReanalysisChannel:
    """Fitted per station on its clean record; scores the de-biased trailing-day offset."""

    def __init__(self) -> None:
        self._bias: dict[int, float] | None = None
        self._fallback = 0.0
        self._scale = 0.0

    @property
    def channel(self) -> EvidenceChannel:
        return EvidenceChannel.REANALYSIS

    def fit(self, clean: pl.DataFrame) -> None:
        difference = _difference(clean)
        overall = difference.select(pl.col("d").median()).item()
        self._fallback = 0.0 if overall is None else float(overall)
        by_hour = (
            difference.drop_nulls("d")
            .group_by("hour")
            .agg(pl.col("d").median().alias("b"), pl.len().alias("n"))
        )
        self._bias = {
            int(row["hour"]): float(row["b"])
            for row in by_hour.iter_rows(named=True)
            if row["n"] >= BIAS_MIN_SAMPLES_PER_HOUR
        }
        offset = self._offset(clean).abs().drop_nulls()
        quantile = offset.quantile(SCALE_QUANTILE) if offset.len() else None
        self._scale = 0.0 if quantile is None else float(quantile)

    def score(self, frame: pl.DataFrame) -> ChannelOutput:
        if self._bias is None:
            raise RuntimeError("ReanalysisChannel must be fit on a clean record before scoring")
        offset = self._offset(frame)
        return ChannelOutput(
            channel=self.channel,
            score=saturate(offset.abs(), scale=self._scale).alias("s_F"),
            evidence={"reanalysis_offset_hpa": offset.alias("reanalysis_offset_hpa")},
        )

    def _offset(self, frame: pl.DataFrame) -> pl.Series:
        bias = self._bias or {}
        residual = _difference(frame).select(
            (
                pl.col("d")
                - pl.col("hour").replace_strict(
                    bias, default=self._fallback, return_dtype=pl.Float64
                )
            ).alias("r")
        )
        return residual.select(
            pl.col("r")
            .rolling_median(window_size=WINDOW_HOURS, min_samples=MIN_WINDOW_SAMPLES)
            .alias("m")
        )["m"]


def _difference(frame: pl.DataFrame) -> pl.DataFrame:
    missing = [c for c in ("time", "pressure", REFERENCE_COLUMN) if c not in frame.columns]
    if missing:
        raise ValueError(f"ReanalysisChannel needs columns {missing}; see with_reanalysis")
    return frame.select(
        (pl.col("pressure") - pl.col(REFERENCE_COLUMN)).alias("d"),
        pl.col("time").dt.hour().alias("hour"),
    )

"""§13.4's table: one cell's entry, and the summary that must not pool units (ADR-0043).

Separate from the runner because this is the table's *shape* -- what a cell reports and
how cells are summarised -- while the runner owns loading, masking and fitting.

**The ranking is over common rows only** (decision 4): `best_on_common_rows` names the
method with the lowest error on the rows every ranked method answered, and is `None`
where there are none. **The summary is a mean over cells** (decision 5): with
calibration-offset windows at most of the scored hours, a pooled error would rank the
methods on one fault type and present it as all nine.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

import numpy as np
import numpy.typing as npt
import polars as pl

from app.engine.correction import MEASURED_VARIABLES
from app.eval import imputation as imp

__all__ = [
    "BASELINES",
    "RANKED",
    "CellKey",
    "cell_entry",
    "cell_rows",
    "companions_healthy",
    "summarise",
]

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]
#: A table cell: variable, fault type, severity band.
CellKey = tuple[str, str, str]

#: §13.4's five named baselines, in the order it names them.
BASELINES: tuple[str, ...] = ("carry_forward", "interpolation", "rolling_median", "knn", "mice")
#: The ranked methods: the baselines and the two-sided ensemble.
RANKED: tuple[str, ...] = (*BASELINES, "skyguard")


def _mean_abs(estimate: FloatArray, truth: FloatArray) -> float | None:
    """Mean absolute error, or `None` if there are no rows or any row went unanswered."""
    error = np.abs(estimate - truth)
    return float(np.mean(error)) if error.size and bool(np.isfinite(error).all()) else None


def cell_entry(joined: dict[str, FloatArray]) -> dict[str, Any]:
    """One variable, fault type and severity band, pooled over stations.

    `joined` carries `truth`, every name in `RANKED`, `forecast_only`, the two intervals
    (`low`/`high`, `low_fo`/`high_fo`) and `auto`, the rows the gate auto-corrected.
    """
    truth = joined["truth"]
    cell = imp.score_cell(truth, {name: joined[name] for name in RANKED})
    ranked = {name: s.common_mae for name, s in cell.methods.items() if s.common_mae is not None}
    auto = (joined["auto"] > 0.5) & np.isfinite(truth)
    budgets = [
        m for m in (_mean_abs(joined[n][auto], truth[auto]) for n in BASELINES) if m is not None
    ]
    return {
        "rows": cell.rows,
        "common_rows": cell.common_rows,
        "best_on_common_rows": min(ranked, key=lambda name: ranked[name]) if ranked else None,
        "methods": {name: asdict(score) for name, score in cell.methods.items()},
        "forecast_only": asdict(imp.score_cell(truth, {"f": joined["forecast_only"]}).methods["f"]),
        "coverage": {
            "two_sided": imp.interval_coverage(truth, joined["low"], joined["high"]),
            "forecast_only": imp.interval_coverage(truth, joined["low_fo"], joined["high_fo"]),
        },
        "gate": {
            "auto_corrected": int(auto.sum()),
            "auto_rate": float(auto.sum()) / cell.rows if cell.rows else 0.0,
            "auto_mae": _mean_abs(joined["skyguard"][auto], truth[auto]),
            "best_baseline_mae": min(budgets) if budgets else None,
        },
    }


def summarise(table: dict[str, Any]) -> dict[str, Any]:
    """Per variable, a mean over ranked cells -- never an error pooled over rows."""
    summary: dict[str, Any] = {}
    for variable, faults in table.items():
        ranked = [c for bands in faults.values() for c in bands.values() if c["common_rows"] > 0]
        summary[variable] = {
            "cells_ranked": len(ranked),
            "mean_common_mae": {
                name: float(np.mean([c["methods"][name]["common_mae"] for c in ranked]))
                if ranked
                else None
                for name in RANKED
            },
            "cells_won": {
                name: sum(c["best_on_common_rows"] == name for c in ranked) for name in RANKED
            },
        }
    return summary


def companions_healthy(cells: dict[str, BoolArray], variable: str) -> BoolArray:
    """Oracle companion health: healthy exactly where no label covers a companion."""
    covered = np.zeros(cells[variable].size, dtype=np.bool_)
    for name in MEASURED_VARIABLES:
        if name != variable:
            covered |= cells[name]
    return ~covered


def cell_rows(labels: pl.DataFrame, times: pl.Series) -> dict[CellKey, BoolArray]:
    """Each label's window, keyed by the cell it belongs to; unions where labels share one."""
    keys: dict[CellKey, BoolArray] = {}
    for row in labels.iter_rows(named=True):
        window = ((times >= row["t_start"]) & (times <= row["t_end"])).to_numpy()
        for variable in MEASURED_VARIABLES if row["variable"] is None else (row["variable"],):
            key = (variable, row["fault_type"], row["severity_band"])
            keys[key] = keys.get(key, np.zeros(times.len(), dtype=np.bool_)) | window
    return keys

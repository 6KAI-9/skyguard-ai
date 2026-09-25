"""The sections of docs/BENCHMARKS.md, one renderer per results kind (P9, §14.6).

Every renderer takes one loaded results file and returns Markdown. Numbers are
copied out of the file and formatted; none is computed here beyond formatting,
and none is typed. A key the renderer expects and does not find raises
`KeyError` rather than printing a blank cell: a quietly absent number is the
failure §14.6 exists to prevent. A key that is present and `None` is a
measurement that does not exist (a rung that never flagged has no delay) and
renders as `—`.

No section has a single headline number (§14.2): every table is stratified or
side by side.
"""

from __future__ import annotations

from typing import Any

DASH = "—"

VARIANTS = ("fixed", "learned")


def number(value: float | None, digits: int = 3) -> str:
    """A result as printed: `—` for a measurement that does not exist, never `0`."""
    if value is None:
        return DASH
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return str(value)
    return f"{value:.{digits}f}"


def p_value(value: float | None) -> str:
    if value is None:
        return DASH
    return "< 0.001" if value < 0.001 else f"{value:.3f}"


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = [
        _line(header),
        "|" + "|".join("---" for _ in header) + "|",
        *(_line(row) for row in rows),
    ]
    return "\n".join(lines)


def _line(cells: list[str]) -> str:
    """One table row. A `|` inside a cell (Channel D's `|delta e|`) is escaped, not a column."""
    return "| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |"


METRIC_HEADER = [
    "Configuration",
    "Precision",
    "Recall",
    "F1",
    "Average precision",
    "False alarms / station-day",
    "Event detection",
    "Median delay (samples)",
    "Extreme preservation",
]


def _metric_cells(row: dict[str, Any]) -> list[str]:
    pointwise, event = row["pointwise"], row["event"]
    return [
        number(pointwise["precision"]),
        number(pointwise["recall"]),
        number(pointwise["f1"]),
        number(row["average_precision"]),
        number(row["false_alarm_rate_per_station_day"]),
        number(event["detection_rate"]),
        number(event["median_detection_delay_samples"], 1),
        number(row["extreme_preservation"]["preservation_rate"]),
    ]


def metric_row(name: str, row: dict[str, Any]) -> str:
    """One §14.3 row: pointwise, ranking, false alarms, events and extremes side by side."""
    return _line([name, *_metric_cells(row)])


def _metric_table(rows: list[tuple[str, dict[str, Any]]]) -> str:
    return _table(METRIC_HEADER, [[name, *_metric_cells(row)] for name, row in rows])


def _suites(result: dict[str, Any]) -> str:
    return (
        f"Thresholds chosen on `{result['selection_suite']}`, "
        f"scored on `{result['scoring_suite']}`."
    )


def ladder_section(result: dict[str, Any]) -> str:
    rows = [(row["label"], row) for row in result["results"].values()]
    return "\n\n".join(
        [
            "## §14.3 — The baseline ladder",
            _suites(result) + " Every rung is scored on the complete hourly grid, the same "
            "rows the channel table below is scored on (STATE open item 10).",
            _metric_table(rows),
        ]
    )


def channels_section(result: dict[str, Any]) -> str:
    rows = [(row["label"], row) for row in result["results"].values()]
    return "\n\n".join(
        ["## §10.5 — Each evidence channel alone", _suites(result), _metric_table(rows)]
    )


def ablation_section(result: dict[str, Any]) -> str:
    parts = [
        "## §14.3 — Ablation: the fused detector with each channel removed",
        _suites(result),
    ]
    for variant in VARIANTS:
        rows = list(result["results"][variant].items())
        parts += [f"### {variant.capitalize()} fusion", _metric_table(rows)]
    verdicts = result["verdicts"]
    parts += [
        "### Verdicts",
        _table(
            ["Channel", "Removed as", "Redundant"],
            [
                [channel, f"`{v['configuration']}`", number(v["redundant"])]
                for channel, v in verdicts.items()
            ],
        ),
        "Rule: " + next(iter(verdicts.values()))["rule"] + ".",
        "![Event detection with each channel removed, learned fusion]"
        "(figures/ablation_event_detection.svg)",
    ]
    return "\n\n".join(parts)


def guard_section(result: dict[str, Any]) -> str:
    rows = [
        (f"{variant}, {gate}", result["results"][variant][gate])
        for variant in VARIANTS
        for gate in ("ungated", "guarded")
    ]
    return "\n\n".join(["## §11.2 — The extreme-event guard", _suites(result), _metric_table(rows)])


def calibration_section(result: dict[str, Any]) -> str:
    rows = []
    for variant in VARIANTS:
        for fit in ("uncalibrated", "crossfit"):
            c = result["results"][variant][fit]["calibration"]
            rows.append(
                [
                    variant,
                    fit,
                    number(c["base_rate"]),
                    number(c["brier"]),
                    number(c["expected_calibration_error"]),
                ]
            )
    return "\n\n".join(
        [
            "## §11.1 — Calibration",
            _table(["Fusion", "Calibration", "Base rate", "Brier", "ECE"], rows),
        ]
    )


def holdout_section(result: dict[str, Any]) -> str:
    rows = [
        (f"{variant}, pooled over held-out stations", result["results"][variant]["pooled_shipping"])
        for variant in VARIANTS
    ]
    return "\n\n".join(
        [
            "## §14.1 — Station holdout",
            "Each station scored by a model whose supervised layer never saw its labels.",
            _metric_table(rows),
        ]
    )


def isd_section(result: dict[str, Any]) -> str:
    rows = []
    for variant in VARIANTS:
        for gate in ("ungated", "guarded"):
            p = result["results"][variant][gate]["pooled"]
            rows.append(
                [
                    variant,
                    gate,
                    number(p["rows"]),
                    number(p["positives"]),
                    number(p["flagged"]),
                    number(p["detection_rate"]),
                    number(p["base_rate"]),
                    number(p["enrichment"], 2),
                    p_value(p["p_value"]),
                ]
            )
    header = [
        "Fusion", "Gate", "Rows", "Labelled positives", "Flagged",
        "Detection rate", "Base rate", "Enrichment", "p-value",
    ]  # fmt: skip
    return "\n\n".join(
        [
            "## §14.4 — Real quality labels (ISD)",
            "Pooled over stations. Enrichment is the flagged rows' positive rate over the base rate.",
            _table(header, rows),
        ]
    )


def correction_section(result: dict[str, Any]) -> str:
    rows = []
    for variable, faults in result["results"]["table"].items():
        for fault, bands in faults.items():
            for band, cell in bands.items():
                gate = cell["gate"]
                rows.append(
                    [
                        variable,
                        fault,
                        band,
                        number(cell["rows"]),
                        number(gate["auto_rate"]),
                        number(gate["auto_mae"]),
                        number(gate["best_baseline_mae"]),
                    ]
                )
    header = [
        "Variable", "Fault", "Band", "Rows",
        "Auto-corrected", "SkyGuard MAE", "Best baseline MAE",
    ]  # fmt: skip
    return "\n\n".join(
        [
            "## §13.4 — Correction",
            "MAE in the variable's own unit. `—` where SkyGuard declined to auto-correct: "
            "the gate withholds a correction rather than guess.",
            _table(header, rows),
        ]
    )


def root_cause_section(result: dict[str, Any]) -> str:
    r = result["results"]
    suite = r["suites"]["test"]
    rows = [
        [
            name,
            number(suite[key]["macro_f1"]),
            number(suite[key]["unknown_rate"]),
            number(suite[key]["answered_accuracy"]),
        ]
        for name, key in (("Rule tree", "tree"), ("Stage 2", "stage2"))
    ]
    c = suite["comparison"]
    return "\n\n".join(
        [
            "## §12.1 — Root cause",
            _table(["Classifier", "Macro F1", "Unknown rate", "Answered accuracy"], rows),
            f"Stage 2 minus rule tree, macro F1: {number(c['difference'])}, one-sided lower "
            f"bound {number(c['lower'])} ({c['resamples']} resamples over {c['windows']} "
            f"windows). Ships: `{r['ships']}`.",
        ]
    )


def offsets_section(result: dict[str, Any]) -> str:
    cells = result["results"]["by_variable_and_band"]
    rows = [
        [
            variable,
            band,
            number(c["events"]),
            number(c["detection_rate"]),
            number(c["chance_rate"]),
            number(c["median_delay_hours"], 1),
        ]
        for variable in sorted(cells)
        for band, c in sorted(cells[variable].items())
    ]
    header = ["Variable", "Band", "Events", "Detection rate", "Chance rate", "Median delay (hours)"]
    return "\n\n".join(
        [
            "## Isolated calibration offsets",
            _table(header, rows),
            "Read each detection rate against the chance rate beside it: the chance rate is how "
            "often the same windows are flagged when no offset was injected. The event metric in "
            "the tables above credits offsets that FaultLab stacks in each series' tail "
            "(ADR-0083 §6); this table measures an offset that arrives alone, as it does live "
            "(ADR-0084). ADR-0085 records what the first run of this measure found and the "
            "decision it left open.",
            "![Isolated offsets: detection beside chance](figures/isolated_offsets.svg)",
        ]
    )

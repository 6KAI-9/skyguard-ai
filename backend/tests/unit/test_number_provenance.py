"""Acceptance tests for the ROADMAP §14.6 number-provenance check.

The rule being enforced: a *measured* number — an accuracy, an F1, a false-alarm
rate, a latency — may only appear in a generated file whose provenance traces to
`benchmarks/results/*.json`. A *configured* number we chose ourselves (a coverage
floor, a display-band edge) is fine anywhere, but must say so on its own line.

Design rationale — why the detector targets metric-*shaped* numbers rather than
every digit — is in docs/TEST_PLAN.md §9 and ADR-0007. The short version: a check
that fires on section references and version strings gets switched off, and a
switched-off check protects nothing.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from check_number_provenance import main, scan_text

GENERATED_HEADER = "<!-- GENERATED — DO NOT EDIT -->"


# ---------------------------------------------------------------------------
# What must be caught
# ---------------------------------------------------------------------------


def test_bare_percentage_in_a_hand_written_doc_is_a_violation() -> None:
    text = "SkyGuard detects sensor faults with 93.4% accuracy on the sealed test set."

    violations = scan_text(text, filename="docs/PITCH.md")

    assert len(violations) == 1
    assert violations[0].line_number == 1
    assert "93.4%" in violations[0].matched_text


def test_metric_keyword_with_a_decimal_is_a_violation_even_without_a_percent_sign() -> None:
    text = "Our fused model reaches an F1 of 0.91 against the baseline ladder."

    violations = scan_text(text, filename="docs/PITCH.md")

    assert len(violations) == 1
    assert "0.91" in violations[0].matched_text


def test_every_offending_line_is_reported_not_just_the_first() -> None:
    text = "\n".join(
        [
            "Recall is 0.88 on gross faults.",
            "This line is fine.",
            "False alarm rate: 0.4 per station-day.",
        ]
    )

    violations = scan_text(text, filename="docs/BENCHMARKS_DRAFT.md")

    assert [v.line_number for v in violations] == [1, 3]


def test_a_metric_hidden_inside_a_fenced_code_block_is_still_caught() -> None:
    """A fabricated number does not become sourced by wrapping it in backticks."""
    text = "\n".join(["```json", '{"f1_score": 0.97}', "```"])

    violations = scan_text(text, filename="docs/API.md")

    assert len(violations) == 1
    assert violations[0].line_number == 2


# ---------------------------------------------------------------------------
# What must NOT be caught — the false positives that would get this check disabled
# ---------------------------------------------------------------------------


def test_generated_file_is_skipped_wholesale() -> None:
    text = "\n".join([GENERATED_HEADER, "", "F1: 0.913 · FAR/station-day: 0.21 · EEPR: 96.2%"])

    assert scan_text(text, filename="docs/BENCHMARKS.md") == []


def test_generated_header_is_honoured_only_near_the_top_of_the_file() -> None:
    """Burying the marker at the bottom must not launder the whole document."""
    text = "\n".join(["Accuracy is 99.9%."] * 30 + [GENERATED_HEADER])

    violations = scan_text(text, filename="docs/SNEAKY.md")

    assert violations, "a trailing GENERATED marker must not whitelist the file"


def test_threshold_marker_permits_a_configured_number_on_that_line() -> None:
    text = "Coverage floor for the engine is 90%. <!-- threshold: ROADMAP §16.3 -->"

    assert scan_text(text, filename="docs/TEST_PLAN.md") == []


def test_threshold_marker_does_not_leak_to_neighbouring_lines() -> None:
    text = "\n".join(
        [
            "Coverage floor is 90%. <!-- threshold: ROADMAP §16.3 -->",
            "Measured engine coverage is 94.2%.",
        ]
    )

    violations = scan_text(text, filename="docs/TEST_PLAN.md")

    assert [v.line_number for v in violations] == [2]


@pytest.mark.parametrize(
    "line",
    [
        "See ROADMAP.md §16.3 for the testing matrix.",
        "Requires Python 3.12 and Node 20.",
        "Install ruff>=0.8 and mypy>=1.13.",
        "The API is served under /api/v1/observations.",
        "Day 18 is the hard feature freeze.",
        "Stations are spaced 100-400 km apart in the Indian AWS network.",
        "Deadline: 2026-09-20.",
        "Commit a851d12 is the last green build.",
        # Section references sitting next to a metric word. These are the false
        # positives that showed up on the very first run against the real docs.
        "Expected values are never copied from program output (§1.1).",
        "Coverage floors come from ROADMAP §16.3 and may only be raised.",
        "### 7.1 False-alarm regression — `regression/test_false_alarm_rate.py`",
        "### 7.2 EEPR regression — `regression/test_eepr.py`",
        "## 14.5 Performance benchmarks — latency and throughput, precisely defined",
    ],
)
def test_ordinary_prose_numbers_are_not_flagged(line: str) -> None:
    """A check that cries wolf gets switched off, which defeats its entire purpose."""
    assert scan_text(line, filename="docs/STATE.md") == []


def test_percentage_inside_a_url_or_encoded_string_is_not_flagged() -> None:
    text = "Fetch https://example.org/a%20b?q=50%25 for the raw archive."

    assert scan_text(text, filename="docs/DATASET_CARD.md") == []


# ---------------------------------------------------------------------------
# Violation reporting shape — the checker has to be usable from CI output alone
# ---------------------------------------------------------------------------


def test_violation_carries_enough_context_to_locate_and_fix_it() -> None:
    text = "\n".join(["intro", "Precision reached 0.95 on the val split."])

    (violation,) = scan_text(text, filename="docs/NOTES.md")

    assert violation.filename == "docs/NOTES.md"
    assert violation.line_number == 2
    assert "Precision reached 0.95" in violation.line
    assert violation.matched_text


def test_reporting_survives_a_console_that_cannot_encode_the_offending_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: the checker crashed instead of reporting on a Windows console.

    The docs are full of box-drawing characters and typographic dashes. When
    stdout was a legacy code page, printing a violation raised UnicodeEncodeError
    and the build failed with a traceback instead of the list of offending lines
    — the one thing the developer actually needed to see.
    """
    doc = tmp_path / "REPORT.md"
    doc.write_text("│ Accuracy is 93.4% │ ─ see chart\n", encoding="utf-8")

    legacy_console = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", legacy_console)

    exit_code = main([str(doc)])

    assert exit_code == 1

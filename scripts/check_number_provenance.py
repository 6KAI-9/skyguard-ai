"""Enforce the ROADMAP §14.6 number-provenance rule.

The failure mode this exists to prevent is the most damaging one in hackathon
judging: a placeholder metric surviving into the presentation. The rule is that
every *measured* number originates in `benchmarks/results/<timestamp>.json` and
reaches a document only through a generated file. This script makes that
structural instead of something we have to remember.

Two classes of number, and only one of them is dangerous:

* A **threshold** is an input we chose — a coverage floor, a display-band edge.
  It is fine in a hand-written document, but it must announce itself with an
  inline ``<!-- threshold: reason -->`` marker on its own line.
* A **metric** is an output we measured. It can be silently wrong in a way that
  misleads a judge, so it may appear only in a file carrying the generated
  header near the top.

Design note (ADR-0007): this operates on an explicit-allow basis. A check that
fires on section references and version strings gets switched off within a day,
which would defeat the entire purpose, so the detector deliberately targets
metric-shaped numbers rather than every digit.

Usage::

    python scripts/check_number_provenance.py            # scan docs/ and README.md
    python scripts/check_number_provenance.py path.md    # scan specific files

Exit code 0 if clean, 1 if any violation was found.
"""

from __future__ import annotations

import contextlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

#: A file is treated as generated only if this marker appears near the top.
#: Checking the whole file would let a trailing marker launder a hand-written
#: document.
GENERATED_MARKER = "GENERATED"
GENERATED_HEADER_SCAN_LINES = 5

#: Inline marker exempting a single line. Deliberately scoped to its own line so
#: it shows up in a diff next to the number it excuses.
THRESHOLD_MARKER = re.compile(r"<!--\s*threshold:", re.IGNORECASE)

#: Source-of-truth documents, exempt with a stated reason each. Keep this list
#: short — every entry is a hole in the check.
EXEMPT_FILENAMES: dict[str, str] = {
    # The build contract itself. It predates the rule, it is the specification
    # that *defines* the rule, and its numbers are targets and worked examples.
    "ROADMAP.md": "the build contract; defines this rule",
    # Verbatim official SIH26073 text. Editing it to add markers would destroy
    # the thing that makes it authoritative (§0.4).
    "PROBLEM_STATEMENT.md": "verbatim official PS text; must not be altered",
    # Append-only ADR log. Retro-fitting markers into past entries is forbidden
    # by the file's own governance, and its numbers are quoted external facts
    # (judge weights) or configured choices, reviewed one ADR at a time.
    "DECISIONS.md": "append-only; past entries must never be edited",
}

#: Words whose presence makes a nearby decimal a claim about performance.
_METRIC_WORDS = [
    r"f1",
    r"f-?score",
    r"precision",
    r"recall",
    r"accuracy",
    r"pr-?auc",
    r"roc-?auc",
    r"\bauc\b",
    r"\bmae\b",
    r"\brmse\b",
    r"\beepr\b",
    r"\bfar\b",
    r"false[- ]alarm",
    r"detection[- ]rate",
    r"detection[- ]delay",
    r"latency",
    r"throughput",
    r"\bp50\b",
    r"\bp95\b",
    r"\bp99\b",
    r"coverage",
    r"calibration[- ]error",
]
METRIC_KEYWORD = re.compile("|".join(_METRIC_WORDS), re.IGNORECASE)

#: A percentage is a metric claim on its own — nothing else is written that way.
PERCENTAGE = re.compile(r"\d+(?:\.\d+)?\s*%")

#: A bare decimal only counts when a metric word shares the line, otherwise it
#: matches every version string and section reference in the repository.
DECIMAL = re.compile(r"\d+\.\d+")

#: Stripped before scanning: percent-encoding inside a URL is not a metric.
URL = re.compile(r"(?:https?://|www\.)\S+")

#: Stripped before scanning: a cross-reference to a numbered section is not a
#: measurement. Covers "§14.6", "section 14.6", and "ROADMAP.md §16.3".
SECTION_REFERENCE = re.compile(r"(?:§|\bsections?\s+)\s*\d+(?:\.\d+)*", re.IGNORECASE)

#: Stripped before scanning: a numbered Markdown heading. "### 7.2 EEPR
#: regression" is a heading *about* a metric, not a claim about one — and
#: headings are exactly where a metric word and a section number collide.
HEADING_NUMBER = re.compile(r"^\s{0,3}#{1,6}\s+\d+(?:\.\d+)*")


@dataclass(frozen=True)
class Violation:
    """One line carrying an unsourced metric-shaped number."""

    filename: str
    line_number: int
    line: str
    matched_text: str

    def render(self) -> str:
        """Format for CI output, in the file:line convention editors linkify."""
        return (
            f"{self.filename}:{self.line_number}: "
            f"unsourced number {self.matched_text} — {self.line.strip()}"
        )


def _is_generated(lines: list[str]) -> bool:
    """True if the generated header appears near the top of the document."""
    return any(GENERATED_MARKER in line for line in lines[:GENERATED_HEADER_SCAN_LINES])


def _inside_any(match: re.Match[str], pattern: re.Pattern[str], text: str) -> bool:
    """True if ``match`` falls inside a span already matched by ``pattern``."""
    return any(
        other.start() <= match.start() and match.end() <= other.end()
        for other in pattern.finditer(text)
    )


def _find_metric_numbers(line: str) -> list[str]:
    """Return metric-shaped numbers on ``line``, ignoring URLs.

    Percentages count on their own. A bare decimal counts only when a metric
    word shares the line, which is what keeps version strings and section
    references out of the results.
    """
    cleaned = HEADING_NUMBER.sub(" ", line)
    cleaned = URL.sub(" ", cleaned)
    cleaned = SECTION_REFERENCE.sub(" ", cleaned)

    matches = [m.group(0) for m in PERCENTAGE.finditer(cleaned)]
    if METRIC_KEYWORD.search(cleaned):
        matches.extend(
            m.group(0) for m in DECIMAL.finditer(cleaned) if not _inside_any(m, PERCENTAGE, cleaned)
        )
    return matches


def scan_text(text: str, filename: str) -> list[Violation]:
    """Return every unsourced metric-shaped number in ``text``.

    ``filename`` is used both for reporting and to apply the source-of-truth
    exemptions, so pass the path the reader would recognise.
    """
    if Path(filename).name in EXEMPT_FILENAMES:
        return []

    lines = text.splitlines()
    if _is_generated(lines):
        return []

    violations: list[Violation] = []
    for index, line in enumerate(lines, start=1):
        if THRESHOLD_MARKER.search(line):
            continue
        matches = _find_metric_numbers(line)
        if matches:
            violations.append(
                Violation(
                    filename=filename,
                    line_number=index,
                    line=line,
                    matched_text=", ".join(dict.fromkeys(matches)),
                )
            )
    return violations


def scan_file(path: Path) -> list[Violation]:
    """Scan one Markdown file. Unreadable files are a hard error, never skipped."""
    return scan_text(path.read_text(encoding="utf-8"), filename=path.as_posix())


def default_targets(root: Path) -> list[Path]:
    """Documents the rule applies to: everything in docs/, plus README.md."""
    targets = sorted(p for p in (root / "docs").rglob("*.md") if p.is_file())
    readme = root / "README.md"
    if readme.is_file():
        targets.append(readme)
    return targets


def _tolerate_a_legacy_console() -> None:
    """Stop a legacy code page from turning a report into a traceback.

    The documents this scans are full of box-drawing characters and typographic
    dashes, and a Windows console defaults to cp1252. Without this, printing a
    violation raises `UnicodeEncodeError` and the developer sees a stack trace
    instead of the list of offending lines — the check fails in the one moment
    it is supposed to be useful.
    """
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is None:
        return
    # A stream that refuses reconfiguration is not worth failing the build over;
    # the report is still readable, just lossy on exotic characters.
    with contextlib.suppress(ValueError, OSError):
        reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    """Entry point. Returns 0 when clean, 1 when any violation was found."""
    _tolerate_a_legacy_console()
    args = list(sys.argv[1:] if argv is None else argv)
    root = Path(__file__).resolve().parent.parent
    targets = [Path(a) for a in args] if args else default_targets(root)

    violations = [v for target in targets for v in scan_file(target)]

    if not violations:
        print(f"number-provenance: {len(targets)} file(s) clean")
        return 0

    print("number-provenance: unsourced numbers found.\n")
    for violation in violations:
        print(violation.render())
    print(
        "\nEvery measured number must come from benchmarks/results/*.json via a generated file."
        "\nIf this is a threshold you chose, mark the line: <!-- threshold: why -->"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

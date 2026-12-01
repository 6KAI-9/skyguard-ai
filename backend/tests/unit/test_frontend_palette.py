"""ADR-0093: the console's tokens carry the locked Command Centre design's palette.

The values are copied from the decision record, which copies them from
`docs/design/command-centre-final.html` - the design's source, not this
implementation's output. Token names are unchanged, so every page that reads
`--sg-*` picks up the palette without an edit.
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TOKENS = REPO / "frontend" / "src" / "styles" / "tokens.css"

PALETTE = {
    "--sg-canvas": "#0f0f11",
    "--sg-rule": "#1e1e22",
    "--sg-surface": "#1b1b1e",
    "--sg-control": "#2a2a2e",
    "--sg-text": "#f2f2f2",
    "--sg-muted": "#8b8b90",
    "--sg-soft": "#b5b5ba",
    "--sg-accent": "#5db8f2",
    "--sg-selection": "#8b6cf6",
    "--sg-state-normal": "#43d18b",
    "--sg-state-critical": "#e5195e",
}


def test_tokens_carry_the_final_palette() -> None:
    tokens = TOKENS.read_text(encoding="utf-8").lower()
    for name, value in PALETTE.items():
        assert f"{name}: {value};" in tokens, name


def test_watch_and_suspicious_are_distinct_from_every_other_hue() -> None:
    """The mock shows no watch or suspicious station; ADR-0094 picks their hues.

    Whatever they are, neither may equal a hue the design already gives a
    meaning to, or a watch station would read as selected, accented or healthy.
    """
    tokens = TOKENS.read_text(encoding="utf-8").lower()
    taken = set(PALETTE.values())
    for name in ("--sg-state-watch", "--sg-state-suspicious"):
        line = next(line for line in tokens.splitlines() if line.strip().startswith(f"{name}:"))
        value = line.split(":", 1)[1].strip().rstrip(";")
        assert value not in taken, name
        taken.add(value)

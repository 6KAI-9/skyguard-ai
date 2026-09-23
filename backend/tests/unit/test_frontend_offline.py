"""Section 3: nothing in the demo path resolves over the network.

A Google Fonts reference is invisible in development and blank on venue wifi -
the same defect class as a map tile CDN, which ROADMAP section 15.3 names as a
demo killer. This asserts it at the source level, before a build.

`next/font/google` is listed beside the hosts because it never spells a host
out: it downloads the font at build time from a module specifier, so a
host-only scan passes straight over the scaffold's own Geist import (ADR-0071).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "frontend" / "src"
TOKENS = SRC / "styles" / "tokens.css"
SOURCE_SUFFIXES = {".ts", ".tsx", ".css", ".js", ".jsx"}

FORBIDDEN_REFERENCES = (
    "next/font/google",
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "cdn.jsdelivr.net",
    "unpkg.com",
    "cdnjs.cloudflare.com",
    "tile.openstreetmap.org",
    "api.mapbox.com",
)

# A hex colour, or a functional colour notation. Deliberately broad: a false
# positive costs one token, a false negative is a colour outside the ramp.
COLOUR_LITERAL = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab)\(", re.IGNORECASE)


def _sources() -> list[Path]:
    return [p for p in SRC.rglob("*") if p.suffix in SOURCE_SUFFIXES]


@pytest.mark.parametrize("reference", FORBIDDEN_REFERENCES)
def test_no_source_file_references_the_network(reference: str) -> None:
    offenders = [
        path.relative_to(REPO).as_posix()
        for path in _sources()
        if reference in path.read_text(encoding="utf-8", errors="ignore")
    ]
    assert not offenders, (
        f"{reference} referenced in {offenders}; section 3 forbids network at demo time"
    )


def test_state_colours_are_declared_in_tokens() -> None:
    tokens = TOKENS.read_text(encoding="utf-8")
    for name in (
        "--sg-state-normal",
        "--sg-state-watch",
        "--sg-state-suspicious",
        "--sg-state-critical",
        "--sg-state-unknown",
    ):
        assert name in tokens, f"{name} is not declared in tokens.css"


def test_colour_literals_appear_only_in_tokens() -> None:
    """'Colour means state' is enforceable only if no other file can mint a
    colour (section 15.4). Everything else references a --sg-* property."""
    offenders = {
        path.relative_to(REPO).as_posix(): sorted(set(COLOUR_LITERAL.findall(text)))
        for path in _sources()
        if path != TOKENS
        and COLOUR_LITERAL.search(text := path.read_text(encoding="utf-8", errors="ignore"))
    }
    assert not offenders, f"colour literals outside tokens.css: {offenders}"

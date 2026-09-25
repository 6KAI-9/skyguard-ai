"""Hand-written SVG bar charts for docs/BENCHMARKS.md (P9, ROADMAP §14.6).

No plotting dependency: a horizontal bar chart is a few rectangles, and adding a
library for it would need a recorded justification that does not exist
(CLAUDE.md). Colours come from a `<style>` block built on `currentColor`, so a
figure inherits the text colour of whatever page renders it and reads in light
and dark alike.

Both functions refuse a value outside `[0, maximum]` rather than clipping it: a
bar drawn past its axis, or quietly shortened to fit, would show a number that
is not the one in the results file. `None` is a measurement that does not exist
(a rung that never flagged has no delay) and is drawn as an empty bar labelled
`—`, never as a zero-length bar labelled `0`.
"""

from __future__ import annotations

from html import escape

_WIDTH = 640
_LABEL_WIDTH = 200
_BAR_AREA = 340
_BAR = 14
_GAP = 8
_TOP = 40
_BOTTOM = 12

_STYLE = (
    "<style>"
    "text{fill:currentColor;font:12px system-ui,sans-serif}"
    ".title{font-weight:600;font-size:13px}"
    ".bar{fill:currentColor;fill-opacity:.75}"
    ".bar.second{fill-opacity:.3}"
    ".axis{stroke:currentColor;stroke-opacity:.4}"
    "</style>"
)


def _check(label: str, value: float | None, maximum: float) -> None:
    if value is not None and not 0.0 <= value <= maximum:
        raise ValueError(f"{label!r} = {value} is outside [0, {maximum}]")


def _shown(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


def _bar(css: str, y: float, value: float | None, maximum: float) -> str:
    width = 0.0 if value is None else _BAR_AREA * value / maximum
    return (
        f'<rect class="{css}" x="{_LABEL_WIDTH}" y="{y:.1f}" '
        f'width="{width:.1f}" height="{_BAR}"/>'
        f'<text x="{_LABEL_WIDTH + width + 4:.1f}" y="{y + 11:.1f}">{_shown(value)}</text>'
    )


def _frame(title: str, body_height: int, body: list[str], legend: str = "") -> str:
    height = _TOP + body_height + _BOTTOM
    axis = (
        f'<line class="axis" x1="{_LABEL_WIDTH}" y1="{_TOP - 4}" '
        f'x2="{_LABEL_WIDTH}" y2="{height - _BOTTOM}"/>'
    )
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_WIDTH} {height}" '
            f'role="img" aria-label="{escape(title)}">',
            _STYLE,
            f'<text class="title" x="0" y="16">{escape(title)}</text>{legend}',
            axis,
            *body,
            "</svg>",
            "",
        ]
    )


def bar_chart(title: str, bars: list[tuple[str, float | None]], *, maximum: float = 1.0) -> str:
    """One horizontal bar per `(label, value)`, value printed beside it."""
    row = _BAR + _GAP
    body: list[str] = []
    for index, (label, value) in enumerate(bars):
        _check(label, value, maximum)
        y = _TOP + index * row
        body.append(f'<text x="0" y="{y + 11:.1f}">{escape(label)}</text>')
        body.append(_bar("bar", y, value, maximum))
    return _frame(title, len(bars) * row, body)


def paired_bar_chart(
    title: str,
    groups: list[tuple[str, float | None, float | None]],
    labels: tuple[str, str],
    *,
    maximum: float = 1.0,
) -> str:
    """Two bars per group — a measurement and the rate it must be read against."""
    row = 2 * _BAR + _GAP
    body: list[str] = []
    for index, (label, first, second) in enumerate(groups):
        _check(f"{label} {labels[0]}", first, maximum)
        _check(f"{label} {labels[1]}", second, maximum)
        y = _TOP + index * row
        body.append(f'<text x="0" y="{y + 18:.1f}">{escape(label)}</text>')
        body.append(_bar("bar first", y, first, maximum))
        body.append(_bar("bar second", y + _BAR, second, maximum))
    legend = (
        f'<text x="{_LABEL_WIDTH}" y="29">darker: {escape(labels[0])}; '
        f"lighter: {escape(labels[1])}</text>"
    )
    return _frame(title, len(groups) * row, body, legend)

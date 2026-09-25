"""PROP-03 -- the fused score lies in `[0, 1]` and channel contributions sum to one.

ROADMAP §16.2. Both halves are what make the fusion usable at all: §11.2's guard is
`F · (1 - λ·G)` and only ever *reduces* a bounded score, and §11.3's explanation is
exact only if the contributions are a true decomposition of `F`. The property is
asserted over any subset of the five channels -- every §14.3 ablation row runs on
one -- and over scores that may be silent (`None`) on any row.
"""

from __future__ import annotations

import polars as pl
from hypothesis import given, settings
from hypothesis import strategies as st

from app.engine.fusion import FIXED_CHANNELS, contributions, fixed_weight_fusion
from app.schemas.common import EvidenceChannel

#: The fixed variant's domain: §11.1's five (ADR-0088 §3 keeps Channel F out of it).
CHANNELS = FIXED_CHANNELS
ROWS = 6

score = st.one_of(st.none(), st.floats(min_value=0.0, max_value=1.0, allow_nan=False))
column = st.lists(score, min_size=ROWS, max_size=ROWS)
subset = st.lists(st.sampled_from(CHANNELS), min_size=1, max_size=len(CHANNELS), unique=True)


@settings(max_examples=200, deadline=None)
@given(columns=st.tuples(*[column] * len(CHANNELS)), channels=subset)
def test_the_fused_score_is_bounded_and_decomposes_exactly(
    columns: tuple[list[float | None], ...], channels: list[EvidenceChannel]
) -> None:
    scores = {
        channel: pl.Series(channel.value, values, dtype=pl.Float64)
        for channel, values in zip(CHANNELS, columns, strict=True)
    }

    fused = fixed_weight_fusion(scores, channels=channels)
    shares = contributions(scores, channels=channels)

    assert set(shares) == set(channels)
    for row in range(ROWS):
        value = fused[row]
        if value is None:
            # Silent only when every included channel was silent.
            assert all(scores[channel][row] is None for channel in channels)
            continue
        assert 0.0 <= value <= 1.0

        row_shares = [shares[channel][row] for channel in channels]
        if value > 0.0:
            assert all(share is not None and share >= 0.0 for share in row_shares)
            assert abs(sum(share for share in row_shares if share is not None) - 1.0) < 1e-9
        else:
            assert all(share is None for share in row_shares)

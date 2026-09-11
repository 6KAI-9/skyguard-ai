"""PROP -- the guard only ever reduces a score, and its gate stays bounded.

ROADMAP §11.2 defines the guard as `F* = F * (1 - lambda*G)`, and the rest of the
engine treats "the guard never raises a score" as a fact it may rely on:
`channels/base.py` makes every channel score bounded by construction partly to keep
this multiplicand bounded, and §11.1's display bands would be meaningless if a
post-fusion stage could push a score up past one.

That is a property of every input, not of the handful this codebase happens to
score, so it is asserted here over arbitrary ones -- including silent rows, silent
gates, and the degenerate strengths at both ends of `lambda`.
"""

from __future__ import annotations

import polars as pl
from hypothesis import given, settings
from hypothesis import strategies as st

from app.engine.guard import combine_terms, damp

ROWS = 8

bounded = st.floats(min_value=0.0, max_value=1.0, allow_nan=False)
maybe_bounded = st.one_of(st.none(), bounded)
column = st.lists(maybe_bounded, min_size=ROWS, max_size=ROWS)


def _series(values: list[float | None]) -> pl.Series:
    return pl.Series(values, dtype=pl.Float64)


@settings(max_examples=200, deadline=None)
@given(fused=column, gate=column, lam=bounded)
def test_the_guard_never_raises_a_score(
    fused: list[float | None], gate: list[float | None], lam: float
) -> None:
    damped = damp(_series(fused), _series(gate), lam=lam)

    for row in range(ROWS):
        before = fused[row]
        after = damped[row]
        if before is None:
            assert after is None
            continue
        assert after is not None
        assert 0.0 <= after <= before <= 1.0


@settings(max_examples=200, deadline=None)
@given(coherence=column, persistence=column, rate=column, corroboration=column)
def test_the_gate_is_bounded_and_decisive_on_coherence(
    coherence: list[float | None],
    persistence: list[float | None],
    rate: list[float | None],
    corroboration: list[float | None],
) -> None:
    gate = combine_terms(
        coherence=_series(coherence),
        persistence=_series(persistence),
        rate=_series(rate),
        corroboration=_series(corroboration),
    )

    for row in range(ROWS):
        value = gate[row]
        contributors = (persistence[row], rate[row], corroboration[row])
        if coherence[row] is None or all(term is None for term in contributors):
            assert value is None
            continue
        assert value is not None
        assert 0.0 <= value <= 1.0
        # The decisive term: no coherence, no protection, whatever the rest say.
        if coherence[row] == 0.0:
            assert value == 0.0
        # And the gate can never exceed the coherence that scales it.
        assert value <= coherence[row] + 1e-12

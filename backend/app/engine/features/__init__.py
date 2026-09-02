"""The Polars feature library (ROADMAP §10.3).

Split across modules by responsibility rather than kept as one `features.py`,
because §10.3 asks for six unrelated families of feature and CLAUDE.md caps a
module at 400 lines. `derive` re-expresses `physics.py` as Polars expressions;
the remaining modules build on the frame it returns.
"""

from __future__ import annotations

from app.engine.features.derive import DERIVED_COLUMNS, MEASURED_COLUMNS, add_derived

__all__ = ["DERIVED_COLUMNS", "MEASURED_COLUMNS", "add_derived"]

"""The six evidence channels (ROADMAP §10.4, §10.5, §10.6).

Each channel looks at the same observations through a different lens and emits
one bounded score per observation:

* **A -- statistical** (`s_A`): robust modified z-score, IQR fence, and the
  station's own climatological percentile position;
* **B -- isolation** (`s_B`): Isolation Forest on the clean-training feature
  matrix, ranked against its own training-score distribution;
* **C -- temporal** (`s_C`): a per-station, per-variable LightGBM regressor's
  residual, normalised by the station's robust residual scale. Also the primary
  corrector (§13);
* **D -- coherence** (`s_D`): thermodynamic consistency between T, P and RH --
  the differentiator, and the one §17.2 says gets the most care;
* **E -- persistence** (`s_E`): run-lengths, variance collapse, missing runs and
  CUSUM. It emits raw persistence evidence and deliberately does **not** decide
  what it means: persistence raises suspicion for drift and lowers it for
  genuine extremes, and §11.2's guard resolves that tension, not this channel;
* **F -- reanalysis** (`s_F`): station pressure against ERA5 at its coordinates,
  de-biased per hour of day, over a trailing day -- the only channel that sees an
  isolated pressure offset (§10.6, ADR-0088). Fused by the learned variant only.

`base` holds the contract they share -- the bounded output, the fitted-then-
applied protocol, and the two normalisers that turn unbounded evidence into a
score the linear fusion can consume.
"""

from __future__ import annotations

from app.engine.channels.base import (
    Channel,
    ChannelOutput,
    combine_max,
    rank_against,
    saturate,
)
from app.engine.channels.coherence import CoherenceChannel
from app.engine.channels.isolation import IsolationChannel
from app.engine.channels.persistence import PersistenceChannel
from app.engine.channels.reanalysis import ReanalysisChannel
from app.engine.channels.statistical import StatisticalChannel
from app.engine.channels.temporal import TemporalChannel

__all__ = [
    "Channel",
    "ChannelOutput",
    "CoherenceChannel",
    "IsolationChannel",
    "PersistenceChannel",
    "ReanalysisChannel",
    "StatisticalChannel",
    "TemporalChannel",
    "combine_max",
    "rank_against",
    "saturate",
]

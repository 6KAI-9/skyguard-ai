"""§11.3's third layer -- the paragraph, generated from evidence and nothing else.

ROADMAP §11.3 shows the target and attaches the rule that shapes this whole module:
"That paragraph is what wins the judging round. **Generate it from the evidence,
never hardcode it.**"

Layer one, the exact decomposition `w_i·s_i / Σ w_j·s_j`, already ships in
`fusion.contributions`. This is layer three. Layer two, TreeSHAP over Channel C's
LightGBM, is deliberately **not** here (ADR-0036).

**This module is mostly refusals, and that is the point.** A fluent paragraph is the
easiest place in the system to assert something the evidence does not support, and
the hardest place for a reader to catch it. So:

* **It never names a fault type it was not handed.** §12.1's root-cause tree is P6.
  Contributions say which *evidence* fired, never what *broke* -- a high coherence
  share is equally consistent with a temperature spike, a humidity sensor failure,
  and a genuine micro-front. When no root cause is supplied the paragraph says so.
* **Every clause cites a number that is present.** A missing term drops its clause
  and the key is recorded in `Narrative.omitted`, so the hole is visible instead of
  being papered over with a default described in prose.
* **"Physically impossible" is reserved for an actual physical impossibility** --
  a genuine `Td <= T` violation in the coherence channel's `supersaturation`
  evidence. Weaker signals get weaker words. The strongest claim rests on the
  strictest evidence, or the paragraph is rhetoric.
* **The raw fused score is never called a probability** (ADR-0034 decision 7), and
  §20.1's refusal list is enforced here because this is the only place the system
  writes sentences.

Deterministic by construction: no model, no clock, no randomness. The same bundle
produces the same string byte-for-byte, because §18 transcribes it into a deck and a
sentence that drifts between runs is a sentence nobody can check.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from app.engine.calibration import band_of
from app.schemas.common import EvidenceChannel

__all__ = ["Narrative", "NarrativeEvidence", "narrate"]

#: Units for the measured variables, so a quoted number carries its dimension.
_UNITS: Mapping[str, str] = {
    "temperature": "°C",
    "pressure": "hPa",
    "humidity": "%",
    "dew_point": "°C",
}

#: Below this, a guard term is reporting an absence rather than a weak presence --
#: no corroboration at all, rather than a little.
#: <!-- threshold: a wording boundary for prose, not a measurement -->
_ABSENT = 0.25

#: At or above this share, a channel is described as leading the evidence rather
#: than as one contributor among several.
#: <!-- threshold: a wording boundary for prose, not a measurement -->
_LEADING = 0.35


@dataclass(frozen=True)
class NarrativeEvidence:
    """Everything one paragraph is allowed to draw on, for a single observation.

    `contributions` is §11.3's exact decomposition, already computed -- `narrate`
    does not choose between the fixed and learned variants, because that decision
    belongs to whatever is scoring and would be invisible if buried in a text
    formatter (ADR-0036 decision 6).

    `root_cause` and `faulty_variable` are optional because §12.1's classifier is
    P6. Absent, they are reported as absent.
    """

    station_id: str
    observed: Mapping[str, float | None]
    contributions: Mapping[EvidenceChannel, float | None]
    channel_evidence: Mapping[str, float | None] = field(default_factory=dict)
    guard_terms: Mapping[str, float | None] = field(default_factory=dict)
    gate: float | None = None
    calibrated_probability: float | None = None
    feature_attribution: Mapping[str, float] | None = None
    root_cause: str | None = None
    faulty_variable: str | None = None


@dataclass(frozen=True)
class Narrative:
    """The paragraph, its sentences, and what it declined to say.

    `omitted` names every piece of evidence a clause wanted and did not get. It is
    part of the output rather than a log line because a caller rendering this in a
    UI needs to know the paragraph is short because evidence was missing, not
    because there was nothing wrong.
    """

    sentences: tuple[str, ...]
    omitted: tuple[str, ...]

    @property
    def text(self) -> str:
        return " ".join(self.sentences)


def _number(value: float) -> str:
    """One decimal place, so no floating-point tail lands in a sentence."""
    return f"{value:.1f}"


def _percent(share: float) -> str:
    return f"{share * 100:.0f}%"


def _leading_variable(evidence: NarrativeEvidence) -> str | None:
    """Whichever variable the temporal channel departed from hardest.

    `faulty_variable` wins when §12 supplied one; otherwise the largest absolute
    standardised residual, which is a statement about evidence rather than a
    diagnosis.
    """
    if evidence.faulty_variable is not None:
        return evidence.faulty_variable

    best: tuple[float, str] | None = None
    for variable in sorted(_UNITS):
        value = evidence.channel_evidence.get(f"{variable}_residual_z")
        if value is None:
            continue
        magnitude = abs(float(value))
        if best is None or magnitude > best[0]:
            best = (magnitude, variable)
    return best[1] if best else None


def _observation_clause(
    evidence: NarrativeEvidence, variable: str | None, omitted: list[str]
) -> str | None:
    if variable is None:
        omitted.append("temporal prediction (no *_residual_z evidence)")
        return None

    observed = evidence.observed.get(variable)
    predicted = evidence.channel_evidence.get(f"{variable}_prediction")
    if observed is None or predicted is None:
        omitted.append(f"{variable}_prediction")
        return None

    unit = _UNITS.get(variable, "")
    sentence = (
        f"{evidence.station_id} reported {variable} {_number(float(observed))} {unit} "
        f"against an expected {_number(float(predicted))} {unit}"
    )
    residual = evidence.channel_evidence.get(f"{variable}_residual_z")
    if residual is not None:
        sentence += f", a departure of {_number(abs(float(residual)))} standard deviations"
    return sentence + "."


def _coherence_clause(evidence: NarrativeEvidence, omitted: list[str]) -> str | None:
    """The strongest sentence available, and the strictest gate on saying it."""
    supersaturation = evidence.channel_evidence.get("supersaturation")
    delta_e = evidence.channel_evidence.get("delta_e")

    if supersaturation is not None and float(supersaturation) > 0.0:
        return (
            "The dew point exceeds the air temperature, which would require the air to hold "
            "more water vapour than saturation allows — physically impossible, so at least "
            "one of the two readings is wrong."
        )

    # `delta_e` being *present* is not evidence of incoherence: vapour pressure
    # moves during real weather too. The verdict needs the verdict-bearing term,
    # so a magnitude without one is reported and nothing is concluded from it.
    verdict = evidence.guard_terms.get("coherence")
    moved = (
        f"Vapour pressure moved by {_number(abs(float(delta_e)))} hPa across the same interval"
        if delta_e is not None
        else None
    )

    if verdict is None:
        omitted.append("guard coherence term (no thermodynamic verdict)")
        return f"{moved}." if moved else None

    if float(verdict) < _ABSENT:
        incoherent = (
            "The thermodynamic relationship between temperature, humidity and dew point does "
            "not hold across this observation"
        )
        return (
            f"{moved}, which is inconsistent with the air itself changing."
            if moved
            else f"{incoherent}."
        )

    holds = "The thermodynamic relationship between temperature, humidity and dew point holds"
    return f"{moved}, and {holds.lower()}." if moved else f"{holds}."


def _reanalysis_clause(evidence: NarrativeEvidence, omitted: list[str]) -> str | None:
    """ADR-0088: when Channel F leads, the offset against ERA5 is the argument.

    Stated in hectopascals, the unit it was measured in, because a calibration offset
    is a number an engineer can check against a barometer; said only when F leads,
    because on a row another channel explains, ERA5 agreeing is not news.
    """
    shares = {c: float(s) for c, s in evidence.contributions.items() if s is not None}
    if not shares or max(shares, key=shares.__getitem__) is not EvidenceChannel.REANALYSIS:
        return None
    offset = evidence.channel_evidence.get("reanalysis_offset_hpa")
    if offset is None:
        omitted.append("reanalysis_offset_hpa")
        return None
    return (
        f"Pressure has sat {float(offset):+.1f} hPa from the ERA5 reanalysis over the past day, "
        "which an unchanged sensor does not do."
    )


def _corroboration_clause(evidence: NarrativeEvidence, omitted: list[str]) -> str | None:
    value = evidence.guard_terms.get("corroboration")
    if value is None:
        omitted.append("guard corroboration term")
        return None
    if float(value) < _ABSENT:
        return "The other variables show no corresponding movement, so nothing corroborates it."
    return "The other variables move with it, which is what a real weather signal looks like."


def _persistence_clause(evidence: NarrativeEvidence, omitted: list[str]) -> str | None:
    value = evidence.guard_terms.get("persistence")
    if value is None:
        omitted.append("guard persistence term")
        return None
    if float(value) < _ABSENT:
        return "The deviation has no sustained, smoothly varying shape behind it."
    return "The deviation is sustained and smoothly varying, as weather tends to be."


def _contribution_clause(evidence: NarrativeEvidence, omitted: list[str]) -> str | None:
    """§11.3's exact decomposition, in words. A silent channel gets no share."""
    present = [
        (channel, float(share))
        for channel, share in evidence.contributions.items()
        if share is not None
    ]
    if not present:
        omitted.append("channel contributions")
        return None

    present.sort(key=lambda pair: (-pair[1], pair[0].value))
    named = ", then ".join(f"{channel.value} ({_percent(share)})" for channel, share in present[:3])
    opening = (
        "The evidence is led by" if present[0][1] >= _LEADING else "The evidence is spread across"
    )
    return f"{opening} {named}."


def _attribution_clause(evidence: NarrativeEvidence, omitted: list[str]) -> str | None:
    """§11.3's second layer in words -- what shaped the **expectation**.

    ADR-0037 decision 3: TreeSHAP attributes the forecast, and `s_C` is built from
    the residual around it. So these features explain why the model expected what
    it expected; saying they "caused the anomaly" would be the precise opposite of
    what was computed, and it is the reading careless wording invites.
    """
    attribution = evidence.feature_attribution
    if not attribution:
        omitted.append("feature_attribution")
        return None

    ranked = sorted(attribution.items(), key=lambda pair: (-abs(pair[1]), pair[0]))[:2]
    named = " and ".join(feature for feature, _ in ranked)
    return f"That expectation was shaped mainly by {named}."


def _assessment_clause(evidence: NarrativeEvidence, omitted: list[str]) -> str:
    """The refusal that matters most (ADR-0036 decision 2)."""
    if evidence.root_cause is None:
        omitted.append("root_cause")
        return (
            "Assessment: no root-cause classification is available for this observation, so the "
            "evidence above is reported without one."
        )
    if evidence.faulty_variable is None:
        return f"Assessment: {evidence.root_cause}."
    return f"Assessment: {evidence.root_cause} on the {evidence.faulty_variable} reading."


def _confidence_clause(evidence: NarrativeEvidence, omitted: list[str]) -> str | None:
    """The only place the word "probability" is permitted, and only when earned."""
    if evidence.calibrated_probability is None:
        omitted.append("calibrated_probability")
        return None
    value = float(evidence.calibrated_probability)
    return f"Calibrated fault probability {value:.2f}, which is the {band_of(value)} display band."


def narrate(evidence: NarrativeEvidence) -> Narrative:
    """§11.3's paragraph for one observation, built only from what it was given.

    Clause order follows §11.3's worked example: what was seen against what was
    expected, the physical argument, the corroboration and the duration, the exact
    decomposition, the confidence, and finally the assessment -- which is the one
    clause that may refuse itself.
    """
    omitted: list[str] = []
    variable = _leading_variable(evidence)

    candidates = (
        _observation_clause(evidence, variable, omitted),
        _coherence_clause(evidence, omitted),
        _reanalysis_clause(evidence, omitted),
        _corroboration_clause(evidence, omitted),
        _persistence_clause(evidence, omitted),
        _attribution_clause(evidence, omitted),
        _contribution_clause(evidence, omitted),
        _confidence_clause(evidence, omitted),
        _assessment_clause(evidence, omitted),
    )
    return Narrative(
        sentences=tuple(clause for clause in candidates if clause is not None),
        omitted=tuple(omitted),
    )

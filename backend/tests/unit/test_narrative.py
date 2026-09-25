"""Tests for §11.3's plain-language narrative (ADR-0036).

§11.3 calls this paragraph "what wins the judging round" and attaches the
instruction that matters most: "Generate it from the evidence, never hardcode it."

Most of what is pinned here is therefore a **refusal**, because a fluent paragraph
is the easiest place in the whole system to say something the evidence does not
support, and the hardest place for a reader to catch it:

* `test_it_never_names_a_fault_type_it_was_not_given` — §12's root-cause tree is
  P6 and does not exist. Contributions say which *evidence* fired, never what
  *broke*.
* `test_physical_impossibility_needs_an_actual_violation` — the strongest sentence
  in the product may only appear when `Td <= T` was genuinely violated.
* `test_a_missing_term_drops_its_clause_rather_than_inventing_one` — describing a
  default in prose ("pressure is normal" when pressure was never scored) is the
  failure mode this whole module is shaped around.
"""

from __future__ import annotations

import pytest

from app.engine.narrative import Narrative, NarrativeEvidence, narrate
from app.schemas.common import EvidenceChannel

CH = EvidenceChannel


def _evidence(**overrides: object) -> NarrativeEvidence:
    """A spike-shaped bundle: hot temperature, vapour pressure that did not follow."""
    base: dict[str, object] = {
        "station_id": "AWS-001",
        "observed": {"temperature": 55.3, "pressure": 1006.2, "humidity": 72.1},
        "contributions": {
            CH.COHERENCE: 0.41,
            CH.TEMPORAL: 0.33,
            CH.STATISTICAL: 0.19,
            CH.ISOLATION: 0.05,
            CH.PERSISTENCE: 0.02,
        },
        "channel_evidence": {
            "temperature_prediction": 31.8,
            "temperature_residual_z": 12.4,
            "delta_e": 0.2,
            "supersaturation": 0.0,
        },
        "guard_terms": {
            "coherence": 0.04,
            "persistence": 0.10,
            "rate": 0.20,
            "corroboration": 0.05,
        },
        "gate": 0.04,
        "calibrated_probability": 0.967,
    }
    base.update(overrides)
    return NarrativeEvidence(**base)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# The refusals (ADR-0036 decisions 2, 3, 4)
# ---------------------------------------------------------------------------


def test_it_never_names_a_fault_type_it_was_not_given() -> None:
    """§12.1's classifier is P6. Guessing a diagnosis and stating it fluently is
    worse than declining: it is wrong in the register a reader can least check."""
    text = narrate(_evidence()).text.lower()
    for invented in ("spike", "drift", "frozen", "calibration_offset", "sensor fault"):
        assert invented not in text
    assert "no root-cause classification" in text


def test_a_supplied_root_cause_is_stated_plainly() -> None:
    narrative = narrate(_evidence(root_cause="SPIKE", faulty_variable="temperature"))
    assert "SPIKE" in narrative.text
    assert "temperature" in narrative.text
    assert "no root-cause classification" not in narrative.text.lower()


def test_physical_impossibility_needs_an_actual_violation() -> None:
    """The strongest claim rests on the strictest evidence, or it is rhetoric."""
    without = narrate(_evidence()).text.lower()
    assert "physically impossible" not in without

    violated = narrate(
        _evidence(
            channel_evidence={
                "temperature_prediction": 31.8,
                "temperature_residual_z": 12.4,
                "delta_e": 0.2,
                "supersaturation": 1.7,
            }
        )
    ).text.lower()
    assert "physically impossible" in violated


def test_weaker_evidence_gets_weaker_language() -> None:
    text = narrate(_evidence()).text.lower()
    assert "corroborates" in text or "inconsistent" in text


def test_a_coherent_observation_is_never_called_inconsistent() -> None:
    """A real extreme must not be described as thermodynamically inconsistent.

    `delta_e` being *present* is not evidence of incoherence -- vapour pressure
    moves during real weather too. The verdict needs the verdict-bearing term, and
    when the guard says the relationship holds, the paragraph must agree with it
    rather than talk over it. This is ADR-0036 decision 4 applied one level down
    from "physically impossible".
    """
    coherent = narrate(
        _evidence(
            channel_evidence={
                "temperature_prediction": 38.2,
                "temperature_residual_z": 4.1,
                "delta_e": 0.9,
                "supersaturation": 0.0,
            },
            guard_terms={
                "coherence": 0.95,
                "persistence": 0.88,
                "rate": 0.81,
                "corroboration": 0.77,
            },
        )
    ).text.lower()
    assert "inconsistent" not in coherent
    assert "physically impossible" not in coherent
    assert "holds" in coherent


def test_delta_e_without_a_coherence_verdict_is_stated_without_one() -> None:
    """No verdict-bearing term, so the number is reported and nothing is concluded."""
    text = narrate(
        _evidence(
            channel_evidence={"delta_e": 0.9},
            guard_terms={},
        )
    ).text.lower()
    assert "0.9 hpa" in text
    assert "inconsistent" not in text


def test_the_feature_clause_explains_the_expectation_not_the_anomaly() -> None:
    """ADR-0037 decision 3. TreeSHAP attributes the *forecast*; `s_C` is built from
    the residual. "lag_1 caused the anomaly" is the precise opposite of the truth,
    and it is the reading a judge would take from careless wording."""
    text = narrate(
        _evidence(
            feature_attribution={
                "temperature_lag_1h": 4.2,
                "hour_sin": -1.1,
                "temperature_rollmean_24h": 0.3,
            }
        )
    ).text.lower()
    assert "expect" in text
    assert "caused" not in text
    assert "temperature_lag_1h".lower() in text


def test_the_feature_clause_names_the_largest_movers_first() -> None:
    narrative = narrate(
        _evidence(
            feature_attribution={"small": 0.1, "largest": 9.9, "middle": -3.3},
        )
    )
    text = narrative.text
    assert text.index("largest") < text.index("middle")
    assert "small" not in text


def test_an_absent_feature_attribution_is_recorded_not_invented() -> None:
    narrative = narrate(_evidence())
    assert "feature_attribution" in narrative.omitted


def test_a_missing_term_drops_its_clause_rather_than_inventing_one() -> None:
    narrative = narrate(_evidence(channel_evidence={}, guard_terms={}))
    assert "expected" not in narrative.text.lower()
    assert narrative.omitted
    assert any("prediction" in key for key in narrative.omitted)


def test_an_omitted_clause_is_named_so_the_hole_is_visible() -> None:
    narrative = narrate(_evidence(calibrated_probability=None))
    assert "calibrated_probability" in narrative.omitted


# ---------------------------------------------------------------------------
# Vocabulary rules already on the record (ADR-0036 decision 5)
# ---------------------------------------------------------------------------


def test_the_word_probability_needs_a_calibrated_value() -> None:
    """ADR-0034 decision 7: the raw fused score is an anomaly score, always."""
    text = narrate(_evidence(calibrated_probability=None)).text.lower()
    assert "probability" not in text


def test_a_calibrated_value_earns_the_word_and_its_band() -> None:
    text = narrate(_evidence(calibrated_probability=0.967)).text
    assert "probability" in text.lower()
    assert "Critical" in text


def test_it_honours_the_section_20_1_refusal_list() -> None:
    text = narrate(_evidence(root_cause="SPIKE", faulty_variable="temperature")).text.lower()
    for refused in ("wmo-compliant", "will fail on", "guaranteed", "certified"):
        assert refused not in text


# ---------------------------------------------------------------------------
# What it does say (ADR-0036 decisions 1, 6)
# ---------------------------------------------------------------------------


def test_it_quotes_the_observation_against_its_expectation() -> None:
    text = narrate(_evidence()).text
    assert "55.3" in text
    assert "31.8" in text


def test_it_reports_the_exact_decomposition_strongest_first() -> None:
    text = narrate(_evidence()).text
    coherence_at = text.lower().index("coherence")
    temporal_at = text.lower().index("temporal")
    assert coherence_at < temporal_at
    assert "41" in text


def test_it_is_deterministic_to_the_byte() -> None:
    """This paragraph is transcribed into a deck. A sentence that drifts between
    runs is a sentence nobody can check."""
    assert narrate(_evidence()).text == narrate(_evidence()).text


def test_it_returns_sentences_as_well_as_joined_text() -> None:
    narrative = narrate(_evidence())
    assert isinstance(narrative, Narrative)
    assert len(narrative.sentences) >= 3
    assert narrative.text == " ".join(narrative.sentences)


def test_an_empty_bundle_produces_an_honest_refusal_not_an_empty_string() -> None:
    """Nothing to say must read as nothing to say, not as a blank explanation."""
    narrative = narrate(
        NarrativeEvidence(
            station_id="AWS-001",
            observed={},
            contributions={},
        )
    )
    assert narrative.text
    assert "no root-cause classification" in narrative.text.lower()
    assert narrative.omitted


def test_a_silent_channel_is_not_given_a_share() -> None:
    """`contributions()` returns None where there was nothing to decompose; that
    must not be rendered as a zero per cent contribution, which reads as a
    measurement rather than an absence."""
    narrative = narrate(
        _evidence(
            contributions={
                CH.COHERENCE: 0.6,
                CH.TEMPORAL: 0.4,
                CH.STATISTICAL: None,
                CH.ISOLATION: None,
                CH.PERSISTENCE: None,
            }
        )
    )
    assert "statistical" not in narrative.text.lower()


def test_the_station_is_named_so_the_paragraph_stands_alone() -> None:
    assert "AWS-001" in narrate(_evidence()).text


def test_percentages_are_rendered_without_floating_point_noise() -> None:
    text = narrate(_evidence(contributions={CH.COHERENCE: 1 / 3, CH.TEMPORAL: 2 / 3})).text
    assert "33.333" not in text
    assert "66.666" not in text


@pytest.mark.parametrize(
    "probability,band", [(0.1, "Normal"), (0.45, "Watch"), (0.7, "Suspicious")]
)
def test_the_band_follows_section_11_1s_edges(probability: float, band: str) -> None:
    assert band in narrate(_evidence(calibrated_probability=probability)).text


# ---------------------------------------------------------------------------
# Channel F (ADR-0088): an offset against ERA5 is stated in the unit it was measured in
# ---------------------------------------------------------------------------

_F_LEADS = {
    CH.REANALYSIS: 0.60,
    CH.COHERENCE: 0.08,
    CH.TEMPORAL: 0.08,
    CH.STATISTICAL: 0.08,
    CH.ISOLATION: 0.08,
    CH.PERSISTENCE: 0.08,
}


def test_a_reanalysis_led_verdict_states_the_offset_in_hpa() -> None:
    evidence = _evidence(contributions=_F_LEADS, channel_evidence={"reanalysis_offset_hpa": 3.2})

    assert "+3.2 hPa from the ERA5 reanalysis" in narrate(evidence).text


def test_the_reanalysis_clause_is_absent_when_another_channel_leads() -> None:
    evidence = _evidence(channel_evidence={"reanalysis_offset_hpa": 3.2})

    assert "ERA5" not in narrate(evidence).text


def test_a_reanalysis_led_verdict_without_its_offset_records_the_hole() -> None:
    narrative = narrate(_evidence(contributions=_F_LEADS, channel_evidence={}))

    assert "ERA5" not in narrative.text
    assert "reanalysis_offset_hpa" in narrative.omitted

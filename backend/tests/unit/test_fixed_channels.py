"""ADR-0088 §3: the fixed-weight variant is the five-channel baseline, everywhere."""

from __future__ import annotations

import re
from pathlib import Path

from app.engine.fusion import FIXED_CHANNELS, FIXED_WEIGHTS
from app.schemas.common import EvidenceChannel

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"


def test_the_fixed_variant_has_exactly_the_blueprint_five() -> None:
    assert tuple(FIXED_WEIGHTS) == FIXED_CHANNELS
    assert EvidenceChannel.REANALYSIS not in FIXED_CHANNELS
    assert len(FIXED_CHANNELS) == 5


def test_no_script_hands_the_fixed_variant_every_channel() -> None:
    offenders = [
        f"{path.name}:{number}"
        for path in sorted(SCRIPTS.glob("bench_*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if re.search(r"fixed_weight_fusion\([^)]*ALL_CHANNELS", line)
    ]
    assert offenders == []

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


def test_channel_f_is_kept_but_unenabled_per_adr_0089() -> None:
    """ADR-0088 §4 failed on criterion (b): F stays as a tested, unenabled path."""
    import bench_channels

    enabled = {spec.name for spec in bench_channels.CHANNELS}
    assert EvidenceChannel.REANALYSIS.value not in enabled
    assert [spec.name for spec in bench_channels.UNENABLED] == [EvidenceChannel.REANALYSIS.value]
    assert {EvidenceChannel(n) for n in enabled} == set(bench_channels.ENABLED_CHANNELS)


def test_every_learned_fusion_follows_the_registry_not_the_enum() -> None:
    offenders = [
        path.name
        for path in sorted(SCRIPTS.glob("bench_*.py"))
        if re.search(r"ALL_CHANNELS[^=\n]*=\s*tuple\(EvidenceChannel\)", path.read_text("utf-8"))
    ]
    assert offenders == []

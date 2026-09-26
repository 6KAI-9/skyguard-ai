"""Write ADR-0088 §4's ship decision for Channel F, from two isolated-offset results files.

Usage::

    uv run python scripts/bench_era5_decision.py \
        --current benchmarks/results/era5-trial/20260925T232259Z-isolated_offsets.json \
        --first benchmarks/results/20260925T175200Z-isolated_offsets.json \
        --out-dir benchmarks/results/era5-trial

The rule is `app.eval.preregistered.era5_decision`, fixed before any run; this script
only names its two inputs and writes the result beside them, so the decision in
ADR-0089 is reproducible from the repository rather than from a one-off command.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.eval.preregistered import era5_decision  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ADR-0088 section 4: does Channel F ship?")
    parser.add_argument("--current", required=True, help="the run with Channel F")
    parser.add_argument("--first", required=True, help="the first run's isolated_offsets file")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)

    current = json.loads(Path(args.current).read_text(encoding="utf-8"))
    first = json.loads(Path(args.first).read_text(encoding="utf-8"))
    decision = era5_decision(current, first) | {
        "current_file": Path(args.current).as_posix(),
        "first_file": Path(args.first).as_posix(),
        "git_sha": current["git_sha"],
    }
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out_dir) / f"{stamp}-era5_decision.json"
    out.write_text(json.dumps(decision, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"bench-era5-decision: ships={decision['ships']} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

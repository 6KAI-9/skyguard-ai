"""`make data-verify` (§6.3): recompute SHA-256 for every `data/MANIFEST.json`
entry against `data/raw/`, exit 1 on any mismatch.

The checking logic (`verify_manifest`) lives in `data_acquisition.py`, which
this script's own tests already exercise via
`backend/tests/integration/test_data_acquisition_io.py`; this file is only the
thin CLI around it, matching how `check_number_provenance.py` and
`export_openapi.py` are each a single-purpose Makefile-invoked script.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from data_acquisition import verify_manifest


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify data/MANIFEST.json against data/raw/.")
    parser.add_argument("--manifest", default="data/MANIFEST.json")
    parser.add_argument("--data-dir", default="data/raw")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    manifest_path = Path(args.manifest)
    data_dir = Path(args.data_dir)

    if not manifest_path.exists():
        print(
            f"data-verify: {manifest_path} does not exist — run 'make data' first", file=sys.stderr
        )
        return 1

    mismatches = verify_manifest(manifest_path, data_dir)
    if mismatches:
        print("data-verify: manifest mismatch(es) found:", file=sys.stderr)
        for line in mismatches:
            print(f"  - {line}", file=sys.stderr)
        return 1

    print(f"data-verify: {manifest_path} matches {data_dir} — OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

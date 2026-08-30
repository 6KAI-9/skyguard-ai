"""Publish and verify the frozen OpenAPI contract (ROADMAP §15.1, Day 2).

Two modes, one source of truth:

    python scripts/export_openapi.py --write    # regenerate contracts/openapi.json
    python scripts/export_openapi.py            # fail if it drifted

The committed document is what the Day-2 freeze actually *is*. Five teammates
generate TypeScript from it (§8: "hand-written API types drift and cause a
Day-16 integration failure"), and the mock server serves it. So it is committed
as a reviewable artefact rather than generated on demand: a schema that only
exists at runtime cannot be diffed in a pull request, and a change nobody can
see in a diff is a change nobody reviews.

The check mode is deliberately blunt — byte equality, not a semantic diff.
Semantic comparison would need its own correctness argument, and the failure it
would forgive (a reordering that changes nothing) costs one `make contract` to
resolve, while the failure it might miss costs an integration day.
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path
from typing import Any

# `scripts/` is on pythonpath for tests; for direct invocation the backend must
# be importable too, since the document is generated from the live app.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from main import API_VERSION, app  # noqa: E402

#: Where the frozen contract lives. Outside `backend/` because it is consumed by
#: the frontend and by teammates who never open the Python tree.
CONTRACT_PATH = _REPO_ROOT / "contracts" / "openapi.json"

CONTRACT_VERSION = API_VERSION

#: How many diff lines to print on drift. Enough to identify what moved without
#: burying the instruction underneath a full schema dump.
_MAX_DIFF_LINES = 40


def build_document() -> dict[str, Any]:
    """The OpenAPI document exactly as the app serves it."""
    return app.openapi()


def serialise(document: dict[str, Any]) -> str:
    """Byte-stable JSON: sorted keys, fixed indent, trailing newline.

    `ensure_ascii=False` keeps the °C and § characters in summaries readable in
    a diff instead of expanding them into escapes.
    """
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write(target: Path = CONTRACT_PATH) -> Path:
    """Write with explicit LF endings.

    Without `newline=""`, Python translates `\\n` to `\\r\\n` on Windows, the
    `mixed-line-ending` pre-commit hook rewrites the file back to LF, and the
    two fight on every regeneration. The artefact is diffed and shared across a
    six-laptop team, so its bytes must not depend on who ran `make contract`.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(serialise(build_document()), encoding="utf-8", newline="")
    return target


def check(target: Path = CONTRACT_PATH) -> int:
    """0 if the committed document matches the live app, 1 otherwise."""
    expected = serialise(build_document())

    if not target.exists():
        print(f"FAIL: {target} does not exist. Run `make contract` to create it.")
        return 1

    actual = target.read_text(encoding="utf-8")
    if actual == expected:
        print(f"OK: {target.name} matches the live application ({CONTRACT_VERSION}).")
        return 0

    print(f"FAIL: {target} is out of date — the frozen contract has drifted.")
    print("")
    diff = difflib.unified_diff(
        actual.splitlines(keepends=True),
        expected.splitlines(keepends=True),
        fromfile="committed",
        tofile="live application",
    )
    for line in list(diff)[:_MAX_DIFF_LINES]:
        print(line.rstrip("\n"))
    print("")
    print("If the change is intended, ROADMAP §15.1 asks you to say so out loud:")
    print("  1. record why the frozen contract moved in docs/DECISIONS.md")
    print("  2. run `make contract` to regenerate")
    print("  3. tell the teammates generating clients from it")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="regenerate the committed contract instead of verifying it",
    )
    args = parser.parse_args(argv)

    if args.write:
        target = write()
        print(f"wrote {target} ({CONTRACT_VERSION})")
        return 0

    return check()


if __name__ == "__main__":
    raise SystemExit(main())

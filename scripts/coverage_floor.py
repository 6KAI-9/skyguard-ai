"""Read a coverage floor out of `pyproject.toml`.

ADR-0007 puts the coverage floors in exactly one place so that a Makefile
recipe, a CI workflow, and a document can never disagree about what the gate
actually enforces. This is the accessor that makes the single source usable
from a shell:

    pytest --cov-fail-under=$(python scripts/coverage_floor.py engine)

An unknown scope is a hard error rather than a default. A typo in a recipe must
never silently relax the gate — that is the same class of mistake as narrowing
a failing test to make a suite pass, which ROADMAP §1.1 forbids outright.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

#: Where the floors live. Relative to the repository root.
PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"

#: The table inside pyproject.toml holding the floors.
TABLE_PATH = ("tool", "skyguard", "coverage-floors")


class UnknownFloorError(KeyError):
    """Raised when a caller asks for a scope that is not configured."""


def load_floors(pyproject: Path | None = None) -> dict[str, int]:
    """Return every configured coverage floor, keyed by scope name."""
    path = PYPROJECT if pyproject is None else pyproject
    with path.open("rb") as handle:
        data: object = tomllib.load(handle)

    for key in TABLE_PATH:
        if not isinstance(data, dict) or key not in data:
            raise UnknownFloorError(
                f"{path} is missing the [{'.'.join(TABLE_PATH)}] table; "
                "coverage floors must be configured there (ADR-0007)"
            )
        data = data[key]

    if not isinstance(data, dict):
        raise UnknownFloorError(f"[{'.'.join(TABLE_PATH)}] in {path} is not a table")

    return {str(name): int(value) for name, value in data.items()}


def floor_for(name: str, floors: dict[str, int]) -> int:
    """Return the floor for ``name``, or raise naming the valid scopes."""
    try:
        return floors[name]
    except KeyError:
        known = ", ".join(sorted(floors))
        raise UnknownFloorError(
            f"unknown coverage scope {name!r}; configured scopes: {known}"
        ) from None


def main(argv: list[str] | None = None) -> int:
    """Print one floor as a bare integer. Returns 0 on success, 1 on error."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: coverage_floor.py <scope>", file=sys.stderr)
        return 1

    try:
        print(floor_for(args[0], load_floors()))
    except UnknownFloorError as error:
        print(str(error).strip("'\""), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

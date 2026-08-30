"""Tests for the single source of truth on coverage floors.

ADR-0007: the floors are written in `pyproject.toml` and nowhere else, so a
document can never drift from the gate and the §14.6 provenance check has
nothing to trip over. This helper is what lets the Makefile honour that instead
of hardcoding the numbers into recipes.
"""

from __future__ import annotations

import pytest
from coverage_floor import UnknownFloorError, floor_for, load_floors, main

FLOORS = {"general": 70, "engine": 90, "physics": 100}


def test_returns_the_configured_floor_for_a_known_name() -> None:
    assert floor_for("engine", FLOORS) == 90


def test_every_declared_scope_is_reachable() -> None:
    assert [floor_for(name, FLOORS) for name in ("general", "engine", "physics")] == [70, 90, 100]


def test_an_unknown_scope_is_a_hard_error_not_a_silent_default() -> None:
    """A typo in a Makefile recipe must not quietly weaken the gate to zero."""
    with pytest.raises(UnknownFloorError) as excinfo:
        floor_for("enginee", FLOORS)

    message = str(excinfo.value)
    assert "enginee" in message
    assert "engine" in message, "the error should name the valid scopes"


def test_floors_are_read_from_the_real_pyproject() -> None:
    """The helper must agree with the file the gate actually configures."""
    floors = load_floors()

    assert set(floors) >= {"general", "engine", "physics"}
    assert all(isinstance(value, int) for value in floors.values())


def test_floors_are_ordered_general_then_engine_then_physics() -> None:
    """ROADMAP §16.3 makes the engine stricter than the rest, and physics
    strictest of all. If someone inverts that the gate still passes, but the
    invariant the floors exist to express is gone."""
    floors = load_floors()

    assert floors["general"] <= floors["engine"] <= floors["physics"]


def test_cli_prints_a_bare_integer_for_use_in_a_shell_substitution(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["engine"])

    assert exit_code == 0
    assert capsys.readouterr().out.strip().isdigit()


def test_cli_fails_loudly_on_an_unknown_scope(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["nonsense"])

    assert exit_code == 1
    assert "nonsense" in capsys.readouterr().err

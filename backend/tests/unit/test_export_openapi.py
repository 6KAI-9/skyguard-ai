"""The freeze gate: `scripts/export_openapi.py`.

A contract is frozen only if something fails when it changes. Without this gate,
"frozen on Day 2" is a sentence in a document and the schema drifts the first
time somebody adds a field. With it, drift is a red build that names the routes
that moved and forces the change to be deliberate.

The serialisation must be **byte-stable**, because the committed artefact is
diffed. Unsorted keys would make every regeneration produce a spurious diff, and
a spurious diff trains everyone to run the writer without reading it — which is
the same as not having the gate.
"""

from __future__ import annotations

import json
from pathlib import Path

import export_openapi


def test_document_carries_the_frozen_version() -> None:
    document = export_openapi.build_document()

    assert document["info"]["version"] == export_openapi.CONTRACT_VERSION
    assert document["paths"], "an empty schema would make the gate vacuous"


def test_serialisation_is_byte_stable() -> None:
    once = export_openapi.serialise(export_openapi.build_document())
    twice = export_openapi.serialise(export_openapi.build_document())

    assert once == twice


def test_serialisation_sorts_keys_and_ends_with_a_newline() -> None:
    payload = export_openapi.serialise({"b": 1, "a": 2})

    assert payload.startswith('{\n  "a"')
    assert payload.endswith("\n")


def test_check_passes_when_the_committed_file_matches(tmp_path: Path) -> None:
    target = tmp_path / "openapi.json"
    export_openapi.write(target)

    assert export_openapi.check(target) == 0


def test_check_fails_on_drift(tmp_path: Path) -> None:
    target = tmp_path / "openapi.json"
    export_openapi.write(target)

    document = json.loads(target.read_text(encoding="utf-8"))
    document["paths"]["/api/v1/smuggled"] = {"get": {"summary": "added without a freeze"}}
    target.write_text(export_openapi.serialise(document), encoding="utf-8")

    assert export_openapi.check(target) == 1


def test_check_fails_when_the_committed_file_is_missing(tmp_path: Path) -> None:
    """A deleted artefact must not read as "nothing changed"."""
    assert export_openapi.check(tmp_path / "absent.json") == 1


def test_the_committed_contract_is_in_sync() -> None:
    """The gate, applied to the real file. This is the one that fails in CI.

    It duplicates `make contract-verify` on purpose: a developer running `pytest`
    should not have to remember a separate command to discover they changed the
    frozen contract.
    """
    assert export_openapi.check(export_openapi.CONTRACT_PATH) == 0, (
        "The published contract is out of date. Review what changed, then run "
        "`make contract` to regenerate it."
    )

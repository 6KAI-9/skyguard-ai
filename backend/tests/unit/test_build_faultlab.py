"""Tests for the sealing half of `scripts/build_faultlab.py` (ROADMAP §9.3).

§9.3: "The sealed test suite is opened exactly once, for the final benchmark
run." A hash cannot stop anyone reading the files. What it does is make
*changing* them detectable, so a threshold quietly re-tuned after the fact
cannot be presented as one chosen in advance.

That guarantee has exactly one legitimate exception — re-deriving `sigma_r` and
regenerating the suites, which ADR-0015 §1 required and ADR-0017 carried out —
and the exception is where the danger lives. A re-seal that happens silently is
indistinguishable from a re-seal that happened because the numbers came out
badly. So these tests pin two things in equal measure: that an accidental
re-seal is refused, and that a deliberate one leaves a record of what it
replaced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from build_faultlab import SEAL_FILENAME, SealConflictError, seal_digest, write_seal

BUILT_AT = "2026-09-03T00:00:00+00:00"


def _suite_with(tmp_path: Path, payload: bytes, *, name: str = "AWS-001.parquet") -> Path:
    suite_dir = tmp_path / "test"
    suite_dir.mkdir(exist_ok=True)
    (suite_dir / name).write_bytes(payload)
    return suite_dir


class TestSealDigest:
    def test_the_digest_changes_when_a_data_file_changes(self, tmp_path: Path) -> None:
        """The whole mechanism rests on this. If it did not hold, a modified
        suite would still verify and the seal would be decoration.
        """
        suite_dir = _suite_with(tmp_path, b"alpha")
        before = seal_digest(suite_dir)

        (suite_dir / "AWS-001.parquet").write_bytes(b"beta")

        assert seal_digest(suite_dir) != before

    def test_the_digest_changes_when_a_file_is_added(self, tmp_path: Path) -> None:
        """A suite gains a station and the digest must notice. Hashing only the
        concatenated bytes would miss it if the addition were empty.
        """
        suite_dir = _suite_with(tmp_path, b"alpha")
        before = seal_digest(suite_dir)

        (suite_dir / "AWS-002.parquet").write_bytes(b"")

        assert seal_digest(suite_dir) != before

    def test_the_seal_file_itself_is_not_part_of_the_digest(self, tmp_path: Path) -> None:
        """A digest covering the file that records it could never be written."""
        suite_dir = _suite_with(tmp_path, b"alpha")
        before = seal_digest(suite_dir)

        (suite_dir / SEAL_FILENAME).write_text("{}", encoding="utf-8")

        assert seal_digest(suite_dir) == before


class TestWriteSeal:
    def test_an_unsealed_suite_is_sealed(self, tmp_path: Path) -> None:
        suite_dir = _suite_with(tmp_path, b"alpha")

        digest = write_seal(suite_dir, built_at=BUILT_AT)

        recorded = json.loads((suite_dir / SEAL_FILENAME).read_text(encoding="utf-8"))
        assert digest == seal_digest(suite_dir)
        assert recorded["digest"] == digest
        assert recorded["sealed_at"] == BUILT_AT
        assert "supersedes" not in recorded, "a first seal replaces nothing"

    def test_rebuilding_to_the_same_bytes_leaves_the_seal_untouched(self, tmp_path: Path) -> None:
        """Determinism means an ordinary rebuild reproduces the suite exactly,
        and that must be a no-op rather than a fresh `sealed_at` every time —
        otherwise the file's own history stops meaning anything.
        """
        suite_dir = _suite_with(tmp_path, b"alpha")
        write_seal(suite_dir, built_at=BUILT_AT)
        before = (suite_dir / SEAL_FILENAME).read_text(encoding="utf-8")

        write_seal(suite_dir, built_at="2026-12-25T00:00:00+00:00")

        assert (suite_dir / SEAL_FILENAME).read_text(encoding="utf-8") == before

    def test_a_changed_suite_is_refused_rather_than_resealed(self, tmp_path: Path) -> None:
        """The default, and the one that matters. §1.1 forbids modifying a
        sealed suite; rebuilding it would invalidate every number measured
        against the old one.
        """
        suite_dir = _suite_with(tmp_path, b"alpha")
        original = write_seal(suite_dir, built_at=BUILT_AT)
        (suite_dir / "AWS-001.parquet").write_bytes(b"beta")

        with pytest.raises(SealConflictError) as excinfo:
            write_seal(suite_dir, built_at=BUILT_AT)

        message = str(excinfo.value)
        assert original[:12] in message, "the error must name the digest it refused to replace"
        assert "--reseal" in message, "and must say what a deliberate re-seal would take"

    def test_a_deliberate_reseal_records_what_it_replaced(self, tmp_path: Path) -> None:
        """A re-seal is legitimate exactly once (ADR-0017). What makes it
        auditable rather than merely permitted is that the new seal names the
        digest it superseded, so the swap is visible in the committed file and
        not only in a commit message somebody has to go looking for.
        """
        suite_dir = _suite_with(tmp_path, b"alpha")
        original = write_seal(suite_dir, built_at=BUILT_AT)
        (suite_dir / "AWS-001.parquet").write_bytes(b"beta")

        digest = write_seal(suite_dir, built_at="2026-09-04T00:00:00+00:00", reseal=True)

        recorded = json.loads((suite_dir / SEAL_FILENAME).read_text(encoding="utf-8"))
        assert digest != original
        assert recorded["digest"] == digest
        assert recorded["supersedes"] == original
        assert recorded["superseded_at"] == BUILT_AT
        assert recorded["sealed_at"] == "2026-09-04T00:00:00+00:00"
        assert recorded["reason"], "a re-seal without a stated reason is not auditable"

    def test_reseal_on_an_unchanged_suite_is_still_a_no_op(self, tmp_path: Path) -> None:
        """Passing the flag does not force a rewrite. If the bytes did not
        move there is nothing to supersede, and stamping a supersession anyway
        would put a false record into the file.
        """
        suite_dir = _suite_with(tmp_path, b"alpha")
        write_seal(suite_dir, built_at=BUILT_AT)
        before = (suite_dir / SEAL_FILENAME).read_text(encoding="utf-8")

        write_seal(suite_dir, built_at="2026-12-25T00:00:00+00:00", reseal=True)

        assert (suite_dir / SEAL_FILENAME).read_text(encoding="utf-8") == before

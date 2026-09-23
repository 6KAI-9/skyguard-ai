"""The frontend's hand-written `LiveFrame` mirrors the backend's, field for field.

Every other API type in the frontend is generated from `contracts/openapi.json`
(ADR-0070), and drift fails `make ci`. The socket envelope cannot be: OpenAPI has
no vocabulary for a WebSocket message, so `frontend/src/lib/live/store.ts`
declares it by hand. This test is the generator's stand-in: it reads both
declarations and fails when a field or a frame kind is added on one side only
(ADR-0073).
"""

from __future__ import annotations

import re
import typing
from pathlib import Path

from app.schemas.live import LiveFrame

REPO = Path(__file__).resolve().parents[3]
STORE = REPO / "frontend" / "src" / "lib" / "live" / "store.ts"


def _typescript_block() -> str:
    match = re.search(
        r"export type LiveFrame = \{(.*?)\};", STORE.read_text(encoding="utf-8"), re.S
    )
    assert match, "store.ts no longer declares `export type LiveFrame = { ... };`"
    return match.group(1)


def test_the_mirror_declares_exactly_the_backend_fields() -> None:
    declared = set(re.findall(r"^\s*(\w+)\??:", _typescript_block(), re.M))
    assert declared == set(LiveFrame.model_fields), (
        f"store.ts declares {sorted(declared)}, the backend sends {sorted(LiveFrame.model_fields)}"
    )


def test_the_mirror_accepts_exactly_the_backend_frame_kinds() -> None:
    kind_line = re.search(r"^\s*kind:\s*(.+?);?$", _typescript_block(), re.M)
    assert kind_line, "store.ts's LiveFrame has no `kind` line"
    declared = set(re.findall(r'"(\w+)"', kind_line.group(1)))
    backend = set(typing.get_args(LiveFrame.model_fields["kind"].annotation))
    assert declared == backend, (
        f"store.ts accepts {sorted(declared)}, backend sends {sorted(backend)}"
    )

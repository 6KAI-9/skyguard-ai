"""What the process holds between requests: an engine, a session maker, a bundle.

ADR-0049's rule is that the fit leaves the request path. This is where that
becomes true of the *service* rather than only of the registry: the bundle is
unpickled once, at startup, and every request reads the same object. A container
that loaded 57 MB of boosters per request would not answer a liveness probe, and
one that refitted would not be running the detector the benchmarks measured.

**A missing or stale bundle is a reported state, not a crash.** The service
starts either way and readiness says no. That is deliberate and it is the more
useful failure: a process that refuses to start tells an operator nothing except
that it is gone, while one that starts and reports `model_registry: not ready`
with the reason is a process that can be asked what is wrong over HTTP. It is
also the state the system is genuinely in on a fresh clone, before `make train`
has ever run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.services.live import LiveHub
from app.services.registry import ModelBundle, load_bundle
from app.services.stream import StreamNetwork


@dataclass(frozen=True)
class Runtime:
    """The per-process state a request handler is allowed to reach for.

    Frozen, and assembled once in the lifespan. A handler that could mutate this
    would be a handler that can change what every other request sees — and the
    bundle in particular is the thing every number in `benchmarks/results/`
    describes.
    """

    engine: AsyncEngine
    session_factory: async_sessionmaker[Any]
    model_dir: Path

    #: None when no bundle could be loaded. `bundle_error` then says why, in
    #: words an operator can act on.
    bundle: ModelBundle | None = None
    bundle_error: str | None = None

    #: The live hub (ADR-0063). Frozen does not mean immutable all the way down:
    #: the hub's subscriber set changes as sockets come and go, but *which* hub
    #: every request publishes into is fixed for the process.
    live: LiveHub = field(default_factory=LiveHub)

    #: The streamed network, when one was configured and could be scored
    #: (ADR-0064, ADR-0090). None means no stream is running, which is what
    #: FaultLab's inject asks before it has anything to inject into.
    stream: StreamNetwork | None = None


def load_bundle_or_reason(model_dir: Path) -> tuple[ModelBundle | None, str | None]:
    """Load the bundle, or return why it could not be loaded.

    Every failure mode is caught and turned into a sentence, including the one
    ADR-0049 introduced on purpose: `StaleBundleError`, raised when the bundle
    was written under a different scikit-learn or LightGBM. That refusal is the
    whole point of the manifest — a pickle read under a skewed library can
    reconstruct a *different detector* that still scores and still passes every
    bounds check — so it must surface as a refusal to serve with that bundle,
    never as a warning nobody reads.
    """
    if not model_dir.exists():
        return None, f"no bundle at {model_dir}; run `make train`"

    try:
        bundle = load_bundle(model_dir)
    except Exception as error:
        return None, f"{type(error).__name__}: {error}"

    return bundle, None

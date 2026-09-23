"""The ASGI entrypoint. `uvicorn main:app` — in the container and locally.

Deliberately almost empty. The real routes arrive at the Day-2 contract freeze
(ROADMAP §15.1) and are served from `app/api/v1/`; putting them here now would
place the frozen contract in the one file whose job is to be the process's front
door. What lives here is only what the *container* needs: an application object
to import and a liveness probe to answer.

`/health` sits outside `/api/v1` on purpose. It is an operational probe, not part
of the frozen contract, and it must keep answering when the database is down —
that is how an orchestrator can tell "the process is wedged" apart from "the
process is up and its dependency is not". The richer readiness view, including
database and model-registry state, is an API-contract question and is answered
at `/api/v1/health` by P7.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.db.session import create_async_engine_for, session_factory
from app.services.live import LiveHub
from app.services.runtime import Runtime, load_bundle_or_reason
from app.services.stream import StreamConfig, build_stream

#: The frozen contract's version string (§15.1, Day 2). It is the OpenAPI
#: document's `info.version`, so bumping it is a contract event: the committed
#: schema changes, `make contract-verify` fails, and somebody has to say why.
API_VERSION = "1.0.0"


def _configured_stream() -> StreamConfig | None:
    """The simulator `settings` ask for, or None — it is off unless enabled (ADR-0064)."""
    if not settings.simulator_enabled:
        return None
    return StreamConfig(
        source=settings.simulator_source, interval_seconds=settings.simulator_interval_seconds
    )


def create_app(
    *,
    database_url: str | None = None,
    model_dir: Path | None = None,
    stream: StreamConfig | None = None,
) -> FastAPI:
    """Build an application bound to one database and one bundle directory.

    A factory rather than a module-level singleton because P7.4 gives handlers
    state, and state that is constructed at import time can only ever be
    replaced by monkey-patching. Both arguments default to `settings`, so the
    container's `uvicorn main:app` is unchanged; a test passes a throwaway
    database and a two-channel bundle and gets a genuinely separate application.
    """
    resolved_url = database_url or settings.database_url
    resolved_model_dir = model_dir or settings.model_dir
    resolved_stream = stream or _configured_stream()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        """Open the engine and load the bundle once, then serve.

        Neither failure stops startup. A database that is down and a bundle that
        was never trained are both states readiness exists to report, and a
        process that exits on them is a process that cannot be asked what is
        wrong. Engine construction itself does not connect — SQLAlchemy connects
        lazily — so the first real news about the database arrives at the first
        query, which is exactly where readiness looks.
        """
        engine = create_async_engine_for(resolved_url)
        bundle, bundle_error = load_bundle_or_reason(resolved_model_dir)

        sessions = session_factory(engine)
        hub = LiveHub()
        # The simulator runs in-process, as a task on the serving loop (ADR-0064):
        # it publishes into the same hub the sockets drain, with no broker between.
        simulator = build_stream(resolved_stream, bundle=bundle, sessions=sessions, hub=hub)

        application.state.runtime = Runtime(
            engine=engine,
            session_factory=sessions,
            model_dir=resolved_model_dir,
            bundle=bundle,
            bundle_error=bundle_error,
            live=hub,
            stream=simulator,
        )
        streaming = None if simulator is None else asyncio.create_task(simulator.run())
        try:
            yield
        finally:
            # Stopped before the engine is disposed, so no step is left holding a
            # session on a pool that no longer exists.
            if streaming is not None:
                streaming.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await streaming
            await engine.dispose()

    application = FastAPI(
        title="SkyGuard AI",
        description="Trust layer between an Automatic Weather Station stream and its consumers.",
        version=API_VERSION,
        lifespan=lifespan,
    )

    # The console is served from its own origin, so the browser refuses every read
    # it makes unless the API names that origin (ADR-0076). No credentials: there is
    # no auth here (§3), so there is nothing a cookie could carry.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    # Every `/api/v1` route arrives through this one mount. That is what lets the
    # contract test assert "no route outside the contract" and mean it.
    application.include_router(api_router)

    @application.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        """Liveness. Answers if and only if the process can serve a request.

        It must keep answering while the database is down — that is how an
        orchestrator tells a wedged process from a healthy one with a sick
        dependency — so it touches neither the database nor the bundle.
        """
        return {"status": "ok"}

    return application


#: What the container imports. The OpenAPI document is generated from this one,
#: so the freeze describes the same application that serves.
app = create_app()

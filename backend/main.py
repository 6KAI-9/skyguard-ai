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

from fastapi import FastAPI

# No explicit `version=`: the OpenAPI version string is part of what gets frozen
# on Day 2, and choosing it here would mean choosing it twice.
app = FastAPI(
    title="SkyGuard AI",
    description="Trust layer between an Automatic Weather Station stream and its consumers.",
)


@app.get("/health", tags=["ops"])
async def health() -> dict[str, str]:
    """Liveness. Answers if and only if the process can serve a request."""
    return {"status": "ok"}

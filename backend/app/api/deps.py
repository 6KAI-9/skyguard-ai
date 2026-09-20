"""How a request handler reaches the process's state, and nothing else.

Two accessors, both deliberately thin. `get_runtime` hands over the frozen
`Runtime` the lifespan built; `get_session` opens one `AsyncSession` per request
and closes it afterwards, whatever the handler did.

**Handlers take these as FastAPI dependencies rather than importing a global.**
The difference matters for exactly one reason: a dependency can be overridden
per app instance, so a test can point a whole application at a throwaway
database without monkey-patching a module — and `create_app` can build two apps
in one process, which the readiness tests do.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.runtime import Runtime


def get_runtime(request: Request) -> Runtime:
    """The per-process state, as the lifespan left it."""
    runtime: Runtime = request.app.state.runtime
    return runtime


async def get_session(
    runtime: Annotated[Runtime, Depends(get_runtime)],
) -> AsyncIterator[AsyncSession]:
    """One session per request, closed on the way out.

    No commit here. A handler that writes says so itself, because a dependency
    that committed on every request would commit the half of a handler that
    raised after its first write.
    """
    async with runtime.session_factory() as session:
        yield session


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]

"""Startup/shutdown hooks on top of the app's lifespan.

Starlette 1.0 removed `on_event` / `add_event_handler`; this keeps the old call sites working by wrapping
`app.router.lifespan_context`. Hooks may be sync or async. Startup hooks run in the order they were added,
shutdown hooks in reverse order (like a stack), and shutdown hooks run even if the app body raised.
"""
import inspect
from contextlib import asynccontextmanager


async def _call(fn) -> None:
    result = fn()
    if inspect.isawaitable(result):
        await result


def add_lifespan_hooks(app, start=None, stop=None) -> None:
    inner = app.router.lifespan_context

    @asynccontextmanager
    async def ctx(a):
        async with inner(a) as state:  # earlier hooks start first and stop last
            if start:
                await _call(start)
            try:
                yield state
            finally:
                if stop:
                    await _call(stop)

    app.router.lifespan_context = ctx

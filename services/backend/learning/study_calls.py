"""Bound private learning calls without stopping the student's interactive chat."""
import asyncio
import contextlib
import logging
import time
from contextvars import ContextVar
from threading import Event

import httpx

log = logging.getLogger("learning.study")
_current = ContextVar("private_study_calls", default=None)


class Interrupted(TimeoutError):
    """The user stopped this turn, or a private model request took too long."""


class _Calls:
    def __init__(self):
        self.stopped = Event()
        self.active = None

    async def stop(self):
        self.stopped.set()
        ref = self.active
        if not ref:
            return
        # Resolve by BOTH native owner and the ephemeral, server-generated id.
        # Never fall back to the most recent chat or to the main conversation.
        from .agent_native import QwenPaw
        adapter = QwenPaw(ref)
        try:
            await asyncio.wait_for(adapter.cancel({}), 2)
        except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError):
            log.info("private study stop not confirmed")
        finally:
            await adapter.close()


@contextlib.contextmanager
def session(url, owner, session_id):
    """Bind only the current job's internal request, including its independent review."""
    calls = _current.get()
    if calls is None or not session_id.startswith(("study-", "alan-internal-study-check-", "alan-internal-exam-")):
        yield None
        return
    calls.active = dict(origin=url, user_id=owner, session_id=session_id, agent_id="default")
    try:
        if calls.stopped.is_set():
            raise Interrupted
        yield calls.stopped
    finally:
        calls.active = None


async def run(function, *args, cancelled, timeout=75, interval=1):
    """A streaming provider can keep a read timeout alive without ever finishing."""
    calls = _Calls()
    token = _current.set(calls)
    try:
        task = asyncio.create_task(asyncio.to_thread(function, *args))
    finally:
        _current.reset(token)
    deadline = time.monotonic() + timeout
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise Interrupted
            done, _ = await asyncio.wait({task}, timeout=min(interval, remaining))
            if done:
                return task.result()
            if await asyncio.to_thread(cancelled):
                raise Interrupted
    finally:
        if not task.done():
            task.cancel()
            await calls.stop()

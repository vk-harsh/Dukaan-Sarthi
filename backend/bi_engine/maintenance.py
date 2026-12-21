"""Lets a backup or restore have both databases to itself while the web server keeps answering."""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable, Optional

from fastapi.concurrency import run_in_threadpool

POLL_S = 0.02


class ShopBusy(RuntimeError):
    """Nothing was done. The caller may simply try again."""


class MaintenanceGate:
    """
    Every request passes through `request()`. `exclusive()` first waits until the other requests have finished, and
    keeps new ones waiting. During a restore new writes are refused at once: they were meant for the old records.
    """

    def __init__(self, drain_s: float = 10.0, wait_s: float = 60.0):
        self.drain_s, self.wait_s = drain_s, wait_s
        self.running: Optional[str] = None
        self._active = 0

    @asynccontextmanager
    async def request(self, writes: bool) -> AsyncIterator[None]:
        deadline = time.monotonic() + self.wait_s
        while self.running:
            if (writes and self.running == "restore") or time.monotonic() > deadline:
                raise ShopBusy(f"BUSY: A {self.running} is running. Nothing was saved. Try again in a moment.")
            await asyncio.sleep(POLL_S)
        self._active += 1
        try:
            yield
        finally:
            self._active -= 1

    async def exclusive(self, kind: str, work: Callable[[], Any]) -> Any:
        """Called from inside one request, so the only request allowed to be active is that one."""
        if self.running:
            raise ShopBusy(f"BUSY: A {self.running} is already running.")
        self.running = kind
        try:
            deadline = time.monotonic() + self.drain_s
            while self._active > 1:
                if time.monotonic() > deadline:
                    raise ShopBusy("BUSY: Other work is still being saved. Nothing was changed. Try again in a moment.")
                await asyncio.sleep(POLL_S)
            # Shielded: if the window closes now, the work still ends properly before anything else may start.
            return await asyncio.shield(self._finish(work))
        finally:
            self.running = None

    @staticmethod
    async def _finish(work: Callable[[], Any]) -> Any:
        return await run_in_threadpool(work)

"""A shop on a clock the test controls, reached only through the HTTP routes the desktop app uses."""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime as RealDatetime

from fastapi.testclient import TestClient

_real_time = time.time


class Clock:
    """Runs at normal speed from wherever the test puts it, so ordering by time still works."""

    def __init__(self, start: RealDatetime):
        self.set(start)

    def set(self, when: RealDatetime) -> None:
        self._offset = when.timestamp() - _real_time()

    def time(self) -> float:
        return _real_time() + self._offset

    def today(self) -> str:
        return RealDatetime.fromtimestamp(self.time()).date().isoformat()

    def install(self, monkeypatch) -> None:
        clock = self

        class _Meta(type):
            def __instancecheck__(cls, obj):
                return isinstance(obj, RealDatetime)

        class FakeDatetime(RealDatetime, metaclass=_Meta):
            @classmethod
            def now(cls, tz=None):
                return RealDatetime.fromtimestamp(clock.time(), tz)

        # date.today() already asks time.time(); only datetime.now() reads the system clock directly.
        monkeypatch.setattr(time, "time", self.time)
        for name, module in list(sys.modules.items()):
            if name.split(".")[0] in ("bi_engine", "routes", "asistent", "main") and getattr(module, "datetime", None) is RealDatetime:
                monkeypatch.setattr(module, "datetime", FakeDatetime)


class App:
    """The real backend on its own empty folder. `restart()` closes it and opens the same records again."""

    def __init__(self, folder, monkeypatch, start: RealDatetime):
        monkeypatch.setenv("DUKAAN_DATA_DIR", str(folder))
        monkeypatch.setenv("DUKAAN_DB_PATH", str(folder / "shop.duckdb"))
        monkeypatch.setenv("DUKAAN_DISABLE_OS_HOOKS", "1")
        monkeypatch.setenv("SUBMISSION_MODE", "1")
        monkeypatch.delenv("DUKAAN_OP_DB_PATH", raising=False)
        monkeypatch.delenv("DUKAAN_OWNER_PIN", raising=False)
        import main

        assert str(folder) in os.environ["DUKAAN_DB_PATH"]
        monkeypatch.setattr(main, "RUNTIME_DIR", folder)
        self.main = main
        self.clock = Clock(start)
        self.clock.install(monkeypatch)
        self._open()

    def _open(self) -> None:
        self._context = TestClient(self.main.app, headers={"X-Dukaan-Token": self.main.LAUNCH_TOKEN})
        self.http = self._context.__enter__()

    def close(self) -> None:
        self._context.__exit__(None, None, None)

    def restart(self) -> None:
        self.close()
        self._open()

    @property
    def db(self):
        return self.main.op_store.conn

    def rows(self, sql, *args):
        with self.main.op_store._lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def get(self, path, **params):
        r = self.http.get(path, params=params)
        assert r.status_code == 200, (path, r.status_code, r.text)
        return r.json()

    def post(self, path, body, status=200):
        r = self.http.post(path, json=body)
        assert r.status_code == status, (path, r.status_code, r.text, body)
        return r.json()

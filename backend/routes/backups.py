"""Backup, and the owner's restore: list, read-only preview, then a restore that needs the PIN again."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import APIRouter, Body, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from bi_engine.backup import (
    BackupError,
    RestoreRecoveryError,
    backup_duckdb,
    describe_ledger,
    inspect_backup,
    restore_duckdb,
    scan_backups,
)
from bi_engine.maintenance import ShopBusy
from bi_engine.shop_ops import ShopOperationsService


class BackupRequest(BaseModel):
    extra_folder: Optional[str] = None


class RestoreRequest(BaseModel):
    """Extra fields are refused, so an assistant approval can never stand in for the owner's own confirmation."""

    model_config = ConfigDict(extra="forbid")

    filename: str
    set_id: str
    pin: str
    confirmed: bool = False


def create_backups_router(services: Callable[[], Any], require_owner: Callable[[Request], None]) -> APIRouter:
    router = APIRouter()

    def folder() -> Path:
        return services().RUNTIME_DIR / "backups"

    @router.post("/api/backup")
    async def create_backup(http_req: Request, request: Optional[BackupRequest] = Body(None)):
        require_owner(http_req)
        s = services()
        extra = Path(request.extra_folder) if (request and request.extra_folder) else None
        try:
            made = await s.maintenance.exclusive(
                "backup", lambda: backup_duckdb(s.ingestion_skill, folder(), s.op_store, extra_folder=extra)
            )
            return {"success": True, **made}
        except ShopBusy as e:
            raise HTTPException(status_code=409, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

    @router.get("/api/backups")
    def get_backups(http_req: Request):
        require_owner(http_req)
        return {"success": True, "folder": str(folder()), **scan_backups(folder())}

    @router.get("/api/backups/preview")
    def preview_backup(http_req: Request, filename: str = Query(..., max_length=200)):
        require_owner(http_req)
        s = services()
        try:
            chosen = inspect_backup(folder(), filename)
        except BackupError as e:
            raise HTTPException(status_code=400, detail=str(e))
        with s.op_store._lock:
            now = describe_ledger(s.op_store.conn)
        known = bool(chosen["shop_id"] and now["shop_id"])
        return {
            "success": True,
            **{k: chosen[k] for k in ("filename", "set_id", "created_at", "kind", "shop_name", "last_bill_date", "counts")},
            "same_shop": chosen["shop_id"] == now["shop_id"] if known else None,
            "current": {k: now[k] for k in ("shop_name", "last_bill_date", "counts")},
        }

    @router.post("/api/restore")
    async def restore_backup(http_req: Request, request: RestoreRequest):
        require_owner(http_req)
        s = services()
        if not request.confirmed:
            raise HTTPException(status_code=400, detail="NOT_CONFIRMED: The owner must confirm the restore.")
        if not s.auth_manager.pin_is_set:
            raise HTTPException(status_code=409, detail="PIN_NEEDED: Set an owner PIN before restoring.")
        try:
            s.auth_manager.check_pin(request.pin)
        except PermissionError as e:
            raise HTTPException(status_code=403, detail=str(e))

        def work():
            try:
                return restore_and_refresh()
            except RestoreRecoveryError as exc:
                # The HTTP caller may have gone away before rollback failed.
                s.close_shop(str(exc))
                raise

        def restore_and_refresh():
            done = restore_duckdb(
                folder(), request.filename, s.ingestion_skill, s.op_store, set_id=request.set_id,
                # Creates any table or column an older backup does not have, while it is still only a copy.
                upgrade=lambda store: ShopOperationsService(store, s.ingestion_skill),
            )
            try:
                s.after_restore()
            except Exception as exc:
                raise RestoreRecoveryError("Restored data needs a restart before use.") from exc
            return done

        try:
            done = await s.maintenance.exclusive("restore", work)
        except ShopBusy as e:
            raise HTTPException(status_code=409, detail=str(e))
        except RestoreRecoveryError as e:
            raise HTTPException(status_code=409, detail=f"UNSAFE: {e}")
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"success": True, "shop_scope": s._scope, **done}

    return router

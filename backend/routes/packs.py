"""Which kind of shop this is, and the extra details that kind needs."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from bi_engine.packs import pack_list, set_active_pack


class ActivePackIn(BaseModel):
    pack_id: str


def create_packs_router(services: Callable[[], Any], require_owner: Callable[[Request], None]) -> APIRouter:
    """`services()` returns an object with op_store (the main module)."""
    router = APIRouter()

    @router.get("/api/packs")
    async def packs_list():
        return {"success": True, **pack_list(services().op_store)}

    @router.post("/api/packs/active")
    async def packs_set_active(req: Request, body: ActivePackIn):
        require_owner(req)
        try:
            return {"success": True, **set_active_pack(services().op_store, body.pack_id)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return router

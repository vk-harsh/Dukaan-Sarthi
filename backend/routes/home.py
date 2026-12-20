"""Home and Hisaab: read-only numbers from real bills. Profit is sent to the owner only."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Query, Request

from bi_engine.home_summary import hisaab, home_summary


def create_home_router(services: Callable[[], Any], current_role: Callable[[Request], str]) -> APIRouter:
    """`services()` returns an object with shop_ops and ingestion_skill (the main module)."""
    router = APIRouter()

    # Plain `def`: FastAPI runs these in a worker thread, so a long history never holds up a bill being saved.
    @router.get("/api/home")
    def home():
        return {"success": True, **home_summary(services().shop_ops)}

    @router.get("/api/hisaab")
    def hisaab_report(req: Request, days: int = Query(30, ge=1, le=366)):
        s = services()
        return {
            "success": True,
            **hisaab(s.shop_ops, s.ingestion_skill, days, include_profit=current_role(req) == "owner"),
        }

    return router

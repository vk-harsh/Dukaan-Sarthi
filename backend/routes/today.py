"""Predictions and today's jobs. Shapes: TodayJobs and SalesForecast in desktop/src/api/contract.ts."""

from __future__ import annotations

from typing import Any, Callable, Literal

from fastapi import APIRouter, Query, Request

from bi_engine.backup import list_backups
from bi_engine.sales_forecast import forecast_sales
from bi_engine.today import today_jobs

Lang = Literal["hinglish", "hi", "en"]


def create_today_router(services: Callable[[], Any], current_role: Callable[[Request], str]) -> APIRouter:
    """`services()` returns an object with shop_ops and RUNTIME_DIR (the main module)."""
    router = APIRouter()

    # Plain `def`: FastAPI runs these in a worker thread, so a big shop never holds up the bill counter.
    @router.get("/api/home/jobs")
    def home_jobs(req: Request, lang: Lang = "hinglish"):
        s = services()
        backups = list_backups(s.RUNTIME_DIR / "backups")
        last_backup_at = backups[0]["modified"] if backups else None
        return {"success": True, **today_jobs(s.shop_ops, current_role(req) == "owner", lang, last_backup_at)}

    @router.get("/api/forecast/sales")
    def sales_forecast(days: int = Query(7, ge=1, le=14), lang: Lang = "hinglish"):
        return {"success": True, **forecast_sales(services().shop_ops.op_store, days, lang)}

    return router

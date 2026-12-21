"""Predictions, model evaluation, product demand, business insights, and today's jobs."""

from __future__ import annotations

from typing import Any, Callable, Literal

from fastapi import APIRouter, Query, Request

from bi_engine.backup import list_backups
from bi_engine.bi_insights import generate_bi_insights
from bi_engine.demand_inventory import compute_product_demand
from bi_engine.forecast_eval import ForecastCache
from bi_engine.sales_forecast import forecast_sales
from bi_engine.today import today_jobs

Lang = Literal["hinglish", "hi", "en"]


def create_today_router(services: Callable[[], Any], current_role: Callable[[Request], str]) -> APIRouter:
    """`services()` returns an object with shop_ops, ingestion_skill and RUNTIME_DIR (the main module)."""
    router = APIRouter()
    _caches: dict[str, ForecastCache] = {}

    def _cache_for(runtime_dir: Any) -> ForecastCache:
        key = str(runtime_dir)
        cache = _caches.get(key)
        if cache is None:
            cache = ForecastCache(cache_path=runtime_dir / "cache" / "forecast_meta.json")
            _caches[key] = cache
        return cache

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

    @router.get("/api/forecast/evaluate")
    def forecast_evaluate(
        horizon: int = Query(7, ge=1, le=30),
        lang: Lang = "en",
        start_from_tomorrow: bool = Query(False),
    ):
        s = services()
        cache = _cache_for(s.RUNTIME_DIR)
        return {
            "success": True,
            **cache.get_or_compute(
                s.shop_ops.op_store,
                horizon=horizon,
                lang=lang,
                start_from_tomorrow=start_from_tomorrow,
            ),
        }

    @router.get("/api/demand/products")
    def demand_products(
        window_days: int = Query(90, ge=7, le=365),
        lead_time_days: int = Query(3, ge=1, le=60),
        cover_days: int = Query(7, ge=1, le=90),
        lang: Lang = "en",
    ):
        return {
            "success": True,
            **compute_product_demand(
                services().shop_ops.op_store,
                window_days=window_days,
                lead_time_days=lead_time_days,
                cover_days=cover_days,
                lang=lang,
            ),
        }

    @router.get("/api/insights/business")
    def business_insights(req: Request, lang: Lang = "en"):
        s = services()
        return {
            "success": True,
            **generate_bi_insights(
                s.shop_ops,
                ingestion=getattr(s, "ingestion_skill", None),
                include_profit=current_role(req) == "owner",
                lang=lang,
            ),
        }

    return router

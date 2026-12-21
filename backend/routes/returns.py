"""Open one bill, and return some of its items. Returning is owner only: money leaves the drawer."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from bi_engine.returns import ReturnService


class ReturnItemIn(BaseModel):
    line_no: int
    quantity: float
    restock: bool = True


class ReturnPreviewIn(BaseModel):
    items: List[ReturnItemIn] = Field(min_length=1)
    refund_mode: str = "cash"


class ReturnIn(ReturnPreviewIn):
    reason: str = ""
    confirmed: bool = False
    idempotency_key: Optional[str] = None


def create_returns_router(services: Callable[[], Any], require_owner: Callable[[Request], None]) -> APIRouter:
    router = APIRouter()

    def run(fn: Callable[[ReturnService], Dict[str, Any]]) -> Dict[str, Any]:
        try:
            return {"success": True, **fn(ReturnService(services().shop_ops))}
        except ValueError as exc:
            raise HTTPException(status_code=409 if str(exc).startswith("SAVE_CONFLICT:") else 400, detail=str(exc)) from exc

    @router.get("/api/bills/{invoice_no}")
    async def bill_detail(invoice_no: str):
        return run(lambda r: {"bill": r.get_bill(invoice_no)})

    @router.post("/api/bills/{invoice_no}/returns/preview")
    async def return_preview(invoice_no: str, req: Request, body: ReturnPreviewIn):
        require_owner(req)
        return run(lambda r: r.preview(invoice_no, **body.model_dump()))

    @router.post("/api/bills/{invoice_no}/returns")
    async def return_commit(invoice_no: str, req: Request, body: ReturnIn):
        require_owner(req)

        def work(r: ReturnService) -> Dict[str, Any]:
            saved = r.commit(invoice_no, **body.model_dump())
            services().live_analytics.sync(invoice_no, saved.pop("product_ids"))
            return {"bill_return": saved}

        return run(work)

    return router

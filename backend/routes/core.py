"""
Products, stock, suppliers, purchases and khata balances.

Money is rupees and quantity is a plain number in every request and response. Field names are fixed by
docs/CONTRACT.md and desktop/src/api/contract.ts; tests/test_connected_core.py fails if they drift apart.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field


class ProductPatch(BaseModel):
    product_name: Optional[str] = None
    sku: Optional[str] = None
    barcode: Optional[str] = None
    category: Optional[str] = None
    unit: Optional[str] = None
    hsn: Optional[str] = None
    gst_rate: Optional[float] = None
    unit_price: Optional[float] = None
    cost_price: Optional[float] = None
    mrp: Optional[float] = None
    reorder_level: Optional[float] = None
    track_stock: Optional[bool] = None
    attributes: Optional[Dict[str, Any]] = None


class ProductIn(ProductPatch):
    product_name: str
    opening_stock: float = 0.0


class StockCountIn(BaseModel):
    counted_stock: float
    reason: str


class ImportIn(BaseModel):
    table_name: str
    include_stock: bool = True


class SupplierIn(BaseModel):
    name: str
    mobile: str = ""
    gstin: str = ""
    address: str = ""


class SupplierPaymentIn(BaseModel):
    amount: float
    payment_mode: str = "cash"
    note: str = ""
    confirmed: bool = False
    idempotency_key: Optional[str] = None


class PurchaseItemIn(BaseModel):
    product_id: Optional[int] = None
    product_name: str = ""
    quantity: float
    unit_cost: float
    gst_rate: Optional[float] = None
    unit_price: Optional[float] = None
    mrp: Optional[float] = None
    unit: Optional[str] = None
    category: Optional[str] = None
    hsn: Optional[str] = None
    barcode: Optional[str] = None
    sku: Optional[str] = None
    attributes: Optional[Dict[str, Any]] = None


class PurchaseIn(BaseModel):
    items: List[PurchaseItemIn] = Field(min_length=1)
    supplier_id: Optional[int] = None
    supplier_name: str = ""
    bill_no: str = ""
    paid_amount: float = 0.0
    payment_mode: str = "cash"
    cost_includes_gst: bool = False
    confirmed: bool = False
    idempotency_key: Optional[str] = None


class ReasonIn(BaseModel):
    reason: str


class CustomerPatch(BaseModel):
    name: Optional[str] = None
    mobile: Optional[str] = None
    address: Optional[str] = None
    note: Optional[str] = None


class OpeningIn(BaseModel):
    opening_balance: float
    business_date: Optional[str] = None


def _import_columns(columns: List[str]) -> Dict[str, Optional[str]]:
    """Match an imported file's column names to product fields."""
    have = {c.lower(): c for c in columns}

    def pick(*names: str) -> Optional[str]:
        return next((have[n] for n in names if n in have), None)

    return {
        "product_name": pick("product_name", "product", "item_name", "item", "particulars"),
        "category": pick("category", "group", "dept"),
        "sku": pick("sku", "item_code", "product_code"),
        "barcode": pick("barcode", "ean", "upc"),
        "hsn": pick("hsn", "hsn_code"),
        "unit": pick("unit", "uom"),
        "unit_price": pick("unit_price", "selling_price", "sale_price", "price", "rate"),
        "cost_price": pick("cost_price", "purchase_price", "cost"),
        "mrp": pick("mrp"),
        "gst_rate": pick("gst_rate", "gst_pct", "gst"),
        "reorder_level": pick("reorder_level", "min_stock"),
        "opening_stock": pick("stock", "current_stock", "stock_qty", "qty_in_hand"),
        "_date": pick("date", "bill_date", "order_date"),
    }


def create_core_router(
    services: Callable[[], Any], require_owner: Callable[[Request], None], current_role: Callable[[Request], str]
) -> APIRouter:
    """`services()` returns an object with shop_ops, purchases, live_analytics and ingestion_skill (the main module)."""
    router = APIRouter()

    def run(fn: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
        try:
            return {"success": True, **fn()}
        except ValueError as exc:
            raise HTTPException(status_code=409 if str(exc).startswith("SAVE_CONFLICT:") else 400, detail=str(exc)) from exc

    def is_owner(req: Request) -> bool:
        return current_role(req) == "owner"

    # ---- products and stock
    @router.get("/api/products")
    async def products_list(req: Request, q: str = "", limit: int = Query(5000, ge=1, le=20000)):
        inv = services().shop_ops.inventory
        return {"success": True, "products": inv.list_products(q, include_cost=is_owner(req), limit=limit)}

    @router.post("/api/products")
    async def products_create(req: Request, body: ProductIn):
        require_owner(req)
        s = services()

        def work() -> Dict[str, Any]:
            product = s.shop_ops.inventory.create_product(body.model_dump(exclude_none=True))
            s.live_analytics.sync(product_ids=[product["id"]])
            return {"product": product}

        return run(work)

    @router.post("/api/products/import")
    async def products_import(req: Request, body: ImportIn):
        """Turn an imported file into the shop's product list. Products that already exist are left alone."""
        require_owner(req)
        s = services()

        def work() -> Dict[str, Any]:
            if body.table_name not in s.ingestion_skill.list_tables() or body.table_name in ("shop_sales", "shop_stock"):
                raise ValueError("Choose an imported file first.")
            types = {c["name"]: c["type"] for c in s.ingestion_skill.get_table_schema(body.table_name)}
            cols = _import_columns(list(types))
            date_col = cols.pop("_date")
            name_col = cols.pop("product_name")
            if not name_col:
                raise ValueError("This file has no product name column.")
            if not body.include_stock:
                cols["opening_stock"] = None
            order = f' ORDER BY "{date_col}"' if date_col else ""

            def value(field: str, col: str) -> str:
                # A code column with blank cells arrives as decimals: 8901234567890.0
                if field in ("sku", "barcode", "hsn") and types[col] == "DOUBLE":
                    return f'TRY_CAST("{col}" AS BIGINT)'
                return f'"{col}"'

            picks = [
                f'LAST({value(field, col)}{order}) FILTER (WHERE "{col}" IS NOT NULL) AS {field}' for field, col in cols.items() if col
            ]
            rows = s.ingestion_skill.execute_query(
                f'SELECT TRIM(CAST("{name_col}" AS VARCHAR)) AS product_name{"".join(", " + p for p in picks)} '
                f'FROM "{body.table_name}" WHERE "{name_col}" IS NOT NULL GROUP BY 1 ORDER BY 1'
            )
            for r in rows:
                r["opening_stock"] = max(0.0, float(r.get("opening_stock") or 0))
            result = s.shop_ops.inventory.import_rows(rows)
            result.pop("created_ids")
            s.live_analytics.rebuild()
            return result

        return run(work)

    @router.patch("/api/products/{product_id}")
    async def products_update(product_id: int, req: Request, body: ProductPatch):
        require_owner(req)
        s = services()

        def work() -> Dict[str, Any]:
            # exclude_unset keeps "clear the MRP" (null) different from "MRP not sent".
            product = s.shop_ops.inventory.update_product(product_id, body.model_dump(exclude_unset=True))
            s.live_analytics.sync(product_ids=[product_id])
            return {"product": product}

        return run(work)

    @router.delete("/api/products/{product_id}")
    async def products_remove(product_id: int, req: Request):
        require_owner(req)
        s = services()

        def work() -> Dict[str, Any]:
            result = s.shop_ops.inventory.remove_product(product_id)
            s.live_analytics.sync(product_ids=[product_id])
            return result

        return run(work)

    @router.post("/api/products/{product_id}/stock-count")
    async def products_stock_count(product_id: int, req: Request, body: StockCountIn):
        require_owner(req)
        s = services()

        def work() -> Dict[str, Any]:
            result = s.shop_ops.inventory.set_counted_stock(product_id, body.counted_stock, body.reason)
            s.live_analytics.sync(product_ids=[product_id])
            return result

        return run(work)

    @router.get("/api/products/{product_id}/movements")
    async def products_movements(product_id: int, limit: int = Query(100, ge=1, le=1000)):
        return {"success": True, "movements": services().shop_ops.inventory.movements(product_id, limit)}

    @router.get("/api/stock/status")
    async def stock_status(req: Request):
        return {"success": True, **services().shop_ops.inventory.stock_status(include_cost=is_owner(req))}

    # ---- suppliers and purchases (owner only: they reveal cost prices)
    @router.get("/api/suppliers")
    async def suppliers_list(req: Request):
        require_owner(req)
        return {"success": True, "suppliers": services().purchases.list_suppliers()}

    @router.post("/api/suppliers")
    async def suppliers_create(req: Request, body: SupplierIn):
        require_owner(req)
        return run(lambda: {"supplier": services().purchases.create_supplier(**body.model_dump())})

    @router.post("/api/suppliers/{supplier_id}/payments")
    async def suppliers_pay(supplier_id: int, req: Request, body: SupplierPaymentIn):
        require_owner(req)
        return run(
            lambda: services().purchases.pay_supplier(
                supplier_id, body.amount, body.payment_mode, body.note, body.confirmed, body.idempotency_key
            )
        )

    @router.get("/api/purchases")
    async def purchases_list(req: Request, limit: int = Query(50, ge=1, le=500)):
        require_owner(req)
        return {"success": True, "purchases": services().purchases.list_purchases(limit)}

    @router.get("/api/purchases/{purchase_id}")
    async def purchases_get(purchase_id: int, req: Request):
        require_owner(req)
        return run(lambda: {"purchase": services().purchases.get_purchase(purchase_id)})

    @router.post("/api/purchases")
    async def purchases_commit(req: Request, body: PurchaseIn):
        require_owner(req)
        s = services()

        def work() -> Dict[str, Any]:
            data = body.model_dump()
            data["items"] = [i.model_dump(exclude_none=True) for i in body.items]
            result = s.purchases.commit_purchase(**data)
            s.live_analytics.sync(product_ids=[i["product_id"] for i in result["items"]])
            return {"purchase": result}

        return run(work)

    @router.post("/api/purchases/{purchase_id}/cancel")
    async def purchases_cancel(purchase_id: int, req: Request, body: ReasonIn):
        require_owner(req)
        s = services()

        def work() -> Dict[str, Any]:
            result = s.purchases.cancel_purchase(purchase_id, body.reason)
            s.live_analytics.sync(product_ids=result.pop("product_ids"))
            return result

        return run(work)

    # ---- khata
    @router.get("/api/khata/balances")
    async def khata_balances():
        return {"success": True, "balances": services().shop_ops.khata_balances()}

    @router.get("/api/khata/account")
    async def khata_account(customer: str):
        return run(lambda: services().shop_ops.khata_account(customer))

    @router.patch("/api/customers/{customer_id}")
    async def customers_update(customer_id: int, req: Request, body: CustomerPatch):
        require_owner(req)
        return run(lambda: {"customer": services().shop_ops.update_customer(customer_id, body.model_dump(exclude_unset=True))})

    # ---- daybook
    @router.get("/api/daybook/status")
    async def daybook_status(business_date: Optional[str] = None):
        return run(lambda: services().shop_ops.daybook_status(business_date))

    @router.post("/api/daybook/opening")
    async def daybook_opening(req: Request, body: OpeningIn):
        require_owner(req)
        return run(lambda: services().shop_ops.set_opening(body.opening_balance, body.business_date))

    return router

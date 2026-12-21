# Shared contract: connected core

Every screen and every backend feature uses these names. The exact fields live in
[`desktop/src/api/contract.ts`](../desktop/src/api/contract.ts); import types from there and do not redeclare them.
`backend/tests/test_connected_core.py` compares that file with real responses, so a rename on one side fails the tests.

## Rules

- Money is in **rupees** (`61.5`) in the API. The database keeps whole paise.
- Quantity is a plain number (`2.5`). The database keeps whole thousandths.
- `*_at` is Unix seconds. `business_date` is `YYYY-MM-DD`.
- The product name field is always `product_name`. Never `item`, `name` or `product`.
- `null` means unknown. Show "—"; never invent a price, GST rate or stock figure.
- Errors are `{"detail": "..."}`: 400 = the user can fix it (show the text), 403 = owner only.
- Anything that writes money or stock from a draft needs `confirmed: true`.
- Send one `idempotency_key` per bill or purchase form, and keep it when retrying. When a replay answers with something else than what is on screen, the form keeps its contents and takes a new key.
- `/health` returns `shop_scope`, the name of the records that are open. Send it back as `X-Dukaan-Shop`. It changes with a restore, and a write with an old scope is refused with 409 `SHOP_CHANGED`.
- During a backup other requests wait. During a restore writes get 423 `BUSY`: nothing was saved.

## What one action changes

Each row is one transaction: all of it is saved, or none of it.

| Action | Stock | Khata | Daybook | Supplier dues |
|---|---|---|---|---|
| Bill: cash, UPI, bank | down | – | money in, same mode | – |
| Bill: udhaar | down | full amount | – | – |
| Bill: `amount_paid` below total | down | the rest | paid part | – |
| Cancel a bill | back up | reversed | reversed | – |
| Return some items | back up, unless `restock: false` | unpaid part of that bill reduced first | the rest out | – |
| Purchase | up, average cost updated | – | paid part out | unpaid part |
| Cancel a purchase | back down | – | – | reduced; paid money becomes an advance |
| Supplier payment | – | – | money out | reduced |
| Customer pays udhaar (`POST /api/daybook/entry`, `category: udhaar_received`, `party_name`) | – | reduced | money in | – |

Screens must not post the khata or daybook entry themselves after saving a bill. That would count it twice.

- Udhaar needs a real customer name; "Walk-in" is refused.
- Selling more than the recorded stock is allowed and returns `stock_warnings`. The counter never stops.
- After the day is closed, new bills and udhaar payments go to the next day's `business_date`. Other daybook entries are refused.
- Khata entries belong together by customer name (ignoring case and outer spaces). A customer's name can change only before the first entry.
- Sales figures are net: a bill counts as `total - returned`. In SQL, `bills.total_paise - bills.returned_paise`.
- `undo` in khata refuses entries that belong to a bill (cancel the bill instead) or to a daybook payment (its cash would stay behind).
- Closing a day twice with the same figures is harmless; different figures are refused until the day is reopened with a reason.
- MRP on the product always wins over an `mrp` sent in the request.

## Endpoints

| Endpoint | Who | Returns |
|---|---|---|
| `GET /api/products?q=&limit=` | all | `products: Product[]` |
| `POST /api/products` (+ `opening_stock`) | owner | `product: Product` |
| `PATCH /api/products/{id}` (only the changed fields; `null` clears) | owner | `product: Product` |
| `DELETE /api/products/{id}` (hides it; history stays) | owner | `removed, id` |
| `POST /api/products/{id}/stock-count` `{counted_stock, reason}` | owner | `id, stock, change` |
| `GET /api/products/{id}/movements` | all | `movements: StockMovement[]` |
| `POST /api/products/import` `{table_name, include_stock}` | owner | `created, skipped_existing, errors` |
| `GET /api/stock/status` | all | `StockStatus` |
| `GET` / `POST /api/suppliers` | owner | `suppliers: Supplier[]` / `supplier: {id, name}` |
| `POST /api/suppliers/{id}/payments` `{amount, payment_mode, note, confirmed, idempotency_key}` | owner | `paid, supplier_id, balance_due` |
| `GET /api/purchases`, `GET /api/purchases/{id}` | owner | `purchases` / `purchase: Purchase` |
| `POST /api/purchases` | owner | `purchase: Purchase` + `new_products, idempotent_replay` |
| `POST /api/purchases/{id}/cancel` `{reason}` | owner | `cancelled, id` |
| `GET /api/khata/balances` | all | `balances: KhataBalance[]` |
| `GET /api/khata/account?customer=` (an unknown name gives an empty account) | all | `KhataAccount` |
| `GET` / `POST /api/customers` `{name, mobile, address?, note?, confirmed}` | all | `customers: Customer[]` / `Customer` |
| `PATCH /api/customers/{id}` (only the changed fields) | owner | `customer: Customer` |
| `DELETE /api/customers/{id}` (hides the contact; khata stays) | owner | `deleted, id` |
| `POST /api/daybook/entry` `{direction, amount, mode, category, party_name?, note?, confirmed, idempotency_key?}` | all | the entry + `khata_entry_id, idempotent_replay` |
| `GET /api/daybook/summary?business_date=&opening_balance=` | all | `Daybook` |
| `GET /api/daybook/status?business_date=` | all | `DaybookStatus` |
| `POST /api/daybook/opening` `{opening_balance, business_date?}` | owner | `DaybookStatus` |
| `POST /api/daybook/close` `{business_date, opening_balance, counted_cash}` | owner | `closed, business_date, expected_cash, counted_cash, difference` |
| `POST /api/daybook/reopen` `{business_date?, reason}` | owner | `reopened, business_date, reason` |
| `POST /api/backup` | owner | `backup_file, size_bytes, table_counts` |
| `GET /api/backups` | owner | `folder, backups[], skipped[]` (only whole sets are offered) |
| `GET /api/backups/preview?filename=` | owner | what is in the set, `set_id`, and what is in the shop now. Changes nothing |
| `POST /api/restore` `{filename, set_id, pin, confirmed}` | owner + PIN again | `shop_scope, safety_backup_file`. No other field is accepted |
| `GET /api/saves/lookup?kind=&key=&role=&scope=` | same role | `found, reference, customer, amount, cancelled` |
| `GET /api/bills/catalog` | all | `items: CatalogItem[]` |
| `POST /api/bills/draft` `{text, active_table}` | all | `BillDraft` |
| `POST /api/bills/commit` | all | `BillSaved` |
| `GET /api/bills?limit=` | all | `bills: Bill[]` |
| `GET /api/bills/{invoice_no}` | all | `bill: BillDetail` |
| `POST /api/bills/{invoice_no}/returns/preview` `{items[{line_no, quantity, restock?}], refund_mode}` | owner | `ReturnAmounts` |
| `POST /api/bills/{invoice_no}/returns` (same + `reason, confirmed, idempotency_key`) | owner | `bill_return: BillReturn` |
| `POST /api/bills/{invoice_no}/cancel` `{reason}` | owner | `cancelled, invoice_no, reason` |

`POST /api/purchases` body: `items[{product_id or product_name, quantity, unit_cost, gst_rate?, unit_price?, mrp?, category?, unit?}]`,
`supplier_id` or `supplier_name`, `bill_no`, `paid_amount`, `payment_mode`, `cost_includes_gst`, `confirmed`, `idempotency_key`.
Unknown product names are created. A shop without a GSTIN has GST included in its cost price.

## Wave 2 endpoints

`lang` is `hinglish` (default) or `hi`; the server writes the sentences in that one language.

| Endpoint | Who | Returns |
|---|---|---|
| `GET /api/home` | all | `HomeSummary` |
| `GET /api/home/jobs?lang=` | all | `TodayJobs` |
| `GET /api/hisaab?days=30` | all; profit for owner only | `Hisaab` |
| `GET /api/forecast/sales?days=7&lang=` | all | `SalesForecast` |
| `GET /api/packs` | all | `PackList` |
| `POST /api/packs/active` `{pack_id}` | owner | `PackList` |

Forecast `days` starts today, or tomorrow once today's daybook is closed. `history` never includes an unfinished today.

A screen must still work when one of these fails: show the rest, and say plainly what is missing.

## Look and words

Use `desktop/src/ui/kit.tsx` for buttons, cards, inputs, notices, empty states and money.

- One big number per screen. Everything else is smaller.
- Plain solid surfaces. No glass, blur, gradients or movement on hover.
- Text is 16px; 14px only for labels. Buttons are at least 44px high.
- One language at a time through `pick(uiLang, hinglish, hi)`.
- Words a shopkeeper uses: maal, bill, udhaar, galla, hisaab. Never: immutable, ledger, POS, WAL, SQL, sync, velocity.
- Red only for what must be done today.
- A chart's title says its conclusion ("Shaam 6 se 8 sabse zyada bikri"), and every chart leads to an action.
- Show stock as days left, not only units. Sorted horizontal bars, never pies.
- Every control works from the keyboard and has a visible label and a `data-sarthi-id` like `maal.stock.search`.
- Must fit 1280x720 and 1024x768 with no sideways scrolling.

## Business packs

Pack-specific fields (size, colour, IMEI, expiry, warranty) go in `Product.attributes`. Do not add columns for them.
`attributes` is replaced as a whole on `PATCH`, so send the complete object.

## Charts, questions and forecasts

Two live DuckDB tables hold the shop's own data and work with every existing `/api/ml/*` and question endpoint:

- `shop_sales`: one row per bill line. `date, invoice_no, product_name, category, customer_name, payment_mode, quantity,
  unit_price, gst_rate, total_amount, stock, reorder_level, mrp, cost_price, profit_amount`. Cancelled bills are left out and
  returned items are taken off the original line.
- `shop_stock`: one row per product. `product_name, category, unit, stock, reorder_level, unit_price, mrp, cost_price`.

They appear after the first bill and the first product. SQLite is the source of truth: never write to these tables.
New write paths must call `live_analytics.sync(invoice_no, product_ids)` after saving.

`stock_status` and any prediction must show `low_confidence` (fewer than 14 days of bills) in plain words.

## Known limits

- A bill with returned items cannot be cancelled; return the remaining items instead.
- Cancelling a purchase does not change the average cost back.
- One shop, one stock location. No batch or serial-number stock yet.

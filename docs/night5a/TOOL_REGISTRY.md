# Dukaan Sarthi · Night 5A Allowlisted Tool Registry

All assistant data and prediction requests execute exclusively through `backend/asistent/tool_registry.py` (`DEFAULT_TOOL_REGISTRY`). Arbitrary SQL, shell commands, dynamic imports, and filesystem paths are rejected with `UNKNOWN_TOOL` or `INVALID_TOOL_ARGS`.

## Registered Tools

| Tool Name | Risk Category | Allowed Roles | Allowed Args | Backing Service |
| --- | :---: | --- | --- | --- |
| `get_today_summary` | 1 | `owner`, `staff` | `metric` | `bi_engine.home_summary.home_summary` |
| `get_yesterday_sales` | 1 | `owner`, `staff` | _(none)_ | SQLite `bills` (cancelled excluded) |
| `get_last_week_sales` | 1 | `owner`, `staff` | _(none)_ | `bi_engine.home_summary.hisaab(days=7)` |
| `get_top_products` | 1 | `owner`, `staff` | `limit`, `days` | `bi_engine.home_summary.hisaab` |
| `get_owner_profit` | 5 | **`owner` only** | `days` | `bi_engine.home_summary.hisaab(include_profit=True)` |
| `get_low_stock_products` | 1 | `owner`, `staff` | _(none)_ | `inventory.stock_status()` |
| `get_outstanding_credit` | 1 | `owner`, `staff` | _(none)_ | `shop_ops.khata_ageing()` |
| `get_credit_ageing` | 1 | `owner`, `staff` | _(none)_ | `shop_ops.khata_ageing()` (FIFO integer-paise) |
| `get_sales_forecast` | 1 | `owner`, `staff` | `horizon`, `start_from_tomorrow` | `forecast_eval.ForecastCache` |
| `get_forecast_evaluation` | 1 | `owner`, `staff` | `horizon` | `forecast_eval.ForecastCache` |
| `get_product_demand` | 1 | `owner`, `staff` | `focus` | `demand_inventory.compute_product_demand` |
| `get_business_insights` | 1 | `owner`, `staff` | _(none)_ | `bi_insights.generate_bi_insights` |

## Safety Invariants

- **Staff isolation**: `GET /api/assistant/tools` omits `get_owner_profit` for staff sessions, and `ToolRegistry.execute()` rejects staff attempts with `PERMISSION_REQUIRED`.
- **No direct mutations**: None of these tools modify database tables, bills, inventory, or customer credit.
- **No fabricated numbers**: Insufficient history returns `INSUFFICIENT_HISTORY` with the localized explanation from `forecast_eval.py`.
- **Argument scrubbing**: Unexpected argument keys and values containing SQL write keywords (`DROP`, `DELETE`, `TRUNCATE`, `ALTER`, `INSERT`, `UPDATE`, `PRAGMA`, `ATTACH`) or path patterns (`win.ini`, `/etc/`, `../`) are rejected immediately.

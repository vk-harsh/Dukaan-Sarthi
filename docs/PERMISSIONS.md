# Owner vs Staff Permissions Matrix (`docs/PERMISSIONS.md`)

Role is enforced strictly from the server-side session (`X-Dukaan-Session`), never from a client query/body override without PIN authentication (`scrypt` + lockout).

| Action / Endpoint | Owner | Staff | Enforcement |
|---|---:|---:|---|
| Create & confirm bill (`POST /api/bills/commit`) | Allowed | Allowed | Open POS workflow |
| Print bill (`GET /api/bills/{inv}/print`) | Allowed | Allowed | Prints confirmed bills only; reprint stamped `DUPLICATE` |
| Add/parse customer (`POST /api/customers*`) | Allowed | Allowed | Draft confirmation required |
| Soft-delete customer (`DELETE /api/customers/{id}`) | Allowed | **403 Denied** | `_require_owner` + audit log |
| Record khata entry (`POST /api/khata/commit`) | Allowed | Allowed | Confirmation + idempotency key |
| Record daybook cash in/out (`POST /api/daybook/entry`) | Allowed | Allowed | Requires open business day |
| Close or reopen day (`POST /api/daybook/close`, `reopen`) | Allowed | **403 Denied** | `_require_owner` + reason logged |
| Cancel bill (`POST /api/bills/{inv}/cancel`) | Allowed | **403 Denied** | `_require_owner` (bills immutable) |
| Price change <= 5% (`POST /api/pricing/adjust`) | Allowed | Allowed | Guarded threshold check |
| Price change > 5% (`POST /api/pricing/adjust`) | Allowed | **403 Denied** | Prevents unauthorized discounting |
| View `cost_price`, `profit`, `margin` (`/api/query`, `/api/explain`, `/api/nl2sql`, `/api/ml/*`, `/api/insights`) | Allowed | **403 / Redacted** | SQL guard + recursive `redact_sensitive_fields` |
| Edit shop profile or assistant name (`POST /api/shop/profile`) | Allowed | **403 Denied** | `_require_owner` |
| Change hardware setup, plan, or activate licence (`POST /api/system/setup`, `/api/license/activate`) | Allowed | **403 Denied** | `_require_owner` |
| Create/list/restore backups (`POST /api/backup`, `/api/backups`, `/api/restore`) | Allowed | **403 Denied** | `_require_owner` |
| Switch to owner (`POST /api/auth/role`) | Allowed (with PIN) | Refused without PIN | Salted `scrypt` + 5-attempt lockout. The role survives a restart |
| Set or change the owner PIN (`POST /api/auth/pin`) | Allowed (changing needs the current PIN) | **403 Denied** | No built-in PIN. Switching to staff is refused until one is set |
| Reset a forgotten PIN (`POST /api/auth/pin/reset`) | Recovery code | Recovery code | Code is shown once and stored hashed; same lockout |

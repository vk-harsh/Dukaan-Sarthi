# Night 9A — Save recovery and review regressions

Local branch codex/night9a-save-recovery, base 2f1bd26, code commits eab1e9a and 960c3a6. No installer was rebuilt. The Night 8 installer predates these fixes.

## What changed

- An explicitly cleared bill gets a new transaction key. Pending saves track the submitted form revision. Resolving an earlier receipt clears only the matching draft. Changed uncertain submissions have to be checked before resubmission. The server rejects conflicting replays on billing, customer credit and payments. Matching retries stay idempotent.
- Open outcomes are stored by operation in local browser storage, filtered by shop and role. A new window can check an unresolved operation after the old one closes. This requires working local storage and the same application profile. The unresolved summary can contain a customer name and amount. It is removed on resolution or dismissal. No API credentials are stored there.
- Backup and restore workers keep the maintenance gate until they exit, including after the waiting request is cancelled. Recovery errors close the shop even if the caller is gone.
- The assistant asks for digits for ambiguous English money phrases such as “three fifty”. Explicit payment-from and credit-account phrases use the reviewed Khata draft path.
- Daily sales forecasting now subtracts a return on its own business date, using the original sale's payment category for attribution. A ₹200 sale remains ₹200 in earlier training history after a ₹100 refund today. Today shows a ₹100 subtraction. This is distinct from invoice-based accounting reports. Product demand and historical cancellations still require a separate as-of audit in 9B.
- Home browser tests wait for outstanding API reads before changing pages. The request failure listener stays active.

## Verification

Final source was compared byte for byte with the changed files in the disposable test clone. Synthetic shops only.

- Full repository backend suite passed 626 tests with 13 warnings in 240.71 seconds. Two extra independent review probes outside the repository suite were excluded from collection. Their assertions are covered by backend/tests/test_night9a_recovery.py.
- Web build including TypeScript, Electron build, lint, translation checker and git diff --check passed. Vite still warns about the roughly 501 kB charts chunk.
- All 22 browser configurations passed on final code. Use docs/night7a/HANDOFF_7B.md plus uncertain_saves, shopkeeper_demo, night8_saves, night8_language, night8_restore and night8_demo. The last requires E2E_SEED_DAYS=90. Home flows passed twice during this work. An earlier Night 7A browser assertion expected a repeat submission to discover the earlier save. It now checks records explicitly before saving the changed amount and still verifies both entries total ₹299.
- Independent original browser probes reproduced the expected fixes. Two same-price products generated separate ₹100 invoices, checking the earlier receipt preserved the ₹30 replacement, and a fresh window showed one unresolved save without creating another bill.
- An initial new restore test attempted a write before the worker finished. It correctly received ShopBusy. The final test waits for completion through the read gate before checking that writes resume.

## Limits and next steps

Repeat the lost-response scenarios after a full packaged restart. No clean Windows install, live cloud model, physical microphone, printer or low-memory machine was tested here. Use synthetic data for the demo. Existing releases are unchanged. Do not claim general language accuracy or leakage-free backtesting from these focused regressions. Night 9B should validate cancellations, product demand and multilingual behavior on independent examples and update forecast benchmarks. Night 9C should package a new version.

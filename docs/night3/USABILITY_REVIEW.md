# Dukaan Sarthi · Night 3 Simulated First-Time Shopkeeper Walkthrough

> [!NOTE]
> This is an **automated simulated walkthrough** executed via Playwright (`desktop/e2e/professional_ui_e2e.mjs`) in an isolated clean `DUKAAN_DATA_DIR`, complemented by visual screenshot inspection. It is **not** human shopkeeper user research.

## Steps Exercised (1–18)
1. **Open application** — Clean start with `"Welcome! Start here"` onboarding Card, Add Inventory, Create First Bill, and `"Try sample data"` actions (no empty zero-filled charts).
2. **Choose English** — Switched via More menu (`lang.en`) and persisted across reload (`document.documentElement.lang === 'en'`).
3. **Select shop type** — Verified `PackPicker` in Settings renders translated English shop types (`Any kind of shop`, `Grocery / General store`, `Clothing shop`, `Mobile / Electronics`).
4. **Enter shop details** — Saved shop name (`Walkthrough Kirana`) via `/api/shop/profile`; shop name now appears immediately beneath `Dukaan Sarthi` in the Sidebar.
5. **Add products** — Created `Atta 5kg` (₹240 sale, ₹200 cost, 10 opening stock, reorder 3).
6. **Record a purchase** — Verified purchase flow in `maal_e2e.mjs` (46/46 passing).
7. **Create cash bill** — 2 × `Atta 5kg` = ₹480 saved cleanly.
8. **Create UPI bill** — 1 × `Atta 5kg` = ₹240 saved cleanly.
9. **Create credit bill** — 1 × `Atta 5kg` = ₹240 recorded under `Ramesh Demo`.
10. **Receive customer repayment** — ₹100 cash repayment posted to `daybook` (`udhaar_received`) reducing due cleanly.
11. **Process return** — Verified in `billing_e2e.mjs` (45/45 passing) and `seed_demo_shop.py` (10 returns reconciled).
12. **Check remaining stock** — Verified stock badges (`Out of stock`, `Low`, `In stock`) and `days_left` progress bars with singular/plural grammar (`1 day left`, `2 days left`).
13. **View today's sales** — Simple Home highlights `Today's Sales`, bill count, same-weekday comparison, and primary billing action above the fold.
14. **View business reports** — Single-day history shows concise summary card instead of a giant single-dot chart; 90-day demo shows full line + forecast cone, payment breakdown with exact %, top items with qty + %, category share, weekday/hour heatmap (`8a`–`9p`), Inventory health, and Customer credit snapshot.
15. **Switch to Detailed mode** — Persists across reloads (`dukaan_home_view_v1 = 'pro'`), displays balanced two-tier KPI grid, sales trend, payment mix, tasks, top products, needs attention, recent bills, and 7-day ledger.
16. **Switch to Hindi** — Renders Devanagari cleanly (`व्यापार का विस्तार`, `आज की बिक्री`, `गल्ले में आज का नकद`) with zero clipping or overflow.
17. **Switch back to English** — Draft bill total preserved across `en → hi → hinglish → en`.
18. **Restart and verify saved preferences** — Both `en` language and `pro` Detailed mode survive full page reload.

## Issues Found & Fixed During Walkthrough
- **Touch targets below 44px:** `ViewModeButton` and `home.period.*` were `38px` tall — raised to `min-h-[44px]`.
- **Duplicate `data-sarthi-id="home.open_hisaab"`:** Caused Playwright strict-mode error — removed from Sales Trend button, kept on `WeekStrip` `"View Reports"`.
- **Duplicate delta display on Detailed Home:** Removed redundant `▲ ₹X` pill from `Today's sales (net)` KPI card while keeping colored `home-comparison` sentence.
- **Inventory Health ordering:** Out-of-stock item (`Fresh Paneer 200g`) now sorts first with red badge via `byAttention`.
- **Blank Customer Credit list when settled:** Now renders `"All payments are settled."` empty state instead of an empty box.
- **Duplicate low-confidence forecast warning:** Removed redundant caveat from `ForecastNote`; `forecast.message` displays it once.
- **Narrow 7-day labels at 1024px:** Adjusted `WeekStrip` text sizing and wrapping so compact Indian amounts (`₹1.50 L`) do not clip.
- **Voice language routing gap:** `"switch to hindi"`, `"switch to hinglish"`, and `"change language to ..."` now route deterministically offline (12/12 variants tested).
- **Singular/plural English grammar:** Added `plural()` helper across Home, Reports, Credit, and Inventory (`1 day`, `2 days`, `1 item`, `2 items`, `1 bill`, `2 bills`).

## Remaining Friction / Observation
- In `home_summary.py:63`, `daybook_summary(today.isoformat())` is called with default `opening_balance=0.0`, so an opening cash float saved via `POST /api/daybook/opening` is reflected in the Daybook screen but **not** added into Home's `Cash in drawer` KPI card (`cash_in_drawer`). Logged in `REMAINING_ISSUES.md` as a small backend follow-up.

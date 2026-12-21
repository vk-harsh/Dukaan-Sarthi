# Night 9C — 3-Minute Offline Viva Demo Script

All commands run **100% offline** against an isolated synthetic shop (`Sarthi General Store`). Zero real shop data, zero cloud keys, zero microphone required.

## Setup (Before Viva — 20 seconds)

```powershell
# Isolated 90-day synthetic demo shop (safe: refuses to overwrite real data)
$DEMO = "$env:TEMP\sarthi_viva_demo"
.\backend\.venv\Scripts\python.exe backend\scripts\seed_demo_shop.py --data-dir $DEMO --seed 42 --days 90
```

Launch `release\night9c\win-unpacked\Dukaan Sarthi.exe` with `DUKAAN_DATA_DIR=$DEMO` (or use `scripts\run_demo.ps1`). Confirm the **Offline** badge is visible in the sidebar.

---

## Minute 1 — Safe Assistant & Clarification Correction (EN + HI/Hinglish)

1. Open **Customer Credit (Khata)** and click **Talk to Sarthi** (`Approve` mode).
2. Type: `Put 450 on Meena's credit account`
   - **Show:** Sarthi does **not** guess or touch the form. It asks *"₹450 for which \"Meena\"?"* with all matching customers (`Meena Gupta`, `Meena Joshi`, `Meena Sharma`) and masked phone digits.
3. Type: `No, 350` (before choosing any customer!)
   - **Show:** All customer choices remain visible, the prompt updates to *"Updated to ₹350 (was ₹450). Which \"Meena\"?"*, and the Khata form is still blank (zero writes).
4. Click **1. Meena Gupta** (or type `1`).
   - **Show:** Only now does the Khata form fill **Meena Gupta** and **₹350** — still unsaved until the shopkeeper manually clicks **Record Credit**.
5. *(Bonus HI/Hinglish check)* Show `"मीना के 450 उधार लिखो"` → `"नहीं, 350"` keeps `"नया खाता: मीना"` separate instead of silently merging Devanagari into a Latin customer.

## Minute 2 — Offline ML Forecast, Uncertainty Range & Refund-Date Honesty

1. Open **Reports (Hisaab)**.
2. Show the **Forecast & reliability** card:
   - Dated **Expected sales tomorrow** with **Likely range** (5th–95th percentile empirical residuals; synthetic benchmark median coverage `76.8%` across 24 scenarios, explicitly labeled as synthetic — not real-shop accuracy).
   - Expand **How was this calculated?** and point out the plain-language explanation:
     - **Reports** adjust the **original sale date** for later refunds.
     - **Forecasts** subtract refunds on the **actual refund business date**, so a past day can differ between the two views.
     - Any pre-9B cancelled bills lacking a cancellation date are excluded and counted honestly (`undated_cancellations`) rather than assigned invented dates.
3. Switch language to **Hindi (`हिं`)** and show clean Devanagari across sidebar, cards, insights, and explanations (no stale English flash).

## Minute 3 — Business Reconciliation & Crash-Safe Recovery

1. Walk through the exact arithmetic check (backed by `test_fresh_shop_full_cycle_independent_reconciliation`):
   - Bill: 3 bags × ₹100 = ₹300 (`udhaar`, ₹100 paid now) → Drawer **₹100**, Customer due **₹200**, Stock **17**.
   - Cash credit collection: ₹120 (`udhaar_received`) → Drawer **₹220**, Customer due **₹80**.
   - Return: 1 bag (₹100, restocked) → reduces remaining ₹80 due first, refunds **₹20** cash → Drawer **₹200**, Customer due **₹0**, Stock **18**.
   - Close Day with counted cash ₹200 → Expected **₹200**, Difference **₹0**.
2. Point out `release/night9c/Dukaan Sarthi Setup 1.0.1.exe` (`365.82 MB`, unsigned local candidate) with bundled offline Whisper `base` + `NOTICE_WHISPER.txt` and dual-DB backup/restore (`24/24` packaged restart & recovery checks passed).

# Dukaan Sarthi · Night 3 Remaining Issues & Known Limitations

1. **`home_summary.py` opening cash float (`cash_in_drawer`)**:
   - `backend/bi_engine/home_summary.py:63` calls `ops.daybook_summary(today.isoformat())["expected_cash"]` without passing the day's stored opening cash balance (`daybook_status()["opening"]`). As a result, a shop with a ₹2,000 opening float + cash expense displays a negative `cash_in_drawer` (`-₹1,710` on the synthetic demo) until today's cash sales exceed cash expenses. Fixing this in `home_summary.py` is a clean 2-line follow-up after Codex confirms the intended Daybook contract.
2. **Vite `echarts` vendor chunk size**:
   - Splitting `echarts` via `manualChunks` in `desktop/vite.config.ts` reduced `HisaabScreen` from **524.97 kB** to **31.20 kB** (`11.13 kB` gzipped). The isolated `echarts` chunk itself is `500.63 kB` (`168.21 kB` gzipped), producing Vite's single advisory message. We intentionally did not raise `chunkSizeWarningLimit`.
3. **Payment Mix rounding sum**:
   - Because each payment slice is independently rounded to whole percent (`Math.round`), slices occasionally total `99%` or `101%` (e.g. `52% + 35% + 14% = 101%`). Each individual share is honest and matches `share(part, whole)`.
4. **Custom date range picker on Reports**:
   - Night 3 implemented `Today`, `7 days`, `30 days`, `90 days`, and `This month` using the existing `GET /api/hisaab?days=N` contract without schema/API breaks. Arbitrary `from_date`/`to_date` range queries would need a small backend extension.
5. **Packaged Electron `.exe` smoke test & physical hardware QA**:
   - `build:web` and `build:electron` passed cleanly; packaged installer build, physical thermal printers (`58mm`/`80mm` Hindi glyphs), microphones, live Gemini API, low-end 4 GB PCs, and real shopkeeper usability sessions remain untested.
6. **Non-English narrative replies on legacy NL2SQL/chat endpoints**:
   - Core Home, Billing, Inventory, Credit, Reports, Forecast, Today's Jobs, and optional `?lang=` receipt print HTML support English, Hindi, and Hinglish. Legacy fallback chat narratives and backend `packs.py` category suggestions retain Hinglish/Indian retail terms where appropriate.
7. **Simulated walkthrough disclaimer**:
   - `USABILITY_REVIEW.md` records an automated Playwright walkthrough with synthetic data, not human shopkeeper testing.

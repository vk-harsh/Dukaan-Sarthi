# Dukaan Sarthi · Night 4 Remaining Issues & Honest Limitations

1. **Synthetic benchmark vs real-world validation:** All `model_benchmark.json` metrics reflect synthetic retail data only. Real-world shop accuracy requires longitudinal field evaluation across actual kirana/clothing/electronics stores with real festivals, local holidays, and weather effects.
2. **Holiday & festival calendar:** Not modeled — no verified local holiday calendar was integrated, because hardcoding national dates without multi-year local shop data would introduce spurious bias.
3. **Configurable supplier lead time per supplier:** Currently uses a global configurable assumption (`lead_time_days=3` query param, explicitly labeled as an assumption) rather than per-supplier observed delivery lag history.
4. **Incoming purchase orders:** Pending/in-transit purchase orders are not yet deducted from suggested reorder quantities because the database tracks received purchases only.
5. **Physical 4 GB RAM & thermal printer QA:** Execution times (~22 ms cold, ~0.27 ms warm) were measured on an 8-core Intel desktop CPU; low-end 4 GB RAM hardware and physical thermal printing remain untested.
6. **Legacy `ml_engine.py` DuckDB CSV path:** Retained untouched for backwards compatibility with uploaded Excel/CSV datasets; new Night 4 forecasting runs directly from the live SQLite operational ledger.
7. **Computer vision:** Out of scope for Night 4 (documented only as a future enhancement in `VIVA_PREPARATION.md`).

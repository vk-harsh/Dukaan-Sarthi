# Dukaan Sarthi · Night 2 Translation Coverage

Canonical UI language identifiers: `'hinglish' | 'hi' | 'en'`.
Missing-translation enforcement:
- **Compile time:** `pick(lang: UILanguage, hinglish: string, hi: string, en: string): string` in `desktop/src/i18n/strings.ts` requires the 4th `en` argument. `UI_STRINGS`, `WEEKDAYS`, `WEEKDAYS_SHORT`, `PROBLEMS`, `WRONG`, and `stockWords` are typed against `UILanguage` or 3-tuples.
- **Static check:** `node desktop/e2e/check_i18n.mjs` scans all 80 source files under `desktop/src/` for 367 `pick()` occurrences, 22 3-arg `t()` aliases, legacy 2-arg aliases, empty English literals, and hardcoded `'english'` identifiers (`exit 0`).

## Frontend Coverage by Area

| Area | Files | Status | Notes |
|---|---|---|---|
| Core localization & App shell | `i18n/strings.ts`, `i18n/packLabels.ts`, `ui/kit.tsx`, `App.tsx` | Complete | `UI_STRINGS.en`, `normalizeUiLang`, `parseSavedUiLang`, `localeFor`, `htmlLangFor`; live `storage` sync to `OverlayWindow`. |
| Sidebar & navigation | `components/Shell/Sidebar.tsx`, `registry/actionRegistry.ts` | Complete | `Home`, `Bill`, `Inventory`, `Customer Credit`, `Reports`, `Talk to Sarthi`, 3-button picker (`lang.hinglish`, `lang.hi`, `lang.en`), responsive More menu (`w-80`). |
| Home (Simple & Professional) | `screens/home/HomeScreen.tsx`, `screens/home/homeView.ts` | Complete | `Today's Shop`, `Simple` / `Detailed`, `Today's Sales`, `New Bill`, `Record Credit`, `Record Purchase`, `View Inventory`, `Use Voice`, `Average bill`, 7-day breakdown, onboarding. |
| Billing & checkout | `components/BillingPOS.tsx`, `screens/bill/{BillLines,CancelDialog,LooseItem,Payment,PrintDialog,ProductSearch,RecentBills,lines}.ts(x)` | Complete | `New Bill`, `Items on this bill`, `Cash` / `UPI` / `Credit`, GST & MRP validation, cancel dialog, print dialog, `localeFor(uiLang)`. |
| Returns & refunds | `screens/returns/BillReturn.tsx` | Complete | Return dialog, damaged checkbox, refund methods, preview totals. |
| Inventory (Maal) | `screens/maal/{MaalScreen,StockTab,StockRow,stockWords,format,LoadState,BackButton,AddProduct,ProductForm,ProductPanel,StockCount,StockHistory,PurchaseForm,PurchaseLine,PastPurchases,SuppliersTab,PaySupplier,ImportPanel,OrderList}.ts(x)` | Complete | `Stock`, `Record Purchase`, `Suppliers`, error message mapping (`KNOWN_ERRORS`), stock movement history, stock counts, WhatsApp order list. |
| Business packs | `i18n/packLabels.ts`, `screens/packs/{PackPicker,PackFields,VariantMaker}.tsx` | Complete | Frontend English display names/field labels (`packDisplayName`, `packFieldDisplayLabel`) without altering backend schema. |
| Customer Credit (Khata) | `screens/khata/KhataScreen.tsx` | Complete | `Customer Credit`, `Customers`, `Daybook`, `Outstanding dues`, `Record Credit`, `Payment Received`, copyable reminder, `localeFor(uiLang)`. |
| Reports & predictions (Hisaab) | `screens/hisaab/{HisaabScreen,CloseDay,conclusions,HeatGrid,SalesChart}.ts(x)` | Complete | `Reports`, `Sales (last N days)`, `Bills`, `Profit`, `Close day`, `WEEKDAYS.en`, chart tooltips, forecast legend, heatmap labels. |
| Advanced analysis & data sources | `components/Dashboard/{AdvancedAnalysis,DataSources}.tsx` | Complete | Example questions, ready-made reports, `line.english` explanation rendering, exports, alerts, sample datasets. |
| Settings, setup, PIN & help | `components/Shell/{SettingsScreen,PinDialog,HelpScreen}.tsx`, `components/SetupAssistant.tsx` | Complete | Canonical `'hinglish' \| 'hi' \| 'en'` setup picker, immediate UI propagation via `onLanguageChange`, hardware labels (`Basic`/`Good`/`Fast`), PIN & recovery, backup, Obsidian export, offline mode. |
| Assistant & overlays | `components/AsistentPanel/{AsistentPanel,useSarthi}.ts(x)`, `components/SkydiveOverlay/{SkydiveOverlay,VirtualCursor}.tsx` | Complete | Guide/Approve/Auto labels, voice language kept separate from UI language, `step.label` preference in English mode. |

## Backend Coverage

| Module | Endpoint / Function | Status | Notes |
|---|---|---|---|
| `backend/routes/today.py` | `GET /api/home/jobs?lang=`, `GET /api/forecast/sales?lang=` | Complete | `Lang = Literal["hinglish", "hi", "en"]`; invalid `lang=fr` still returns HTTP 422. |
| `backend/bi_engine/today.py` | `today_jobs()` + all 8 job builders | Complete | `restock`, `collect`, `count_stock`, `slow_stock`, `add_cost`, `close_day`, `backup`, `setup` (all 3 steps). |
| `backend/bi_engine/sales_forecast.py` | `forecast_sales()`, `_message()`, `WEEKDAYS["en"]` | Complete | Insufficient-data, flat, single-day, peak-day, low-confidence, and standard disclaimer messages. |
| `backend/bi_engine/hinglish_lexicon.py` | Voice language toggle rules | Complete | `"english karo"` / `"english mein dikhao"` / `"english ui"` / `"switch to english"` route to `lang.en`; `"hinglish karo"` stays on `lang.hinglish`. |
| `backend/asistent/gemini_planner.py` | Allowed `target_id` set | Complete | Added `"lang.en"`. |

## Intentionally Untranslated Data

- Customer names, product names, shop names, SKUs, barcodes, addresses, invoice numbers, and historical transaction notes.
- Stored fallback item label `'Udhaar'` on written khata entries (`KhataScreen.tsx:154`) — preserved so historical database semantics do not change.
- Hidden accessibility hook `Counter Billing (POS)` (`BillingPOS.tsx:286`) — preserved for existing assistant automation tests.
- `FIRST_COMMANDS` spoken utterance examples in `AsistentPanel.tsx` (matching backend Hinglish lexicon grammar).
- Printable receipt HTML generated server-side (`GET /api/bills/{invoice_no}/print`) — see `REMAINING_ISSUES.md`.

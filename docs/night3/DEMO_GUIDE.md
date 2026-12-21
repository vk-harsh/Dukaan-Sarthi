# Dukaan Sarthi · 90-Day Synthetic Demo Guide

This guide launches an isolated demonstration shop (**"Sarthi General Store (Demo)"**) with deterministic 90-day history (72 Indian retail products across 11 categories, 30 fictional customers, 6 fictional suppliers, Cash/UPI/Credit bills, returns, cancellations, purchases, and daily expenses).

> [!IMPORTANT]
> Demo data is **always isolated** in a separate directory via `DUKAAN_DATA_DIR`. The generator refuses to overwrite any database unless the folder contains `.sarthi_demo_marker` created by the script itself. Your real shop data is never touched.

## 1. Create the isolated 90-day demo dataset

From the repository root (PowerShell):

```powershell
$demoDir = "$env:TEMP\dukaan_sarthi_demo"
.\backend\.venv\Scripts\python.exe .\backend\scripts\seed_demo_shop.py --data-dir $demoDir --seed 42 --days 90
```

The command prints a JSON reconciliation summary (`bills`, `returns`, `cancellations`, `purchases`, `open_credit_customers`, `total_credit_due`, `stock_counts`).

## 2. Launch the backend & web UI against the demo dataset

```powershell
# Terminal 1 — Backend
$env:DUKAAN_DATA_DIR = "$env:TEMP\dukaan_sarthi_demo"
cd backend
.\.venv\Scripts\python.exe main.py
```

```powershell
# Terminal 2 — Frontend (dev server)
cd desktop
npm run dev
```

Or launch Electron pointing at the same `DUKAAN_DATA_DIR`.

## 3. Safely reset only the isolated demo environment

```powershell
$demoDir = "$env:TEMP\dukaan_sarthi_demo"
.\backend\.venv\Scripts\python.exe .\backend\scripts\seed_demo_shop.py --data-dir $demoDir --seed 42 --days 90 --reset-isolated-demo
```

This fails safely with an error if `.sarthi_demo_marker` is absent.

## 4. Return to your normal application

Close the demo terminal and start Dukaan Sarthi normally without setting `DUKAAN_DATA_DIR`:

```powershell
Remove-Item Env:\DUKAAN_DATA_DIR -ErrorAction SilentlyContinue
```

## 5. Verify which database is active

Look at the Sidebar shop subtitle (`Sarthi General Store (Demo)` appears only in the demo DB), or inspect `$env:DUKAAN_DATA_DIR\data\dukaan_op.sqlite` and check for `$env:DUKAAN_DATA_DIR\.sarthi_demo_marker`.

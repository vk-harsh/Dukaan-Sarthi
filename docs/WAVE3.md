# Wave 3 local checks

The Lite build on Windows completed with electron-builder 26.18.1. The unsigned NSIS installer is 254,099,742 bytes. Its length and embedded CRC matched. The desktop smoke test ran against both the unpacked executable and the source desktop using the built web assets. It checked startup, window size, overlay cleanup, navigation and server shutdown. The installer wizard and uninstall were not run.

| Check | Result |
|---|---|
| Backend | 296 passed twice, 12 deprecation warnings per run |
| TypeScript, lint, web and Electron builds | Passed. Vite warned about bundle size and module formats. |
| Keyboard | 18 steps including spoken draft corrections, approval and double Esc |
| Home | 57 checks including staff role, PIN recovery and charts |
| Billing | 45 checks including returning to an unfinished bill, returns and 2,000 random line calculations |
| Maal | 46 checks |
| First-use simulation | 8 combinations of owner or staff, Hindi or Hinglish, 1024×768 or 1280×720 |

## What was exercised

- The first-use script selects kirana, clothing and mobile shop profiles as owner, checks staff cannot access Settings, rejects a negative form amount and submits a simulated voice entry. Each account starts with ₹25 due and shows ₹15 after receiving ₹10. These are automated walkthroughs with synthetic data. No human usability session or microphone recording was involved.
- The mixed counter model checks stock, cash and dues after each of 100 seeded sales and cancellations. Separate checks cover the year boundary, closing the day, simultaneous saves, repeated entries and running balances.
- The staff smoke test visits documented HTTP methods under the API prefix with missing identifiers and malformed request bodies, checking for server errors. Dedicated role tests check restricted operations. This sample does not prove all possible inputs or every permission combination.
- A database created with the v1.0.0 operational store opened under the current migrations and passed SQLite integrity checking. This was a fresh legacy database.
- A missing SQLite backup companion previously left analytics rolled back. The manual repeat retained both analytics tables. The suite also exercises corrupt backups. Spreadsheet exports quote formula-like text, including column headings, while keeping numeric amounts numeric.

## Repeat

Set `DUKAAN_DATA_DIR` to a new temporary folder. Follow the build commands in the README. From the project root run `backend\.venv\Scripts\python.exe scripts/run_playwright_e2e.py wave3_e2e.mjs`, then repeat with the keyboard, home, billing and maal scripts. The desktop checks are in `desktop/e2e/electron_e2e.mjs`. Give it the unpacked executable path for the packaged check.


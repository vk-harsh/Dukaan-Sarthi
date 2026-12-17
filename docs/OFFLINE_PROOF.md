# Offline Proof & Privacy Notice (`docs/OFFLINE_PROOF.md`)

## D1. Runtime Outbound Network Proof
- `backend/tests/test_no_outbound_network.py` wraps `socket.socket.connect` and `socket.create_connection` to raise `AssertionError` on any non-loopback, non-private IP address, then runs full ingest, NL-to-SQL, explain, forecasting, alerts, pricing, udhaar risk, khata commit, PDF export, and WAV voice endpoint workflows with zero failures.
- Legacy cloud fallback in `nl_to_sql.py` was removed so app code executes **zero** cloud LLM/API calls.

## D2. Static URL Scan & Bundled Assets
- `scripts/scan_urls.py` scans `backend/` and `desktop/` source files (`results/url_scan.json`).
- Removed external Google Fonts CDN links (`fonts.googleapis.com`, `fonts.gstatic.com`) from `desktop/index.html`. UI icons (`lucide-react`) are bundled offline into the Vite JS output, and CSS uses local system UI / Devanagari fonts (`Segoe UI`, `Nirmala UI`, `sans-serif`) with zero network calls.
- Remaining URLs in app source are strictly:
  - `http://127.0.0.1:8000`, `http://127.0.0.1:5173`, `http://localhost:11434` (local API, Vite dev server, optional local Ollama)
  - `https://wa.me/?text=...` (opened externally ONLY on explicit shopkeeper click in Electron / browser)
  - `https://{bind_ip}:8443` LAN Phone-as-Microphone pairing URL (strictly RFC1918 private LAN IP, OFF by default, Phase 15)

## D3. WhatsApp Review Templates & Privacy / DPDP Act 2023 Guidance
- **No Auto-Send:** WhatsApp reminder buttons construct `https://wa.me/?text=...` preview links for manual shopkeeper review. Automated banned-phrase checks enforce polite Hindi/Hinglish wording with zero legal threats or coercive language.
- **No Telemetry:** Zero analytics beacons, crash uploaders, or usage trackers exist anywhere in backend or frontend code.
- **DPDP Act 2023 Considerations (Architectural Engineering Note — Not Legal Advice):**
  - Customer names, phone numbers, and udhaar ledgers are personal data stored locally under `%APPDATA%` / local runtime directories and never leave the PC unless the shopkeeper explicitly triggers a WhatsApp reminder or exports a file.
  - PII redaction (`PIIRedactingFilter`) strips mobile numbers and rupee amounts from logs by default, and staff sessions block cost/profit views. Shopkeepers remain Data Fiduciaries responsible for securing their physical PC, PINs, and offline backups.

# Manual Verification Checklist (`docs/MANUAL_TEST_CHECKLIST.md`)

Complete before commercial pilot or final external examination. Check **Pass / Fail** on real hardware.

| # | Check Item | Expected Result | Pass / Fail |
|---|---|---|---|
| 1 | Global `Esc` twice during Auto mode | Automation stops immediately; all held modifier keys released | `[ ] Pass / [ ] Fail` |
| 2 | Physical mouse movement `>6px` during Auto mode | Instant human takeover halt triggers | `[ ] Pass / [ ] Fail` |
| 3 | Auto mode allowlist on non-allowed app (e.g., Chrome/PowerShell) | Action refused cleanly & logged to action log | `[ ] Pass / [ ] Fail` |
| 4 | Real PC microphone voice commands (Hinglish numbers & khata draft) | Transcript populates draft; WRITE requires physical click/Enter | `[ ] Pass / [ ] Fail` |
| 5 | Phone microphone pairing on Android Chrome & iPhone Safari (P1) | QR connects over hotspot/LAN; disconnect button stops mic | `[ ] Pass / [ ] Fail` |
| 6 | Real 58 mm thermal printer Devanagari + INR bill | Clean wrap, crisp characters, reprint shows `DUPLICATE` | `[ ] Pass / [ ] Fail` |
| 7 | Real 80 mm thermal & A4 laser/inkjet printouts | Zero margin cut-off, Tax Invoice / Bill of Supply clear | `[ ] Pass / [ ] Fail` |
| 8 | Visual review of generated Dossier PDF (`docs/Dukaan_Sarthi_Project_Dossier.pdf`) | Inline code preserved in cells, no orphan headings, zero blank pages | `[ ] Pass / [ ] Fail` |
| 9 | Clean-PC install on fresh Windows 10/11 (no Python/Node installed) | SmartScreen steps work; app boots & creates data in `%APPDATA%` | `[ ] Pass / [ ] Fail` |
| 10 | Live 5-minute demo with Wi-Fi OFF (`docs/DEMO_SCRIPT.md`) | All READ analytics, Samjhao, Forecast, Alerts, Billing & Khata work offline | `[ ] Pass / [ ] Fail` |
| 11 | Real 4 GB RAM / spinning HDD Windows PC test (`Lite` mode) | Setup classifies `Dhimi`, zero speech load, smooth keyboard billing | `[ ] Pass / [ ] Fail` |
| 12 | Physical power-cut test during bill/khata save | Reboot recovers clean SQLite WAL state; zero committed entries missing | `[ ] Pass / [ ] Fail` |
| 13 | Wrong system clock test (set PC date back to 2022) | Startup warns `clock jumped backwards` & blocks silent back-dating | `[ ] Pass / [ ] Fail` |

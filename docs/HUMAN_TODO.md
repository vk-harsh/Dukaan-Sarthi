# Human Verification & Action Checklist (`docs/HUMAN_TODO.md`)

Items marked `BLOCKED-ON-HUMAN` cannot be fabricated in code or mocked tests and require owner/human testing on real devices or commercial decisions:

## Hardware & OS (`E8`, `K4`)
1. **Real 4 GB RAM / HDD Windows 10 PC Test (`E8`):**
   - Install `Lite` build on a genuine <=4 GB RAM / 2-core / spinning HDD PC.
   - Measure cold launch time, CSV ingest of 10k rows, billing flow, and idle RAM/CPU.
   - Record pass/fail in `docs/MANUAL_TEST_CHECKLIST.md`.
2. **Physical Power-Cut Test (`C4` / `K4`):**
   - Unplug PC or switch off UPS mid-bill/khata save; reboot and verify no missing committed entries.
3. **Wrong System Clock Test (`C5` / `K4`):**
   - Set Windows clock backward to year 2022, open Dukaan Sarthi, confirm clock sanity warning fires and prevents silent back-dating.

## Devices, Printers & Voice (`Phase 14–16`)
4. **Real 58 mm / 80 mm Thermal & A4 Printers (`F4`):** Print sample Devanagari & English invoices and verify character crispness and paper cut margins.
5. **Real Microphone Voice Recordings (`H1`):** Record the 30 Hindi/Hinglish/English clips listed in `docs/VOICE_RECORDING_GUIDE.md` in quiet & noisy kirana environments.
6. **Held-Out Human Evaluation (`A1`, `F0`, `BLOCKED-ON-HUMAN`):** Collect 20 natural shopkeeper NL questions (`backend/tests/human_questions.txt`) and 20 mixed READ/WRITE/CONTROL intent utterances (`backend/tests/human_intents.txt`), then grade interactively using `scripts/human_review.py` & `scripts/human_review_intents.py` following `docs/HUMAN_GRADING_GUIDE.md`.
7. **Real Android & iPhone Phone-Mic Testing (`G4`):** Test pairing QR workflow over phone hotspot & Windows mobile hotspot on physical Android Chrome and iPhone Safari.

## Legal, Tax, Commercial & Distribution (`E4`, `F4`, `J6`, `K6`)
8. **Plan Prices & EULA (`E4`):** Finalize `Lite`/`Plus`/`Pro` INR prices, EULA, and 14-day trial policy.
9. **CA Review of Invoices & GST (`F4`):** Have a Chartered Accountant review generated Tax Invoice vs Bill of Supply templates, rounding rules, and GSTR CSV/PDF outputs.
10. **Windows Code Signing Certificate (`J6`):** Purchase OV/EV code signing cert if eliminating SmartScreen warnings on customer PCs; otherwise follow unsigned installer documentation in `docs/SELLER_GUIDE.md`.
11. **Clean-PC Install & Real Shopkeeper Interviews (`J4`, `K6`):** Test installer on a fresh Windows VM/PC with no Python/Node installed, and gather feedback from real kirana owners.

## Off-Machine Backups (Step 0 — Copy to Pen Drive)
12. **Copy `v1-rc1` Backups to Pen Drive:**
   - Git bundle (all branches & tags): `C:\Users\Amitoz\Documents\dukaan-backups\dukaan-sarthi-v1-rc1.bundle`
   - Clean source archive (excluding `node_modules`, `.venv`, build output): `C:\Users\Amitoz\Documents\dukaan-backups\dukaan-sarthi-v1-rc1-tree.zip`

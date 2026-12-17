# What You Should Do Next (`docs/WHEN_HARSH_RETURNS.md`)

Everything automated is finished and tested on `feat/p20-final-hardening`. Follow this short numbered checklist when you return:

1. **Copy the emergency backup to a pen drive**
   Open `C:\Users\Amitoz\Documents\dukaan-backups\` and copy `dukaan-sarthi-v1-rc1.bundle` + `dukaan-sarthi-v1-rc1-tree.zip` onto an external USB drive before making any changes.

2. **Collect and grade real shopkeeper questions (do NOT edit parser first)**
   Ask friends or shopkeepers for 20 natural Hinglish/English questions (`backend\tests\human_questions.txt`, replacing `EXAMPLE:` lines) and 20 intents (`backend\tests\human_intents.txt`). Run:
   - `.\backend\.venv\Scripts\python.exe .\scripts\human_review.py`
   - `.\backend\.venv\Scripts\python.exe .\scripts\human_review_intents.py`

3. **Record 30 real voice clips for Whisper accuracy**
   Follow `docs/VOICE_RECORDING_GUIDE.md` (20 Hinglish + 10 English, quiet and noisy room), save under `backend\tests\voice_clips\`, then run `.\backend\.venv\Scripts\python.exe .\scripts\eval_voice.py`.

4. **Test on real hardware (physical counter check)**
   Run through `docs\MANUAL_TEST_CHECKLIST.md`: test Phone-as-Mic (`Phase 15`) on real Android Chrome & iPhone Safari over Wi-Fi/hotspot, print on a physical `58mm`/`80mm` or `A4` printer, verify double-`Esc`/mouse-move halt, and test Lite build on a real `4 GB RAM / HDD` Windows PC.

5. **Optional Ollama hybrid verification (only if presenting hybrid AI)**
   If you install Ollama locally with `qwen2.5-coder:3b` (or similar), run `.\backend\.venv\Scripts\python.exe .\scripts\check_ollama.py` and `.\scripts\eval_nl2sql.py --hybrid` cleanly before updating slides.

6. **Review commercial, legal & viva deliverables**
   - Review `docs\Dukaan_Sarthi_Full_Report.pdf` (29 pages) and `docs\Dukaan_Sarthi_Viva_Slides.pptx` (14 slides with speaker notes).
   - Set real rupee prices in `backend\config\plans.json`, draft your EULA, arrange a Chartered Accountant review of GST invoice rules, and decide on paid Windows code signing to clear SmartScreen warnings.

7. **Run final verification before submitting or tagging release**
   Run `.\scripts\verify_all.ps1` after grading (`2`/`3`) to refresh `docs\EVAL.json`, `docs\EVAL.md`, `docs\Dukaan_Sarthi_Project_Dossier.pdf`, and `docs\Dukaan_Sarthi_Full_Report.pdf`.

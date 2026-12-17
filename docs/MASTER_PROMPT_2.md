# Dukaan Sarthi + Assistant — Final Hardening & Deliverables Specification (`MASTER_PROMPT_2.md`)

ROLE
You are the lead engineer finishing my final-year project "Dukaan Sarthi + Assistant". I am away and cannot answer questions. Work autonomously. If a decision is unclear, choose the safer, more honest option and log it in docs/QUESTIONS.md. Never block waiting for me.

FIRST: save this whole message as docs/MASTER_PROMPT_2.md and commit it (so it cannot be cut off). Then re-read docs/MASTER_PROMPT.md rules R1-R11; they still apply, plus the rules below.

RULES
Q1 Honesty: never tune code, data or evaluation to improve a reported number. Report bad results as they are. No evidence means NOT VERIFIED.
Q2 Never weaken, skip or delete an existing test, scanner or guard. If one must change, explain why in CHANGELOG_AI.md.
Q3 The held-out NL-to-SQL set is already spent. Do NOT change parser, alias or normalization code in this round.
Q4 App code makes no cloud calls. Scripts may use the network only for dependency audits, package installs and downloading public datasets or fonts (record source and licence).
Q5 Work on a new branch feat/p20-final-hardening from the latest branch (currently feat/p17-polish). One commit per step. Run the full pytest suite after every step.
Q6 Never hand-type metrics. Every number in docs, slides and the PDF must come from results/ or docs/EVAL.json.
Q7 If a step needs me (real devices, real people, money, legal), mark BLOCKED-ON-HUMAN in docs/HUMAN_TODO.md and continue.
Q8 If budget runs short, finish the current step completely, update docs/RELEASE_STATUS.md, stop.

STEP 0: Safety net
- git log --oneline --graph --all: confirm feat/p17-polish contains every earlier phase (p9 to p19 and A5). Report anything missing.
- git tag v1-rc1 at the current HEAD.
- Create a backup OUTSIDE the repo and outside the scratch folder: %USERPROFILE%\Documents\dukaan-backups\ with a git bundle (git bundle create ... --all) and a zip of the working tree excluding node_modules, .venv and build output. This is the only allowed write outside the repo. Record the paths in docs/HUMAN_TODO.md and tell me to copy them to a pen drive.

STEP 1: Guard integrity review (P0)
- Run: git diff pre-final-hardening..HEAD -- backend/tests scripts. List every removed or changed assertion, skip/xfail marker, allowlist entry and regex change in scripts/scan_secrets.py, scripts/scan_urls.py and backend/tests/test_no_outbound_network.py. Write docs/GUARD_REVIEW.md with each change and a verdict (legitimate / suspicious). Revert or fix anything suspicious.
- Add "mutation" self-tests proving the guards still bite: plant a fake secret and a fake private-key header in a temp file and assert scan_secrets reports them; plant a fake external URL in a temp file and assert scan_urls reports it; assert the outbound-network test really fails when a socket connects to a public IP (monkeypatch to attempt it); assert the SQL guard blocks 10 fresh attacks you write now (file reads, multi-statement, CTE writes, odd casing).

STEP 2: Forecast range calibration (P0)
- The "80% range" covered only 38.2% of actuals. Fix honestly: calibrate intervals from rolling-origin residuals (empirical or conformal quantiles, per product tier). Calibrate on earlier folds and measure coverage on a later fold that was not used to calibrate. Report coverage for 50%, 80% and 90% levels, per tier.
- If coverage lands within 10 points of the nominal level, keep the label. If not, relabel everywhere (UI, docs, dossier, slides) as "approximate range (not a guarantee)" and show the measured coverage in docs.
- Do not change which method is the default unless the evidence in results/ requires it. Re-run eval_forecast.py and eval_real_retail.py and state which result changed.
- Add property tests: low <= point <= high; ranges never negative; widening level never narrows the range.

STEP 3: Claims audit (P0)
- Grep README, docs/*.md, UI strings, the dossier, VIVA_QA, DEMO_SCRIPT and SELLER_GUIDE for every performance or accuracy claim (any %, ms, MB, "100%", "hybrid", "AI", "ML", "real-time", "offline", "secure", "accuracy"). Create docs/CLAIMS_TABLE.md: claim | where it appears | evidence file | verdict (supported / needs label / remove). Fix each: add context (dataset, synthetic or real, held-out or not) or delete it.
- The NL-to-SQL headline must read: "48.4% on 31 unseen questions (frozen parser); 96.8% after fixing those same questions, which is NOT a fair test." Never present 96.8% alone.
- Remove or label: intent router 64/64 and voice figures as "self-written test set, not independent"; any hybrid/Ollama claim as "not verified".
- Replace the "Lite 18 MB / 62 ms" claim with measurements of the FULL app (Electron process tree and backend process, plus the Edge --app shell if available) on this machine: startup time, idle RAM, RAM during a 100k-row import and a forecast. Record machine specs. If the GUI cannot be launched here, mark NOT VERIFIED and keep the old number labelled "backend only".

STEP 4: Human grading tools (P0)
Build tools so I can finish independent evaluation quickly when I return:
- scripts/human_review.py: reads backend/tests/human_questions.txt (one question per line). For each question it runs the app's pipeline and prints the question, the generated query, a result preview and the Samjhao explanation, then asks me: correct / wrong / partly / refused-correctly. Save to results/human_review.json (with the app commit hash) and add the summary to docs/EVAL.json. Create a starter backend/tests/human_questions.txt with instructions and 5 example lines marked EXAMPLE (the script skips lines starting with #).
- Same for intents: scripts/human_review_intents.py with backend/tests/human_intents.txt, showing the routed intent (READ/WRITE/CONTROL/UNKNOWN) and asking correct or wrong.
- Add a docs/HUMAN_GRADING_GUIDE.md: how to collect 20 questions from shopkeepers or friends, how to grade fairly (do not edit the parser between questions and grading).
- Do NOT run these yourself. Mark the items BLOCKED-ON-HUMAN.

STEP 5: Dependencies and release security (P0)
- Run npm audit --omit=dev and npm audit (both) and pip-audit (install it into the venv if missing; network allowed for this). Classify each advisory as ships-in-app or dev-only. Update docs/SECURITY.md.
- Electron 31 is old. Check the current supported Electron versions (npm view electron versions, or the official timelines page if reachable). Upgrade to the newest stable major that works with the toolchain. After upgrading run: lint, type-check, build:web, build:electron, scripts/check_electron_security.py, full pytest, and a launch smoke test if possible. If anything breaks and cannot be fixed safely, revert the upgrade and document exactly why.
- Run npm audit fix (never --force) and re-run all builds. Document what remains.
- Licence signing: the project uses a hand-written pure-Python Ed25519 (backend/capabilities/ed25519_pure.py). (a) Add ALL RFC 8032 section 7.1 test vectors plus negative tests (altered message, altered signature, non-canonical S, wrong key, truncated inputs) to the test suite. (b) Evaluate a vetted library (cryptography or PyNaCl): does it install in the venv, bundle with PyInstaller, and work on 64-bit Windows 10? If yes, use it for signing in tools/licensing and for verification in the app, keeping the pure version only as a tested fallback. If it does not bundle cleanly, keep the pure verifier but document the risk. Write an ADR in docs/adr/0004-licence-crypto.md with the decision.

STEP 6: Keyboard-first E2E tests (P1)
- Add Playwright as a DEV dependency only (must not ship in the installer; verify). Test against the built web app with demo data, using only the keyboard: new bill, add customer, add daybook entry, check stock, open print preview, switch Owner/Staff and confirm Staff cannot see cost or profit on screen. Save the report to results/. If browsers cannot be downloaded, mark NOT VERIFIED and write the exact command for me.
- Use the same run to capture screenshots into docs/screenshots/ (dashboard, shop operations, bill print preview, Samjhao explanation, setup assistant, Staff view). All screenshots must show the Demo data badge.

STEP 7: Full project report and viva slides (P0)
- Generate docs/Dukaan_Sarthi_Full_Report.pdf (aim for 25 to 40 pages) from Markdown using the existing render pipeline. Sections: Abstract; Problem and motivation; Objectives; Related work (describe existing billing and khata apps only in general terms unless you can cite an official page; list anything needing verification in QUESTIONS.md); Requirements; System architecture (diagrams you generate: architecture, data model/ER, voice flow sequence, security boundaries, plan/feature gating); Implementation by module; Plans and hardware profiles; Evaluation (all numbers from docs/EVAL.json with tables and matplotlib charts: held-out vs post-fix accuracy, perturbation robustness, forecast WAPE by method and tier, interval coverage, real-data check, latency and scale, power-cut results); Security and privacy; Testing strategy; Limitations (synthetic data, parser coverage, forecast error, process-kill vs real power loss, phone-mic untested on real phones, Auto mode risk); Future scope; Conclusion; References.
- References must be real and checkable: DuckDB docs, SQLGlot, Radford et al. 2022 (Whisper), UCI Online Retail dataset, RFC 8032, Hyndman and Athanasopoulos "Forecasting: Principles and Practice", Croston 1972, Syntetos and Boylan 2005, OWASP guidance used. Do not invent citations; mark any detail you could not confirm.
- Generate docs/Dukaan_Sarthi_Viva_Slides.pptx (12 to 14 slides, with speaker notes): problem; solution and plans; architecture; demo flow; the honesty story (48.4% to 96.8% explained correctly); forecasting result (simple method wins) and range calibration; security; offline proof; hardware tiers; limitations; future scope; Q&A backup slides. Use python-pptx (dev dependency; justify).
- Render every PDF page and every slide to PNG and inspect each one: no empty table cells, no orphan headings, no blank pages, no text overflow, images present, readable fonts. Any defect fails the item; fix and re-render. Save the render script and the inspection notes in docs/.

STEP 8: Documentation consistency (P0)
- One product name ("Dukaan Sarthi + Assistant"), spelling "Assistant", plan names Lite/Plus/Pro everywhere.
- Update VIVA_QA.md with the real numbers and the 48.4% story, add 15 new hard questions (for example: why did the simple forecast win; why is the held-out score low; why not just use cloud AI; is the licence unbreakable; what happens on a real power cut; is the pricing suggestion legal under MRP rules; how do you know the phone mic is safe; what does the Staff role protect; how would you get real shop data safely).
- Update RELEASE_STATUS.md for every item touched in this round, with evidence paths.

FINAL OUTPUT
Run scripts/verify_all.ps1. Finish with: Changed / Verified (command outputs) / Not verified / BLOCKED-ON-HUMAN. Then create docs/WHEN_HARSH_RETURNS.md: a plain, short (max 1 page) numbered checklist of what I must do next, in simple English.

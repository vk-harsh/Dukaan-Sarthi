# Night 7A report

**Verdict.** The money paths and the approval step are sound after the fixes below, and the built-in assistant is now
dependable enough to demonstrate offline. Not proven: real microphone, printer, installer, live Ollama, live Gemini.

Branch `codex/night7a-opus-audit`, base `2cc62b5`. Local commits only.

## Defects found and fixed

The money, sentence, name-hiding, forecast and `cmd` defects were reproduced on the old code. The late-reply, settings-change,
frozen-billing, trickling-answer, download and screen-control ones were found by reading the code; tests now cover the fix.

| Priority | Defect | Fix | Commit |
|---|---|---|---|
| Money | If the reply to a save was lost, retrying could save the entry twice | Retry returns the first result (`test_night7a_money.py`) | `1923a95` |
| Money | Undo could leave khata and daybook disagreeing; day close was not atomic | One transaction for each | `1923a95` |
| Money | After a lost reply, a *different* khata entry was shown as saved but was not | The form stays, says so, and saves under a new key (`KhataScreen.tsx`) | `9938630` |
| Money | Wrong person, item, size or amount could be drafted from a sentence | Asks when unclear; never swaps brand or price (`bill_draft.py`, `drafting.py`) | `5daebb8` |
| Money | A spoken item replaced the cashier's open bill | Items join the bill; payment changes only if said (`BillingPOS.tsx`) | `9938630` |
| Approval | A late reply could act over a newer sentence | Late replies may only be read out (`useSarthi.ts`) | `9938630` |
| Approval | The review hid discounts, missing prices and dues, and could push its buttons off screen | Total, paid and due first; buttons always visible (`VirtualCursor.tsx`) | `9938630` |
| Privacy | The question box could use a running Ollama to write SQL, whatever engine was chosen and even in strict offline | Rules only; that model path is removed (`nl_to_sql.py`) | `d776fdf` |
| Privacy | Names reached the model text when written in Hindi, when only part was said, or when the shop had over 200 names. If names could not be read, the text was sent anyway. The older route sent it raw | All hidden; nothing sent if they cannot be (`gemini_planner.py`, `main.py`) | `d776fdf` |
| Privacy | Turning on strict offline, changing role or pressing Stop during a Gemini call did not always drop its answer | One check before and after every call | `d776fdf` |
| Privacy | A request to the old chat route could read the screen or control another program in submission mode | Blocked (`router.py`) | `d776fdf` |
| Trust | Without a speech model, any sound became "show me top selling products" | Says speech is not installed (`voice.py`) | `d776fdf` |
| Trust | Reports and Sarthi gave different figures for the same tomorrow (₹2,929 and ₹3,906 on a synthetic shop) | Same model choice for both (`tool_registry.py`) | `d776fdf` |
| Speed | Speech recognition froze billing until it finished | Runs in a worker thread | `d776fdf` |
| Speed | A slow, trickling Ollama answer had no overall time limit, and Stop waited for it | Total deadline; Stop returns at once | `d776fdf` |
| Offline | Pressing the mic could start a large model download | Local files only | `d776fdf` |
| Polish | Loading speech ran `cmd /c ver`, a likely cause of the terminal flash | Windows version read without a process | `d776fdf` |
| Polish | "Dark mode", "bigger text" and "detailed mode" were understood but did nothing | Connected to their buttons | `9938630` |

The forecast fix changes which figure
Sarthi repeats, not how good the forecast is.

## Checks on `d776fdf`

| Check | Result |
|---|---|
| Backend suite, clean worktree, 4 parallel parts | 500 passed, 0 failed (base: 392 passed, 1 failed) |
| Browser matrix | 16 runs, 0 failed |
| night7a 26, assistant_ui 14, assistant_foundation 9, conversation 7, local_provider 10 | pass |
| billing 46, maal 46, wave3 8, home 57, professional_ui 27, predictive 6, keyboard 18 steps | pass |
| home_modes flows 36 and layout 22; english flows 20 and responsive 13 | pass |
| Type check, lint, translations, `build:web`, `build:electron`, `git diff --check` | pass |
| Assistant evaluation | `ASSISTANT_EVAL.md` |

No old assertion was weakened. In one Night 6 test the mock key was renamed so it no longer looks like a real one, which
clears the base's secret-scan failure; the scan itself is unchanged. `run_playwright_e2e.py` gained optional seeding
(`E2E_SEED_DAYS`) and now decodes output as UTF-8, which had been hiding suite results.

Screens inspected: `screens/n7a_review_1024_1.15.png`, `n7a_review_1366_1.png`, `n7a_unknown_item.png`.

## Still open

- **Terminal flash:** the process is gone in instrumented runs with synthetic sound. Whether that was the flash the owner
  saw needs a real session on the packaged app.
- **Speech model:** a new PC has no voice until 7B decides how the model is supplied.
- **Stopped Ollama request:** the app returns at once, but the daemon may keep computing for up to 12 s.
- **Leaving the screen during a save:** read in the code, not tested. The save completes or fails on the server; the
  screen may not show which. Check recent bills or the khata.
- **Forecast accuracy:** only synthetic sales were used. No claim is made for a real shop.
- **Names not in the customer list** cannot be hidden from an optional model. The default engine sends nothing.

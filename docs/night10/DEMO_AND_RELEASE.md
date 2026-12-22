# Demo and release: Dukaan Sarthi 1.0.2

## The build

`release/night10/`, built from commit `fbbcc5b`. It contains every fix in `REPORT.md`. It is **not signed**. Earlier
release folders were not touched; the four 9C files still match the hashes in 9C's checklist.

| File | Bytes | SHA-256 |
|---|---:|---|
| `Dukaan Sarthi Setup 1.0.2.exe` | 383,591,520 | `A7AABB88F3877504E362DF3A7BDF2B51E625B75B03D7F6EC4C412FDE0EF2D726` |
| `win-unpacked/Dukaan Sarthi.exe` | 250,901,504 | `69682EB1442630A72DD3B288378086C0A55D6C7ACD5ECC62BE311C960DBDF888` |
| `win-unpacked/resources/backend/dukaan-backend.exe` | 20,721,776 | `F85453FA3866A8F06EDB8E9B765DF739E2A59469AC11489DEBDFC0646235D8BF` |
| `win-unpacked/resources/app.asar` | 151,493,971 | `B55F9D7852A51FB7D7509C228B78111FA2CA1490F6CE0245BAE11FA67FB597E2` |

Checked: the version is 1.0.2 everywhere, the window files are the ones that were tested, the Whisper base model and its notice
are inside, and there are no shop files, keys or logs. The backend was built at `9b4f9eb`; its source is identical at `fbbcc5b`.

Measured on this computer, with the 90-day shop: on screen 2.3 to 2.5 s after launch. Memory was 597 MB for all five
processes together (this counts shared memory more than once). The backend alone was 125 MB at start, and 337 MB once speech had
been used. The first speech answer took 1.5 to 1.9 s. A slower computer will be slower.

## Before the demo (do this once, early)

From the project folder in PowerShell. Both the shop and the window settings go in a throwaway folder; your own shop is not opened.

```powershell
$D = "$env:TEMP\sarthi_demo"
.\backend\.venv\Scripts\python.exe backend\scripts\seed_demo_shop.py --data-dir "$D\shop" --seed 42 --days 90
$env:DUKAAN_DATA_DIR = "$D\shop"
Start-Process ".\release\night10\win-unpacked\Dukaan Sarthi.exe" -ArgumentList "--user-data-dir=`"$D\profile`""
```

1. **More → English**. Check that the side bar says **Offline**.
2. **Customer Credit → Customers**: add `Meena Gupta` (9000000031) and `Meena Sharma` (9000000032). The shop already has Meena Joshi.
3. Leave the app open.

## Three minutes

| Time | Do | Expect |
|---|---|---|
| 0:00 | **Bill**. Type `2 parle`, press Enter, press **F9** | 2 × Parle-G Gold 250g, ₹50, saved with a bill number |
| 0:30 | **Print** on that bill, then Close | An A4 receipt for Rs 50.00. No thermal choice is offered |
| 0:50 | **Talk to Sarthi**, choose **Approve**. Type `Put 450 on Meena's credit account` | It asks which Meena and lists all three. Nothing is saved |
| 1:10 | Type `No, 350` | "Updated to ₹350 (was ₹450)", still asking which Meena |
| 1:20 | Type `Meena Gupta` | The form is filled and a review card shows the name and ₹350 |
| 1:35 | **Approve & Save** | Due ₹350 |
| 1:50 | **Reports**, scroll to **Forecast & reliability** | An amount for tomorrow, a likely range, and the average past miss |
| 2:20 | **More → हिन्दी** | The same page in Hindi |
| 2:35 | Close the app and open it with the same last two commands | The bill and Meena Gupta's ₹350 are still there |

**If voice fails**, type the same sentence; typing uses the same path after the words are recognised. Plan to type, and show
voice only as an extra. **If the app does not open**, start it again with the same commands: the shop is in `$D\shop`. **If
the shop gets muddled**, use a new folder name for `$D`.

Every step above was rehearsed in the 1.0.2 app by a script (`desktop/e2e/night10_demo_packaged.mjs`). Rehearse it once by hand too.

## Five claims you can defend

1. **It works without the internet.** The packaged backend saved bills, restored a backup and recognised speech with its
   web proxies pointed at a dead address and no model cache. *Limit:* the network card was not switched off, and speech was
   one clear computer-made sentence.
2. **A lost reply does not make a second bill.** The backend was killed twice in the middle of saving; sending everything again
   made no copies. *Limit:* tested on synthetic shops, not by pulling a real plug.
3. **The assistant does not save money entries by itself in Approve mode.** It asks when a name is unclear and a person
   presses Approve. *Limit:* it misunderstands some sentences, more often in Hindi (17 of 27 in our test).
4. **The books agree.** Drawer, credit, stock and reports match a separately written ledger to the paisa. *Limit:* an
   unclosed day is left out of the next day's opening cash; the app points it out.
5. **The forecast shows how wrong it has been.** It beat the best simple rule on 8 of 12 synthetic series for the next day,
   but only 1 of 12 for seven days. *Limit:* its range held 75 to 80% of days, not the 90% it aims at. Never call that accuracy.

## Before giving the installer to anyone

On a spare or virtual Windows computer, not your own:

1. Check the installer's SHA-256 against the table.
2. Install as a normal user. Windows will warn that the publisher is unknown.
3. Make a shop, set a PIN and write down the recovery code. Add one product, one bill and one backup.
4. Close. Task Manager must show no `Dukaan Sarthi` or `dukaan-backend`. Open again; the bill must be there.
5. Install 1.0.2 over a 1.0.0 or 1.0.1 test shop; the old bills must still be there.
6. Uninstall. The shop data should remain in `%APPDATA%\DukaanSarthi`.
7. Then try a real printer, a real microphone and a 4 GB computer.

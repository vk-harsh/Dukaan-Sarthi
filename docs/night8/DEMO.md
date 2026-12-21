# Three-minute demo, no internet

`desktop/e2e/night8_demo_e2e.mjs` runs these steps on the synthetic 90-day shop and blocks every address outside the
computer. The steps take about 21 seconds without talking, which leaves over two minutes for you.

## Before

1. Make a synthetic shop in its own folder. **Never use a real one.** From `backend`:
   `.venv/Scripts/python.exe scripts/seed_demo_shop.py --data-dir <folder> --seed 42 --days 90`, then start the app with
   `DUKAAN_DATA_DIR` set to that folder.
2. Add Demo Soap ₹30, Taaza Dahi 500ml ₹28, Taaza Dahi 1L ₹56, and the customer Suresh Sharma. Ramesh Sharma is already there.
3. Set an owner PIN. Take one backup. Turn Wi-Fi off.

## Say and do

| Time | Do | Say |
|---|---|---|
| 0:00 | Bill → Sarthi → Approve. Type `2 Demo Soap bill mein daalo` | It fills the bill. It does not save it |
| 0:20 | `What did we sell today?` | It answers, and the bill is still there |
| 0:35 | `2 Taaza Dahi bill mein daalo` | Two sizes match, so it asks |
| 0:50 | `Rehne do`, then `Sharma ji ke 500 udhaar likho` | Two Sharmas, so it asks. Choose Suresh |
| 1:05 | `नहीं, साढ़े तीन सौ` | A spoken correction: 350. Now click **Approve**. Only a click saves money |
| 1:25 | `What are tomorrow's expected sales?` | A range and the name of the method, not one confident number |
| 1:50 | Write a wrong ₹9,999 credit by hand | A mistake anyone can make |
| 2:05 | Settings → Restore a backup → View → tick → PIN → Replace data | Both sides are shown first. The app comes back with the old balance |
| 2:40 | Open Suresh's khata | ₹350 again |

In step 0:50 choose by name: "doosra wala" is whoever is second in the list on screen.

## If something is missing

- **Microphone:** type the same sentences. Voice fills the same box.
- **Settings says hands-free listening is off:** less than 2.5 GB of memory is free. The mic button still works. Close games
  and browsers before the viva, because speech is also slower then.
- **Printer:** open the receipt preview.
- **A step fails:** press Esc twice and do it by hand on the same screen. Every step has a normal button.
- **The restore looks slow:** wait. If the app is closed in the middle, opening it again finishes it or undoes it.

## Be ready to answer

- The forecast is a baseline on synthetic sales, so it shows the method and not real accuracy.
- Speech with a real microphone in a noisy shop has not been measured.
- The installer is not signed, so Windows shows a warning.

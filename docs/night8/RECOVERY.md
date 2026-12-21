# Backup and restore

This replaces section 2 of the Night 7B guide. Restore now has a screen.

## Take a backup

1. More → Settings → Data backup → **Back up now**.
2. Copy the newest **three** files from the backup folder to a USB drive. They share one name and end in `.duckdb`,
   `.sqlite` and `.manifest.json`. One or two of them are not a backup.

A backup on the same computer does not help if the computer is lost.

## Restore a backup

1. If the backup is on a USB drive, copy all three files into the backup folder first. The screen shows the folder
   under "Is the backup on a USB drive?".
2. Finish or save open work. Close other windows of the app.
3. More → Settings → Data backup → **Restore a backup**. Only the owner has this.
4. Choose a backup → **View**. Compare the shop name, the bills and the date with "Data now". Nothing has changed yet.
5. Tick the box, enter the **owner PIN**, press **Replace data**. If there is no PIN yet, the screen asks for one.
6. The app opens again and says which backup it is showing. Check one balance, one stock figure and the last bill.

Everything entered after that backup is removed. A backup of the data from just before the restore is made first and
appears in the same list, so a wrong choice can be undone the same way.

The owner PIN, the AI choice and strict-offline stay as they are on this computer. They do not come from the backup.

## If something goes wrong

| What you see | What to do |
|---|---|
| "One entry may not have been saved" | Press **Check records** on the notice at the top, then come back |
| "A file of this backup is missing" | Copy all three files again |
| "This backup is damaged" | Choose another one. The shop has not changed |
| "This backup is from a newer version of the app" | Update the app first |
| Power cut during a restore | Open the app again. It finishes the restore or puts the old shop back by itself, and says which |
| "The restore stopped", or the app opens only with a notice | Do not delete anything. Keep a copy of the whole data folder and ask for help. The app refuses new entries until it is safe |
| Another window says the shop data was restored | Press **Reload** there. Nothing was saved in it |

## How it stays safe

- Both databases are copied while no entry is being written, and each has a checksum.
- A restore works on a checked copy. A small file, `data/restore_work/state.json`, records how far it got. The next
  start reads it before opening the shop.
- Sarthi, voice, staff and the AI tools have no way to restore. The server asks for the PIN again each time.
- After a restore the shop's records have a new identity. Work from before it, in any window, is refused.

What was tested is in [REPORT.md](REPORT.md).

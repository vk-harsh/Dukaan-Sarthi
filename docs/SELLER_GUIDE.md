# Seller & Shopkeeper Deployment Guide (`docs/SELLER_GUIDE.md`)

*(Simple Hinglish + English guide for deploying, licensing, and supporting Dukaan Sarthi on kirana shop PCs)*

## 1. Kaunsa Plan Chunein? (Choosing Lite / Plus / Pro from PC Check)
App kholte hi **Computer & Plan Check** chalaiye:
- **PC speed `Dhimi` (Tier S — <=4 GB RAM ya HDD):** **Lite** choose karein (Sirf Keyboard/Mouse, zero lag, super fast billing, khata, daybook, GST & typed Q&A).
- **PC speed `Theek` (Tier M — 8 GB RAM, 4+ cores):** **Plus** choose karein (PC mic voice khata/billing + forecasting + udhaar alerts).
- **PC speed `Tez` (Tier L — 16 GB+ RAM, SSD):** **Pro** choose karein (Sab kuch: Pricing Optimizer, Festival Planner, Segments, Multi-Staff, optional local Ollama/Auto mode).

## 2. Install Steps & Windows SmartScreen Notice (`J6`)
Kyunki starter academic/pilot `.exe` installer par paid commercial code-signing certificate abhi nahi laga hai, Windows Defender **SmartScreen ("Windows protected your PC")** popup dikha sakta hai:
1. Popup par **"More info"** par click karein.
2. **"Run anyway"** dabayein — setup normally chalu ho jaayega.
3. App data hamesha user ke **`%APPDATA%\DukaanSarthi`** folder mein save hota hai; uninstall karne par purana khata/bill delete nahi hota unless manually delete kiya jaye.

## 3. Offline Licence Kaise Issue Karein? (No Internet Needed)
1. Customer apni Settings screen se apna **Machine Code** (`16-char code`) WhatsApp par bhejega.
2. Seller apne secure PC par (internet bina bhi) offline key tool chalaye:
   `backend\.venv\Scripts\python.exe tools\licensing\make_license.py --key-file D:\keys\vendor_private_key.json --customer "SharmaKirana" --plan plus --machine-code <CODE> --expires 2027-12-31 --out SharmaKirana.lic`
3. Customer woh `.lic` JSON **Settings -> Advanced -> Offline Licence Activation** mein paste karke **Activate** dabaye.
*Note: Expiry ya tampering hone par shop data lock nahi hota — app safely free `Lite` plan par aa jaata hai.*

## 4. Shopkeeper Support via WhatsApp (`Support Report .zip`)
Agar kisi dukaan par problem aaye:
1. Shopkeeper **Settings -> Computer & Plan -> Export Support Report (.zip)** dabaye.
2. Yeh zip file WhatsApp par bhejein — ismein sirf PC hardware stats, versions, DB migration status aur **redacted logs** hote hain (**kisi customer ka naam, phone ya bill bilkul nahi hota**).

## 5. Bijli (Power-Cut) aur Backup Salah
- Dukaan ke PC par ek basic **UPS** zaroor lagwayein taaki hardware SSD/HDD kharab na ho (SQLite WAL power-cut safe hai, par disk hardware ke liye UPS best hai).
- Har Saturday shop band karte waqt **Settings -> Backup** se ek copy **Pen Drive / alag drive** mein save karein.

# Dukaan Sarthi · English Copy & Rollout Inventory

This is a read-only translation deliverable for a separate future PR. **English is not enabled tonight** and neither `UILanguage` nor the server `Lang` validator was modified.

## Summary Counts (Source Strings Scanned)

| Area | Files / Lines with `pick()` or `t()` | Covered Here |
|---|---:|---|
| Home | 46 | Complete (all Home UI strings + Pro mode) |
| Sidebar | 19 | Complete (nav menu, role badge, More menu) |
| App / Kit / i18n | 7 | Rollout checklist + shared errors |
| Billing | 98 | Top 12 common labels |
| Khata | 42 | Top 12 common labels |
| Inventory (Maal) | 194 | Top 12 common labels |
| Hisaab (Reports) | 77 | Top 12 common labels |
| Setup / Settings / PIN / Help | 66 | Top 10 common labels |
| Server-generated (`today.py`, `sales_forecast.py`) | 2 modules | Complete job & forecast templates |

Absent variants are noted explicitly. Customer names, product names, SKUs, and user-entered text must never be translated. Keep ₹ and Indian digit grouping (`en-IN`).

## 1. Home (`desktop/src/screens/home/HomeScreen.tsx`)

| Proposed key | Component / fn | File:line | Hinglish | Hindi | Proposed English | Variables | Notes |
|---|---|---|---|---|---|---|---|
| `home.title` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:94` | `Aaj ki dukaan` | `आज की दुकान` | `Today in your shop` | — | Single visible `<h1>` |
| `home.mode.group` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:98` | `Home dikhane ka tareeka` | `होम दिखाने का तरीका` | `Home view style` | — | `aria-label` |
| `home.mode.simple` | `ViewModeButton` | `desktop/src/screens/home/HomeScreen.tsx:106` | `Seedha` | `सरल` | `Simple` | — | Button label (`aria-pressed`) |
| `home.mode.pro` | `ViewModeButton` | `desktop/src/screens/home/HomeScreen.tsx:113` | `Vistaar` | `विस्तार` | `Detailed` | — | Button label (`aria-pressed`) |
| `home.error.load` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:120` | `Aaj ka hisaab nahi khul paaya.` | `आज का हिसाब नहीं खुल पाया।` | `Could not load today's summary.` | `{error}` | Appends sanitized error |
| `home.error.retry` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:121` | `Dobara koshish` | `दोबारा कोशिश` | `Try again` | — | Retry button |
| `home.action.new_bill` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:133` | `Naya bill` | `नया बिल` | `New bill` | — | Primary CTA |
| `home.action.credit_sale` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:136` | `Udhaar likho` | `उधार लिखो` | `Record credit sale` | — | Distinct from payment received |
| `home.action.stock_in` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:140` | `Maal aaya` | `माल आया` | `Receive stock` | — | Owner only (`home.stock_in`) |
| `home.action.stock_view` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:144` | `Maal dekho` | `माल देखो` | `View stock` | — | Staff only (`home.stock`) |
| `home.action.speak` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:148` | `Bolkar karo` | `बोलकर करो` | `Use voice` | — | Opens assistant panel |
| `home.fact.cash` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:159` | `Galle mein aaj ka cash` | `गल्ले में आज का नकद` | `Cash in drawer` | `rupees` | Links to daybook |
| `home.fact.dues` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:165` | `Udhaar lena baaki` | `उधार लेना बाकी` | `Outstanding dues` | `rupees` | Links to Khata |
| `home.fact.low_stock` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:171` | `Maal khatam ya kam` | `माल ख़त्म या कम` | `Low or out of stock` | `count` | Links to Stock tab |
| `home.fact.low_stock_val` | `HomeScreen` | `desktop/src/screens/home/HomeScreen.tsx:172` | `{n} cheez` | `{n} चीज़` | `{n} item(s)` | `{n}` | Needs singular/plural for English |
| `home.sales.label` | `TodaySales` | `desktop/src/screens/home/HomeScreen.tsx:220` | `Aaj ki bikri` | `आज की बिक्री` | `Sales today` | — | Net of returns |
| `home.sales.net_note` | `TodaySales` | `desktop/src/screens/home/HomeScreen.tsx:223` | `Wapsi ghatakar` | `वापसी घटाकर` | `Net of returns` | — | Shown in Detailed view |
| `home.sales.meta` | `TodaySales` | `desktop/src/screens/home/HomeScreen.tsx:233` | `{bills} bill, {until} tak` | `{bills} बिल, {until} तक` | `{bills} bill(s), as of {until}` | `{bills}`, `{until}` | Needs singular/plural + locale time |
| `home.sales.avg_bill` | `TodaySales` | `desktop/src/screens/home/HomeScreen.tsx:241` | `Ausat bill` | `औसत बिल` | `Average bill` | — | Integer-paise rounded |
| `home.sales.last_week_label` | `TodaySales` | `desktop/src/screens/home/HomeScreen.tsx:248` | `Pichhle {lastWeekLabel}` | `पिछले {lastWeekLabel}` | `Last {lastWeekLabel}` | `{weekday}`, `{date}` | Uses `dateLabel` (no UTC shift) |
| `home.compare.missing_pro` | `comparison` | `desktop/src/screens/home/HomeScreen.tsx:268` | `Pichhle {when} se milan uplabdh nahi hai.` | `पिछले {when} से मिलान उपलब्ध नहीं है।` | `No comparison available for {when}.` | `{when}` | When `last_week_sales === null` |
| `home.compare.missing_simple` | `comparison` | `desktop/src/screens/home/HomeScreen.tsx:269` | `Pichhle {day} koi bill nahi tha.` | `पिछले {day} कोई बिल नहीं था।` | `No bills last {day}.` | `{day}` | Simple view variant |
| `home.compare.same` | `comparison` | `desktop/src/screens/home/HomeScreen.tsx:272` | `Pichhle {when} isi samay tak bhi itni hi bikri thi.` | `पिछले {when} इसी समय तक भी इतनी ही बिक्री थी।` | `Same sales as {when} by this time.` | `{when}` | No percentage |
| `home.compare.up` | `comparison` | `desktop/src/screens/home/HomeScreen.tsx:276` | `▲ Pichhle {when} ke isi samay se {amount} zyada` | `▲ पिछले {when} के इसी समय से {amount} ज़्यादा` | `▲ {amount} more than {when} by this time` | `{when}`, `{amount}` | Rupee diff only |
| `home.compare.down` | `comparison` | `desktop/src/screens/home/HomeScreen.tsx:277` | `▼ Pichhle {when} ke isi samay se {amount} kam` | `▼ पिछले {when} के इसी समय से {amount} कम` | `▼ {amount} less than {when} by this time` | `{when}`, `{amount}` | Rupee diff only |
| `home.onboarding.title` | `FirstSteps` | `desktop/src/screens/home/HomeScreen.tsx:288` | `Namaste! Yahan se shuru karein` | `नमस्ते! यहाँ से शुरू करें` | `Welcome! Start here` | — | New shop card |
| `home.onboarding.step1` | `FirstSteps` | `desktop/src/screens/home/HomeScreen.tsx:292` | `1. Apni 5-10 sabse zyada bikne wali cheezein likhein.` | `1. अपनी 5-10 सबसे ज़्यादा बिकने वाली चीज़ें लिखें।` | `1. Add your 5–10 best-selling items.` | — | Owner only when no products |
| `home.onboarding.add_stock` | `FirstSteps` | `desktop/src/screens/home/HomeScreen.tsx:294` | `Maal jodo` | `माल जोड़ो` | `Add stock` | — | Button |
| `home.onboarding.step2` | `FirstSteps` | `desktop/src/screens/home/HomeScreen.tsx:301` | `Pehla bill banaiye. Bikri yahin dikhne lagegi.` | `पहला बिल बनाइए। बिक्री यहीं दिखने लगेगी।` | `Create your first bill. Sales will appear here.` | — | Prefix `2. ` when step 1 shown |
| `home.onboarding.first_bill` | `FirstSteps` | `desktop/src/screens/home/HomeScreen.tsx:304` | `Pehla bill banao` | `पहला बिल बनाओ` | `Create first bill` | — | Button |
| `home.jobs.title_count` | `Jobs` | `desktop/src/screens/home/HomeScreen.tsx:354` | `Aaj {ka/ke} {count} kaam` | `आज {का/के} {count} काम` | `{count} task(s) for today` | `{count}` | Hinglish/Hindi vary `ka/ke` |
| `home.jobs.title` | `Jobs` | `desktop/src/screens/home/HomeScreen.tsx:355` | `Aaj ke kaam` | `आज के काम` | `Today's tasks` | — | Fallback title |
| `home.jobs.missing` | `Jobs` | `desktop/src/screens/home/HomeScreen.tsx:360` | `Aaj ke kaam ki list abhi nahi mil paayi. Baaki sab chalu hai.` | `आज के काम की सूची अभी नहीं मिल पाई। बाकी सब चालू है।` | `Today's task list is unavailable right now. Everything else still works.` | — | Graceful fallback |
| `home.jobs.loading` | `Jobs` | `desktop/src/screens/home/HomeScreen.tsx:363` | `Dekh rahe hain…` | `देख रहे हैं…` | `Checking…` | — | Loading state |
| `home.jobs.empty` | `Jobs` | `desktop/src/screens/home/HomeScreen.tsx:365` | `Aaj koi zaroori kaam baaki nahi hai.` | `आज कोई ज़रूरी काम बाकी नहीं है।` | `No urgent tasks left today.` | — | Empty list |
| `home.jobs.urgent` | `Jobs` | `desktop/src/screens/home/HomeScreen.tsx:374` | `Aaj hi` | `आज ही` | `Today` | — | Only allowed red badge |
| `home.jobs.why` | `Jobs` | `desktop/src/screens/home/HomeScreen.tsx:379` | `Kyun?` | `क्यों?` | `Why?` | `{job.reason}` | Server supplies `reason` |
| `home.jobs.low_confidence` | `Jobs` | `desktop/src/screens/home/HomeScreen.tsx:390` | `Abhi sirf {basis_days} din ke bill hain, isliye yeh kaccha andaza hai.` | `अभी सिर्फ़ {basis_days} दिन के बिल हैं, इसलिए यह कच्चा अंदाज़ा है।` | `Only {basis_days} day(s) of bills so far, so this is a rough estimate.` | `{basis_days}` | Plural needed |
| `home.week.prefix` | `WeekStrip` | `desktop/src/screens/home/HomeScreen.tsx:417` | `7 din:` | `7 दिन:` | `7 days:` | `{bestDayTitle}` | Combines with `conclusions.ts` |
| `home.week.open_reports` | `WeekStrip` | `desktop/src/screens/home/HomeScreen.tsx:421` | `Poora hisaab dekho` | `पूरा हिसाब देखो` | `View reports` | — | Opens Hisaab |
| `home.week.aria` | `WeekStrip` | `desktop/src/screens/home/HomeScreen.tsx:425` | `Pichhle 7 din ki bikri` | `पिछले 7 दिन की बिक्री` | `Sales over the last 7 days` | — | `aria-label` |
| `home.week.today` | `WeekStrip` | `desktop/src/screens/home/HomeScreen.tsx:445` | `Aaj` | `आज` | `Today` | — | Today bar label |
| `home.week.partial_note` | `WeekStrip` | `desktop/src/screens/home/HomeScreen.tsx:455` | `Har din ka kul (aaj ka din abhi poora nahi)` | `हर दिन का कुल (आज का दिन अभी पूरा नहीं)` | `Daily totals (today is still in progress)` | — | Detailed view |
| `home.week.total` | `WeekStrip` | `desktop/src/screens/home/HomeScreen.tsx:458` | `7 din kul: {total}` | `7 दिन कुल: {total}` | `7-day total: {total}` | `{total}` | Integer-paise sum |
| `home.week.so_far` | `WeekStrip` | `desktop/src/screens/home/HomeScreen.tsx:433,471` | `(abhi tak)` | `(अभी तक)` | `(so far)` | — | Marks incomplete day |

## 2. Sidebar (`desktop/src/components/Shell/Sidebar.tsx`)

| Proposed key | Component / fn | File:line | Hinglish | Hindi | Proposed English | Variables | Notes |
|---|---|---|---|---|---|---|---|
| `nav.home` | `MENU` | `desktop/src/components/Shell/Sidebar.tsx:10` | `Home` | `होम` | `Home` | — | — |
| `nav.bill` | `MENU` | `desktop/src/components/Shell/Sidebar.tsx:11` | `Bill` | `बिल` | `Bill` | — | — |
| `nav.stock` | `MENU` | `desktop/src/components/Shell/Sidebar.tsx:12` | `Maal` | `माल` | `Stock` | — | — |
| `nav.khata` | `MENU` | `desktop/src/components/Shell/Sidebar.tsx:13` | `Khata` | `खाता` | `Credit book` | — | — |
| `nav.reports` | `MENU` | `desktop/src/components/Shell/Sidebar.tsx:14` | `Hisaab` | `हिसाब` | `Reports` | — | — |
| `nav.role.staff` | `Sidebar` | `desktop/src/components/Shell/Sidebar.tsx:58` | `Staff (munafa chhupa hai)` | `स्टाफ़ (मुनाफ़ा छुपा है)` | `Staff (profit hidden)` | — | Role badge |
| `nav.role.owner` | `Sidebar` | `desktop/src/components/Shell/Sidebar.tsx:59` | `Maalik` | `मालिक` | `Owner` | — | Role badge |
| `nav.demo_open` | `Sidebar` | `desktop/src/components/Shell/Sidebar.tsx:63` | `Demo Data khula hai` | `डेमो डेटा खुला है` | `Demo data is open` | — | Badge |
| `nav.main_aria` | `Sidebar` | `desktop/src/components/Shell/Sidebar.tsx:68` | `Mukhya menu` | `मुख्य मेनू` | `Main menu` | — | `aria-label` |
| `nav.assistant` | `Sidebar` | `desktop/src/components/Shell/Sidebar.tsx:87` | `Sarthi se bolo` | `सारथी से बोलो` | `Talk to Sarthi` | — | Keeps product name |
| `nav.more` | `Sidebar` | `desktop/src/components/Shell/Sidebar.tsx:106` | `Aur` | `और` | `More` | — | Menu toggle |
| `more.import` | `MoreMenu` | `desktop/src/components/Shell/Sidebar.tsx:140` | `File laao (Excel, Tally)` | `फ़ाइल लाओ (Excel, Tally)` | `Import file (Excel, Tally)` | — | — |
| `more.settings` | `MoreMenu` | `desktop/src/components/Shell/Sidebar.tsx:144` | `Settings` | `सेटिंग` | `Settings` | — | Owner only |
| `more.help` | `MoreMenu` | `desktop/src/components/Shell/Sidebar.tsx:148` | `Madad` | `मदद` | `Help` | — | — |
| `more.demo_reset` | `MoreMenu` | `desktop/src/components/Shell/Sidebar.tsx:157` | `Demo Data phir se kholo` | `डेमो डेटा फिर से खोलो` | `Reload demo data` | — | — |
| `more.language` | `MoreMenu` | `desktop/src/components/Shell/Sidebar.tsx:161` | `Bhasha` | `भाषा` | `Language` | — | Add 3rd button (`lang.en`) later |
| `more.role` | `MoreMenu` | `desktop/src/components/Shell/Sidebar.tsx:168` | `Kaun chala raha hai` | `कौन चला रहा है` | `Who is using the app` | — | Role picker label |
| `more.text_size` | `MoreMenu` | `desktop/src/components/Shell/Sidebar.tsx:175` | `Likhai` | `लिखाई` | `Text size` | — | Choices: `Normal` / `Large` |
| `more.theme_light` | `MoreMenu` | `desktop/src/components/Shell/Sidebar.tsx:187` | `Ujla rang karo` | `उजला रंग करो` | `Switch to light` | — | Dark mode toggle |
| `more.theme_dark` | `MoreMenu` | `desktop/src/components/Shell/Sidebar.tsx:187` | `Gehra rang karo` | `गहरा रंग करो` | `Switch to dark` | — | Dark mode toggle |

## 3. Common Labels by Screen (Top 10–12 each)

### Billing (`desktop/src/components/BillingPOS.tsx`, `desktop/src/screens/bill/Payment.tsx`)

| Proposed key | File:line | Hinglish | Hindi | Proposed English | Variables |
|---|---|---|---|---|---|
| `bill.title` | `BillingPOS.tsx:288` | `Naya bill` | `नया बिल` | `New bill` | — |
| `bill.items_title` | `BillingPOS.tsx:306` | `Is bill ka maal` | `इस बिल का माल` | `Items on this bill` | — |
| `bill.clear` | `BillingPOS.tsx:310` | `Bill khaali karein` | `बिल खाली करें` | `Clear bill` | — |
| `bill.err_empty` | `BillingPOS.tsx:100` | `Pehle bill mein maal jodein.` | `पहले बिल में माल जोड़ें।` | `Add an item to the bill first.` | — |
| `bill.err_credit_name` | `BillingPOS.tsx:114` | `Udhaar ke liye grahak ka naam likhein.` | `उधार के लिए ग्राहक का नाम लिखें।` | `Enter a customer name for a credit sale.` | — |
| `bill.saved` | `BillingPOS.tsx:132` | `Bill {invoice_no} save ho gaya: {total}.` | `बिल {invoice_no} सेव हो गया: {total}।` | `Saved bill {invoice_no}: {total}.` | `{invoice_no}`, `{total}` |
| `bill.payment_mode` | `Payment.tsx:42` | `Paisa kaise mila? (F4)` | `पैसा कैसे मिला? (F4)` | `How was it paid? (F4)` | — |
| `bill.mode_cash` | `Payment.tsx:16` | `Cash` | `कैश` | `Cash` | — |
| `bill.mode_credit` | `Payment.tsx:18` | `Udhaar` | `उधार` | `Credit` | — |
| `bill.amount_received` | `Payment.tsx:61` | `Abhi kitna diya? ₹` | `अभी कितना दिया? ₹` | `Amount received now (₹)` | — |
| `bill.to_credit` | `Payment.tsx:101` | `Khate mein jayega: {due}` | `खाते में जाएगा: {due}` | `Added to credit book: {due}` | `{due}` |
| `bill.change_due` | `Payment.tsx:106` | `Wapas dein: {extra}` | `वापस दें: {extra}` | `Change to return: {extra}` | `{extra}` |

### Khata (`desktop/src/screens/khata/KhataScreen.tsx`)

| Proposed key | File:line | Hinglish | Hindi | Proposed English | Variables |
|---|---|---|---|---|---|
| `khata.tab.credit` | `KhataScreen.tsx:13` | `Khata / Udhaar` | `खाता / उधार` | `Credit book` | — |
| `khata.tab.customers` | `KhataScreen.tsx:14` | `Grahak` | `ग्राहक` | `Customers` | — |
| `khata.tab.daybook` | `KhataScreen.tsx:15` | `Roznamcha` | `रोज़नामचा` | `Daybook` | — |
| `khata.action.credit_sale` | `KhataScreen.tsx:193` | `Udhaar likho` | `उधार लिखें` | `Record credit sale` | Money owed by customer |
| `khata.action.payment_in` | `KhataScreen.tsx:194` | `Paisa mila` | `पैसा मिला` | `Payment received` | Money paid back |
| `khata.amount` | `KhataScreen.tsx:195` | `Rakam ₹` | `रकम ₹` | `Amount (₹)` | — |
| `khata.total_due` | `KhataScreen.tsx:209` | `Kul udhaar` | `कुल उधार` | `Outstanding dues` | `{total}` |
| `khata.outstanding_title` | `KhataScreen.tsx:237` | `Baaki hisaab` | `बाकी हिसाब` | `Open balances` | — |
| `khata.sort_oldest` | `KhataScreen.tsx:243` | `Sabse purana` | `सबसे पुराना` | `Oldest first` | — |
| `khata.sort_largest` | `KhataScreen.tsx:244` | `Sabse bada` | `सबसे बड़ा` | `Largest first` | — |
| `khata.customer` | `KhataScreen.tsx:263` | `Grahak` | `ग्राहक` | `Customer` | — |
| `khata.mode_cash` | `KhataScreen.tsx:302` | `Nakad` | `नकद` | `Cash` | — |

### Inventory / Maal (`desktop/src/screens/maal/`)

| Proposed key | File:line | Hinglish | Hindi | Proposed English | Variables |
|---|---|---|---|---|---|
| `maal.tab.stock` | `MaalScreen.tsx:10` | `Stock` | `स्टॉक` | `Stock` | — |
| `maal.tab.purchase` | `MaalScreen.tsx:11` | `Maal aaya` | `माल आया` | `Purchases` | — |
| `maal.tab.suppliers` | `MaalScreen.tsx:12` | `Supplier` | `सप्लायर` | `Suppliers` | — |
| `maal.add_product` | `StockTab.tsx:103` | `Naya maal jodein` | `नया माल जोड़ें` | `Add item` | — |
| `maal.import` | `StockTab.tsx:108` | `File se laayein` | `फ़ाइल से लाएँ` | `Import file` | — |
| `maal.search` | `StockTab.tsx:176` | `Maal dhundein: naam, SKU ya barcode scan` | `माल ढूँढें: नाम, SKU या बारकोड स्कैन` | `Search stock by name, SKU, or barcode` | — |
| `maal.filter_all` | `StockTab.tsx:187` | `Sab` | `सब` | `All` | `{count}` |
| `maal.select_low` | `StockTab.tsx:206` | `Sab kam maal chunein` | `सब कम माल चुनें` | `Select low stock` | — |
| `maal.state.out` | `stockWords.ts:20` | `Khatam` | `खत्म` | `Out of stock` | — |
| `maal.state.low` | `stockWords.ts:21` | `Kam hai` | `कम है` | `Low` | — |
| `maal.state.slow` | `stockWords.ts:22` | `Nahi bik raha` | `नहीं बिक रहा` | `Slow-moving` | — |
| `maal.state.ok` | `stockWords.ts:23` | `Theek hai` | `ठीक है` | `In stock` | — |

### Hisaab / Reports (`desktop/src/screens/hisaab/`)

| Proposed key | File:line | Hinglish | Hindi | Proposed English | Variables |
|---|---|---|---|---|---|
| `reports.back` | `HisaabScreen.tsx:47` | `Hisaab par wapas` | `हिसाब पर वापस` | `Back to reports` | — |
| `reports.range_aria` | `HisaabScreen.tsx:118` | `Kitne din ka hisaab` | `कितने दिन का हिसाब` | `Report period` | — |
| `reports.range_days` | `HisaabScreen.tsx:127` | `{n} din` | `{n} दिन` | `{n} days` | `{n}` |
| `reports.show_numbers` | `HisaabScreen.tsx:132` | `Number dikhao` | `नंबर दिखाओ` | `Show table` | — |
| `reports.hide_numbers` | `HisaabScreen.tsx:132` | `Number chhupao` | `नंबर छुपाओ` | `Hide table` | — |
| `reports.more_analysis` | `HisaabScreen.tsx:135` | `Aur jaankari` | `और जानकारी` | `More analysis` | — |
| `reports.error` | `HisaabScreen.tsx:141` | `Hisaab nahi khul paaya.` | `हिसाब नहीं खुल पाया।` | `Could not load reports.` | `{error}` |
| `reports.sales_period` | `HisaabScreen.tsx:248` | `Pichhle {n} din ki bikri` | `पिछले {n} दिन की बिक्री` | `Sales (last {n} days)` | `{n}` |
| `reports.bills` | `HisaabScreen.tsx:254` | `Bill` | `बिल` | `Bills` | — |
| `reports.profit` | `HisaabScreen.tsx:259` | `Munafa` | `मुनाफ़ा` | `Profit` | Owner only |
| `reports.close_day.title` | `CloseDay.tsx:70` | `{day} ka hisaab band karna baaki hai` | `{day} का हिसाब बंद करना बाकी है` | `Close day for {day}` | `{day}` |
| `reports.close_day.cta` | `CloseDay.tsx:94` | `Hisaab band karo` | `हिसाब बंद करो` | `Close day` | — |

### Setup & Settings (`desktop/src/components/Shell/SettingsScreen.tsx`)

| Proposed key | File:line | Hinglish | Hindi | Proposed English | Variables |
|---|---|---|---|---|---|
| `settings.pin.title` | `SettingsScreen.tsx:38` | `Maalik ka PIN` | `मालिक का PIN` | `Owner PIN` | — |
| `settings.pin.action` | `SettingsScreen.tsx:47` | `PIN banayein ya badlein` | `PIN बनाएँ या बदलें` | `Set or change PIN` | — |
| `settings.privacy.title` | `SettingsScreen.tsx:56` | `Aapka data isi computer par hai` | `आपका डेटा इसी कंप्यूटर पर है` | `Your data stays on this computer` | — |
| `settings.privacy.local_on` | `SettingsScreen.tsx:66` | `Internet band hai` | `इंटरनेट बंद है` | `Offline mode on` | — |
| `settings.privacy.local_off` | `SettingsScreen.tsx:66` | `Internet chalu hai` | `इंटरनेट चालू है` | `Online mode on` | — |
| `settings.shop.title` | `SettingsScreen.tsx:134` | `Bill par kya chhape` | `बिल पर क्या छपे` | `Printed bill details` | — |
| `settings.shop.name` | `SettingsScreen.tsx:137` | `Dukaan ka naam` | `दुकान का नाम` | `Shop name` | — |
| `settings.shop.address` | `SettingsScreen.tsx:138` | `Pata` | `पता` | `Address` | — |
| `settings.shop.phone` | `SettingsScreen.tsx:140` | `Phone` | `फ़ोन` | `Phone` | — |
| `settings.shop.save` | `SettingsScreen.tsx:144` | `Save karo` | `सेव करो` | `Save` | — |

## 4. Server-Generated Text Inventory

`backend/routes/today.py:13` defines `Lang = Literal["hinglish", "hi"]`. Adding `en` to the frontend picker without updating the server will fail query validation (HTTP 422) on `/api/home/jobs` and `/api/forecast/sales`.

| Module & fn | Kind / Case | Hinglish | Hindi | Proposed English | Variables |
|---|---|---|---|---|---|
| `today.py:restock_job` | `restock` | `{what} mangwa lo` (staff: `Maalik ko batao: {what} kam hai`) | `{what} मंगवा लो` (staff: `मालिक को बताओ: {what} कम है`) | `Reorder {what}` (staff: `Tell owner: {what} is low`) | `{what}`, `{days}`, `{sold}`, `{lost}`, `{d}` |
| `today.py:collect_job` | `collect` | `{name} se {amount} udhaar lena hai` | `{name} से {amount} उधार लेना है` | `Collect {amount} from {name}` | `{name}`, `{amount}`, `{days}` |
| `today.py:count_stock_job` | `count_stock` | `{what} ka stock gino` | `{what} का स्टॉक गिनो` | `Count stock for {what}` | `{what}`, `{name}`, `{stock}` |
| `today.py:slow_stock_job` | `slow_stock` | `{total} ka ruka hua maal nikaalo` | `{total} का रुका हुआ माल निकालो` | `Clear {total} of slow stock` | `{total}`, `{n}`, `{d}`, `{name}` |
| `today.py:add_cost_job` | `add_cost` | `{what} ka kharid daam likho` | `{what} का खरीद दाम लिखो` | `Add purchase cost for {what}` | `{what}`, `{name}` |
| `today.py:close_day_job` | `close_day` | `{day} ka hisaab band karo` | `{day} का हिसाब बंद करो` | `Close day for {day}` | `{day}`, `{cash}` |
| `today.py:backup_job` | `backup` | `Dukaan ke data ka backup lo` | `दुकान के डेटा का बैकअप लो` | `Back up shop data` | `{days}`, `{bills}` |
| `today.py:setup_jobs` | `setup` (3 steps) | `Apna maal jodo` / `Dukaan ka naam likho` / `Pehla bill banao` | `अपना माल जोड़ो` / `दुकान का नाम लिखो` / `पहला बिल बनाओ` | `Add your stock` / `Add shop name` / `Create first bill` | `{printed_name}` |
| `sales_forecast.py:_message` | flat / peak | `Agle {n} din roz karib {amount}...` | `अगले {n} दिन रोज़ करीब {amount}...` | `About {amount}/day expected over the next {n} days ({low}–{high})` | `{n}`, `{amount}`, `{low}`, `{high}`, `{basis_days}` |
| `sales_forecast.py:forecast_sales` | not enough data | `Andaza lagane ke liye abhi {more} din ke bill aur chahiye.` | `अंदाज़ा लगाने के लिए अभी {more} दिन के बिल और चाहिए।` | `{more} more day(s) of bills needed for a forecast.` | `{more}` |

Note: `today.py:242` and `sales_forecast.py:91,155` use binary `if lang == "hi" else ...` — adding `"en"` requires a 3-way selector plus an `"en"` entry in `WEEKDAYS` (`sales_forecast.py:35-38`).

## 5. Exact Rollout Checklist (Places to Update Later)

1. `desktop/src/i18n/strings.ts`: Extend `UILanguage = 'hinglish' | 'hi' | 'en'` and add `UI_STRINGS.en`.
2. `desktop/src/ui/kit.tsx:7`: Update `pick(lang, hinglish, hi, en)` (keep `en` required or migrate to keyed table so missing English fails TypeScript compilation). Keep `rupees()` on `'en-IN'`.
3. `desktop/src/App.tsx:77` (**OverlayWindow**): Add `'en'` to `useSaved<UILanguage>('dukaan_sarthi_lang', ['hinglish', 'hi', 'en'])`.
4. `desktop/src/App.tsx:106` (**Shop**): Add `'en'` to the second `useSaved<UILanguage>('dukaan_sarthi_lang', ['hinglish', 'hi', 'en'])`.
5. `desktop/src/App.tsx:197`: Map `document.documentElement.lang = uiLang === 'hi' ? 'hi' : uiLang === 'en' ? 'en' : 'hi-Latn'`.
6. `desktop/src/App.tsx:310`: Accept `'en'` in `sarthi:set-lang` event handler.
7. `desktop/src/components/Shell/Sidebar.tsx:160-166`: Add third option (`id: 'lang.en'`, label `'English'`) and adjust `Choice` grid from `grid-cols-2` to handle 3 buttons cleanly.
8. `desktop/src/registry/actionRegistry.ts`: Add `'lang.en'` entry if voice/assistant should switch to English.
9. `desktop/src/components/SetupAssistant.tsx:429`: Notice it currently checks `lang === 'english'` (not `'en'`) — align with canonical `'en'` code or deprecate.
10. Date/time locale helpers: `HomeScreen.tsx:215`, `conclusions.ts:24`, `SettingsScreen.tsx:190,248`, `maal/format.ts:22,30`, `RecentBills.tsx:57`, `KhataScreen.tsx:340`. Always keep `en-IN` for English/Hinglish Indian number formatting and local `T00:00` parsing to avoid UTC shifts.
11. `backend/routes/today.py:13`: Extend `Lang = Literal["hinglish", "hi", "en"]`.
12. `backend/bi_engine/today.py:241-242` & `backend/bi_engine/sales_forecast.py:35-38,90-117,153-157`: Add English copy and `WEEKDAYS["en"]`.

## 6. How to Test All Three Languages Later (One Example Per Layer)

- **TypeScript / Unit (`pick` & helpers):** Compile with `npm run type-check` and assert `pick('en', 'Naya bill', 'नया बिल', 'New bill') === 'New bill'`, plus verify singular/plural outputs and `rupees(123456.5)` stays `'₹1,23,456.50'`.
- **Backend API (`pytest`):** Request `GET /api/home/jobs?lang=en` and `GET /api/forecast/sales?lang=en` and assert HTTP 200 with English `title`/`reason`/`message` and no Hinglish/Hindi leftovers.
- **Browser E2E (Playwright):** Extend the language matrix from 2 to 3 (`hinglish`, `hi`, `en`), verify `document.documentElement.lang === 'en'`, persistence across reload via `dukaan_sarthi_lang`, `OverlayWindow` renders English, and no overflow or clipped buttons at `1024×768`.

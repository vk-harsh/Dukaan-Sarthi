# Visual Inspection Notes: Full Report PDF & Viva Slides (`Step 7`)

- **Render Script:** [`scripts/render_report_and_slides.ps1`](../scripts/render_report_and_slides.ps1) (WinRT `Windows.Data.Pdf.PdfDocument` -> `results/full_report_pages/page_*.png`; PowerPoint COM `Export("PNG", 1280, 720)` -> `results/slide_pages/Slide*.PNG`)
- **Report Generators:** [`scripts/gen_report_figs.py`](../scripts/gen_report_figs.py) (`matplotlib 3.10.9` dev-time figure synthesis) + [`scripts/render_full_report.py`](../scripts/render_full_report.py) -> `docs/Dukaan_Sarthi_Full_Report.md` & `docs/Dukaan_Sarthi_Full_Report.pdf`
- **Slide Generator:** [`scripts/generate_viva_slides.py`](../scripts/generate_viva_slides.py) (`python-pptx 1.0.2` dev-only tool justified strictly for generating offline PPTX slide decks; never imported by backend runtime) -> `docs/Dukaan_Sarthi_Viva_Slides.pptx`

## Summary of Visual Checks & Resolved Defects

1. **Initial PDF Render (`17 pages` -> Upgraded to `29 pages` within 25–40 page target):**
   - *Fix Applied:* Added Cover Page, Table of Contents, proportional table widths, full 16-row Frozen Held-Out Failure matrix, SQLite Schema & API Role Permissions tables, Power-Cut cycle table, Playwright Step table, `pip-audit` package table, and Electron Security table pulled cleanly from `docs/EVAL.json`.
   - *Markdown Italic & Alignment Fix:* Fixed `_safe()` so single-asterisk emphasis (`*kirana*`, `*udhaar*`, `*Samjhao*`) no longer leaks literal `*` characters, and switched `fpdf2` cells to `align="L"` removing word-justified spacing gaps.
   - *Real Latency Consistency Fix:* Eliminated manual prose typo (`19.29 ms`) by sourcing `ps_rows[-1]['nl2sql_median_ms']` (`12.25 ms` at `500k` rows) directly from `docs/EVAL.json`.
2. **Orphan Heading & Stub-Page Elimination (`page_05.png`, `page_10.png`):**
   - *Defect Caught:* First 31-page pass left a 2-bullet stub on `page_05.png` before `Section 4` and orphaned Section `6.3` heading text above a page break separating Figure 4 onto the next page.
   - *Fix Applied:* Removed unnecessary `<!-- PAGE_BREAK -->` before Section 4 and placed break cleanly *above* `### 6.3` so Section `6.3` prose stays paired with `Figure 4` on `page_10.png`. Re-verified total pages = `29` (`>= 58 KB` per page, zero empty/stub pages).
3. **Table Header / URL / SQL Cell Reflow (`page_15`, `page_16`, `page_27`, `page_29`):**
   - *Defect Caught:* Token spacing helper broke URLs (`https:// cheatsheetseries.owasp.org/`) and filenames (`scripts/ check_...`) in body prose; `"Acknowledged Commits"` split mid-word in the 8-column powercut table; Held-Out failure SQL strings truncated tightly at 78 chars.
   - *Fix Applied:* Restricted long-token soft breaks strictly to inside table cells (`break_long_tokens=True`), shortened header to `Acked Commits`, applied proportional `[0.07, 0.13, 0.15, 0.30, 0.35]` widths on the failure matrix, and expanded SQL output snippet budget to `120` chars.
4. **Slide 6 Figure & Caption Check (`Slide6.PNG`):**
   - *Defect Caught:* Slide 6 caption read `500-query` instead of `600-query`, and the grey footnote `*Same 31 questions after parser fixes` overlapped slightly onto the red bar in `fig6_nl2sql_accuracy.png`.
   - *Fix Applied:* Moved the matplotlib footnote cleanly beneath the axes (`fig.text(0.27, -0.02, ...)`) and updated Slide 6 caption to read `{pt['total_perturbations']}-query` (`600-query`). Re-rendered and re-inspected all 14 slide PNGs cleanly (`Slide1.PNG` .. `Slide14.PNG`): zero overflows, zero clipped text, readable fonts, all diagrams & UI screenshots sharp.

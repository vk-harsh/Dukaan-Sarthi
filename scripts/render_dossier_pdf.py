"""
Generate clean PDF from Dukaan Sarthi + Assistant Project Dossier using fpdf2.
Preserves inline code inside table cells and prevents orphan headings at page bottoms.
"""

import re
from pathlib import Path
from fpdf import FPDF

ROOT = Path(__file__).resolve().parent.parent


def _clean_latin1(text: str) -> str:
    replacements = {
        "—": "-",
        "–": "-",
        "₹": "Rs.",
        "’": "'",
        "‘": "'",
        "“": '"',
        "”": '"',
        "·": "|",
        "→": "->",
        "≥": ">=",
        "≤": "<=",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    # Strip markdown bold/backticks while keeping inline code text intact
    text = text.replace("**", "").replace("`", "")
    return text.encode("latin-1", errors="replace").decode("latin-1")


class DossierPDF(FPDF):
    def header(self):
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(110, 110, 120)
        self.cell(0, 6, "Dukaan Sarthi + Assistant - Project Dossier", align="R", new_x="LMARGIN", new_y="NEXT")

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(110, 110, 120)
        self.cell(0, 8, f"Page {self.page_no()}", align="C")

    def ensure_space(self, needed_mm: float):
        if self.get_y() + needed_mm > self.h - self.b_margin:
            self.add_page()


def render_markdown_to_pdf(md_text: str, out_pdf: Path) -> None:
    pdf = DossierPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    lines = md_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip() or line.strip() == "---":
            pdf.ln(2)
            i += 1
            continue

        # Table block
        if line.strip().startswith("|") and i + 1 < len(lines) and "|" in lines[i + 1]:
            tbl_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                tbl_lines.append(lines[i].strip())
                i += 1
            rows = []
            for idx, tl in enumerate(tbl_lines):
                if idx == 1 and re.match(r"^\|[\s\-:|]+\|$", tl):
                    continue
                cells = [_clean_latin1(c.strip()) for c in tl.strip("|").split("|")]
                rows.append(cells)
            if rows:
                ncols = max(len(r) for r in rows)
                col_w = (pdf.w - pdf.l_margin - pdf.r_margin) / max(1, ncols)
                pdf.ensure_space(18)
                for r_idx, r in enumerate(rows):
                    pdf.set_font("Helvetica", "B" if r_idx == 0 else "", 8.5)
                    pdf.set_fill_color(235, 243, 255) if r_idx == 0 else pdf.set_fill_color(250, 252, 255)
                    row_h = 6
                    # Compute max lines needed in this row
                    max_lines = 1
                    for c_idx in range(ncols):
                        txt = r[c_idx] if c_idx < len(r) else ""
                        est = max(1, int(len(txt) * 1.85 / max(10, col_w)) + 1)
                        max_lines = max(max_lines, est)
                    cell_h = max(6, max_lines * 4.5)
                    pdf.ensure_space(cell_h + 2)
                    y_start = pdf.get_y()
                    x_start = pdf.l_margin
                    for c_idx in range(ncols):
                        txt = r[c_idx] if c_idx < len(r) else ""
                        pdf.set_xy(x_start + c_idx * col_w, y_start)
                        pdf.multi_cell(col_w, 4.5, txt, border=1, fill=(r_idx == 0))
                    pdf.set_y(y_start + cell_h)
                pdf.set_x(pdf.l_margin)
                pdf.ln(3)
            continue

        # Headings (prevent orphan heading at page bottom)
        if line.startswith("# "):
            pdf.ensure_space(22)
            pdf.set_font("Helvetica", "B", 16)
            pdf.set_text_color(29, 78, 216)
            pdf.multi_cell(0, 8, _clean_latin1(line[2:]))
            pdf.set_text_color(20, 20, 30)
            pdf.ln(2)
        elif line.startswith("## "):
            pdf.ensure_space(18)
            pdf.set_font("Helvetica", "B", 12.5)
            pdf.set_text_color(30, 64, 175)
            pdf.multi_cell(0, 7, _clean_latin1(line[3:]))
            pdf.set_text_color(20, 20, 30)
            pdf.ln(1)
        elif line.startswith("> "):
            pdf.ensure_space(12)
            pdf.set_font("Helvetica", "I", 10)
            pdf.set_text_color(60, 70, 90)
            pdf.multi_cell(0, 5.5, _clean_latin1(line[2:]))
            pdf.set_text_color(20, 20, 30)
            pdf.ln(2)
        else:
            pdf.set_x(pdf.l_margin)
            pdf.set_font("Helvetica", "", 9.5)
            pdf.multi_cell(0, 5, _clean_latin1(line))
        i += 1

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out_pdf))


if __name__ == "__main__":
    src = Path(r"C:\Users\Amitoz\.gemini\antigravity\brain\4c3f8429-65cd-43bb-918d-9331be446974\Dukaan_Sarthi_Project_Dossier.md")
    out = ROOT / "docs" / "Dukaan_Sarthi_Project_Dossier.pdf"
    render_markdown_to_pdf(src.read_text(encoding="utf-8"), out)
    print(f"Generated {out} ({out.stat().st_size} bytes)")

"""One report object, four renderers: HTML (interactive), PDF (ReportLab + kaleido PNG), DOCX (python-docx) and XLSX (openpyxl).

Report object: {title, question, run_id, sentence, dataset{filename, sha256, row_count}, scope,
tables[{caption, columns[{key, label, style}], rows}], charts[{spec, figure}],
method{lines, sql, params}, checks{name: bool}, assumptions[]}.
It is built only after every check passed, so every renderer prints numbers already bound to a result.
"""

import html
import io
import json
import threading
import warnings
from pathlib import Path
from urllib.parse import quote

import plotly.graph_objects as go

from ..config import ROOT
from .evidence import fmt

STYLE_FMT = {"inr": "inr", "num": "num", "int": "num", "pct": "pct", "pct100": "pct100"}
XLSX_FMT = {"inr": "[$₹-4009] #,##,##0", "num": "#,##,##0.00", "int": "#,##,##0", "pct": "0.0%", "pct100": '0.0"%"'}


def cell_text(value, style: str) -> str:
    if value is None:
        return "—"
    return fmt(value, STYLE_FMT[style]) if style in STYLE_FMT and isinstance(value, (int, float)) else str(value)


# ---------- HTML ----------

def tab_icon() -> str:
    """Ciara's mark inside the page, so a saved or mailed report keeps it."""
    icon = ROOT / "frontend" / "public" / "favicon.svg"
    return f'<link rel="icon" href="data:image/svg+xml,{quote(icon.read_text(encoding="utf-8").strip())}">' if icon.exists() else ""


def render_html(rep: dict) -> str:
    e = html.escape
    parts = []
    for i, t in enumerate(rep["tables"]):
        head = "".join(f"<th{' class=n' if c['style'] != 'text' else ''}>{e(c['label'])}</th>" for c in t["columns"])
        body = "".join("<tr>" + "".join(
            f"<td{' class=n' if c['style'] != 'text' else ''}>{e(cell_text(r.get(c['key']), c['style']))}</td>" for c in t["columns"]) + "</tr>"
            for r in t["rows"])
        parts.append(f"<table><caption class=muted>{e(t['caption'])}</caption><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
        if i < len(rep["charts"]):
            ch = rep["charts"][i]
            fig = go.Figure(ch["figure"]).to_html(full_html=False, include_plotlyjs=i == 0, config={"displaylogo": False})
            parts.append(f'<figure role="img" aria-label="{e(ch["spec"]["alt_text"])}">{fig}</figure>')
    ds, m = rep["dataset"], rep["method"]
    method = "".join(f"<p>{e(x)}</p>" for x in m["lines"])
    if m.get("sql"):
        method += f"<pre>{e(m['sql'])}\nparams: {e(json.dumps(m.get('params', [])))}</pre>"
    checks = "".join(f"<li>{e(k)}: {'pass' if v else 'FAIL'}</li>" for k, v in rep["checks"].items())
    lims = "".join(f"<li>{e(a)}</li>" for a in rep["assumptions"])
    return f"""<!DOCTYPE html>
<html lang="en-IN"><head><meta charset="utf-8">{tab_icon()}<title>{e(rep['title'])}</title>
<style>
body{{font-family:Inter,system-ui,sans-serif;color:#14161C;max-width:880px;margin:40px auto;padding:0 20px;line-height:1.5}}
h1{{font-size:24px}} h2{{font-size:17px;margin-top:32px;border-bottom:1px solid #E3E6EC;padding-bottom:4px}}
.answer{{font-size:18px;background:#E6E4FF;padding:14px 18px;border-radius:8px}}
table{{border-collapse:collapse;width:100%;margin:12px 0}} th,td{{text-align:left;padding:6px 10px;border-bottom:1px solid #E3E6EC}}
.n{{text-align:right;font-variant-numeric:tabular-nums}} code,pre{{font-size:12px;background:#EFF1F5;padding:2px 4px}}
pre{{padding:10px;overflow:auto}} .muted{{color:#5A6070;font-size:13px}}
</style></head><body>
<h1>{e(rep['title'])}</h1>
<p class="muted">Question: “{e(rep['question'])}” · Run {e(rep['run_id'])}</p>
<h2>Answer</h2><p class="answer">{e(rep['sentence'])}</p>
<h2>Scope and data</h2>
<p>File <b>{e(ds['filename'])}</b> (SHA-256 <code>{e(ds['sha256'][:16])}…</code>) · {e(rep['scope'])}</p>
<h2>Findings</h2>
{''.join(parts)}
<h2>Method and validation</h2>
{method}
<ul>{checks}</ul>
<h2>Limitations and assumptions</h2><ul>{lims}</ul>
</body></html>"""


# ---------- PDF ----------

_kaleido_lock = threading.Lock()
_kaleido_up = False
FONT_CANDIDATES = ["C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   "/Library/Fonts/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"]


def chart_png(figure: dict) -> bytes:
    """PNG for print: 900 px wide at scale 2.3, about 300 DPI at 6.8 in. One kaleido server is kept for the process."""
    global _kaleido_up
    import kaleido

    with _kaleido_lock:
        if not _kaleido_up:
            kaleido.start_sync_server(silence_warnings=True)
            _kaleido_up = True
        fig = go.Figure(figure)
        fig.update_layout(width=900, height=500)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # plotly warns that kopts are unused with a running server
            return fig.to_image(format="png", scale=2.3)


def stop_kaleido() -> None:
    global _kaleido_up
    if _kaleido_up:
        import kaleido

        kaleido.stop_sync_server(silence_warnings=True)
        _kaleido_up = False


def _font() -> tuple[str, str, bool]:
    """A TTF with the ₹ glyph, embedded in the PDF. Without one, ₹ prints as 'Rs ' in Helvetica."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for path in FONT_CANDIDATES:
        if Path(path).exists():
            if "Ciara" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("Ciara", path))
                bold = Path(path).with_name("arialbd.ttf")
                pdfmetrics.registerFont(TTFont("Ciara-Bold", str(bold) if bold.exists() else path))
            return "Ciara", "Ciara-Bold", True
    return "Helvetica", "Helvetica-Bold", False


def render_pdf(rep: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import Image, KeepTogether, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle

    font, bold, has_rupee = _font()

    def t(s: str) -> str:
        s = str(s) if has_rupee else str(s).replace("₹", "Rs ")
        return html.escape(s)

    body = ParagraphStyle("b", fontName=font, fontSize=10, leading=14)
    small = ParagraphStyle("s", parent=body, fontSize=8.5, leading=11, textColor=colors.HexColor("#5A6070"))
    h1 = ParagraphStyle("h1", parent=body, fontName=bold, fontSize=18, leading=22, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=body, fontName=bold, fontSize=12.5, leading=16, spaceBefore=14, spaceAfter=6)
    answer = ParagraphStyle("a", parent=body, fontSize=12, leading=17, backColor=colors.HexColor("#E6E4FF"), borderPadding=8, spaceBefore=12, spaceAfter=14)
    mono = ParagraphStyle("m", parent=body, fontName="Courier", fontSize=7.5, leading=9.5, backColor=colors.HexColor("#EFF1F5"), borderPadding=6)

    ds, m = rep["dataset"], rep["method"]
    story = [Paragraph(t(rep["title"]), h1),
             Paragraph(t(f"Question: “{rep['question']}” · Run {rep['run_id']}"), small),
             Paragraph("Answer", h2), Paragraph(t(rep["sentence"]), answer),
             Paragraph("Scope and data", h2),
             Paragraph(t(f"File {ds['filename']} (SHA-256 {ds['sha256'][:16]}…) · {rep['scope']}"), body),
             Paragraph("Findings", h2)]
    width = A4[0] - 1.4 * inch
    for i, tb in enumerate(rep["tables"]):
        cols = tb["columns"]
        data = [[Paragraph(t(c["label"]), ParagraphStyle("th", parent=body, fontName=bold, alignment=2 if c["style"] != "text" else 0)) for c in cols]]
        data += [[Paragraph(t(cell_text(r.get(c["key"]), c["style"])), ParagraphStyle("td", parent=body, alignment=2 if c["style"] != "text" else 0))
                  for c in cols] for r in tb["rows"]]
        table = Table(data, colWidths=[width / len(cols)] * len(cols), repeatRows=1)
        table.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#E3E6EC")),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story += [Paragraph(t(tb["caption"]), small), table, Spacer(1, 8)]
        if i < len(rep["charts"]):
            ch = rep["charts"][i]
            png = chart_png(ch["figure"])
            img = Image(io.BytesIO(png), width=width, height=width * 500 / 900)
            story.append(KeepTogether([img, Paragraph(t("Chart description: " + ch["spec"]["alt_text"]), small)]))
    story.append(Paragraph("Method and validation", h2))
    story += [Paragraph(t(x), body) for x in m["lines"]]
    if m.get("sql"):
        story += [Spacer(1, 4), Preformatted(f"{m['sql']}\nparams: {json.dumps(m.get('params', []))}", mono, maxLineLength=110)]
    story += [Spacer(1, 6)] + [Paragraph(t(f"• {k}: {'pass' if v else 'FAIL'}"), body) for k, v in rep["checks"].items()]
    story.append(Paragraph("Limitations and assumptions", h2))
    story += [Paragraph(t("• " + a), body) for a in rep["assumptions"]]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=0.7 * inch, rightMargin=0.7 * inch, topMargin=0.7 * inch,
                            bottomMargin=0.7 * inch, title=rep["title"], author="Ciara", subject=rep["question"], lang="en-IN")

    def footer(canvas, d):
        canvas.setFont(font, 7.5)
        canvas.setFillColor(colors.HexColor("#5A6070"))
        canvas.drawString(0.7 * inch, 0.45 * inch, t(f"Ciara · run {rep['run_id']}")[:120])
        canvas.drawRightString(A4[0] - 0.7 * inch, 0.45 * inch, f"Page {d.page}")

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


# ---------- DOCX ----------

def render_docx(rep: dict) -> bytes:
    """Same sections as the PDF, as an editable Word file. Cells hold the formatted text the other renderers print."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    doc.core_properties.title, doc.core_properties.subject = rep["title"], rep["question"]
    doc.core_properties.author, doc.core_properties.language = "Ciara", "en-IN"
    muted = RGBColor(0x5A, 0x60, 0x70)

    def small(text: str):
        run = doc.add_paragraph().add_run(text)
        run.font.size, run.font.color.rgb = Pt(8.5), muted

    ds, m = rep["dataset"], rep["method"]
    doc.add_heading(rep["title"], 0)
    small(f"Question: “{rep['question']}” · Run {rep['run_id']}")
    doc.add_heading("Answer", 1)
    doc.add_paragraph(rep["sentence"])
    doc.add_heading("Scope and data", 1)
    doc.add_paragraph(f"File {ds['filename']} (SHA-256 {ds['sha256'][:16]}…) · {rep['scope']}")
    doc.add_heading("Findings", 1)
    for i, tb in enumerate(rep["tables"]):
        small(tb["caption"])
        cols = tb["columns"]
        table = doc.add_table(rows=1, cols=len(cols))
        table.style = "Light List"
        for cell, c in zip(table.rows[0].cells, cols):
            cell.text = c["label"]
        for r in tb["rows"]:
            for cell, c in zip(table.add_row().cells, cols):
                cell.text = cell_text(r.get(c["key"]), c["style"])
        for row in table.rows:
            for cell, c in zip(row.cells, cols):
                if c["style"] != "text":
                    cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if i < len(rep["charts"]):
            ch = rep["charts"][i]
            doc.add_picture(io.BytesIO(chart_png(ch["figure"])), width=Inches(6.3))
            doc.inline_shapes[-1]._inline.docPr.set("descr", ch["spec"]["alt_text"])  # alt text for screen readers
            small("Chart description: " + ch["spec"]["alt_text"])
    doc.add_heading("Method and validation", 1)
    for x in m["lines"]:
        doc.add_paragraph(x)
    if m.get("sql"):
        run = doc.add_paragraph().add_run(f"{m['sql']}\nparams: {json.dumps(m.get('params', []))}")
        run.font.name, run.font.size = "Courier New", Pt(8)
    for k, v in rep["checks"].items():
        doc.add_paragraph(f"{k}: {'pass' if v else 'FAIL'}", style="List Bullet")
    doc.add_heading("Limitations and assumptions", 1)
    for a in rep["assumptions"]:
        doc.add_paragraph(a, style="List Bullet")
    doc.sections[0].footer.paragraphs[0].text = f"Ciara · run {rep['run_id']}"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------- XLSX ----------

def safe_cell(v):
    """Text that a spreadsheet would run as a formula is stored as literal text (formula injection)."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def render_xlsx(rep: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    wb.remove(wb.active)
    for i, tb in enumerate(rep["tables"]):
        ws = wb.create_sheet(f"Result {i + 1}" if len(rep["tables"]) > 1 else "Result")
        ws.append([safe_cell(tb["caption"])])
        ws["A1"].font = Font(bold=True)
        ws.append([safe_cell(c["label"]) for c in tb["columns"]])
        for cell in ws[2]:
            cell.font = Font(bold=True)
        for r in tb["rows"]:
            ws.append([safe_cell(r.get(c["key"])) for c in tb["columns"]])
        for j, c in enumerate(tb["columns"], start=1):
            if c["style"] in XLSX_FMT:
                for row in ws.iter_rows(min_row=3, min_col=j, max_col=j):
                    row[0].number_format = XLSX_FMT[c["style"]]
            ws.column_dimensions[ws.cell(2, j).column_letter].width = max(12, len(c["label"]) + 4)
        ws.freeze_panes = "A3"

    ds, m = rep["dataset"], rep["method"]
    d = wb.create_sheet("Definitions")
    for row in [("Question", rep["question"]), ("Answer", rep["sentence"]), ("Scope", rep["scope"]),
                *[("Method", x) for x in m["lines"]], *[("Assumption", a) for a in rep["assumptions"]]]:
        d.append([safe_cell(x) for x in row])
    d.column_dimensions["A"].width, d.column_dimensions["B"].width = 14, 110

    ln = wb.create_sheet("Lineage")
    for row in [("Run", rep["run_id"]), ("File", ds["filename"]), ("SHA-256", ds["sha256"]), ("Rows in file", ds["row_count"]),
                ("SQL", m.get("sql") or ""), ("Params", json.dumps(m.get("params", []))),
                *[("Check", f"{k}: {'pass' if v else 'FAIL'}") for k, v in rep["checks"].items()]]:
        ln.append([safe_cell(x) for x in row])
    ln.column_dimensions["A"].width, ln.column_dimensions["B"].width = 14, 110
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

"""Hisobotni Excel (.xlsx) va PDF ga chiqarish.

Excel: write-only rejim (katta hajmda xotira kam). Matn kataklari formula sifatida talqin qilinmasligi uchun (=, +, -, @ bilan
boshlansa) boshiga `'` qo'yiladi (CSV/Excel formula in'ektsiyasidan himoya).
PDF: reportlab; kirill harflari uchun TTF shrift kerak (topilmasa Helvetica + «?» almashtirish va izoh qo'shiladi).
"""
from __future__ import annotations

import io
import os
from datetime import date, datetime, timezone
from functools import lru_cache

from config import settings
from services.report_data import Col, ReportData, Table
from services.trips import TASHKENT

MAX_PDF_ROWS = 5000
MAX_XLSX_ROWS = 200_000
FORMULA_CHARS = ("=", "+", "-", "@", "\t", "\r")
APP = "NAVOI GPS EXPORT"


class TooLarge(ValueError):
    pass


def safe_text(v: str) -> str:
    return "'" + v if v.startswith(FORMULA_CHARS) else v


def _local(dt: datetime) -> datetime:
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(TASHKENT)


def text_value(kind: str, v) -> str:
    """PDF va oddiy matn uchun ko'rinish."""
    if v is None or v == "":
        return "—" if kind != "text" else ""
    if kind == "dt" and isinstance(v, datetime):
        return _local(v).strftime("%d.%m.%Y %H:%M")
    if kind == "date" and isinstance(v, date):
        return v.strftime("%d.%m.%Y")
    if kind == "dur" and isinstance(v, (int, float)):
        return f"{v / 3600:.2f}"
    if kind in ("km", "kmh", "l") and isinstance(v, (int, float)):
        return f"{v:.1f}"
    if kind == "pct" and isinstance(v, (int, float)):
        return f"{v:.0f}%"
    if kind == "int" and isinstance(v, (int, float)):
        return str(int(v))
    if isinstance(v, datetime):
        return _local(v).strftime("%d.%m.%Y %H:%M")
    return str(v)


def excel_value(kind: str, v):
    if v is None:
        return None
    if kind == "dt" and isinstance(v, datetime):
        return _local(v).replace(tzinfo=None)
    if kind == "dur" and isinstance(v, (int, float)):
        return round(v / 3600, 2)
    if kind in ("km", "kmh", "l") and isinstance(v, (int, float)):
        return round(v, 1)
    if isinstance(v, datetime):
        return _local(v).replace(tzinfo=None)
    if isinstance(v, str):
        return safe_text(v)
    return v


# ---------------- Excel ----------------
def render_xlsx(data: ReportData) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font, PatternFill

    if data.row_count > MAX_XLSX_ROWS:
        raise TooLarge(f"Qatorlar soni {MAX_XLSX_ROWS} dan oshdi; davrni qisqartiring")
    wb = Workbook(write_only=True)
    head_font, head_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1D4ED8")
    bold = Font(bold=True)
    used: set[str] = set()
    for i, t in enumerate(data.tables):
        name = "".join(ch for ch in t.title if ch not in '[]:*?/\\')[:28] or f"Jadval{i + 1}"
        while name in used:
            name = name[:25] + f"_{i}"
        used.add(name)
        ws = wb.create_sheet(name)
        ws.freeze_panes = "A5"
        for j, col in enumerate(t.columns):
            width = 18 if col.kind in ("dt",) else 14 if col.kind != "text" else max(14, min(40, len(col.label) + 2))
            ws.column_dimensions[chr(65 + j) if j < 26 else f"A{chr(65 + j - 26)}"].width = width
        c1 = WriteOnlyCell(ws, value=safe_text(data.title)); c1.font = Font(bold=True, size=14)
        ws.append([c1])
        ws.append([safe_text(data.subtitle)])
        ws.append([f"Yaratildi: {datetime.now(TASHKENT).strftime('%d.%m.%Y %H:%M')} (Asia/Tashkent) · {APP}"])
        hdr = []
        for col in t.columns:
            c = WriteOnlyCell(ws, value=col.label)
            c.font, c.fill, c.alignment = head_font, head_fill, Alignment(wrap_text=True, vertical="center")
            hdr.append(c)
        ws.append(hdr)
        for r in t.rows:
            row = []
            for col, v in zip(t.columns, r):
                c = WriteOnlyCell(ws, value=excel_value(col.kind, v))
                if col.kind == "dt" and v is not None and not isinstance(v, str):
                    c.number_format = "DD.MM.YYYY HH:MM"
                elif col.kind == "date":
                    c.number_format = "DD.MM.YYYY"
                elif col.kind in ("km", "kmh", "l"):
                    c.number_format = "0.0"
                elif col.kind == "dur":
                    c.number_format = "0.00"
                row.append(c)
            ws.append(row)
        if t.totals:
            row = []
            for col, v in zip(t.columns, t.totals):
                c = WriteOnlyCell(ws, value=excel_value(col.kind, v)); c.font = bold
                row.append(c)
            ws.append(row)
        for n in data.notes if i == 0 else []:
            ws.append([])
            ws.append([safe_text("Izoh: " + n)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------- PDF ----------------
@lru_cache(maxsize=1)
def _fonts() -> tuple[str, str, bool]:
    """(oddiy, qalin shrift nomi, unicode_ok)"""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    cands = [
        (settings.report_font_regular, settings.report_font_bold),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ]
    for reg, bold in cands:
        if reg and os.path.exists(reg):
            pdfmetrics.registerFont(TTFont("RptRegular", reg))
            pdfmetrics.registerFont(TTFont("RptBold", bold if bold and os.path.exists(bold) else reg))
            return "RptRegular", "RptBold", True
    return "Helvetica", "Helvetica-Bold", False


def _latin(s: str) -> str:
    return s.encode("latin-1", "replace").decode("latin-1")


def render_pdf(data: ReportData) -> bytes:
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table as RTable, TableStyle
    from xml.sax.saxutils import escape

    if data.row_count > MAX_PDF_ROWS:
        raise TooLarge(f"PDF uchun qatorlar juda ko'p ({data.row_count} > {MAX_PDF_ROWS}); Excel formatini tanlang yoki davrni qisqartiring")
    reg, bold, uni = _fonts()
    fix = (lambda s: s) if uni else _latin
    notes = list(data.notes) + ([] if uni else ["Diqqat: kirill harflarini qo'llovchi shrift topilmadi, bunday belgilar «?» ko'rinadi (REPORT_FONT_REGULAR sozlang)."])

    title_st = ParagraphStyle("t", fontName=bold, fontSize=16, leading=20, textColor=colors.HexColor("#0f2557"))
    sub_st = ParagraphStyle("s", fontName=reg, fontSize=9, leading=12, textColor=colors.HexColor("#475569"))
    h2_st = ParagraphStyle("h", fontName=bold, fontSize=11, leading=14, spaceBefore=8, spaceAfter=4, textColor=colors.HexColor("#0f2557"))
    cell_st = ParagraphStyle("c", fontName=reg, fontSize=7.5, leading=9)
    head_st = ParagraphStyle("hd", fontName=bold, fontSize=7.5, leading=9, textColor=colors.white)
    note_st = ParagraphStyle("n", fontName=reg, fontSize=8, leading=10, textColor=colors.HexColor("#475569"))
    P = lambda txt, st: Paragraph(escape(fix(str(txt))), st)  # noqa: E731

    page_w = landscape(A4)[0] - 20 * mm
    story = [P(data.title, title_st), P(data.subtitle, sub_st),
             P(f"Yaratildi: {datetime.now(TASHKENT).strftime('%d.%m.%Y %H:%M')} (Asia/Tashkent)", sub_st), Spacer(1, 6)]
    for n in notes:
        story.append(P("• " + n, note_st))
    if data.chart and data.chart["values"]:
        ch = data.chart
        d = Drawing(page_w, 150)
        bc = VerticalBarChart()
        bc.x, bc.y, bc.width, bc.height = 40, 25, page_w - 60, 100
        bc.data = [ch["values"]]
        bc.categoryAxis.categoryNames = ch["labels"]
        bc.categoryAxis.labels.fontName, bc.categoryAxis.labels.fontSize = reg, 6
        bc.categoryAxis.labels.angle = 45 if len(ch["labels"]) > 14 else 0
        bc.valueAxis.labels.fontName, bc.valueAxis.labels.fontSize = reg, 7
        bc.valueAxis.valueMin = 0
        bc.bars[0].fillColor = colors.HexColor("#2563eb")
        d.add(String(40, 135, fix(f"{ch['title']} ({ch['unit']})"), fontName=bold, fontSize=9))
        d.add(bc)
        story += [Spacer(1, 6), d]

    for t in data.tables:
        story.append(P(t.title, h2_st))
        if not t.rows:
            story.append(P("Ma'lumot yo'q", note_st))
            continue
        n = len(t.columns)
        weights = [2.2 if c.kind == "text" and c.key in ("loc", "from", "to", "note", "g", "name") else 1.4 if c.kind == "dt" else 1 for c in t.columns]
        widths = [page_w * w / sum(weights) for w in weights]
        rows = [[Paragraph(escape(fix(c.label)), head_st) for c in t.columns]]
        for r in t.rows:
            rows.append([Paragraph(escape(fix(text_value(c.kind, v))), cell_st) for c, v in zip(t.columns, r)])
        if t.totals:
            rows.append([Paragraph(f"<b>{escape(fix(text_value(c.kind, v)))}</b>", cell_st) for c, v in zip(t.columns, t.totals)])
        tb = RTable(rows, colWidths=widths, repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1d4ed8")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
                 ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
        if t.totals:
            style.append(("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#dbeafe")))
        tb.setStyle(TableStyle(style))
        story.append(tb)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(reg, 7)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(10 * mm, 6 * mm, fix(f"{APP} · {data.title}"))
        canvas.drawRightString(landscape(A4)[0] - 10 * mm, 6 * mm, fix(f"Sahifa {doc.page}"))
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm, topMargin=10 * mm, bottomMargin=12 * mm,
                            title=fix(data.title), author=APP)
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()

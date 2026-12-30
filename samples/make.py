"""Creates the fictional invoices and their correct answers.

The answers come from the data below, never from the reader. Nothing here imports the reader.
`python samples/make.py` writes samples/reference/<id>.pdf and <id>.truth.json.
"""
from __future__ import annotations

import io
import json
import random
import sys
from decimal import ROUND_HALF_UP, Decimal as D
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent
CENT = D("0.01")


def money(value) -> D:
    return D(value).quantize(CENT, ROUND_HALF_UP)


def us(value):
    return f"{money(value):,.2f}"


def eu(value):
    return us(value).replace(",", "_").replace(".", ",").replace("_", ".")


def doc(id, supplier, number, date, due, currency, tax_rate, lines, po=None, **extra):
    rows = [
        {"description": d, "quantity": str(q), "unit_price": str(money(p)), "amount": str(money(D(str(q)) * D(str(p))))}
        for d, q, p in lines
    ]
    subtotal = sum(D(r["amount"]) for r in rows)
    tax = money(subtotal * D(str(tax_rate)) / 100)
    truth = {
        "supplier": supplier, "invoice_number": number, "invoice_date": date, "due_date": due, "po_number": po,
        "currency": currency, "subtotal": str(money(subtotal)), "tax": str(tax), "total": str(money(subtotal + tax)),
        "line_items": rows,
    }
    truth.update(extra.pop("printed", {}))  # what the page really says, when it is wrong on purpose
    return {"id": id, "truth": truth, "rate": tax_rate, **extra}


# --- layouts -------------------------------------------------------------------------------

def right(c, x, y, text, font="Helvetica", size=10):
    c.setFont(font, size)
    c.drawRightString(x, y, text)


def left(c, x, y, text, font="Helvetica", size=10):
    c.setFont(font, size)
    c.drawString(x, y, text)


def ruled(c, t, d):
    """Classic invoice with a ruled table and a meta block on the right."""
    w, h = letter
    left(c, 50, h - 60, t["supplier"], "Helvetica-Bold", 17)
    left(c, 50, h - 78, "14 Quay Street, Port Ellery", size=9)
    right(c, w - 50, h - 60, "INVOICE", "Helvetica-Bold", 20)
    meta = [("Invoice No.", t["invoice_number"]), ("Invoice Date", d["fmt_date"](t["invoice_date"])),
            ("Due Date", d["fmt_date"](t["due_date"])), ("PO Number", t["po_number"]), ("Currency", t["currency"])]
    y = h - 110
    for label, value in meta:
        if value:
            left(c, w - 230, y, label, "Helvetica-Bold", 9)
            right(c, w - 50, y, value, size=10)
            y -= 16
    left(c, 50, h - 120, "Bill to", "Helvetica-Bold", 9)
    left(c, 50, h - 134, "Northfold Trading Ltd")
    y = h - 230
    cols = [50, 320, 385, 470, w - 50]
    heads = ["Description", "Qty", "Unit price", "Amount"]
    c.setFillGray(.9); c.rect(50, y - 6, w - 100, 20, fill=1, stroke=0); c.setFillGray(0)
    left(c, 56, y, heads[0], "Helvetica-Bold", 9)
    for i in range(1, 4):
        right(c, cols[i + 1] - 6, y, heads[i], "Helvetica-Bold", 9)
    top = y + 14
    for r in t["line_items"]:
        y -= 20
        left(c, 56, y, r["description"])
        right(c, cols[2] - 6, y, r["quantity"])
        right(c, cols[3] - 6, y, us(r["unit_price"]))
        right(c, cols[4] - 6, y, us(r["amount"]))
        c.line(50, y - 6, w - 50, y - 6)
    for x in cols:
        c.line(x, top, x, y - 6)
    c.line(50, top, w - 50, top)
    y -= 34
    for label, key in (("Subtotal", "subtotal"), (f"Tax ({d['rate']}%)", "tax"), ("Total due", "total")):
        bold = "Helvetica-Bold" if key == "total" else "Helvetica"
        left(c, 400, y, label, bold); right(c, w - 56, y, us(t[key]), bold); y -= 18


def plain(c, t, d):
    """No rules at all, labels with colons, serif type."""
    w, h = A4
    left(c, 60, h - 70, t["supplier"], "Times-Bold", 20)
    y = h - 110
    for label, value in (("Invoice #:", t["invoice_number"]), ("Issued:", d["fmt_date"](t["invoice_date"])),
                         ("Payment due:", d["fmt_date"](t["due_date"])), ("Your order:", t["po_number"])):
        if value:
            left(c, 60, y, label, "Times-Roman", 11); left(c, 150, y, value, "Times-Bold", 11); y -= 17
    y -= 30
    for x, head in ((60, "Item"), ):
        left(c, x, y, head, "Times-Italic", 11)
    for x, head in ((350, "Quantity"), (440, "Price"), (w - 60, "Line total")):
        right(c, x, y, head, "Times-Italic", 11)
    for r in t["line_items"]:
        y -= 22
        left(c, 60, y, r["description"], "Times-Roman", 11)
        right(c, 350, y, r["quantity"], "Times-Roman", 11)
        right(c, 440, y, us(r["unit_price"]), "Times-Roman", 11)
        right(c, w - 60, y, us(r["amount"]), "Times-Roman", 11)
    y -= 40
    for label, key in (("Net", "subtotal"), ("Sales tax", "tax"), (f"Amount payable ({t['currency']})", "total")):
        right(c, 440, y, label, "Times-Roman", 11); right(c, w - 60, y, us(t[key]), "Times-Bold", 11); y -= 18


def european(c, t, d):
    """Decimal commas, dotted dates, euro sign, bilingual labels."""
    w, h = A4
    c.setFillColorRGB(.13, .27, .36); c.rect(0, h - 70, w, 70, fill=1, stroke=0); c.setFillGray(1)
    left(c, 50, h - 44, t["supplier"], "Helvetica-Bold", 18); c.setFillGray(0)
    cells = [("Rechnung Nr. / Invoice no.", t["invoice_number"]), ("Datum / Date", d["fmt_date"](t["invoice_date"])),
             ("Fällig / Due", d["fmt_date"](t["due_date"])), ("Bestellung / PO", t["po_number"])]
    x = 50
    for label, value in cells:
        if value:
            left(c, x, h - 100, label, size=8); left(c, x, h - 116, value, "Helvetica-Bold", 11)
        x += 132
    y = h - 180
    for x, head in ((50, "Pos."), (85, "Bezeichnung / Description")):
        left(c, x, y, head, "Helvetica-Bold", 9)
    for x, head in ((370, "Menge / Qty"), (455, "Einzelpreis"), (w - 50, "Betrag")):
        right(c, x, y, head, "Helvetica-Bold", 9)
    c.line(50, y - 5, w - 50, y - 5)
    for n, r in enumerate(t["line_items"], 1):
        y -= 21
        left(c, 50, y, str(n)); left(c, 85, y, r["description"])
        right(c, 370, y, r["quantity"].replace(".", ",")); right(c, 455, y, eu(r["unit_price"])); right(c, w - 50, y, eu(r["amount"]))
    y -= 12; c.line(300, y, w - 50, y); y -= 18
    for label, key in (("Zwischensumme / Subtotal", "subtotal"), (f"MwSt. / VAT {d['rate']} %", "tax"), ("Gesamtbetrag / Total", "total")):
        left(c, 300, y, label, "Helvetica-Bold" if key == "total" else "Helvetica"); right(c, w - 50, y, eu(t[key]) + " €"); y -= 18


def letterform(c, t, d):
    """Mostly prose. The key facts sit inside sentences."""
    w, h = letter
    left(c, 72, h - 80, t["supplier"], "Times-Bold", 15)
    text = c.beginText(72, h - 130); text.setFont("Times-Roman", 12); text.setLeading(18)
    for row in ["Dear client,", "",
                f"Please find our invoice {t['invoice_number']} dated {d['fmt_date'](t['invoice_date'])} for the work below.",
                f"Payment is due by {d['fmt_date'](t['due_date'])}" + (f", quoting your order {t['po_number']}." if t["po_number"] else "."), ""]:
        text.textLine(row)
    for r in t["line_items"]:
        text.textLine(f"{r['description']}: {r['quantity']} x {us(r['unit_price'])} = {us(r['amount'])}")
    text.textLine("")
    text.textLine(f"The subtotal is {us(t['subtotal'])}, tax adds {us(t['tax'])},")
    text.textLine(f"and the total comes to {t['currency']} {us(t['total'])}.")
    text.textLine(""); text.textLine("With thanks,"); text.textLine("Accounts")
    c.drawText(text)


def hero_total(c, t, d):
    """Modern layout: total on top, stacked labels, amounts with currency signs."""
    w, h = letter
    sign = {"USD": "$", "GBP": "£", "EUR": "€"}[t["currency"]]
    left(c, 50, h - 56, t["supplier"], "Helvetica-Bold", 13)
    left(c, 50, h - 110, "Amount due", size=9); left(c, 50, h - 140, sign + us(t["total"]), "Helvetica-Bold", 28)
    x = 330
    for label, value, dy in (("Invoice", t["invoice_number"], 0), ("Issue date", d["fmt_date"](t["invoice_date"]), 34),
                             ("Pay by", d["fmt_date"](t["due_date"]), 68)):
        if value:
            left(c, x, h - 100 - dy, label, size=8); left(c, x, h - 113 - dy, value, "Helvetica-Bold", 11)
    if t["po_number"]:
        left(c, 470, h - 100, "PO", size=8); left(c, 470, h - 113, t["po_number"], "Helvetica-Bold", 11)
    y = h - 240
    for r in t["line_items"]:
        left(c, 50, y, r["description"], "Helvetica-Bold", 10)
        left(c, 50, y - 13, f"{r['quantity']} × {sign}{us(r['unit_price'])}", size=9)
        right(c, w - 50, y, sign + us(r["amount"])); c.setStrokeGray(.8); c.line(50, y - 22, w - 50, y - 22); y -= 40
    for label, key in (("Subtotal", "subtotal"), ("VAT", "tax"), ("Total", "total")):
        left(c, 400, y, label); right(c, w - 50, y, sign + us(t[key])); y -= 18


def two_pages(c, t, d):
    """Table continues on page 2, where the totals are. Page 1 shows a carried-forward sum."""
    w, h = letter
    rows = t["line_items"]; cut = 14
    left(c, 50, h - 60, t["supplier"], "Helvetica-Bold", 16)
    for i, (label, value) in enumerate((("Invoice number", t["invoice_number"]), ("Date", d["fmt_date"](t["invoice_date"])),
                                        ("Due", d["fmt_date"](t["due_date"])), ("Purchase order", t["po_number"]))):
        if value:
            left(c, 350, h - 60 - i * 15, label + ":", size=9); left(c, 440, h - 60 - i * 15, value, "Helvetica-Bold", 9)
    for page, part in enumerate((rows[:cut], rows[cut:])):
        y = h - 150 if page == 0 else h - 90
        if page:
            left(c, 50, h - 50, f"{t['supplier']}, invoice {t['invoice_number']}, page 2", size=9)
        left(c, 50, y, "Description", "Helvetica-Bold", 9)
        for x, head in ((370, "Qty"), (460, "Rate"), (w - 50, "Amount")):
            right(c, x, y, head, "Helvetica-Bold", 9)
        for r in part:
            y -= 24
            left(c, 50, y, r["description"], size=9); right(c, 370, y, r["quantity"], size=9)
            right(c, 460, y, us(r["unit_price"]), size=9); right(c, w - 50, y, us(r["amount"]), size=9)
        y -= 34
        if page == 0:
            left(c, 380, y, "Carried forward", "Helvetica-Oblique", 9)
            right(c, w - 50, y, us(sum(D(r["amount"]) for r in part)), "Helvetica-Oblique", 9)
            c.showPage()
    for label, key in (("Subtotal", "subtotal"), ("Tax", "tax"), (f"TOTAL {t['currency']}", "total")):
        left(c, 380, y, label, "Helvetica-Bold", 10); right(c, w - 50, y, us(t[key]), "Helvetica-Bold", 10); y -= 17


# --- dates, damage, output -----------------------------------------------------------------

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
iso = lambda s: s or ""
dotted = lambda s: ".".join(reversed(s.split("-"))) if s else ""
def worded(s):
    if not s: return ""
    y, m, d = s.split("-"); return f"{int(d)} {MONTHS[int(m) - 1]} {y}"
def american(s):
    if not s: return ""
    y, m, d = s.split("-"); return f"{m}/{d}/{y}"


def render(layout, t, d, size):
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=size, invariant=1)
    c.setTitle(f"Fictional invoice {t['invoice_number']}"); c.setAuthor("Demo data")
    layout(c, t, d)
    if d.get("hidden_text"):  # an old value left in the text layer, invisible on the page
        d["hidden_text"](c, t)
    c.save()
    return buffer.getvalue()


def scan(pdf, angle, noise, seed):
    """Print and scan: image only, slightly turned, softened and speckled."""
    rng = random.Random(seed); out = io.BytesIO(); pages = pdfium.PdfDocument(pdf); c = None
    for page in pages:
        image = page.render(scale=170 / 72).to_pil().convert("L")
        image = image.rotate(angle, expand=False, fillcolor=250, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(.6))
        px = image.load()
        for _ in range(int(image.width * image.height * noise)):
            px[rng.randrange(image.width), rng.randrange(image.height)] = rng.choice((40, 90, 215))
        w, h = page.get_size()
        c = c or canvas.Canvas(out, pagesize=(w, h), invariant=1)
        jpg = io.BytesIO(); image.save(jpg, "JPEG", quality=62); jpg.seek(0)
        c.drawImage(ImageReader(jpg), 0, 0, w, h); c.showPage()
    c.save()
    return out.getvalue()


class HeaderOnly(canvas.Canvas):
    """Drops everything drawn below `split`, so a picture can take its place."""
    split = 0

    def drawString(self, x, y, text, *a, **k):
        if y >= self.split: super().drawString(x, y, text, *a, **k)

    def drawRightString(self, x, y, text, *a, **k):
        if y >= self.split: super().drawRightString(x, y, text, *a, **k)

    def line(self, x1, y1, x2, y2):
        if min(y1, y2) >= self.split: super().line(x1, y1, x2, y2)

    def rect(self, x, y, w, h, *a, **k):
        if y >= self.split: super().rect(x, y, w, h, *a, **k)


def table_as_image(pdf, layout, t, d, size, split=570):
    """Hybrid file: the header stays text, the table below it is a picture."""
    page = pdfium.PdfDocument(pdf)[0]
    scale = 200 / 72
    image = page.render(scale=scale).to_pil().convert("RGB")
    crop = image.crop((0, int((size[1] - split) * scale), image.width, image.height))
    out = io.BytesIO()
    c = HeaderOnly(out, pagesize=size, invariant=1)
    c.split = split
    layout(c, t, d)
    c.drawImage(ImageReader(crop), 0, 0, size[0], split)
    c.save()
    return out.getvalue()


def old_total_underneath(c, t):
    """The page shows the new total. The text layer still carries the old one, as re-saved files sometimes do."""
    c.saveState()
    shown = us(t["total"])
    stale = us(D(t["total"]) - D("100.00"))
    width, _ = letter
    c.setFillGray(1); c.rect(width - 150, c.total_y - 4, 96, 14, fill=1, stroke=0); c.setFillGray(0)
    path_text(c, width - 56, c.total_y, shown)
    text = c.beginText(width - 56 - c.stringWidth(stale, "Helvetica-Bold", 10), c.total_y)
    text.setFont("Helvetica-Bold", 10); text.setTextRenderMode(3); text.textOut(stale)
    c.drawText(text); c.restoreState()


def path_text(c, x_right, y, value):
    """Draws the visible value as a small picture, so it exists on the page but not in the text layer."""
    tmp = io.BytesIO(); k = canvas.Canvas(tmp, pagesize=(90, 14), invariant=1)
    k.setFont("Helvetica-Bold", 10); k.drawRightString(89, 3, value); k.save()
    image = pdfium.PdfDocument(tmp.getvalue())[0].render(scale=300 / 72).to_pil().convert("RGB")
    c.drawImage(ImageReader(image), x_right - 89, y - 3, 90, 14)


class RuledStale:
    """The ruled layout with its real total removed from the text layer."""
    def __call__(self, c, t, d):
        original = c.drawRightString
        shown = us(t["total"])
        def patched(x, y, text, *a, **k):
            if text == shown and y < 500 and not hasattr(c, "total_y") and c._fontname == "Helvetica-Bold":
                c.total_y = y; return None
            return original(x, y, text, *a, **k)
        c.drawRightString = patched
        ruled(c, t, d)
        c.drawRightString = original


OFFICE = [("Oak standing desk", 2, "389.00"), ("Task chair, grey", 4, "212.50"), ("Cable tray", 6, "18.75")]
PRINT = [("Brochure, 16 pages", 500, "1.24"), ("Business cards, box", 8, "32.00"), ("Delivery", 1, "45.00")]
FOOD = [("Espresso beans, 1 kg", 24, "17.90"), ("Oat milk, case", 10, "21.60"), ("Paper cups, 500", 6, "38.25"), ("Syrup, vanilla", 5, "8.40")]
HOURS = [("Site survey", "6.5", "95.00"), ("Electrical drawings", 12, "110.00"), ("Permit filing", 1, "240.00")]
PARTS = [(f"Bracket type {chr(65 + i)}{i + 10}", 3 + (i * 7) % 11, f"{4 + i * 1.35:.2f}") for i in range(22)]

REFERENCE = [
    (doc("01-ruled-table", "Harbor Office Supply", "HO-20418", "2026-10-05", "2026-11-04", "USD", 8, OFFICE, "PO-7731"), ruled, american, letter, {}),
    (doc("02-plain-serif", "Linden Print House", "LP/3307", "2026-09-18", "2026-10-18", "GBP", 20, PRINT, "NF-552"), plain, worded, A4, {}),
    (doc("03-european", "Kranich Technik GmbH", "RE-2026-0194", "2026-11-12", "2026-12-12", "EUR", 19, [("Montageplatte", 14, "86.50"), ("Schaltschrank", 1, "1249.00"), ("Kabel, 50 m", 3, "74.90")], "B-88120"), european, dotted, A4, {}),
    (doc("04-letter", "Marlow & Finch Surveyors", "MF-1182", "2026-08-03", "2026-09-02", "USD", 6, HOURS, "7745-A"), letterform, worded, letter, {}),
    (doc("05-total-on-top", "Bluebird Coffee Roasters", "INV-90233", "2026-10-21", "2026-11-20", "USD", "7.25", FOOD), hero_total, worded, letter, {}),
    (doc("06-two-pages", "Tern Hardware Co.", "TH-55810", "2026-07-14", "2026-08-13", "USD", 8, PARTS, "PO-8102"), two_pages, american, letter, {}),
    (doc("07-scan", "Harbor Office Supply", "HO-20533", "2026-11-02", "2026-12-02", "USD", 8, [("Filing cabinet", 3, "164.00"), ("Desk lamp", 9, "38.90")], "PO-7802"), ruled, american, letter, {"scan": (.5, .0015, 7)}),
    (doc("08-scan-rough", "Linden Print House", "LP/3391", "2026-11-09", "2026-12-09", "GBP", 20, [("Poster, A2", 75, "3.85"), ("Folding service", 2, "28.00")], "NF-601"), plain, worded, A4, {"scan": (-1.1, .006, 8)}),
    (doc("09-text-and-image", "Tern Hardware Co.", "TH-55907", "2026-09-07", "2026-10-07", "USD", 8, [("Hinge, brass", 40, "3.15"), ("Door closer", 6, "58.00"), ("Screws, box", 12, "6.45")], "PO-8155"), ruled, american, letter, {"image_table": True}),
    (doc("10-missing-fields", "Ridge Lane Studio", "RL-077", "2026-10-30", None, "USD", 0, [("Logo refresh", 1, "850.00"), ("Style guide", 1, "420.00")]), ruled, iso, letter, {}),
    (doc("11-total-does-not-add-up", "Bluebird Coffee Roasters", "INV-90310", "2026-11-15", "2026-12-15", "USD", "7.25", FOOD[:3], printed={"total": "1009.12"}), hero_total, worded, letter, {}),
    (doc("12-line-does-not-add-up", "Linden Print House", "LP/3402", "2026-11-20", "2026-12-20", "GBP", 20, PRINT, "NF-618"), plain, worded, A4, {"bad_line": (1, "265.00")}),
    (doc("13-old-total-in-text-layer", "Harbor Office Supply", "HO-20588", "2026-11-18", "2026-12-18", "USD", 8, [("Whiteboard", 2, "145.00"), ("Marker set", 10, "9.60")], "PO-7844"), RuledStale(), american, letter, {"hidden": True}),
    (doc("14-ambiguous-date", "Tern Hardware Co.", "TH-56002", "2026-04-03", "2026-05-03", "USD", 8, [("Padlock", 15, "11.20"), ("Chain, per metre", "7.5", "6.80")], "PO-8170"), ruled, american, letter, {}),
]

def build(folder: str, items):
    out = HERE / folder
    out.mkdir(exist_ok=True)
    for d, layout, fmt, size, opts in items:
        t = json.loads(json.dumps(d["truth"]))
        if "bad_line" in opts:
            row, amount = opts["bad_line"]; t["line_items"][row]["amount"] = amount
        info = {"fmt_date": fmt, "rate": d["rate"], "hidden_text": old_total_underneath if opts.get("hidden") else None}
        pdf = render(layout, t, info, size)
        if "scan" in opts: pdf = scan(pdf, *opts["scan"])
        if opts.get("image_table"): pdf = table_as_image(pdf, layout, t, info, size)
        (out / f"{d['id']}.pdf").write_bytes(pdf)
        (out / f"{d['id']}.truth.json").write_text(json.dumps(t, indent=1, ensure_ascii=False) + "\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    build("reference", REFERENCE)
    print(len(REFERENCE), "reference files")

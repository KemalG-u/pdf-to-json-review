"""Holdout invoices: written before the reader and kept away from it until it was finished."""
from __future__ import annotations

from reportlab.lib.pagesizes import A4, letter

from make import american, build, doc, dotted, european, iso, left, letterform, right, ruled, us, worded


def sidebar(c, t, d):
    """Holdout layout: dark sidebar with the facts, amount column first."""
    w, h = A4
    c.setFillGray(.93); c.rect(0, 0, 185, h, fill=1, stroke=0); c.setFillGray(0)
    left(c, 25, h - 60, t["supplier"], "Helvetica-Bold", 12)
    y = h - 110
    for label, value in (("INVOICE NO", t["invoice_number"]), ("DATE OF ISSUE", d["fmt_date"](t["invoice_date"])),
                         ("DUE DATE", d["fmt_date"](t["due_date"])), ("PO REFERENCE", t["po_number"]), ("CURRENCY", t["currency"])):
        if value:
            left(c, 25, y, label, size=7); left(c, 25, y - 14, value, size=11); y -= 42
    y = h - 110
    right(c, 290, y, "AMOUNT", size=8); left(c, 310, y, "DESCRIPTION", size=8); right(c, w - 30, y, "QTY @ RATE", size=8)
    for r in t["line_items"]:
        y -= 24
        right(c, 290, y, us(r["amount"])); left(c, 310, y, r["description"]); right(c, w - 30, y, f"{r['quantity']} @ {us(r['unit_price'])}")
    y -= 40
    for label, key in (("Subtotal", "subtotal"), ("Tax", "tax"), ("Balance due", "total")):
        right(c, 290, y, us(t[key]), "Helvetica-Bold"); left(c, 310, y, label); y -= 18


def compact(c, t, d):
    """Holdout layout: monospaced receipt style."""
    w, h = A4
    rows = [t["supplier"].upper(), "", f"INVOICE  {t['invoice_number']}", f"DATE     {d['fmt_date'](t['invoice_date'])}",
            f"DUE      {d['fmt_date'](t['due_date'])}"]
    if t["po_number"]:
        rows.append(f"PO       {t['po_number']}")
    rows += ["", f"{'ITEM':<34}{'QTY':>6}{'EACH':>12}{'TOTAL':>12}", "-" * 64]
    rows += [f"{r['description']:<34}{r['quantity']:>6}{us(r['unit_price']):>12}{us(r['amount']):>12}" for r in t["line_items"]]
    rows += ["-" * 64, f"{'SUBTOTAL':<52}{us(t['subtotal']):>12}", f"{'TAX':<52}{us(t['tax']):>12}", f"{'TOTAL ' + t['currency']:<52}{us(t['total']):>12}"]
    text = c.beginText(70, h - 80); text.setFont("Courier", 10.5); text.setLeading(16)
    for r in rows:
        text.textLine(r)
    c.drawText(text)


# Written before the reader existed and not shown to whoever wrote it. Measured, never tuned on.
HOLDOUT = [
    (doc("h1-sidebar", "Osprey Lighting Ltd", "OL-6120", "2026-10-11", "2026-11-10", "GBP", 20, [("Pendant lamp", 5, "129.00"), ("Dimmer switch", 11, "23.40")], "Q4-118"), sidebar, worded, A4, {}),
    (doc("h2-receipt", "Juniper Supplies", "J-2209", "2026-09-26", "2026-10-26", "USD", 5, [("Nitrile gloves, box", 30, "12.35"), ("Hand soap, 5 l", 4, "27.80"), ("Mop heads", 7, "9.15")]), compact, iso, A4, {}),
    (doc("h3-known-layout", "Alder Workwear", "AW-4471", "2026-11-03", "2026-12-03", "USD", "8.875", [("Hi-vis vest", 60, "7.95"), ("Work gloves, pair", 48, "5.60"), ("Knee pads", 14, "18.25")], "W-3090"), ruled, american, letter, {}),
    (doc("h4-european-scan", "Falke Verpackung GmbH", "FV-88017", "2026-10-28", "2026-11-27", "EUR", 19, [("Karton, 40 x 30", 250, "1.15"), ("Klebeband", 36, "2.80")], "B-90044"), european, dotted, A4, {"scan": (.7, .003, 21)}),
    (doc("h5-sidebar-wrong-tax", "Osprey Lighting Ltd", "OL-6188", "2026-11-22", "2026-12-22", "GBP", 20, [("Wall light", 8, "64.50"), ("LED strip, 5 m", 12, "31.25")], printed={"tax": "187.20"}), sidebar, worded, A4, {}),
    (doc("h6-letter", "Pell & Moor Translators", "PM-0931", "2026-09-01", "2026-10-01", "EUR", 0, [("Contract translation", "4.5", "120.00"), ("Proofreading", 3, "75.00")]), letterform, worded, letter, {}),
]


if __name__ == "__main__":
    build("holdout", HOLDOUT)

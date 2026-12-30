"""Regression invoices rendered in memory, read independently from text and pixels."""
import io

import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

from reader import page_image, text_layer
from reader.compare import compare


def invoice(number="MR-1042", po="PO-55", continuation=None, usd=False, footer=None):
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=letter, invariant=1)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, 722, "Maple Ridge Supply")
    if footer:
        c.setFont("Helvetica", 9)
        c.drawString(50, 706, "88 King St, Toronto, ON, Canada")
    c.setFont("Helvetica-Bold", 20)
    c.drawRightString(562, 732, "INVOICE")
    for i, (label, value) in enumerate([("Invoice No.", number), ("Invoice Date", "2026-10-05"),
                                        ("Due Date", "2026-11-04"), ("PO Number", po)]):
        y = 682 - i * 16
        c.setFont("Helvetica-Bold", 9)
        c.drawString(382, y, label)
        c.setFont("Helvetica", 10)
        c.drawRightString(562, y, value)
    if usd:
        c.drawString(56, 600, "Currency: USD")

    def row(y, title, qty, price, amount):
        c.drawString(56, y, title)
        for x, value in zip((379, 464, 556), (qty, price, amount)):
            c.drawRightString(x, y, value)

    c.setFont("Helvetica-Bold", 9)
    row(562, "Description", "Qty", "Unit price", "Amount")
    c.setFont("Helvetica", 10)
    row(534, "Safety helmet", "2", "$50.00", "$100.00")
    if continuation:
        c.drawString(56, 522, continuation)
        row(506, "Work gloves", "1", "$10.00", "$10.00")
    if footer:
        c.drawString(56, 522 if footer == "Carried forward" else 30, footer)
    # Keep the table open until the page footer in the pagination case.
    if footer != "Page 1 of 2":
        for i, (label, amount) in enumerate(zip(("Subtotal", "Tax", "Total due"),
                                                ("110.00", "5.00", "115.00") if continuation
                                                else ("100.00", "5.00", "105.00"))):
            c.drawString(400, 466 - i * 18, label)
            c.drawRightString(556, 466 - i * 18, "$" + amount)
    c.save()
    return compare(text_layer.read(io.BytesIO(buf.getvalue())), page_image.read(io.BytesIO(buf.getvalue())))


def assert_uncertain(field):
    assert field["status"] == "review", field
    for reading in field["readings"].values():
        assert reading and reading.get("uncertain"), field


def assert_single_line(field, expected):
    for source in ("text", "image"):
        reading = field["readings"][source]
        assert reading and reading["value"] == expected, field
        assert not reading.get("uncertain"), field


@pytest.mark.parametrize("number,po,key", [
    ("2026 0042", "PO-55", "invoice_number"),
    ("2026 - 0042", "PO-55", "invoice_number"),
    ("MR-1042", "PO-55 A42", "po_number"),
])
def test_split_identifier(number, po, key):
    assert_uncertain(invoice(number, po)["fields"][key])


@pytest.mark.parametrize("extra", ["extended warranty NOT included", "including tax and shipping"])
def test_wrapped_description(extra):
    first, second = invoice(continuation=extra)["line_items"]
    assert_uncertain(first["description"])
    assert_single_line(second["description"], "Work gloves")


@pytest.mark.parametrize("footer", ["Carried forward", "Page 1 of 2"])
def test_footer_is_not_a_continuation(footer):
    item, = invoice(footer=footer)["line_items"]
    assert_single_line(item["description"], "Safety helmet")


def test_symbol_only_currency():
    currency = invoice()["fields"]["currency"]
    assert currency["status"] == "review"
    assert {"code": "ambiguous_currency",
            "message": "The invoice only shows $, which several currencies use."} in currency["reasons"]


def test_explicit_usd_before_dollar_amounts():
    currency = invoice(usd=True)["fields"]["currency"]
    assert currency["value"] == "USD"
    assert currency["status"] == "approved", currency

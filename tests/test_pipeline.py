import ast
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2
import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from reader import page_image, text_layer
from reader.compare import CELLS, FIELDS, compare
from reader.measure import measure, table
from reader.run import batch

HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parent / "samples" / "reference"


@pytest.fixture(scope="module")
def records():
    with TemporaryDirectory(dir=HERE) as folder:
        out = Path(folder)
        docs = batch(REFERENCE, out)
        index = json.loads((out / "index.json").read_text(encoding="utf-8"))
        assert [d["id"] for d in index["documents"]] == [r["id"] for r in docs]
        for doc in docs:
            assert "error" not in doc, doc
            assert json.loads((out / (doc["id"] + ".json")).read_text(encoding="utf-8")) == doc
            assert doc["tools"]["tesseract"] and doc["recorded_at"]
            for page in doc["pages"]:
                with Image.open(out / page["image"]) as preview:
                    assert preview.format == "WEBP"
                    assert preview.size == (page["width"], page["height"])
                    assert preview.width == 1240
                    preview.load()
        return {r["id"].split("-")[0]: r for r in docs}


def all_fields(doc):
    yield from doc["fields"].values()
    for row in doc["line_items"]:
        yield from row.values()


def codes(field):
    assert field["status"] == "review"
    return {reason["code"] for reason in field["reasons"]}


def test_reference_no_wrong_approvals(records):
    results = measure(REFERENCE, list(records.values()))
    print("\n" + table(results))
    total = results["totals"]
    assert total["wrong_approved"] == 0
    assert total["correct_approved"] > 0
    assert total["missing_rows"] == 0
    assert "missing_rows" in table(results).splitlines()[0].split()
    assert total["fields"] == total["review"] + total["correct_approved"]
    for doc in records.values():
        assert set(doc["fields"]) == set(FIELDS)
        for row in doc["line_items"]:
            assert set(row) == set(CELLS)
        for field in all_fields(doc):
            assert bool(field["reasons"]) == (field["status"] == "review")
            for reading in field["readings"].values():
                if reading:
                    assert 0 <= reading["page"] < len(doc["pages"])
                    x0, y0, x1, y1 = reading["box"]
                    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


def test_stale_text_and_visible_total(records):
    total = records["13"]["fields"]["total"]
    assert "readings_differ" in codes(total)
    assert total["value"] == total["readings"]["text"]["value"] == "316.88"
    assert total["readings"]["image"]["value"] == "416.88"


def test_arithmetic_and_ambiguity(records):
    for name in ("subtotal", "tax", "total"):
        assert "total_math" in codes(records["11"]["fields"][name])
    for name in ("quantity", "unit_price", "amount"):
        assert "line_math" in codes(records["12"]["line_items"][1][name])
    assert "sum_math" in codes(records["12"]["fields"]["subtotal"])
    for name in ("due_date", "po_number"):
        assert "missing" in codes(records["10"]["fields"][name])
    field = records["14"]["fields"]["invoice_date"]
    assert "ambiguous_date" in codes(field)
    assert set(field["candidates"]) == {"2026-04-03", "2026-03-04"}


@pytest.mark.parametrize("name", ["07", "08"])
def test_scan_has_no_approvals(records, name):
    doc = records[name]
    assert doc["line_items"]
    assert any(f["readings"]["image"] for f in all_fields(doc))
    for field in all_fields(doc):
        assert field["status"] == "review"
        assert field["readings"]["text"] is None


def test_multiple_pages_and_mixed_page(records):
    doc = records["06"]
    assert len(doc["pages"]) == 2
    assert len(doc["line_items"]) == 22
    assert doc["line_items"][-1]["quantity"]["readings"]["image"]["page"] == 1
    assert doc["fields"]["total"]["readings"]["text"]["page"] == 1
    assert "single_reading" in codes(records["09"]["fields"]["total"])


def test_invalid_inputs_do_not_abort_batch():
    with TemporaryDirectory(dir=HERE) as folder:
        root = Path(folder)
        (root / "empty.pdf").write_bytes(b"")
        (root / "corrupt.pdf").write_bytes(b"%PDF-1.7\nbroken")
        (root / "other.txt").write_bytes(b"not a pdf")
        for name in ("blank", "locked", "valid"):
            c = Canvas(str(root / (name + ".pdf")), encrypt="test-only" if name == "locked" else None)
            if name != "blank":
                c.drawString(40, 650, "Invoice number: GN-1038")
            c.showPage()
            c.save()
        result = batch(root, root / "output", jobs=3)
        assert len(result) == 6
        assert {r["id"] for r in result if "error" in r} == {"empty", "corrupt", "other", "blank", "locked"}
        for r in result:
            assert (root / "output" / (r["id"] + ".json")).exists()


@pytest.mark.parametrize("module", [text_layer, page_image])
def test_no_shared_locators_or_answer_files(module):
    source = Path(module.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level or node.module.startswith("reader"):
                assert node.module in ("values", "reader.values")
        if isinstance(node, ast.Import):
            assert all(not n.name.startswith("reader") for n in node.names)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert "truth" not in node.value.lower()
        if isinstance(node, ast.Attribute):
            assert node.attr not in {"stem", "filename", "get_textpage", "get_text_range"}
    if module is page_image:
        assert "pdfplumber" not in source
    else:
        assert "pypdfium2" not in source and "tesseract" not in source


def test_anonymous_pdf_and_independent_layout(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Image reader accessed PDF text")

    monkeypatch.setattr(pypdfium2.PdfPage, "get_textpage", forbidden)
    buf = io.BytesIO()
    c = Canvas(buf)
    c.setFont("Helvetica-Bold", 17)
    c.drawString(32, 780, "Pine Valley Tools")
    c.setFont("Helvetica", 12)
    for i, line in enumerate(["Inv. No: NX-531", "Issued on: 26/03/2026", "Due on: 02/04/2026",
                              "Purchase order: Z-83", "Currency: EUR"]):
        c.drawString(55, 720 - i * 21, line)
    for y, row in [(545, ("Product", "Units", "Unit cost", "Amount")),
                   (515, ("Spindle", "2", "16.40", "32.80"))]:
        c.drawString(42, y, row[0])
        for x, value in zip((246, 365, 488), row[1:]):
            c.drawRightString(x, y, value)
    for y, value in [(470, "Net amount: 32.80"), (445, "VAT: 3.28"), (420, "Grand total: 36.08")]:
        c.drawString(320, y, value)
    c.save()
    text = text_layer.read(io.BytesIO(buf.getvalue()))
    image = page_image.read(io.BytesIO(buf.getvalue()))
    doc = compare(text, image)
    assert doc["fields"]["due_date"]["value"] == "2026-04-02"
    assert doc["fields"]["invoice_number"]["value"] == "NX-531"
    assert doc["fields"]["total"]["value"] == "36.08"
    assert doc["line_items"][0]["description"]["value"] == "Spindle"
    assert image["line_items"][0]["amount"]["value"] == "32.80"
    assert all(c["ok"] for c in doc["checks"])


def test_inverse_rotation():
    box = page_image.original_box((200, 100, 300, 150), (400, 400), 90)
    assert box == pytest.approx([.625, .5, .75, .75])


def test_export_schema_matches_invoice_fields():
    schema = json.loads((HERE.parent / "reader" / "schema.json").read_text(encoding="utf-8"))
    assert set(schema["required"]) == {*FIELDS, "line_items"}
    assert set(schema["properties"]["line_items"]["items"]["required"]) == set(CELLS)

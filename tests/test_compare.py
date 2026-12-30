from copy import deepcopy

import pytest

from reader.compare import compare, compare_field
from reader.measure import score
from reader.values import numeric, parse_date


def r(value, **extra):
    return dict(value=value, raw=value, page=0, box=[.1, .1, .2, .2], **extra)


def invoice():
    row = dict(description=r("Spare part"), quantity=r("2"), unit_price=r("4.25"), amount=r("8.50"))
    return dict(subtotal=r("8.50"), tax=r("1.70"), total=r("10.20"), line_items=[row])


def reasons(field):
    assert field["status"] == "review"
    return {reason["code"] for reason in field["reasons"]}


def test_disagreement_proposes_text_without_approval():
    field = compare_field("invoice_number", r("AB-03"), r("AB-08"))
    assert "readings_differ" in reasons(field)
    assert field["value"] == "AB-03"
    assert field["readings"]["image"]["value"] == "AB-08"


@pytest.mark.parametrize("key", ["due_date", "po_number", "supplier"])
def test_missing_is_not_approved(key):
    assert reasons(compare_field(key, None, None)) == {"missing"}


@pytest.mark.parametrize("pair", [(None, r("Q")), (r("Q"), None)])
def test_no_single_source_approval(pair):
    assert reasons(compare_field("supplier", *pair)) == {"single_reading"}


def test_low_confidence_and_ambiguity_override_agreement():
    assert "low_confidence" in reasons(compare_field("supplier", r("X"), r("X", confidence=41)))
    for name, raw, parser, code in [("due_date", "01/03/2026", parse_date, "ambiguous_date"),
                                    ("amount", "1.200", numeric, "ambiguous_number")]:
        reading = dict(raw=raw, **parser(raw))
        field = compare_field(name, reading, reading)
        assert code in reasons(field)
        assert len(field["candidates"]) == 2
        assert field["value"] is None


def test_valid_arithmetic_and_exact_decimal_agreement():
    right = invoice()
    right["line_items"][0]["quantity"] = r("2.00")
    result = compare(invoice(), right)
    assert all(c["ok"] for c in result["checks"])
    assert all(f["status"] == "approved" for f in result["line_items"][0].values())
    assert result["fields"]["total"]["status"] == "approved"


def test_line_and_sum_failures_propagate_to_all_operands():
    doc = invoice()
    doc["line_items"][0]["amount"] = r("8.60")
    result = compare(doc, deepcopy(doc))
    row = result["line_items"][0]
    for k in ("quantity", "unit_price", "amount"):
        assert "line_math" in reasons(row[k])
    assert "sum_math" in reasons(row["amount"])
    assert "sum_math" in reasons(result["fields"]["subtotal"])
    assert result["fields"]["total"]["status"] == "approved"


def test_arithmetic_checks_both_sources():
    image = invoice()
    image["total"] = r("11.20")
    result = compare(invoice(), image)
    for k in ("subtotal", "tax", "total"):
        assert "total_math" in reasons(result["fields"][k])
    assert "11.20" in result["checks"][-1]["message"]


def test_extra_row_cannot_silently_shift_approvals():
    image = invoice()
    image["line_items"] *= 2
    result = compare(invoice(), image)
    assert len(result["line_items"]) == 2
    assert all("row_count" in reasons(f) for row in result["line_items"] for f in row.values())


def test_measurement_counts_extra_and_missing_cells_and_actual_false_positives():
    record = dict(id="test", **compare(invoice(), invoice()))
    truth = {k: f["value"] for k, f in record["fields"].items()}
    truth.update(total="12.00", line_items=[])
    counts = score(record, truth)
    assert counts["fields"] == 13
    assert counts["wrong_approved"] == 5
    assert counts["review_correct"] == 6
    truth["line_items"] = [{"description": "D", "quantity": "2", "unit_price": "3.00", "amount": "6.00"}]
    record["line_items"] = []
    missing = score(record, truth)
    assert missing["fields"] == 13
    assert missing["missing_rows"] == 4
    assert missing["review_wrong"] == 0
    assert missing["review"] == 6

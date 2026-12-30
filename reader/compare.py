"""Agreement is necessary, never sufficient. Check both sources independently."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from itertools import zip_longest

FIELDS = ("supplier", "invoice_number", "invoice_date", "due_date", "po_number",
          "currency", "subtotal", "tax", "total")
CELLS = ("description", "quantity", "unit_price", "amount")
NUMERIC = set(CELLS[1:] + FIELDS[-3:])
MIN_CONFIDENCE = 80


def _review(field, code, message):
    field["status"] = "review"
    reason = dict(code=code, message=message)
    if reason not in field["reasons"]:
        field["reasons"].append(reason)


def _decimal(value):
    try:
        n = Decimal(str(value))
        return n if n.is_finite() else None
    except InvalidOperation:
        return None


def compare_field(name, text, image):
    first = text or image or {}
    field = dict(value=first.get("value"), status="approved", reasons=[],
                 readings=dict(text=text, image=image))
    if not text and not image:
        _review(field, "missing", "Neither reader found this field.")
        return field
    if not (text and image):
        label = "PDF text" if text else "page image"
        _review(field, "single_reading", f"Only the {label} supplied a reading: {first['raw']}.")
    else:
        left, right = text["value"], image["value"]
        same = left == right
        if name in NUMERIC and left is not None and right is not None:
            same = _decimal(left) is not None and _decimal(left) == _decimal(right)
        if not same or (left is None and text["raw"] != image["raw"]):
            _review(field, "readings_differ", f"PDF text reads {text['raw']}. The page image reads {image['raw']}.")
    for r in (text, image):
        if not r:
            continue
        if name == "currency" and r["raw"] == "$":
            _review(field, "ambiguous_currency", "The invoice only shows $, which several currencies use.")
        if r.get("ambiguous"):
            choices = r.get("candidates", [])
            field["candidates"] = list(dict.fromkeys(field.get("candidates", []) + choices))
            code = "ambiguous_date" if name.endswith("_date") else "ambiguous_number"
            _review(field, code, f"Check {r['raw']}. It could mean " + " or ".join(choices) + ".")
        elif r.get("value") in (None, "") or (name in NUMERIC and _decimal(r["value"]) is None):
            _review(field, "low_confidence", f"Could not validate {r['raw']}.")
        if r.get("uncertain"):
            label = {"description": "description", "invoice_number": "invoice number",
                     "po_number": "purchase order number"}.get(name)
            message = (f"Check the full {label} on the invoice." if label else
                       f"More than one value was found for {name.replace('_', ' ')}.")
            _review(field, "low_confidence", message)
        if r.get("confidence", 100) < MIN_CONFIDENCE:
            _review(field, "low_confidence", f"OCR confidence for {r['raw']} is {r['confidence']:.0f} out of 100.")
    return field


def _operands(fields, source):
    return [_decimal((f["readings"][source] or {}).get("value")) for f in fields]


def compare(text, image):
    fields = {k: compare_field(k, text.get(k), image.get(k)) for k in FIELDS}
    a, b = text.get("line_items", []), image.get("line_items", [])
    items = [{k: compare_field(k, l.get(k), r.get(k)) for k in CELLS}
             for l, r in zip_longest(a, b, fillvalue={})]
    checks = []

    def check(code, ok, message, affected):
        checks.append(dict(code=code, ok=ok, message=message))
        if not ok:
            for field in affected:
                _review(field, code, message)

    check("row_count", len(a) == len(b) and bool(a),
          f"PDF text has {len(a)} line items. The page image has {len(b)}.",
          [f for row in items for f in row.values()] + [fields["subtotal"]])

    def arithmetic(code, label, affected, calculate):
        results = {}
        for source in ("text", "image"):
            numbers = _operands(affected, source)
            if None in numbers or (code == "sum_math" and not items):
                results[source] = (False, "Some numbers are missing or unclear.")
                continue
            try:
                expected, expression = calculate(numbers[:-1])
                printed = numbers[-1]
                equal = expected == printed
                results[source] = (equal, f"{expression} = {expected}. Printed value: {printed}.")
            except InvalidOperation:
                results[source] = (False, "These numbers could not be verified.")
        ok = all(v[0] for v in results.values())
        t, i = results["text"][1], results["image"][1]
        detail = t if t == i else f"PDF text: {t} Page image: {i}"
        check(code, ok, f"{label}: {detail}", affected)

    for n, row in enumerate(items, 1):
        arithmetic("line_math", f"Line {n}", [row[k] for k in CELLS[1:]],
                   lambda v: ((v[0]*v[1]).quantize(Decimal(".01"), ROUND_HALF_UP), f"{v[0]} × {v[1]}"))
    arithmetic("sum_math", "Subtotal", [r["amount"] for r in items] + [fields["subtotal"]],
               lambda v: (sum(v), f"Sum of {len(v)} line amounts"))
    arithmetic("total_math", "Total", [fields[k] for k in ("subtotal", "tax", "total")],
               lambda v: (sum(v), f"{v[0]} + {v[1]}"))
    return dict(fields=fields, line_items=items, checks=checks)

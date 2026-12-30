"""Read positioned PDF words, using vertical rules or header alignment for tables."""
import re

import pdfplumber

from .values import CODES, SYMBOLS, currency_key, date_order, numeric, parse_date

LABELS = {
    "supplier": r"(?:supplier|vendor|sold by|issued by|from|seller)(?: name)?",
    "due_date": r"(?:payment (?:is )?due(?: date| by| on)?|date due|due(?: date| by| on)?|pay by|payable by|fällig(?: am)?)",
    "invoice_date": r"(?:invoice date|issue date|date (?:of issue|issued)|issued(?: on)?|dated?|datum|rechnungsdatum)",
    "po_number": r"(?:purchase order|your order|p\.?o\.?|bestellung|order (?:number|no\.?))(?:\s*(?:number|no\.?|#|id))?",
    "invoice_number": r"(?:invoice|inv\.?|rechnung|bill)(?:\s*(?:number|no\.?|nr\.?|#|id|ref(?:erence)?\.?))?",
    "currency": r"(?:currency|währung)",
    "subtotal": r"(?:sub[ -]?total|net(?: amount| total)?|zwischensumme|before tax|taxable amount)",
    "tax": r"(?:(?:sales |total )?tax(?: amount)?|vat(?: amount)?|gst|mwst\.?)",
    "total": r"(?:grand total|invoice total|total(?: due| payable| amount| incl\.? tax)?|amount (?:due|payable)|balance due|gesamtbetrag)",
}
HEADINGS = {
    "description": r"description|item(?: description)?|product|service|details|bezeichnung|particulars",
    "quantity": r"qty|quantity|units|menge|hours",
    "unit_price": r"unit (?:price|cost|rate)|price|rate|einzelpreis|cost",
    "amount": r"(?:line )?total|amount|betrag|extended(?: price)?",
}
DATE = r"(?:\d{1,4}[-./]\d{1,2}[-./]\d{1,4}|\d{1,2}[- ]+[a-z]{3,9}\.?[- ,]+\d{4}|[a-z]{3,9}\.? \d{1,2},? \d{4})"
ID = r"(?=[\w./-]*\d)[\w/-]+(?:\.[\w/-]+)*"
NUM = r"\(?[-+−]?[$€£]?\s*(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d+)(?:[.,]\d+)*\)?"
CURRENCY = rf"\b(?:{CODES})\b|[€£$]"
LABEL_RE = re.compile(r"(?<!\w)(?:" + "|".join(f"(?P<{k}>{v})" for k, v in LABELS.items()) + r")(?!\w|[-/]\w)", re.I)
FOOTER = re.compile(r"^(?:(?:carried|brought) forward|(?:page|seite)\s*\d+|continued (?:on|from) (?:the )?(?:next )?page)\b", re.I)
TOTAL_LINE = re.compile(
    r"(?:" + "|".join(LABELS[k] for k in ("subtotal", "tax", "total")) + r")"
    rf"\s*[:=]?\s*(?:(?:{CODES})|[\s\d.,%()+−£€$-])*", re.I)


def _rows(page):
    groups = []
    for w in sorted(page.extract_words(x_tolerance=2), key=lambda w: w["top"] + w["bottom"]):
        mid = (w["top"] + w["bottom"]) / 2
        if not groups or mid - groups[-1][0] > max(3, .42 * w["height"]):
            groups.append((mid, []))
        groups[-1][1].append(w)
    return [sorted(words, key=lambda w: w["x0"]) for _, words in groups]


def _join(words):
    return " ".join(w["text"] for w in words)


def _span(words, start, end):
    out, pos = [], 0
    for w in words:
        if pos < end and pos + len(w["text"]) > start:
            out.append(w)
        pos += len(w["text"]) + 1
    return out


def _reading(page, words, raw=None, **data):
    raw = _join(words) if raw is None else raw
    # Some encodings report zero advance for a visible currency glyph.
    # Estimate its ink width from the font height, staying in PDF space.
    right = max(w["x1"] if w["x1"] > w["x0"] else w["x0"] + .56 * w["height"] for w in words)
    coords = [min(w["x0"] for w in words) / page.width, min(w["top"] for w in words) / page.height,
              right / page.width, max(w["bottom"] for w in words) / page.height]
    return dict(raw=raw, page=page.page_number - 1, box=[max(0., min(1., x)) for x in coords],
                **(data or {"value": raw}))


def _columns(page, row):
    line = _join(row)
    anchors = {}
    for key, pattern in HEADINGS.items():
        m = re.search(r"\b(?:" + pattern + r")\b", line, re.I)
        if not m:
            return None
        words = _span(row, *m.span())
        anchors[key] = words[0]["x0"], words[-1]["x1"]
    ordered = sorted(anchors, key=anchors.get)
    rules = [edge["x0"] for edge in page.vertical_edges
             if edge["top"] <= row[0]["bottom"] and edge["bottom"] > row[0]["top"]]
    boundaries = [0]
    for left, right in zip(ordered, ordered[1:]):
        a, b = anchors[left][1], anchors[right][0]
        boundaries.append(next((x for x in rules if a <= x <= b), (a + b) / 2))
    boundaries.append(page.width)
    if ordered[0] == "description" and re.search(r"^(?:pos\.?|#|no\.?|line)\s", line, re.I):
        boundaries[0] = anchors["description"][0] - 4
    return dict(zip(ordered, zip(boundaries, boundaries[1:])))


def _table_row(page, columns, row):
    cells = {}
    for name, (left, right) in columns.items():
        words = [w for w in row if left <= (w["x0"] + w["x1"]) / 2 < right]
        if not words:
            continue
        if name == "description":
            cells[name] = _reading(page, words)
        else:
            data = numeric(_join(words), name == "quantity")
            if data["value"] is not None or data.get("ambiguous"):
                cells[name] = _reading(page, words, **data)
    if len(cells.keys() - {"description"}) >= 2 and "description" in cells:
        return cells


def _continuation(page, columns, row, description):
    left, right = columns["description"]
    bottom = description["box"][3] * page.height
    height = bottom - description["box"][1] * page.height
    return (row[0]["top"] - bottom <= 1.5 * height
            and all(left <= (word["x0"] + word["x1"]) / 2 < right for word in row))


def _formula(page, row, prev):
    line = _join(row)
    m = re.fullmatch(rf"(?:(.+?):?\s+)?({NUM})\s*[x×*]\s*({NUM})(?:\s*=\s*({NUM}))?", line, re.I)
    if not m:
        return None
    cells = {}
    for i, key in enumerate(("description", "quantity", "unit_price", "amount"), 1):
        if m[i]:
            raw = m[i].rstrip(":").strip()
            cells[key] = _reading(page, _span(row, *m.span(i)), raw,
                                  **({} if i == 1 else numeric(raw, i == 2)))
    if not m[1] and not m[4] and prev:
        prior = re.fullmatch(rf"(.+?)\s+({NUM})", _join(prev))
        if prior:
            cells["description"] = _reading(page, _span(prev, *prior.span(1)), prior[1])
            cells["amount"] = _reading(page, _span(prev, *prior.span(2)), prior[2], **numeric(prior[2]))
    return cells if "description" in cells else None


def _nearby(rows, i, match, end):
    """Prefer the right-hand value, then a cell aligned below the label."""
    row = rows[i]
    label = _span(row, *match.span())
    text = _join(row)
    yield row, text[match.end():end], match.end()
    x = label[0]["x0"]
    for below in rows[i+1:i+4]:
        if below[0]["top"] - label[0]["bottom"] > 26:
            break
        nearby = [w for w in below if x - 6 <= w["x0"] < x + 126]
        if nearby and abs(nearby[0]["x0"] - x) <= 16:
            yield nearby, _join(nearby), 0
            break


def _label_value(page, key, words, part, offset):
    prefix = r"^\s*(?:[:#=–]|-(?=\s))?\s*"
    if key.endswith("_date"):
        pattern = DATE
    elif key.endswith("_number"):
        pattern = ID
    elif key == "supplier":
        pattern = r"[^\d:|][^|]*"
    elif key == "currency":
        pattern = CURRENCY
    else:
        prefix += rf"(?:(?:is|adds|comes to|of)\s+)?(?:\(?\d+(?:[.,]\d+)?\s*%\)?\s*)?(?:\(?(?:{CODES})\)?\s*)?"
        pattern = NUM + r"(?!\w|\s*%)"
    m = re.match(prefix + "(" + pattern + ")", part, re.I)
    if not m:
        return
    raw = m[1].strip()
    selected = _span(words, m.start(1) + offset, m.end(1) + offset)
    if key.endswith("_number") and re.fullmatch(DATE, raw):
        return
    if key == "supplier":
        if not re.search(r"[a-z]", raw, re.I):
            return
        for j in range(1, len(selected)):
            if selected[j]["x0"] - selected[j-1]["x1"] > 30:
                selected = selected[:j]
                break
        raw = _join(selected)
    if key in ("subtotal", "tax", "total"):
        data = numeric(raw)
    elif key == "currency":
        data = dict(value=SYMBOLS.get(raw, raw.upper()))
    else:
        data = {}
    reading = _reading(page, selected, raw, **data)
    if key.endswith("_number"):
        tail = re.match(r"\s*(?:[-–—./]\s*)?[\w./-]*\d[\w./-]*", part[m.end(1):])
        if tail:
            run = _span(words, m.start(1) + offset, m.end(1) + offset + tail.end())
            if all(b["x0"] - a["x1"] <= 1.5 * a["height"] for a, b in zip(run, run[1:])):
                reading["uncertain"] = True
    return reading


def read(path):
    fields, items, currencies = {}, [], {}
    calendar = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            rows, columns = _rows(page), None
            previous = None
            for i, row in enumerate(rows):
                line = _join(row)
                calendar.extend(re.findall(r"(?<![\w./-])\d{1,2}[./-]\d{1,2}[./-]\d{4}(?![\w/-])", line))
                for w in row:
                    for m in re.finditer(CURRENCY, w["text"]):
                        code = SYMBOLS.get(m[0], m[0])
                        currencies["$" if m[0] == "$" else code] = _reading(page, [w], m[0], value=code)
                header = _columns(page, row)
                if header:
                    columns = header
                    previous = None
                    continue
                if columns:
                    if FOOTER.match(line):
                        columns = previous = None
                        continue
                    cells = _table_row(page, columns, row)
                    if cells:
                        items.append(cells)
                        previous = cells["description"]
                        continue
                    if TOTAL_LINE.fullmatch(line):
                        columns = None
                    elif previous and _continuation(page, columns, row, previous):
                        previous["uncertain"] = True
                        continue
                    previous = None
                formula = _formula(page, row, rows[i-1] if i else None)
                if formula:
                    items.append(formula)
                    continue
                matches = list(LABEL_RE.finditer(line))
                for j, match in enumerate(matches):
                    key = match.lastgroup
                    end = matches[j+1].start() if j+1 < len(matches) else len(line)
                    if key == "invoice_date" and re.search(r"(?:delivery|service|shipping|order|payment|dispatch)\s+$", line[:match.start()], re.I):
                        continue
                    if key == "invoice_number" and match[0].lower() == "bill" and line[match.end():].lstrip().lower().startswith("to"):
                        continue
                    if key == "invoice_number" and match[0].lower() == "invoice" and key in fields:
                        continue
                    for words, part, offset in _nearby(rows, i, match, end):
                        found = _label_value(page, key, words, part, offset)
                        if found:
                            old = fields.get(key)
                            if old and (old.get("uncertain") or old["value"] != found["value"]):
                                found["uncertain"] = True
                            fields[key] = found
                            break
            if page.page_number == 1 and "supplier" not in fields:
                candidates = []
                for row in rows[:5]:
                    group = []
                    for w in row:
                        if group and w["x0"] - group[-1]["x1"] > 28:
                            break
                        group.append(w)
                    title = _join(group)
                    if re.search(r"[A-Za-z]{2}", title) and not LABEL_RE.search(title) and not re.search(r"(^\d|:|@|\b(?:address|customer|client|receipt|statement|to)\b)", title, re.I):
                        candidates.append(group)
                if candidates:
                    group = max(candidates, key=lambda g: g[0]["height"])
                    if group[0]["height"] >= 11:
                        fields["supplier"] = _reading(page, group)
    code = currency_key(currencies)
    if code and ("currency" not in fields or fields["currency"]["raw"] == "$"):
        fields["currency"] = currencies[code]
    dates = [r for k, r in fields.items() if k.endswith("_date")]
    order = date_order(calendar)
    for reading in dates:
        reading.update(parse_date(reading["raw"], order))
    if items:
        fields["line_items"] = items
    return fields

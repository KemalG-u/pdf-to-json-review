"""Raster-only invoice reader. OCR lines and token patterns, no PDF text access."""
import io
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from dataclasses import dataclass

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .values import CODES, SYMBOLS, currency_key, date_order, numeric, parse_date


def executable():
    local = Path("C:/Program Files/Tesseract-OCR/tesseract.exe")
    return str(local) if os.name == "nt" and local.exists() else shutil.which("tesseract") or "tesseract"


def _lighten_banners(gray):
    """Invert bands of light type on dark paper before estimating rotation."""
    profile = gray.resize((1, gray.height), Image.Resampling.BOX).tobytes()
    for band in re.finditer(rb"[\x00-\x75]{20,}", profile):
        box = (0, band.start(), gray.width, band.end())
        light = ImageOps.invert(gray.crop(box)).point(lambda p: 255 if p > 140 else p)
        gray.paste(light, box)


def _angle(gray):
    """Maximize horizontal ink concentration, ignoring solid banner regions."""
    small = gray.resize((760, round(760 * gray.height / gray.width)), Image.Resampling.BOX)
    ink = small.point(lambda p: 255 if p < 165 else 0)

    def score(a, bands=1):
        rotated = ink.rotate(a, resample=Image.Resampling.NEAREST)
        profile = rotated.resize((bands, ink.height), Image.Resampling.BOX).tobytes()
        return sum(p * p for p in profile if p < 230)

    base = score(0)
    best = max(range(-8, 9), key=lambda i: score(i / 2)) / 2
    fine = max((best + i / 10 for i in range(-4, 5)), key=score)
    if score(fine) <= base * 1.035:
        return 0
    # Unrelated entries in opposite columns can line up at a false angle.
    # Require the alignment gain to survive scoring the two halves separately.
    return fine if score(fine, 2) > score(0, 2) else 0


def _erase_rules(gray):
    """Remove long, thin horizontal and vertical strokes, preserving large fills."""
    draw = ImageDraw.Draw(gray)
    mask = gray.point(lambda p: 0 if p < 185 else 255)
    for vertical, view in ((False, mask), (True, mask.transpose(Image.Transpose.TRANSPOSE))):
        data = view.tobytes()
        for m in re.finditer(rb"\x00{115,}", data):
            y, x = divmod(m.start(), view.width)
            end = m.end() - y * view.width - 1
            if end >= view.width or not 6 <= y < view.height - 6:
                continue
            mid = (m.start() + m.end()) // 2
            if not (data[mid - 6 * view.width] or data[mid + 6 * view.width]):
                continue
            box = (y-1, x, y+1, end) if vertical else (x, y-1, end, y+1)
            draw.rectangle(box, fill=255)
    return gray


@dataclass
class Token:
    text: str
    x: int
    y: int
    right: int
    bottom: int
    confidence: float

    @property
    def mid(self):
        return (self.y + self.bottom) / 2


def _ocr(gray, mode=6):
    buf = io.BytesIO()
    gray.save(buf, format="PPM")
    cmd = [executable(), "stdin", "stdout", "-l", "eng", "--dpi", "300", "--psm", str(mode), "tsv"]
    proc = subprocess.run(cmd, input=buf.getvalue(), capture_output=True, check=True, timeout=40,
                          env=dict(os.environ, OMP_THREAD_LIMIT="1"))
    tokens = []
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        cols = line.split("\t", 11)
        if len(cols) != 12 or cols[0] != "5" or not cols[11].strip():
            continue
        x, y, w, h = map(int, cols[6:10])
        tokens.append(Token(cols[11].strip(), x, y, x+w, y+h, float(cols[10])))
    lines = []
    for token in sorted(tokens, key=lambda t: t.mid):
        if not lines or token.mid - lines[-1][0].mid > max(15, .55 * (token.bottom - token.y)):
            lines.append([])
        lines[-1].append(token)
    return [sorted(row, key=lambda t: t.x) for row in lines]


def original_box(rect, size, angle):
    width, height = size
    a = math.radians(angle)
    xs, ys = [], []
    for x in rect[::2]:
        for y in rect[1::2]:
            dx, dy = x - width/2, y - height/2
            xs.append(.5 + (dx * math.cos(a) - dy * math.sin(a)) / width)
            ys.append(.5 + (dx * math.sin(a) + dy * math.cos(a)) / height)
    return [max(0., min(1., v)) for v in (min(xs), min(ys), max(xs), max(ys))]


def _words(tokens):
    return " ".join(t.text for t in tokens)


def _slice(tokens, span):
    start, end = span
    pos, result = 0, []
    for t in tokens:
        if pos < end and pos + len(t.text) > start:
            result.append(t)
        pos += 1 + len(t.text)
    return result


# Unlike the text reader, recognize complete OCR runs, not column boundaries.
MONEY = r"\(?[-−]?(?:[£€$]\s*)?\d+(?:[.,]\d+)*\)?"
DATE = r"\b(?:\d{1,4}[./-]\d{1,2}[./-]\d{1,4}|\d{1,2}[ -][a-z]{3,9}\.?[ -]\d{4}|[a-z]{3,9} \d{1,2},? \d{4})\b"
REFERENCE = r"(?=[\w./-]*\d)[\w/-]+(?:\.[\w/-]+)*"
META = {
    "invoice_number": (r"\b(?:invoice|inv\.?|rechnung|bill)(?:\s*(?:number|no\.?|nr\.?|id|reference|ref\.?|#))?(?!\w|[-/]\w)", REFERENCE),
    "po_number": (r"\b(?:purchase order|your order|order number|order no\.?|p\.?o\.?|bestellung)(?:\s*(?:number|no\.?|id|#))?(?!\w|[-/]\w)", REFERENCE),
    "invoice_date": (r"\b(?:invoice date|issued(?: on)?|issue date|date (?:issued|of issue)|dated?|datum)\b", DATE),
    "due_date": (r"\b(?:pay by|payment (?:is )?due(?: date| by| on)?|date due|due(?: date| on| by)?|payable by|f[aä]llig)\b", DATE),
}
SUMMARY = {
    "subtotal": r"\b(?:sub[ -]?total|net(?: total| amount)?|zwischensumme|before tax|taxable amount)\b",
    "tax": r"\b(?:(?:sales |total )?tax|vat|gst|mwst\.?)(?: amount)?\b",
    "total": r"\b(?:grand total|total(?! tax)(?: due| payable| amount)?|amount (?:payable|due)|balance due|gesamtbetrag)\b",
}
MULTIPLY = re.compile(rf"(?:(.+?)[: ]+)?({MONEY})\s*[x×*]\s*({MONEY})(?:\s*=\s*({MONEY}))?", re.I)
TRIPLE = re.compile(rf"(.+?)\s+({MONEY})\s+({MONEY})\s+({MONEY})$")
PAIR = re.compile(rf"(.+?)\s+({MONEY})\s+({MONEY})$")
FOOTER = re.compile(r"^(?:(?:carried|brought) forward|(?:page|seite)\s*\d+|continued (?:on|from) (?:the )?(?:next )?page)\b", re.I)
TOTAL_LINE = re.compile(
    r"(?:" + "|".join(SUMMARY.values()) + r")"
    rf"\s*[:=]?\s*(?:(?:{CODES})|[\s\d.,%()+−£€$-])*", re.I)


class Scan:
    def __init__(self):
        self.fields = {}
        self.items = []
        self.currencies = {}
        self.calendar = []

    def record(self, tokens, raw=None, **data):
        raw = raw if raw is not None else _words(tokens)
        rect = (min(t.x for t in tokens), min(t.y for t in tokens),
                max(t.right for t in tokens), max(t.bottom for t in tokens))
        return dict(raw=raw, page=self.page, box=original_box(rect, self.size, self.angle),
                    confidence=round(min(t.confidence for t in tokens), 2), **(data or {"value": raw}))

    def put(self, key, reading):
        old = self.fields.get(key)
        if old and (old.get("uncertain") or old["value"] != reading["value"]):
            reading["uncertain"] = True
        self.fields[key] = reading

    def metadata(self, lines, i):
        tokens = lines[i]
        line = _words(tokens)
        for key, (label, pattern) in META.items():
            for m in re.finditer(label, line, re.I):
                if key == "invoice_date" and re.search(r"(?:due|order|delivery|payment|service|shipping|dispatch)\s+$", line[:m.start()], re.I):
                    continue
                if key == "due_date" and re.search(r"(?:amount|total|balance)\s*$", line[:m.start()], re.I):
                    continue
                if key == "invoice_number" and self.page and key in self.fields:
                    continue
                tag = _slice(tokens, m.span())[0]
                value = re.compile(r"[\s:#=|–-]*(?:\d:\s+)?(" + pattern + r")(?![\w:])", re.I)
                match = value.match(line, m.end())
                source = tokens
                if not match:
                    for other in lines[i+1:i+4]:
                        near = [t for t in other if tag.x - 60 <= t.x <= tag.x + self.size[0] * .23]
                        if not near or abs(near[0].x - tag.x) > 60 or near[0].y - tag.bottom > 115:
                            continue
                        source, match = near, value.match(_words(near))
                        break
                if match and not (key.endswith("_number") and re.fullmatch(DATE, match[1])):
                    reading = self.record(_slice(source, match.span(1)), match[1])
                    if key.endswith("_number"):
                        tail = re.match(r"\s*(?:[-–—./]\s*)?[\w./-]*\d[\w./-]*", match.string[match.end(1):])
                        if tail:
                            run = _slice(source, (match.start(1), match.end(1) + tail.end()))
                            if all(b.x - a.right <= 2 * max(a.bottom - a.y, b.bottom - b.y)
                                   for a, b in zip(run, run[1:])):
                                reading["uncertain"] = True
                    self.put(key, reading)
                    break

    def summary(self, tokens):
        line = _words(tokens)
        for key, label in SUMMARY.items():
            pattern = (label + rf"\s*(?:is|adds|comes to|of)?\s*[:=]?\s*"
                       rf"(?:\(?\d+(?:[.,]\d+)?\s*%\)?\s*)?(?:\(?(?:{CODES})\)?\s*)?"
                       rf"({MONEY}(?: \d{{3}}(?:[.,]\d+)?)?)(?!\w|\s*%)")
            match = re.search(pattern, line, re.I)
            if match:
                self.put(key, self.record(_slice(tokens, match.span(1)), match[1], **numeric(match[1])))

    def item(self, tokens, previous, in_table, numbered):
        if numbered and tokens[0].text.rstrip(".").isdigit():
            tokens = tokens[1:]
        line = _words(tokens)
        mul = MULTIPLY.fullmatch(line)
        match = mul or (TRIPLE.fullmatch(line) if in_table else None)
        keys = ("description", "quantity", "unit_price", "amount")
        if not match and in_table:
            match = PAIR.fullmatch(line)
            keys = ("description", "unit_price", "amount")
        if not match:
            return False
        cells = {}
        for n, key in enumerate(keys, 1):
            if match[n]:
                raw = match[n].rstrip(":")
                data = {} if key == "description" else numeric(raw, key == "quantity")
                cells[key] = self.record(_slice(tokens, match.span(n)), raw, **data)
        if mul and not mul[1] and not mul[4] and previous:
            prior = re.fullmatch(rf"(.+?)\s+({MONEY})", _words(previous))
            if prior:
                cells["description"] = self.record(_slice(previous, prior.span(1)), prior[1])
                cells["amount"] = self.record(_slice(previous, prior.span(2)), prior[2], **numeric(prior[2]))
        if "description" not in cells:
            return False
        self.items.append(cells)
        return True

    def continuation(self, tokens, item):
        # The previous OCR run locates the numeric columns, even on an unruled table.
        left, top, _, bottom = item["description"]["box"]
        numbers = min(cell["box"][0] for key, cell in item.items() if key != "description")
        x, y, right, _ = self.record(tokens)["box"]
        return x >= left - .015 and right < numbers and y - bottom <= 2 * (bottom - top)

    def parse(self, lines):
        table = numbered = False
        previous = None
        for i, tokens in enumerate(lines):
            if table:
                tokens = [t for t in tokens if t.text != "|"]
                if not tokens:
                    continue
            line = _words(tokens)
            self.calendar.extend(t.text.strip(".,:") for t in tokens if re.fullmatch(DATE, t.text.strip(".,:")))
            for t in tokens:
                for m in re.finditer(rf"\b(?:{CODES})\b|[£€$]", t.text):
                    code = SYMBOLS.get(m[0], m[0])
                    self.currencies["$" if m[0] == "$" else code] = self.record([t], m[0], value=code)
            if re.search(r"\b(qty|quantity|units|hours|menge)\b", line, re.I) and re.search(
                    r"\b(amount|total|price|rate|cost|betrag|einzelpreis)\b", line, re.I):
                table = True
                previous = None
                numbered = bool(re.match(r"^(?:#|pos\.?|no\.?|line)\s", line, re.I))
                continue
            if table and FOOTER.match(line):
                table = False
                previous = None
                continue
            if table and TOTAL_LINE.fullmatch(line):
                table = False
            if self.item(tokens, lines[i-1] if i else [], table, table and numbered):
                previous = self.items[-1] if table else None
                continue
            if table and previous and self.continuation(tokens, previous):
                previous["description"]["uncertain"] = True
                continue
            previous = None
            self.metadata(lines, i)
            self.summary(tokens)
            if self.page == 0:
                explicit = re.match(r"^(?:supplier|vendor|seller|sold by|issued by|from)(?: name)?\s*:?\s+(.+)", line, re.I)
                if explicit:
                    self.put("supplier", self.record(_slice(tokens, explicit.span(1))))
                elif i < 4 and "supplier" not in self.fields:
                    title = []
                    for t in tokens:
                        if (title and t.x - title[-1].right > 115) or re.fullmatch(
                                r"invoice|bill|tax|receipt|statement|rechnung|date|supplier|customer|to|from|vendor", t.text.strip(":").lower()):
                            break
                        title.append(t)
                    if title and re.search(r"[a-zA-Z]{2}", _words(title)) and not re.search(r"[-/]\d", _words(title)) and max(t.bottom-t.y for t in title) > 32:
                        self.fields["supplier"] = self.record(title)

    def result(self):
        code = currency_key(self.currencies)
        if code:
            self.fields["currency"] = self.currencies[code]
        dates = [v for k, v in self.fields.items() if k.endswith("_date")]
        order = date_order(self.calendar)
        for r in dates:
            r.update(parse_date(r["raw"], order))
        if self.items:
            self.fields["line_items"] = self.items
        return self.fields


def read(path, on_page=None):
    scan = Scan()
    with pdfium.PdfDocument(path) as doc:
        if not len(doc):
            raise ValueError("PDF has no pages.")
        for i in range(len(doc)):
            page = doc[i]
            w, h = page.get_size()
            if min(w, h) < 1 or w * h * (300/72)**2 > 45000000:
                raise ValueError("Unsupported PDF page size.")
            bitmap = page.render(scale=300/72)
            image = bitmap.to_pil()
            if on_page:
                on_page(i, image)
            gray = image.convert("L")
            bitmap.close()
            page.close()
            scan.size, scan.page = gray.size, i
            _lighten_banners(gray)
            scan.angle = _angle(gray)
            if scan.angle:
                gray = gray.rotate(scan.angle, resample=Image.Resampling.BILINEAR, fillcolor=255)
                gray = gray.filter(ImageFilter.GaussianBlur(1)).point(lambda p: 255 if p > 155 else p)
            lines = _ocr(_erase_rules(gray))
            for line in lines:
                for t in line:
                    if re.fullmatch(DATE, t.text) and parse_date(t.text) == {"value": None}:
                        # Retry an impossible calendar date in isolation, never infer digits.
                        patch = gray.crop((t.x-10, t.y-10, t.right+10, t.bottom+10))
                        retry = _ocr(patch, mode=7)
                        if len(retry) == 1 and len(retry[0]) == 1 and re.fullmatch(DATE, retry[0][0].text):
                            t.text, t.confidence = retry[0][0].text, retry[0][0].confidence
            scan.parse(lines)
    return scan.result()

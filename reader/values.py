"""Pure value conversion. Never locate fields or infer values from invoice totals."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP"}
CODES = "USD|EUR|GBP|CAD|AUD|CHF|JPY|NZD|INR|TRY|SEK|DKK|NOK|PLN|ZAR|CNY|HKD|SGD|AED"
_MONTHS = "january february march april may june july august september october november december".split()
_MONTH_NUMBER = {name: i for i, month in enumerate(_MONTHS, 1) for name in (month, month[:3])}
_MONTH_NUMBER["sept"] = 9
_NUM_DATE = re.compile(r"(\d{1,2})([./-])(\d{1,2})\2(\d{4})")


def currency_key(keys):
    """A dollar sign adds no currency evidence alongside an explicit dollar code."""
    codes = set(keys)
    if codes & {"USD", "CAD", "AUD", "NZD", "HKD", "SGD"}:
        codes.discard("$")
    return next(iter(codes)) if len(codes) == 1 else None


def number(raw):
    """Return a Decimal or None and, if ambiguous, both possible Decimals."""
    s = re.sub(rf"\b(?:{CODES})\b|[£€$]", "", raw, flags=re.I).strip()
    negative = s.startswith("(") and s.endswith(")")
    if negative:
        s = s[1:-1].strip()
    s = s.replace("−", "-")
    if not negative and s.startswith(("-", "+")):
        negative = s.startswith("-")
        s = s[1:].strip()
    if not re.fullmatch(r"(?:\d{1,3}(?:[\s'’]\d{3})+|\d+)(?:[.,]\d+)*|[.,]\d+", s):
        return None, ()
    s = re.sub(r"[\s'’]", "", s)
    sign = "-" if negative else ""
    if "," in s and "." in s:
        sep = max(",.", key=s.rfind)
        group = "," if sep == "." else "."
        whole, frac = s.rsplit(sep, 1)
        if not re.fullmatch(r"\d{1,3}(?:" + re.escape(group) + r"\d{3})+", whole) or not frac.isdigit():
            return None, ()
        s = whole.replace(group, "") + "." + frac
    elif "," in s or "." in s:
        bits = re.split("[.,]", s)
        if len(bits) > 2:
            if len(bits[0]) > 3 or any(len(b) != 3 for b in bits[1:]):
                return None, ()
            s = "".join(bits)
        elif len(bits[1]) == 3 and 1 <= len(bits[0]) <= 3 and int(bits[0]):
            return None, (Decimal(sign + ".".join(bits)), Decimal(sign + "".join(bits)))
        else:
            s = ".".join(bits)
    try:
        return Decimal(sign + s), ()
    except InvalidOperation:
        return None, ()


def numeric(raw, quantity=False):
    n, candidates = number(raw)
    if candidates:
        return dict(value=None, ambiguous=True, candidates=[str(c) for c in candidates])
    if n is None:
        return dict(value=None)
    # Preserve fractional unit prices. Do not round evidence to make math pass.
    return dict(value=format(n, "f") if quantity or n.as_tuple().exponent < -2 else format(n, ".2f"))


def _iso(year, month, day):
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


def date_order(dates):
    evidence = set()
    for raw in dates:
        match = _NUM_DATE.fullmatch(raw.strip())
        if match:
            a, _, b, year = match.groups()
            if int(a) > 12 and _iso(year, b, a):
                evidence.add("DMY")
            if int(b) > 12 and _iso(year, a, b):
                evidence.add("MDY")
    return next(iter(evidence)) if len(evidence) == 1 else None


def parse_date(raw, order=None):
    raw = raw.strip().strip(".,")
    m = _NUM_DATE.fullmatch(raw)
    if m:
        a, _, b, y = m.groups()
        dmy, mdy = _iso(y, b, a), _iso(y, a, b)
        if dmy and mdy and dmy != mdy:
            if order not in ("DMY", "MDY"):
                return dict(value=None, ambiguous=True, candidates=[dmy, mdy])
            return dict(value=dmy if order == "DMY" else mdy)
        return dict(value=dmy or mdy)
    m = re.fullmatch(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", raw)
    if m:
        return dict(value=_iso(*m.groups()))
    words = re.sub(r"[,.-]", " ", raw.lower()).split()
    if len(words) == 3 and re.fullmatch(r"\d{4}", words[2]):
        a, b, y = words
        day, month = (a, b) if a.isdigit() else (b, a)
        if month in _MONTH_NUMBER and day.isdigit():
            return dict(value=_iso(y, _MONTH_NUMBER[month], day))
    return dict(value=None)

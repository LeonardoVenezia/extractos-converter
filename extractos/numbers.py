"""Locale-aware amount and date parsing for Spanish-speaking banks."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

# Money needs a 2-digit decimal part: this avoids matching years, ids and counts.
_SUFFIX = r"(?:\s?(?:CR|DB|C|D))?"
AMOUNT_RE = re.compile(
    r"^\(?[-+]?(?:U\$S|US?\$|\$|€|S/)?[-+]?\d{1,3}(?:[.,' ]\d{3})*[.,]\d{2}[-+]?\)?" + _SUFFIX + r"$"
    r"|^\(?[-+]?(?:U\$S|US?\$|\$|€|S/)?[-+]?\d+[.,]\d{2}[-+]?\)?" + _SUFFIX + r"$",
    re.I,
)
_DEC_TAIL = re.compile(r"([.,])\d{2}\)?[-+]?" + _SUFFIX + r"$", re.I)


def looks_like_amount(tok: str) -> bool:
    return bool(AMOUNT_RE.match(tok.strip()))


def guess_decimal_sep(tokens) -> str:
    """',' for 1.234,56 (AR/ES/CL/CO) or '.' for 1,234.56 (MX/US)."""
    comma = dot = 0
    for t in tokens:
        m = _DEC_TAIL.search(t.strip())
        if m:
            if m.group(1) == ",":
                comma += 1
            else:
                dot += 1
    return "," if comma >= dot else "."


def parse_amount(tok: str, dec: str = ",") -> Decimal:
    """Signed Decimal. Leading/trailing minus, parentheses and DB/D mean negative."""
    t = tok.strip()
    neg = False
    if t.startswith("(") and t.endswith(")"):
        neg, t = True, t[1:-1]
    m = re.search(r"\s?(CR|DB|C|D)$", t, re.I)
    if m:
        neg = neg or m.group(1).upper() in ("DB", "D")
        t = t[: m.start()]
    if t.endswith("-"):
        neg, t = True, t[:-1]
    elif t.endswith("+"):
        t = t[:-1]
    if t.startswith("-"):
        neg, t = True, t[1:]
    elif t.startswith("+"):
        t = t[1:]
    t = re.sub(r"(U\$S|US?\$|\$|€|S/)", "", t).strip()
    if t.startswith("-"):
        neg, t = True, t[1:]
    grp = "." if dec == "," else ","
    t = t.replace(grp, "").replace(" ", "").replace("'", "")
    if dec == ",":
        t = t.replace(",", ".")
    try:
        v = Decimal(t)
    except InvalidOperation as e:
        raise ValueError(f"not an amount: {tok!r}") from e
    return -v if neg else v


MESES = {
    "ene": 1, "enero": 1, "feb": 2, "febrero": 2, "mar": 3, "marzo": 3, "abr": 4, "abril": 4,
    "may": 5, "mayo": 5, "jun": 6, "junio": 6, "jul": 7, "julio": 7, "ago": 8, "agosto": 8,
    "sep": 9, "set": 9, "sept": 9, "septiembre": 9, "setiembre": 9, "oct": 10, "octubre": 10,
    "nov": 11, "noviembre": 11, "dic": 12, "diciembre": 12,
}
_NUM = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{2,4}))?$")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_TXT = re.compile(r"^(\d{1,2})[-/ ]?([A-Za-z]{3,10})\.?(?:[-/ ]?(\d{2,4}))?$")


def parse_date(tok: str, default_year=None, mdy: bool = False):
    """Day-first dates ('31/10/2026', '31-oct-26', '31 OCT', '2026-10-31'). None if not a date."""
    t = tok.strip().rstrip(".")
    y = mth = d = None
    m = _ISO.match(t)
    if m:
        y, mth, d = int(m[1]), int(m[2]), int(m[3])
    else:
        m = _NUM.match(t)
        if m:
            d, mth = (int(m[2]), int(m[1])) if mdy else (int(m[1]), int(m[2]))
            y = int(m[3]) if m[3] else default_year
        else:
            m = _TXT.match(t)
            if m and m[2].lower() in MESES:
                d, mth = int(m[1]), MESES[m[2].lower()]
                y = int(m[3]) if m[3] else default_year
    if y is None or mth is None:
        return None
    if y < 100:
        y += 2000
    try:
        return date(y, mth, d)
    except ValueError:
        return None

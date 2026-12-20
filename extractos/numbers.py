"""Locale-aware amount and date parsing for Spanish-speaking banks."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

# Money needs a 2-digit decimal part: this avoids matching years, ids and counts.
_SUFFIX = r"(?:\s?(?:CR|DB|C|D))?"
AMOUNT_RE = re.compile(
    r"^\(?[-+]?(?:U\$S|US?\$|\$|€|S/)?[-+]?\d{1,3}(?:[.,' ]\d{3})*[.,]\d{2}[-+]?\)?" + _SUFFIX + r"$"
    r"|^\(?[-+]?(?:U\$S|US?\$|\$|€|S/|¥|￥)?[-+]?\d+[.,]\d{2}[-+]?\)?" + _SUFFIX + r"$"
    r"|^\(?[-+]?(?:U\$S|US?\$|\$|€|S/|¥|￥)?[-+]?[.,]\d{2}[-+]?\)?" + _SUFFIX + r"$",   # '.75' (Banco Azteca)
    re.I,
)
_DEC_TAIL = re.compile(r"([.,])\d{2}\)?[-+]?" + _SUFFIX + r"$", re.I)
# Whole-number amounts (JPY, KRW, CLP): '194,453'. Only used when the statement has no decimals at all.
INT_AMOUNT_RE = re.compile(
    r"^\(?[-+]?(?:U\$S|US?\$|\$|€|S/|¥|￥)?[-+]?\d{1,3}(?:[.,' ]\d{3})+[-+]?\)?" + _SUFFIX + r"$", re.I)


_UNI_MINUS = str.maketrans({"\u2212": "-", "\u2013": "-", "\u2014": "-"})


def looks_like_amount(tok: str) -> bool:
    return bool(AMOUNT_RE.match(tok.strip().translate(_UNI_MINUS)))


def as_decimal_amount(tok: str) -> str:
    """'194,453' -> '194,453.00', so a whole-number amount reads like any other one."""
    t = tok.strip()
    if t.endswith("-"):
        return t[:-1] + ".00-"
    return t + ".00"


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
    t = tok.strip().translate(_UNI_MINUS)
    neg = False
    if t.startswith("(") and t.endswith(")"):
        neg, t = True, t[1:-1]
    elif t.endswith(")"):
        t = t[:-1]          # parentesis de cierre suelto: 'de $101,698.09)' (Banorte, cuadro resumen)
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
    # '8.161.000.00' (Banco de Chile): miles y decimales con el mismo signo porque el PDF perdio la coma.
    # Manda el ultimo separador: si esta seguido de dos digitos, es el decimal.
    seps = re.findall(r"[.,]", t)
    if len(seps) >= 2 and seps[0] == seps[-1] and re.search(re.escape(seps[-1]) + r"\d{2}$", t):
        head, tail = t.rsplit(seps[-1], 1)
        t = head.replace(seps[-1], "") + "." + tail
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
    # español
    "ene": 1, "enero": 1, "feb": 2, "febrero": 2, "mar": 3, "marzo": 3, "abr": 4, "abril": 4,
    "may": 5, "mayo": 5, "jun": 6, "junio": 6, "jul": 7, "julio": 7, "ago": 8, "agosto": 8,
    "sep": 9, "set": 9, "sept": 9, "septiembre": 9, "setiembre": 9, "oct": 10, "octubre": 10,
    "nov": 11, "noviembre": 11, "dic": 12, "diciembre": 12,
    # inglés
    "jan": 1, "january": 1, "february": 2, "march": 3, "april": 4, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "dec": 12, "december": 12,
    # francés
    "janv": 1, "janvier": 1, "fev": 2, "fevr": 2, "février": 2, "fevrier": 2, "mars": 3,
    "avr": 4, "avril": 4, "mai": 5, "juin": 6, "juil": 7, "juillet": 7, "aout": 8, "août": 8,
    "septembre": 9, "octobre": 10, "novembre": 11, "déc": 12, "decembre": 12, "décembre": 12,
    # neerlandés
    "mrt": 3, "maart": 3, "mei": 5, "juni": 6, "juli": 7, "augustus": 8, "okt": 10, "oktober": 10,
    # alemán
    "januar": 1, "februar": 2, "mär": 3, "märz": 3, "marz": 3,
    "dez": 12, "dezember": 12,
    # portugués
    "fev": 2, "fevereiro": 2, "maio": 5, "junho": 6, "julho": 7,
    "setembro": 9, "out": 10, "outubro": 10, "novembro": 11, "dezembro": 12,
    # italiano
    "gen": 1, "gennaio": 1, "febbraio": 2, "aprile": 4, "maggio": 5, "giu": 6, "giugno": 6,
    "lug": 7, "luglio": 7, "ott": 10, "ottobre": 10,
}
_NUM = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{2,4}))?$")
_ISO = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$")
_TXT = re.compile(r"^(\d{1,2})(?!\d)[-/ ]?(?:de\s+)?([A-Za-z\u00c0-\u00ff]{3,10})\.?(?:[-/ ]?(\d{2,4}))?$")
_TXT_MDY = re.compile(r"^([A-Za-z\u00c0-\u00ff]{3,10})\.?[-/ ]?(\d{1,2})(?!\d)(?:,?[-/ ]?(\d{2,4}))?$")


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
            else:
                m = _TXT_MDY.match(t)                     # 'Mar 1', 'May 5 2026'
                if m and m[1].lower() in MESES:
                    mth, d = MESES[m[1].lower()], int(m[2])
                    y = int(m[3]) if m[3] else default_year
    if y is None or mth is None:
        return None
    if y < 100:
        y += 2000
    try:
        return date(y, mth, d)
    except ValueError:
        return None

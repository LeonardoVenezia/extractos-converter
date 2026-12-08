"""Layout-driven statement parser with running-balance proof.

Pipeline: PDF words (with coordinates) -> visual lines -> column map from header row
-> transaction rows -> sign/amount reconciliation against printed balances.
No network, no LLM: deterministic. Rows that cannot be proven are flagged, never guessed.
"""
import re
from collections import Counter
from decimal import Decimal

import pdfplumber

from .banks import detect_bank, norm
from .model import Statement, Txn
from .numbers import guess_decimal_sep, looks_like_amount, parse_amount, parse_date

KIND_WORDS = {
    "date": {"fecha", "f.operacion", "fecha operacion", "f.valor"},
    "desc": {"descripcion", "concepto", "detalle", "movimiento", "movimientos", "referencia"},
    "debit": {"debito", "debitos", "cargo", "cargos", "retiro", "retiros", "egreso", "egresos",
              "salidas", "debe", "retiros/cargos"},
    "credit": {"credito", "creditos", "abono", "abonos", "deposito", "depositos", "ingreso",
               "ingresos", "entradas", "haber", "depositos/abonos"},
    "balance": {"saldo", "saldos"},
    "amount": {"importe", "monto", "importes"},
    "balance_op": {"operacion"},            # BBVA-style: saldo operacion (ignored) vs liquidacion
}
KIND_WORDS["balance"] |= {"liquidacion"}
OPENING_RE = re.compile(r"saldo\s+final\s+del\s+per[ií]odo\s+anterior|saldo\s+(de\s+liquidaci[oó]n\s+)?(anterior|inicial|apertura|previo)|saldo\s+al\s+inicio|opening balance", re.I)
CLOSING_RE = re.compile(r"saldo\s+(de\s+liquidaci[oó]n\s+)?(final|al\s+cierre|nuevo|al\s+corte)|total\s+saldo|closing balance", re.I)
NOISE_RE = re.compile(r"p[aá]gina\s+\d|page\s+\d|^\d+\s*/\s*\d+$|continua|continúa|resumen\s+de\s+cuenta", re.I)
CUT_RE = re.compile(r"\b(periodo\s+del|moneda(?:\s+nacional)?|p[aá]gina\s*\d|pagina\s+\d+\s+de)\b.*$", re.I)
END_RE = re.compile(r"glosario|abreviaturas|total\s+de\s+movimientos|informaci[oó]n\s+fiscal|cuadro\s+resumen", re.I)
TOL = 3.0


def _lines(pdf):
    out = []
    for pno, page in enumerate(pdf.pages, 1):
        words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
        words.sort(key=lambda w: (round(w["top"]), w["x0"]))
        cur, top = [], None
        for w in words:
            if top is None or abs(w["top"] - top) <= TOL:
                cur.append(w)
                top = w["top"] if top is None else top
            else:
                out.append((pno, sorted(cur, key=lambda x: x["x0"])))
                cur, top = [w], w["top"]
        if cur:
            out.append((pno, sorted(cur, key=lambda x: x["x0"])))
    return out


def _merge_currency(words):
    """'$' '1.234,56' as separate words -> one token."""
    res, i = [], 0
    while i < len(words):
        w = words[i]
        if re.fullmatch(r"[-+(]?(?:\$|US\$|U\$S|€|S/)", w["text"]) and i + 1 < len(words):
            n = words[i + 1]
            res.append({**n, "text": w["text"] + n["text"], "x0": w["x0"]})
            i += 2
        else:
            res.append(w)
            i += 1
    return res


def _header_kinds(words):
    kinds = {}
    for w in words:
        t = norm(w["text"]).strip(":.")
        for k, vocab in KIND_WORDS.items():
            if t in vocab:
                kinds.setdefault(k, w)
    return kinds


def _first_date(words, year):
    """Returns (date, n_words_consumed) if the line starts with a date ('31/10/26' or '31 oct')."""
    if not words:
        return None, 0
    d = parse_date(words[0]["text"], year)
    if d and not looks_like_amount(words[0]["text"]):
        return d, 1
    if len(words) > 1:
        d = parse_date(words[0]["text"] + " " + words[1]["text"], year)
        if d and words[0]["text"].isdigit():
            return d, 2
    return None, 0


def parse_pdf(path: str, password: str = None, ocr: bool = True) -> Statement:
    tmp = None
    scanned = False
    if ocr and password is None:
        from .ocr import ensure_text
        path, tmp, scanned = ensure_text(path)
    try:
        with pdfplumber.open(path, password=password) as pdf:
            lines = _lines(pdf)
            first_text = " ".join(w["text"] for _, ws in lines[:40] for w in ws)
    finally:
        if tmp:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
    st = parse_lines(lines, first_text)
    if scanned:
        st.warnings.append("PDF escaneado: leído por OCR, revisar descripciones")
    return st


def parse_lines(lines, first_text="") -> Statement:
    bank = detect_bank(first_text)
    all_text = " ".join(w["text"] for _, ws in lines for w in ws)
    years = Counter(re.findall(r"\b(20\d{2})\b", all_text))
    year = int(years.most_common(1)[0][0]) if years else None
    dec = guess_decimal_sep(w["text"] for _, ws in lines for w in ws if looks_like_amount(w["text"]))

    cols = {}                      # kind -> (x0, x1) of header word
    raw, warnings = [], []
    opening = closing = None
    cur = None
    last_page = 0
    in_head = False
    for pno, ws in lines:
        if pno != last_page:
            last_page, in_head = pno, True      # page header: skip until the column header or a dated row
        ws = _merge_currency(ws)
        text = " ".join(w["text"] for w in ws)
        amounts = [w for w in ws if looks_like_amount(w["text"])]
        kinds = _header_kinds(ws)
        d, used = _first_date(ws, year)
        noyear = d is not None and parse_date(" ".join(w["text"] for w in ws[:used]), None) is None
        if not amounts and d is None and len(kinds) >= 2 and ("balance" in kinds or "debit" in kinds
                                                             or "amount" in kinds or "credit" in kinds):
            new = {k: (w["x0"], w["x1"]) for k, w in kinds.items()}
            for k, v in cols.items():                  # repeated header may be garbled: keep columns seen before
                if k not in new and not any(abs(v[0] - n[0]) < 6 for n in new.values()):
                    new[k] = v
            cols = new
            if cur is None or not cur.get("pending"):
                cur = None
            in_head = False
            continue
        if OPENING_RE.search(norm(text)) and amounts:
            opening = parse_amount(amounts[-1]["text"], dec)
            cur = None
            continue
        if CLOSING_RE.search(norm(text)) and amounts:
            closing = parse_amount(amounts[-1]["text"], dec)
            cur = None
            continue
        if END_RE.search(norm(text)) and d is None:
            cur = None
            in_head = False
            continue
        if in_head and d is None:
            continue
        in_head = False
        if d is not None and (amounts or cur is None or True):
            rest = ws[used:]
            if rest and parse_date(rest[0]["text"], year) and not looks_like_amount(rest[0]["text"]):
                rest = rest[1:]                       # value date column: keep operation date only
            am = [w for w in rest if looks_like_amount(w["text"])]
            desc = CUT_RE.sub("", " ".join(w["text"] for w in rest if w not in am)).strip()
            if not am:
                cur = {"date": d, "desc": desc, "cells": {}, "page": pno, "pending": True, "raw": text, "noyear": noyear}
                raw.append(cur)
                continue
            cells = _assign(am, cols, dec)
            cur = {"date": d, "desc": desc, "cells": cells, "page": pno, "raw": text, "noyear": noyear}
            raw.append(cur)
        elif cur is not None and not NOISE_RE.search(norm(text)):
            if amounts and cur.get("pending"):
                cur["cells"] = _assign(amounts, cols, dec)
                cur.pop("pending")
                cur["desc"] += " " + " ".join(w["text"] for w in ws if w not in amounts)
            elif not amounts and not kinds:
                cur["desc"] += " " + text
        elif NOISE_RE.search(norm(text)) and cur is not None and not cur.get("pending"):
            cur = None

    _fix_years(raw, years)
    for r in raw:
        if not r["cells"]:
            r["cells"] = {"unreadable": ""}          # dated row with no readable amount: keep it visible
    txns, warns = _reconcile(raw, opening, dec)
    warnings += warns
    if opening is None and txns and txns[0].balance is not None:
        opening = txns[0].balance - txns[0].amount
    if closing is None and txns and txns[-1].balance is not None:
        closing = txns[-1].balance
    return Statement(bank, dec, opening, closing, txns, warnings)


def _fix_years(raw, years):
    """Dates printed without a year take the document year. If months run backwards by 6+ (Dec -> Jan) the year
    steps forward from there. With a single year in the document it is taken as the END year (statement issue year),
    so rows before the rollover get year-1. Descending statements are left untouched."""
    rows = [r for r in raw if r.get("noyear")]
    if len(rows) < 2:
        return
    ms = [r["date"].month for r in rows]
    drops = [i for i in range(1, len(ms)) if ms[i - 1] - ms[i] >= 6]
    if not drops or len(drops) > 1:
        return
    if sum(1 for i in range(1, len(ms)) if ms[i] - ms[i - 1] >= 6):
        return                                                        # also climbs: not a clean ascending statement
    ys = sorted(int(y) for y in years)
    base_end = max(ys) if ys else rows[0]["date"].year
    start_year = base_end - 1 if len(set(ys)) <= 1 else min(ys)
    from datetime import date as _d
    for i, r in enumerate(rows):
        y = start_year if i < drops[0] else start_year + 1
        try:
            r["date"] = _d(y, r["date"].month, r["date"].day)
        except ValueError:
            pass


def _assign(am, cols, dec):
    """Map amount tokens to columns by header x-position; fallback by order."""
    cells = {}
    usable = {k: v for k, v in cols.items() if k in ("debit", "credit", "balance", "balance_op", "amount")}
    if usable:
        for w in am:
            xc = (w["x0"] + w["x1"]) / 2
            hit = [k for k, h in usable.items() if w["x0"] < h[1] + 2 and w["x1"] > h[0] + 1]
            if len(hit) == 1:                       # overlaps exactly one header: unambiguous
                k = hit[0]
            else:                                   # right/left alignment mismatch: last header starting left of the centre
                left = [k for k, h in usable.items() if h[0] - 2 <= xc]
                k = max(left, key=lambda k: usable[k][0]) if left else min(usable, key=lambda k: usable[k][0])
            cells[k] = w["text"]
        cells.pop("balance_op", None)
        return cells
    if len(am) >= 2:
        cells["balance"] = am[-1]["text"]
        cells["amount"] = am[-2]["text"]
    else:
        cells["amount"] = am[0]["text"]
    return cells


def _reconcile(raw, opening, dec):
    txns, warnings = [], []
    prev = opening
    unsigned_unverified = 0
    for r in raw:
        c = r["cells"]
        bal = parse_amount(c["balance"], dec) if "balance" in c else None
        flags = []
        amt = None
        sign_mode = "amount" in c and "debit" not in c and "credit" not in c
        if "unreadable" in c:
            flags.append("sin_prueba_monto_ilegible")
        if "debit" in c or "credit" in c:
            amt = Decimal(0)
            if "credit" in c:
                amt += abs(parse_amount(c["credit"], dec))
            if "debit" in c:
                amt -= abs(parse_amount(c["debit"], dec))
        elif "amount" in c:
            amt = parse_amount(c["amount"], dec)
            explicit_sign = bool(re.search(r"[-()]|\b(DB|CR)\b|[DC]$", c["amount"], re.I))
            if not explicit_sign:
                flags.append("sign_inferred")
        if bal is not None and prev is not None:
            delta = bal - prev
            if amt is None:
                amt, flags = delta, flags + ["amount_from_balance"]
            elif delta == amt:
                flags = [f for f in flags if f != "sign_inferred"]
            elif delta == -amt and amt != 0 and sign_mode:
                amt = delta
                flags.append("sign_fixed_by_balance")
            else:
                flags.append(f"balance_mismatch:{delta}")
        elif bal is None and "sign_inferred" in flags:
            unsigned_unverified += 1
        if amt is None and "unreadable" in c:
            amt = Decimal(0)
        if amt is None:
            continue
        txns.append(Txn(r["date"], re.sub(r"\s+", " ", CUT_RE.sub("", r["desc"])).strip(), amt, bal, r["page"], flags, r.get("raw", "")))
        prev = bal if bal is not None else (prev + amt if prev is not None else None)
    # rows without their own balance are proven by the next checkpoint that matches
    pending = []
    for t in txns:
        if t.balance is None:
            pending.append(t)
        else:
            ok = not any(f.startswith("balance_mismatch") for f in t.flags)
            for q in pending:
                q.flags.append("cubierto_por_saldo_posterior" if ok else "sin_prueba")
            pending = []
    for q in pending:
        q.flags.append("sin_prueba")
    if unsigned_unverified:
        warnings.append(f"{unsigned_unverified} movimientos sin saldo ni signo explícito: signo no verificable")
    bad = sum(1 for t in txns for f in t.flags if f.startswith("balance_mismatch"))
    if bad:
        warnings.append(f"{bad} movimientos no cuadran con el saldo impreso")
    return txns, warnings

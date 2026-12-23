"""Layout-driven statement parser with running-balance proof.

Pipeline: PDF words (with coordinates) -> visual lines -> column map from header row
-> transaction rows -> sign/amount reconciliation against printed balances.
No network, no LLM: deterministic. Rows that cannot be proven are flagged, never guessed.
"""
import bisect
import re
from collections import Counter
from datetime import date
from decimal import Decimal

import pdfplumber

from .banks import detect_bank, detect_bank_detalle, norm
from . import profiles as _profiles
from .model import Statement, Txn, cant, row_level, verbo
from .numbers import (INT_AMOUNT_RE, MESES, as_decimal_amount, guess_decimal_sep, looks_like_amount,
                      parse_amount, parse_date)

KIND_WORDS = {
    "date": {"dia", "fecha", "f.operacion", "fecha operacion", "f.valor"},
    "desc": {"descripcion", "concepto", "detalle", "movimiento", "movimientos", "referencia"},
    "debit": {"debito", "debitos", "cargo", "cargos", "retiro", "retiros", "egreso", "egresos",
              "salidas", "debe", "retiros/cargos"},
    "credit": {"credito", "creditos", "abono", "abonos", "deposito", "depositos", "ingreso",
               "ingresos", "entradas", "haber", "depositos/abonos"},
    "balance": {"saldo", "saldos"},
    "amount": {"importe", "monto", "importes"},
    "balance_op": {"operacion"},            # BBVA-style: saldo operacion (ignored) vs liquidacion
    # El signo impreso como letra suelta en su propia columna, no pegado al importe: Banco Pichincha (Ecuador)
    # imprime 'Tipo: D / C'. Solo cuenta si la celda es exactamente esa letra, asi una columna 'Tipo' con palabras
    # ('TRANSFERENCIA') no da signo: la fila queda sin signo y lo dice.
    "dbcr": {"tipo", "tipo movimiento", "tipo de movimiento", "tipo operacion", "tipo de operacion",
             "d/c", "db/cr", "deb/cred", "debito/credito"},
}
KIND_WORDS["balance"] |= {"liquidacion"}
KIND_WORDS["date"] |= {"date", "datum", "日付", "取引日"}              # English/Dutch headings (bilingual statements)
KIND_WORDS["desc"] |= {"description", "details", "particulars", "narrative", "libelle", "libellé", "摘要", "内容", "詳細",
                       "omschrijving", "verwendungszweck", "descrizione", "historico", "histórico"}
KIND_WORDS["amount"] |= {"bedrag", "montant", "betrag", "金額", "取引金額", "valor"}

VALUE_DATE_RE = re.compile(r"^(?:f\.?|fecha|date|data)$", re.I)     # 'fecha valor' is a date column, not an amount
HORA_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?")
KIND_WORDS["balance"] |= {"差引残高", "残高"}
KIND_WORDS["debit"] |= {"お支払金額", "出金", "お引出し", "opname", "af"}
KIND_WORDS["credit"] |= {"お預り金額", "入金", "お預入れ", "bij", "bijschrijving"}
MULTI_WORDS = {                                       # two-word headings ('Paid out', 'Payment details')
    "paid out": "debit", "paid in": "credit", "money out": "debit", "money in": "credit",
    "payment details": "desc", "post date": "date", "trans date": "date", "transaction date": "date",
    "f. operacion": "date", "f operacion": "date", "fecha operacion": "date",
}
KIND_WORDS["debit"] |= {"debit", "debits", "withdrawal", "withdrawals", "withdrawal(-)"}
KIND_WORDS["credit"] |= {"credit", "credits", "deposit", "deposits", "deposit(+)"}
KIND_WORDS["balance"] |= {"balance"}
KIND_WORDS["amount"] |= {"amount"}
_ALL_WORDS = set().union(*KIND_WORDS.values())
OPENING_RE = re.compile(r"saldo\s+final\s+del\s+per[ií]odo\s+anterior|saldo\s+(de\s+liquidaci[oó]n\s+)?(anterior|inicial|apertura|previo)|saldo\s+al\s+inicio|opening\s+balance|balance\s+(brought|carried)\s+forward|previous\s+balance|beginning\s+balance", re.I)
CLOSING_RE = re.compile(r"saldo\s+(de\s+liquidaci[oó]n\s+)?(final|al\s+cierre|nuevo|al\s+corte)"
                        r"|saldo\s+a\s+(la\s+)?fecha\s+de\s+corte"     # 'Saldo a fecha de corte 6.853,35'
                        r"|saldo\s+al\s+\d{1,2}/(?:\d{1,2}/)?\d{2,4}|saldo\s+al\s+\d{1,2}\s+de\s+[a-záéíóú]+"
                        r"|total\s+saldo|closing\s+balance|ending\s+balance", re.I)
NOISE_RE = re.compile(r"p[aá]gina\s+\d|page\s+\d|^\d+\s*/\s*\d+$|contin[uú][aáe]|contin[uú]ed|resumen\s+de\s+cuenta", re.I)
CCY_RE = re.compile(r"d[oó]lar|usd|u\$s|pesos|\bars\b", re.I)
CUT_RE = re.compile(r"\b(periodo\s+del|moneda(?:\s+nacional)?|p[aá]gina\s*\d|pagina\s+\d+\s+de)\b.*$", re.I)
SEC_IN_RE = re.compile(r"^\W*(dep[oó]sitos|abonos|ingresos|cr[eé]ditos|deposits|credits|payments? received)\b(?!.*(total|saldo))", re.I)
SEC_OUT_RE = re.compile(r"^\W*(retiros|cargos|d[eé]bitos|egresos|withdrawals|debits|pagos|purchases|compras)\b(?!.*(total|saldo))", re.I)
TOTAL_RE = re.compile(r"^\W*total", re.I)
# Un 'total' de comisiones, ISR o IVA es un renglon del cuadro de resumen, no el total de la tabla de movimientos.
TOTAL_NO_TABLA_RE = re.compile(r"comisi|\bisr\b|\biva\b|impuesto|objetad")
END_RE = re.compile(r"glosario|abreviaturas|total\s+de\s+movimientos|informaci[oó]n\s+fiscal|cuadro\s+resumen"
                    r"|spei\s+(?:enviados|recibidos)|codi\b|informaci[oó]n\s+spei|^\W*legenda\b|^\W*gloss[aá]rio\b"
                    r"|^\W*totales\b|^\W*denominaci[oó]n\b", re.I)
PERIOD_RANGE_RE = re.compile(
    r"(?:\b\d{1,2}\s+[a-z]{3,10}\.?|\b[a-z]{3,10}\.?\s+\d{1,2})(?:,?\s+20\d{2})?\s+"
    r"(?:-|–|—|to|al|hasta|au|tot)\s+"
    r"(?:\d{1,2}\s+[a-z]{3,10}\.?|[a-z]{3,10}\.?\s+\d{1,2})\b", re.I)
CCY_ONLY_RE = re.compile(r"^(?:\$|€|£|¥|￥|US\$|U\$S|S/)$")
TOL = 3.0
PUA_RE = re.compile("[\ue000-\uf8ff]")      # glyphos de fuente sin mapear ('\ue024' = '$' en Santander Mexico)


def _enderezar(page, words):
    """Una pagina girada trae las palabras en el eje equivocado: el PDF dice su rotacion y pdfplumber devuelve las
    coordenadas sin girarlas, asi que la fecha y su renglon caen en 'lineas' distintas y el extracto se lee mal.
    Se llevan las coordenadas a la posicion en que se ve la pagina. No cuesta nada: la rotacion esta en el PDF."""
    r = getattr(page, "rotation", 0) or 0
    if r % 360 == 0:
        return words
    # pdfplumber ya devuelve las coordenadas en la posicion en que se ve la pagina cuando los glifos estan
    # derechos: solo hay que enderezar cuando el texto viene girado de verdad (glifos no upright)
    upright = [c.get("upright") for c in getattr(page, "chars", [])[:200]]
    if upright and sum(1 for u in upright if u) > len(upright) / 2:
        return words
    W, H = page.width, page.height
    out = []
    for w in words:
        x0, x1, top, bottom = w["x0"], w["x1"], w["top"], w["bottom"]
        if r % 360 == 90:
            nx0, nx1, ntop, nbot = top, bottom, W - x1, W - x0
        elif r % 360 == 270:
            nx0, nx1, ntop, nbot = H - bottom, H - top, x0, x1
        else:                                     # 180
            nx0, nx1, ntop, nbot = W - x1, W - x0, H - bottom, H - top
        out.append({**w, "x0": nx0, "x1": nx1, "top": ntop, "bottom": nbot})
    return out


def _lines(pdf):
    out = []
    for pno, page in enumerate(pdf.pages, 1):
        words = _enderezar(page, page.extract_words(keep_blank_chars=False, use_text_flow=False))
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
    return _pegar_fecha_suelta(out)


SOLO_FECHA_RE = re.compile(r"^\d{1,2}[/\-.]\d{1,2}(?:[/\-.]\d{2,4})?$")


def _linea_solo_fecha(ws):
    """Un renglon que trae unicamente la fecha (y a veces el comprobante), sin ningun importe."""
    return bool(ws) and len(ws) <= 2 and bool(SOLO_FECHA_RE.match(ws[0]["text"])) \
        and not any(looks_like_amount(w["text"]) for w in ws)


def _pegar_fecha_suelta(lines):
    """La fecha y su renglon caen en dos lineas distintas cuando el PDF las imprime a distinta altura (Santander
    Argentina: la fecha sola arriba, o sola abajo, del movimiento). Una linea que solo trae la fecha es la fecha
    de ese movimiento, no un renglon aparte: se pega a la linea de los importes que le queda mas cerca en vertical,
    que es la suya."""
    def con_importes(ws):
        return any(looks_like_amount(w["text"]) for w in ws) \
            and not any(SOLO_FECHA_RE.match(w["text"]) for w in ws)

    def distancia(ws, top):
        return abs(ws[0]["top"] - top)

    out, i = [], 0
    while i < len(lines):
        pno, ws = lines[i]
        if _linea_solo_fecha(ws):
            top = ws[0]["top"]
            antes = out[-1] if out and out[-1][0] == pno and con_importes(out[-1][1]) else None
            despues = lines[i + 1] if i + 1 < len(lines) and lines[i + 1][0] == pno \
                and con_importes(lines[i + 1][1]) and not _linea_solo_fecha(lines[i + 1][1]) else None
            if antes and despues:
                el = antes if distancia(antes[1], top) <= distancia(despues[1], top) else despues
            else:
                el = antes or despues
            if el is not None and el is antes:
                out[-1] = (pno, sorted(list(antes[1]) + list(ws), key=lambda w: w["x0"]))
                i += 1
                continue
            if el is not None and el is despues:
                out.append((pno, sorted(list(despues[1]) + list(ws), key=lambda w: w["x0"])))
                i += 2
                continue
        out.append((pno, ws))
        i += 1
    return out


def _merge_currency(words):
    """'$' '1.234,56' as separate words -> one token."""
    res, i = [], 0
    while i < len(words):
        w = words[i]
        pegado = re.fullmatch(r"([A-Za-zÁÉÍÓÚÑÜáéíóúñü]{1,12})((?:US\$|U\$S|\$|€|S/)\d[\d.,]*[-+]?)", w["text"])
        if pegado:                                  # 'de$34,732,400.28': la etiqueta pegada a su importe
            corte = w["x0"] + 4.0 * len(pegado.group(1))
            res.append({**w, "text": pegado.group(1), "x1": corte})
            res.append({**w, "text": pegado.group(2), "x0": corte})
            i += 1
            continue
        if re.fullmatch(r"[-+(]?(?:\$|US\$|U\$S|€|S/)", w["text"]) and i + 1 < len(words):
            n = words[i + 1]
            res.append({**n, "text": w["text"] + n["text"], "x0": w["x0"]})
            i += 2
        else:
            res.append(w)
            i += 1
    return res


def _number_head(t):
    """Primer trozo de un importe partido por el espacio: '1', '-', '$150', '134,'. None si no lo es."""
    if re.fullmatch(r"\d{1,3}", t) or t in ("-", "+"):
        return True
    if re.fullmatch(r"(?:U\$S|US?\$|\$|€|S/)?\d{1,3}", t):      # '$150' '763.69' en la columna de al lado
        return True
    return t.endswith((",", "."))                                  # '134,' + '155.88' (espacio tras el separador)


def _merge_bare_separator(words):
    """'$201' ',' '132.59' -> '$201,132.59': el separador impreso como palabra suelta (HSBC Mexico)."""
    res, i = [], 0
    while i < len(words):
        if 0 < i < len(words) - 1 and words[i]["text"] in (",", ".") \
                and re.search(r"\d$", words[i - 1]["text"]) and re.match(r"\d", words[i + 1]["text"]):
            res[-1] = {**res[-1], "text": res[-1]["text"] + words[i]["text"] + words[i + 1]["text"],
                       "x1": words[i + 1]["x1"]}
            i += 2
            continue
        res.append(words[i])
        i += 1
    return res


def _merge_number_parts(words):
    """Importes que el PDF parte en dos palabras: '1' '554,17', '-' '$936.67', '$150' '763.69' (miles con
    espacio) y '$134,' '155.88' (espacio despues del separador de miles, como imprime HSBC Mexico)."""
    res, i = [], 0
    while i < len(words):
        w = words[i]
        if i + 1 < len(words):
            n = words[i + 1]
            gap = n["x0"] - w["x1"]
            joined = w["text"] + (" " if w["text"][-1:].isdigit() else "") + n["text"]
            # un trozo con simbolo de moneda o con el separador de miles colgando solo puede ser parte de un
            # importe, asi que se tolera un espacio algo mayor ('$1' '283.46' viene con 3,8 pt en HSBC Mexico)
            frag = w["text"][:1] in "$€S" or w["text"][-1:] in ",." or w["text"] in ("-", "+")
            if gap <= (6.0 if frag else 3.5) and _number_head(w["text"]) \
                    and looks_like_amount(joined) and not looks_like_amount(w["text"]):
                res.append({**w, "text": joined, "x1": n["x1"]})
                i += 2
                continue
            # '17' '4,885.25': el corte cae dentro del numero y sin espacio vuelve a ser un importe bien formado
            tight = w["text"] + n["text"]
            if re.fullmatch(r"(?:U\$S|US?\$|\$|€|S/)?\d{1,3}", w["text"]) \
                    and re.match(r"\d{1,3}[.,]\d{3}[.,]\d{2}$", n["text"]) \
                    and gap <= 6.0 and looks_like_amount(tight):
                res.append({**w, "text": tight, "x1": n["x1"]})
                i += 2
                continue
            # '1,134,836' '.25': el OCR corta el importe justo antes de los decimales. Se vuelven a pegar para
            # que '.25' no se lea como un importe suelto (que ademas le ganaba la columna al saldo de verdad).
            if gap <= 6.0 and re.fullmatch(r"[.,]\d{2}[-+]?", n["text"]) and w["text"][-1:].isdigit() \
                    and looks_like_amount(w["text"] + n["text"]):
                res.append({**w, "text": w["text"] + n["text"], "x1": n["x1"]})
                i += 2
                continue
        res.append(w)
        i += 1
    return res


def _merge_spaced_letters(words):
    """'F E C H A  D E B I T O': headers printed letter by letter (tracked out) -> one word per header."""
    res, i, n = [], 0, len(words)
    while i < n:
        if re.fullmatch(r"[A-Za-zÁÉÍÓÚÑÜ]", words[i]["text"]):
            j = i
            while j + 1 < n and re.fullmatch(r"[A-Za-zÁÉÍÓÚÑÜ]", words[j + 1]["text"]) \
                    and words[j + 1]["x0"] - words[j]["x1"] <= 10:
                j += 1
            if j - i >= 3:
                chunk = words[i:j + 1]
                res.append({**chunk[0], "text": "".join(w["text"] for w in chunk), "x1": chunk[-1]["x1"]})
                i = j + 1
                continue
        res.append(words[i])
        i += 1
    return res


def _strip_pua(words):
    """Glyphs from an unmapped font ('\ue024' = '$') are not text: drop them so the amount reads."""
    return [{**w, "text": PUA_RE.sub("", w["text"])} if PUA_RE.search(w["text"]) else w for w in words]


# Fecha impresa sin espacio antes de la descripcion: '30-JUN-25SALDO ANTERIOR', '31-JUL-25LIQ.INT.S/TASA'.
_GLUED_DATE_RE = re.compile(
    r"^(\d{1,2}[-/.](?:[A-Za-z]{3,10}|\d{1,2})[-/.](?:(?:19|20)\d{2}|\d{2})|\d{1,2}[-/.][A-Za-z]{3,10})"
    r"(?=\d*[A-Za-z\u00c0-\u00ff]|\d{6,})")   # '07-FEB-25002601002502...': fecha pegada a una referencia numerica


def _split_glued_date(words):
    """'30-JUN-25SALDO' -> '30-JUN-25' + 'SALDO'. La fecha pegada a la descripcion no la lee _first_date y
    la fila se pierde; se parte el token con la x proporcional para que el resto siga siendo descripcion."""
    out = []
    for w in words:
        m = _GLUED_DATE_RE.match(w["text"])
        if not m or looks_like_amount(w["text"]):
            out.append(w)
            continue
        d = m.group(1)
        rest = w["text"][len(d):]
        wid = w["x1"] - w["x0"]
        cut = w["x0"] + wid * (len(d) / (len(d) + len(rest)))
        out.append({**w, "text": d, "x1": cut})
        out.append({**w, "text": rest, "x0": cut})
    return out


def _doubled_core(t):
    """'FFEECCHHAA' -> 'FECHA', '77..4433' -> '7.43', 'EEEssstttaaadddooo' -> 'Estado' (Banamex lo imprime tres
    veces). None cuando el token no es la misma palabra repetida dos, tres o cuatro veces."""
    core = t.strip(".,;:()")
    if len(core) < 4:
        return None
    for k in (2, 3, 4):
        if len(core) % k:
            continue
        partes = [core[i::k] for i in range(k)]      # el caracter se repite k veces, no el bloque
        if len(set(partes)) != 1:
            continue
        base = partes[0]
        if k > 2 and (len(base) < 3 or not re.search(r"[A-Za-z\u00c0-\u00ff]", base)):
            continue                      # '0000000' o '121212' son referencias, no texto repetido
        return base
    return None


def _collapse_doubled(words):
    """Statements that print every glyph twice ('FFEECCHHAA FFOOLLIIOO', '0011--AABBRR--22002255').
    Only when most alphabetic tokens on the line are printed that way, so a real '11' or 'AA' is left alone."""
    alpha = [w for w in words if re.search(r"[A-Za-z\u00c0-\u00ff]", w["text"])]
    hit = [w for w in alpha if _doubled_core(w["text"])]
    whole = len(hit) >= 2 and len(hit) >= 0.6 * len(alpha)
    out = []
    for w in words:
        t = w["text"]
        d = _doubled_core(t)
        if d and (whole or _only_readable_when_collapsed(t, d)):
            out.append({**w, "text": d})
        else:
            out.append(w)
    return out


def _only_readable_when_collapsed(t, d):
    """'8866,,228877..9944' no es un importe y '86,287.94' si: el token venia impreso dos veces."""
    if looks_like_amount(t) or INT_AMOUNT_RE.match(t) or parse_date(t, None):
        return False
    return bool(looks_like_amount(d) or INT_AMOUNT_RE.match(d) or parse_date(d, None))


def _ntok(s):
    return norm(s).strip(":. ")


def _profile_cols(ws, profile):
    """Column positions taken from the header the bank declares ('Fecha Descripción Origen Crédito Débito Saldo').
    Returns None when the line is not that header. Only a hypothesis of layout: the balance proof still decides."""
    toks = [_ntok(w["text"]) for w in ws]
    pos, found = 0, {}
    for idx, name in enumerate(_profiles.header(profile)):
        parts = _ntok(name).split()
        for i in range(pos, len(toks) - len(parts) + 1):
            if " ".join(toks[i:i + len(parts)]) == _ntok(name):
                found[idx] = (ws[i], ws[i + len(parts) - 1])
                pos = i + len(parts)
                break
        else:
            return None
    cols = {}
    for idx, (kind, _name) in enumerate(profile["columns"]):
        if kind in ("date", "desc", "debit", "credit", "balance") and idx in found:
            a, b = found[idx]
            cols[kind] = (a["x0"], b["x1"])
    return cols or None


def _with_profile(base, extra):
    """Generic pattern plus the one the profile declares (anchored at the start of the line)."""
    if not extra:
        return base
    return re.compile(f"(?:{base.pattern})|(?:^\\W*(?:{extra}))", re.I)


def _period(text, year):
    """(year, month) of the statement period for day-only date columns, or None."""
    t = norm(text)
    names = "|".join(sorted(MESES, key=len, reverse=True))
    m = re.search(r"\b(" + names + r")\b\s*(?:de\s+)?(20\d{2})", t)
    if m:
        return int(m[2]), MESES[m[1]]
    m = re.search(r"periodo\s+del\s+\d{1,2}/(\d{1,2})/(20\d{2})", t)
    if m:
        return int(m[2]), int(m[1])
    return None


# Cuando el encabezado trae varias columnas de saldo, gana la que dice el saldo de la cuenta: 'Saldo total' o
# 'Saldo disponible' antes que 'Saldo en garantia', y nunca 'Saldo anterior' (ese es el inicial).
SALDO_BUENO = ("total", "disponible", "actual", "final", "corriente", "cuenta")
SALDO_MALO = ("garantia", "anterior", "inicial", "promedio", "minimo", "requerido", "prom")


def _saldo_score(words, i):
    cola = [norm(x["text"]).strip(":.") for x in words[i + 1:i + 3]]
    texto = " ".join(c for c in cola if c)
    score = 0
    if any(b in texto for b in SALDO_BUENO):
        score += 3
    if any(m in texto for m in SALDO_MALO):
        score -= 3
    return score


def _header_kinds(words):
    kinds = {}
    saldos = []                                       # candidatos a columna de saldo, con su puntaje
    for i, w in enumerate(words):
        t = norm(w["text"]).strip(":.")
        if t == "valor" and i and VALUE_DATE_RE.match(norm(words[i - 1]["text"]).strip(":.")):
            continue                                  # 'FECHA VALOR': the value date column, not an amount
        hit = False
        for k, vocab in KIND_WORDS.items():
            if t in vocab:
                if k == "balance":
                    saldos.append((_saldo_score(words, i), w))
                else:
                    kinds.setdefault(k, w)
                hit = True
        if not hit and "/" in t:                      # 'Retiro/Cargo', 'Depósito/Abono': one heading, two words
            sides = [x.strip() for x in t.split("/") if x.strip()]
            found = {k for x in sides for k, vocab in KIND_WORDS.items() if x in vocab}
            if len(found) == 1:
                kinds.setdefault(found.pop(), w)
                hit = True
        if not hit and i + 1 < len(words):
            pair = norm(w["text"] + " " + words[i + 1]["text"]).strip(":.")
            if pair in MULTI_WORDS:
                kinds.setdefault(MULTI_WORDS[pair], {**w, "text": pair, "x1": words[i + 1]["x1"]})
                hit = True
        if not hit and t.isalpha() and len(t) > 6:          # tight columns glue headers: 'DIACONCEPTO'
            for a in sorted(_ALL_WORDS, key=len, reverse=True):
                if t.startswith(a) and t[len(a):] in _ALL_WORDS:
                    b, f = t[len(a):], len(a) / len(t)
                    wid = w["x1"] - w["x0"]
                    for part, x0, x1 in ((a, w["x0"], w["x0"] + wid * f), (b, w["x0"] + wid * f, w["x1"])):
                        for k, vocab in KIND_WORDS.items():
                            if part in vocab:
                                kinds.setdefault(k, {**w, "text": part, "x0": x0, "x1": x1})
                    break
    if saldos:
        kinds["balance"] = max(saldos, key=lambda p: p[0])[1]     # empate: el primero impreso
    if not any(k in kinds for k in ("amount", "debit", "credit", "balance")):
        # Tabla de consumos de tarjeta: 'Fecha Comprobante Descripcion Cuota Pesos Dolares'. No dice 'importe' en
        # ningun lado; se reconoce por el conjunto de columnas, no por una palabra suelta. La columna de la moneda
        # de la cuenta es el importe del consumo y Cuota dice en cuantas cuotas se pago.
        ccy = [w for w in words if norm(w["text"]).strip(":.") in ("pesos", "dolares", "usd")]
        if len(ccy) >= 2 and "date" in kinds:
            kinds["amount"] = ccy[0]
    return kinds


def _not_pct(ws, amounts):
    """Amounts printed right before a '%' are percentages, never a balance ('Saldo Final 121,988.82 99.66 %')."""
    keep = []
    for i, w in enumerate(ws):
        if not any(w is a for a in amounts):
            continue
        nxt = ws[i + 1]["text"] if i + 1 < len(ws) else ""
        if nxt.startswith("%"):
            continue
        keep.append(w)
    return keep or amounts


def _amount_after_label(ws, amounts, rx):
    """El importe del saldo inicial. Si el renglon sigue con otra etiqueta ('Saldo inicial de $34.732.400,28 Otros
    cargos $21.182.751,47') el saldo inicial es el que sigue a su etiqueta, no el ultimo del renglon; si los
    importes van seguidos son columnas de la misma tabla y manda el de mas a la derecha ('Saldo inicial 0.00 988.40')."""
    letras = re.compile(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]{3}")
    for k in range(1, len(ws) + 1):
        if rx.search(norm(" ".join(w["text"] for w in ws[:k]))):
            x = ws[k - 1]["x1"]
            derecha = [a for a in amounts if a["x0"] >= x - 6]
            if len(derecha) == 1:
                return derecha[0]
            if len(derecha) > 1:
                entre = [w for w in ws if derecha[0]["x1"] <= w["x0"] < derecha[1]["x0"] and letras.search(w["text"])]
                if entre:
                    return derecha[0]
            break
    return amounts[-1]


PERIODO_LINEA_RE = re.compile(r"(?i)per[ií]odo|rango de fechas|vigencia")
FECHA_CORTA_RE = re.compile(r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}")
FECHA_LARGA_RE = re.compile(r"\d{1,2}\s*(?:de\s+)?[A-Za-z\u00c0-\u00ff]{3,10}\s*(?:de\s+|del\s+)?\d{4}")
FECHA_MES_RE = re.compile(r"\d{1,2}[/\-.][A-Za-z\u00c0-\u00ff]{3,10}[/\-.]\d{2,4}")     # '01/SEP/2024' (Actinver)
FECHA_ANIO_RE = re.compile(r"\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2}")      # '2025/12/01': el año de 4 cifras va entero


def _fechas_impresas(texto, year):
    """Las fechas de un renglon, con el año de 4 cifras tomado entero: '2025/12/01' no se puede leer como '25/12/01'."""
    largas = [m.group(0) for m in FECHA_ANIO_RE.finditer(texto)]
    resto = FECHA_ANIO_RE.sub(" ", texto)
    cortas = [m.group(0) for m in FECHA_MES_RE.finditer(resto)] + \
             [m.group(0) for m in FECHA_LARGA_RE.finditer(resto)] + \
             [m.group(0) for m in FECHA_CORTA_RE.finditer(resto)]
    return [d for d in (parse_date(t, year) for t in largas + cortas) if d]


# Encabezado de un estado de cuenta: el periodo impreso y el numero de cuenta o de cliente. Sirven para saber si
# un archivo trae dos veces el mismo estado de cuenta o dos cuentas distintas.
_FECHA_HDR = r"\d{1,2}[/\-](?:[a-z][a-z ]{1,9}|\d{1,2})[/\-]\d{2,4}"
HDR_PERIODO_RE = re.compile(r"periodo\s*(?:del|de)?\s*(" + _FECHA_HDR + r")\s*(?:al|a)\s*(" + _FECHA_HDR + r")",
                            re.I)
HDR_CUENTA_RE = re.compile(r"(?:no\.?\s*(?:de\s+)?cuenta|cuenta\s+clabe|n[uú]mero\s+de\s+cuenta|"
                           r"cliente)\s*:?\s*(\d[\d\-\s]{5,24})", re.I)


def _documentos(lines):
    """[(pagina, periodo, cuenta)] por cada pagina que imprime un ENCABEZADO de estado de cuenta.

    Encabezado es la pagina que trae el periodo y ademas el numero de cuenta o de cliente. Sirve para distinguir un
    archivo con dos cuentas (legitimo: cada una con su periodo o su numero) de uno con el mismo estado de cuenta
    pegado dos veces."""
    por_pagina = {}
    for pno, ws in lines:
        t = " ".join(w["text"] for w in ws)
        d = por_pagina.setdefault(pno, {"per": None, "cuenta": None})
        if d["per"] is None:
            m = HDR_PERIODO_RE.search(t)
            if m:
                d["per"] = (re.sub(r"\s+", "", m.group(1).lower()), re.sub(r"\s+", "", m.group(2).lower()))
        if d["cuenta"] is None:
            m2 = HDR_CUENTA_RE.search(t)
            if m2:
                d["cuenta"] = re.sub(r"[\s\-]", "", m2.group(1))
    return [(pno, d["per"], d["cuenta"]) for pno, d in sorted(por_pagina.items())
            if d["per"] is not None and d["cuenta"] is not None]


def _periodo_impreso(lines, year):
    """(desde, hasta) que imprime la cabecera ('Periodo DEL 01/11/2024 AL 30/11/2024', 'PERIODO Del 1 Junio 2025
    al 30 junio 2025'). Es lo unico que puede decir el periodo de un extracto sin movimientos."""
    buscando = 0          # renglones que faltan mirar despues de una cabecera 'Desde ... Hasta'
    for _, ws in lines:
        texto = " ".join(w["text"] for w in ws)
        if not PERIODO_LINEA_RE.search(texto):
            # Cabecera 'Desde | Hasta' con las fechas en el renglon de abajo (Banco Popular, Colombia): se
            # aceptan las dos primeras fechas en orden, que es lo que el documento imprime como periodo.
            if re.search(r"\bdesde\b", norm(texto)) and re.search(r"\bhasta\b", norm(texto)):
                fechas = _fechas_impresas(texto, year)
                if len(fechas) >= 2 and fechas[0] <= fechas[1]:
                    return fechas[0], fechas[1]
                buscando = 2
                continue
            if buscando:
                buscando -= 1
                fechas = _fechas_impresas(texto, year)
                if len(fechas) >= 2 and fechas[0] <= fechas[1]:
                    return fechas[0], fechas[1]
            continue
        fechas = _fechas_impresas(texto, year)
        if len(fechas) >= 2 and fechas[0] <= fechas[1]:
            return fechas[0], fechas[1]
    return None


def _fecha_por_periodo(text, year, mdy, rango):
    """La fecha del renglon, con el orden que decide el rango exacto que imprime el documento.

    '09/03' se puede leer 9 de marzo (dia/mes) o 3 de septiembre (mes/dia). Si el documento imprime que va del
    01/SEP/2024 al 30/SEP/2024, la unica lectura que cae adentro es la segunda: Actinver imprime el detalle en
    mes/dia y el anexo de operaciones en dia/mes, en el mismo documento. Tambien salva el caso en que el orden
    equivocado hace que la fecha no exista ('09/13'): antes ese renglon se perdia como movimiento, sin aviso.
    Sin rango impreso no hay con que decidir y manda el orden que ya traia el documento.
    """
    d = parse_date(text, year, mdy)
    if rango is None:
        return d
    alt = parse_date(text, year, not mdy)
    if alt is None or alt == d:
        return d
    dentro = lambda x: x is not None and rango[0] <= x <= rango[1]
    return alt if (dentro(alt) and not dentro(d)) else d


def _first_date(words, year, mdy=False, period=None):
    """Returns (date, n_words_consumed) if the line starts with a date ('31/10/26' or '31 oct')."""
    if not words:
        return None, 0
    if re.fullmatch(r"[A-Za-z\u00c0-\u00ff]{3,10}\d{1,2}", words[0]["text"].strip(".")) \
            and not any(looks_like_amount(w["text"]) for w in words):
        return None, 0                     # 'FEB07 15:41 PRAC 4201': a reference glued to a month, not a row date
    # '19/ENE 09:15 Red:CREDICOOP Term:832151': la fecha viene con la hora y el renglon no trae ningun importe, asi
    # que es el detalle del movimiento anterior (canal y terminal de la operacion), no un movimiento nuevo sin
    # importe. Un movimiento de verdad imprime su importe, aunque el banco tambien imprima la hora.
    if len(words) > 1 and HORA_RE.fullmatch(words[1]["text"].strip(".")) \
            and not any(looks_like_amount(w["text"]) for w in words):
        return None, 0
    d = _fecha_por_periodo(words[0]["text"], year, mdy, period)
    if d and not looks_like_amount(words[0]["text"]):
        return d, 1
    if len(words) > 1:
        joined = words[0]["text"] + " " + words[1]["text"]
        d = parse_date(joined, year)
        if d and not looks_like_amount(joined):
            return d, 2
    return None, 0


def statement_from_rows(raw, opening=None, dec=",", bank="Desconocido", nota=None):
    """Arma un extracto con renglones propuestos desde afuera (por ejemplo por vision) y la MISMA reconciliacion
    del lector de texto: el saldo impreso decide que fila entra y con que nivel de prueba queda. Asi una fila
    leida por un modelo no vale mas ni menos que una leida del texto."""
    derivado = None
    if opening is None and raw:
        r0 = raw[0]
        a, b = _amt_or_none([{"text": r0["cells"].get("amount", "")}], dec), _amt_or_none([{"text": r0["cells"].get("balance", "")}], dec)
        if a is not None and b is not None:
            derivado = b - a         # el saldo inicial no impreso se deduce del primer renglon, y queda dicho
    # El saldo deducido NO se usa para probar: probar la primera fila contra b - a es probarla contra si misma y
    # daria por verificado un extracto cuyo saldo anterior no esta impreso. Se muestra, no prueba: la primera
    # fila queda sin saldo anterior igual que en la lectura de texto, y el extracto queda en parcial con su numero.
    txns, warns, desc = _reconcile(list(raw), opening, dec)
    st = Statement(bank=bank, decimal_sep=dec, opening=opening if opening is not None else derivado, closing=None,
                   txns=txns)
    st.warnings.extend(warns)
    st.proof = _prove_by_totals_o_parcial(txns, [], st.warnings)
    if derivado is not None and opening is None:
        st.proof["opening_derived"] = True
    if nota:
        st.notes.append(nota)
    return st


def parse_pdf_auto(path, vision_ask=None, max_pages=8, **kw):
    """Determinista primero; si no prueba el documento, respaldo por vision juzgado con el mismo saldo.

    Devuelve (extracto, via). El extracto que se entrega es el que prueba mas filas: si la vision no mejora lo
    que ya habia, se queda el del lector de texto. `via` es 'texto' o 'vision', para que la pantalla lo diga y
    para poder anotar que documentos caen al respaldo y por que."""
    st = parse_pdf(path, **kw)
    if st.verified or vision_ask is None:
        return st, "texto"
    try:
        import time as _t
        from .vision import filas
        for intento in range(3):
            try:
                raw = filas(path, vision_ask, max_pages)
                break
            except Exception:
                if intento == 2:
                    raise
                _t.sleep(3)          # el proveedor limita por minuto: un reintento corto evita perder el respaldo
    except Exception as e:
        det = ""
        try:
            det = (getattr(e, "read", lambda: b"")() or b"")[:160].decode("utf-8", "replace")
        except Exception:
            pass
        st.notes.append(f"el respaldo por visión no respondió ({type(e).__name__} {getattr(e, 'code', '')} {det}): "
                        f"se entrega la lectura de texto")
        return st, "texto"
    if not raw:
        st.notes.append("el respaldo por visión no propuso ninguna fila: se entrega la lectura de texto")
        return st, "texto"
    # El saldo de cierre impreso no es el saldo de la ultima fila: si el documento imprime el saldo una vez por dia
    # (Itau) o solo el total (BBVA Mexico), darlo por probado fila por fila seria mentir sobre lo que probamos. El
    # lector de texto no lo hace; el modelo a veces se lo pega a la ultima fila, asi que se descarta antes de juzgar.
    ultima_sin_saldo = bool(st.txns) and st.txns[-1].balance is None
    if ultima_sin_saldo and st.closing is not None and raw:
        try:
            if _amt_or_none([{"text": raw[-1]["cells"].get("balance", "")}], st.decimal_sep) == st.closing:
                raw[-1]["cells"].pop("balance", None)
        except (KeyError, TypeError):
            pass
    st2 = statement_from_rows(raw, opening=None, dec=st.decimal_sep, bank=st.bank,
                              nota="las filas se leyeron por visión de las páginas y se probaron contra el saldo impreso")
    probadas = lambda x: sum(1 for t in x.txns if row_level(t.flags) == "verificada")
    if probadas(st2) > probadas(st) or (st2.verified and not st.verified):
        st2.proof["via"] = "vision"
        st2.proof["motivo_respaldo"] = st.proof.get("estado") or st.proof_level or "sin_prueba"
        return st2, "vision"
    st.notes.append("el respaldo por visión no mejoró la lectura de texto: se entrega la de texto")
    return st, "texto"


def parse_pdf(path: str, password: str = None, ocr: bool = True, profile=None, ocr_timeout: float = None,
              ai_kinds=None) -> Statement:
    tmp = None
    scanned = False
    if ocr and password is None:
        from .ocr import ensure_text
        path, tmp, scanned = ensure_text(path, timeout=ocr_timeout)
    try:
        with pdfplumber.open(path, password=password) as pdf:
            lines = _lines(pdf)
            # la primera pagina con texto, entera: el nombre del banco puede estar en el pie (BBVA Bancomer)
            # y las portadas sin texto (escaneadas) no dicen nada
            first_text, first_lineas = "", []
            for pno in sorted({p for p, _ in lines}):
                # con los glifos sin mapear fuera y los duplicados colapsados: 'BancoSantanderMØxico' es el banco
                ls = [" ".join(w["text"] for w in _collapse_doubled(_strip_pua(ws)))
                      for p, ws in lines if p == pno]
                t = " ".join(ls)
                if len(t.strip()) > 40:
                    first_text, first_lineas = t, ls
                    break
    finally:
        if tmp:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
    st = parse_lines(lines, first_text, profile=profile, first_lineas=first_lineas, ai_kinds=ai_kinds)
    if scanned == "texto_ilegible":
        st.warnings.append("la capa de texto del PDF está ilegible (codificación de fuente rota): leído por OCR")
    elif scanned:
        st.warnings.append("PDF escaneado: leído por OCR, revisar descripciones")
    return st


def _amt_or_none(cands, dec):
    """Primer candidato que sea un importe. Un token raro no puede tumbar el extracto entero: si ninguno
    parsea se sigue sin ese saldo (y el extracto queda sin prueba, que es lo honesto)."""
    for c in cands:
        try:
            return parse_amount(c["text"], dec)
        except ValueError:
            continue
    return None


def _whole_number_amounts(lines) -> bool:
    """True when the statement prints amounts without decimals ('194,453'), as JPY/KRW/CLP statements do."""
    decimals = whole = 0
    for _, ws in lines:
        for i, w in enumerate(ws):
            if looks_like_amount(w["text"]):
                decimals += 1
            elif INT_AMOUNT_RE.match(w["text"]):
                whole += 1
                # '7,916,358' + '95': el importe tiene centavos, impresos como otra palabra. No es un importe sin
                # decimales: pegarle '.00' dejaria el saldo sin centavos y ninguna fila cerraria contra el.
                n = ws[i + 1] if i + 1 < len(ws) else None
                if n is not None and re.fullmatch(r"\d{2}", n["text"]) and n["x0"] - w["x1"] <= 8.0:
                    decimals += 1
    return decimals == 0 and whole >= 3


def _repeated_non_txn_lines(lines, year, mdy) -> set:
    """Lineas que son encabezado o pie de pagina: se repiten en dos o mas paginas **a la misma altura**. La altura
    es lo que las distingue de una descripcion repetida (el mismo pagador en cada pagina), que cae en distinta
    posicion y si es parte de un movimiento."""
    vistos = {}
    for pno, ws in lines:
        if any(looks_like_amount(w["text"]) for w in ws) or _first_date(ws, year, mdy)[0] is not None:
            continue
        t = norm(" ".join(w["text"] for w in ws)).strip()
        if t and len(t) <= 90:
            vistos.setdefault(t, []).append((pno, ws[0]["top"]))
    out = set()
    for t, apar in vistos.items():
        if len({p for p, _ in apar}) < 2:
            continue
        tops = [y for _, y in apar]
        if max(tops) - min(tops) <= 6:              # misma altura en todas las paginas: es furniture
            out.add(t)
    return out


def parse_lines(lines, first_text="", profile=None, first_lineas=None, ai_kinds=None) -> Statement:
    all_text = " ".join(w["text"] for _, ws in lines for w in ws)
    # El banco del documento se decide por el encabezado y el pie legal, nunca por un nombre que aparece dentro
    # de un movimiento: la contraparte de una transferencia no dice quien emitio el extracto. Si el unico indicio
    # es un movimiento, el banco queda sin detectar y el extracto lo dice, en vez de elegir el que salio primero.
    lineas_todas = [" ".join(w["text"] for w in ws) for _, ws in lines]
    fuente_encabezado = first_lineas if first_lineas else (first_text if first_text.strip() else lineas_todas)
    bank, motivo_banco = detect_bank_detalle(fuente_encabezado)
    if bank == "Desconocido":
        # el nombre del banco puede estar solo en el pie legal de una pagina posterior (Scotiabank Mexico)
        bank, motivo_paginas = detect_bank_detalle(lineas_todas)
        # si aparece en una pagina posterior, el motivo es el de esa pagina: normalmente el pie o la leyenda
        motivo_banco = motivo_paginas if bank != "Desconocido" else (motivo_banco or motivo_paginas)
    prof = _profiles.get(profile) if isinstance(profile, str) else profile
    if prof is None:
        prof = _profiles.for_bank(bank)          # hipótesis de layout, nunca prueba de soporte
    open_re = _with_profile(OPENING_RE, prof["opening"] if prof else None)
    close_re = _with_profile(CLOSING_RE, prof["closing"] if prof else None)
    years = Counter(re.findall(r"\b(20\d{2})\b", all_text))
    year = int(years.most_common(1)[0][0]) if years else None
    if year is None:                                  # '01-MAR-24', '04/03/24': two-digit year in a dated header
        two = Counter(re.findall(r"\b\d{1,2}[-/](?:[a-z]{3}|\d{2})[-/](\d{2})\b", all_text.lower()))
        if two:
            year = 2000 + int(two.most_common(1)[0][0])
    period = _period(all_text, year)
    rango_impreso = _periodo_impreso(lines, year)     # 'Del 01/SEP/2024 al 30/SEP/2024': el unico dato que dice el orden de la fecha
    pairs = [tuple(map(int, m)) for m in re.findall(r"(?m)^\s*(\d{1,2})/(\d{1,2})(?:/\d{2,4})?\b", "\n".join(" ".join(w["text"] for w in ws) for _, ws in lines))]
    mdy = bool(pairs) and all(a <= 12 for a, b in pairs) and any(b > 12 for a, b in pairs)   # 12/31 can only be month-first
    sec_sign, grp, totals = 0, 0, {}
    head_mov = False                   # se acepto un encabezado de tabla de movimientos (fecha + importes)
    tgroup, tot_tabla = 0, {}          # tabla (encabezado aceptado) -> total impreso al pie de esa tabla
    nombre_tabla = {}                  # tabla -> titulo impreso arriba de su encabezado, para poder decir de donde salio
    day_only, last_day = False, 0
    if _whole_number_amounts(lines):                 # JPY/KRW/CLP style: no decimals anywhere
        lines = [(pno, [{**w, "text": as_decimal_amount(w["text"])} if INT_AMOUNT_RE.match(w["text"]) else w
                        for w in ws]) for pno, ws in lines]
    dec = guess_decimal_sep(w["text"] for _, ws in lines for w in ws if looks_like_amount(w["text"]))
    lines = [(pno, _norm_words(ws)) for pno, ws in lines]     # normalizado una vez: el recorrido y la asociacion
                                                              # de descripciones ven el mismo texto

    cols = {}                      # kind -> (x0, x1) of header word
    cols_kinds = 0                 # columnas que nombraba el encabezado aceptado: una linea con menos no lo pisa
    raw, warnings = [], []
    # Un segundo encabezado de estado de cuenta en el mismo archivo: si es de otra cuenta o de otro periodo se
    # separa en secciones, como siempre. Si es la misma cuenta y el mismo periodo, el archivo trae el estado de
    # cuenta dos veces y el veredicto no puede quedar en verde. Un encabezado que se repite en todas las hojas es
    # el pie de pagina del banco, no otro estado de cuenta: solo cuenta si entre las dos apariciones hay hojas sin
    # ese encabezado, o sea si hay un cuerpo entero entre las dos.
    docs = _documentos(lines)
    if len(docs) >= 2:
        primera = docs[0]
        iguales = [d for d in docs[1:] if d[1] == primera[1] and d[2] == primera[2]]
        distintas = [d for d in docs[1:] if d[1] != primera[1] or d[2] != primera[2]]
        pags = sorted(p for p, per, cue in docs if per == primera[1] and cue == primera[2])
        corrido = pags == list(range(pags[0], pags[0] + len(pags)))
        if iguales and not corrido:
            warnings.append(f"el archivo trae {len(iguales) + 1} veces el mismo estado de cuenta (misma cuenta y "
                            f"mismo período): puede ser un archivo con páginas repetidas")
        # No hay un tercer caso que decidir: una hoja con periodo y numero de cuenta o es la misma (repetida) o es
        # otra (dos cuentas). Lo que no se puede distinguir de un pie de pagina que repite el periodo en todas las
        # hojas es una segunda copia a la que le falta la hoja de datos, y avisar por eso marcaria como sospechoso
        # cualquier extracto de dos paginas con el encabezado repetido.
    if motivo_banco == "nombres_en_contradiccion":
        warnings.append("el documento nombra a más de un banco fuera de los movimientos: no alcanza para decidir "
                        "cuál emitió el extracto, así que queda sin banco detectado")
    if motivo_banco == "solo_movimientos":
        warnings.append("el nombre del banco aparece solo dentro de movimientos: no se usa para decidir el banco, "
                        "así que el extracto queda sin banco detectado")
    nota_banco = None
    if motivo_banco == "pie":
        # el banco sale de un indicio mas debil que el encabezado y el usuario esta confiando en la etiqueta
        nota_banco = "Banco detectado por el nombre impreso en el pie del documento, no en el encabezado."
    elif motivo_banco == "dominio":
        nota_banco = "Banco detectado por el dominio del banco impreso en el documento, no por su nombre en el encabezado."
    if motivo_banco in ("iban", "cuenta"):
        # el banco se infirio del numero de cuenta: se dice de donde salio, no se presenta como si el documento
        # imprimiera el nombre (la cuenta tambien podria ser de otra entidad del mismo grupo)
        nota_banco = ("el documento no imprime el nombre del banco: se detectó por el código de entidad de la "
                      "cuenta impresa" if motivo_banco == "cuenta" else
                      "el documento no imprime el nombre del banco: se detectó por el código de entidad del IBAN")
    opening = closing = None
    nota_cierre = None
    nota_apertura = None
    aperturas_impresas = []        # todos los saldos iniciales que imprime el documento
    cierre_para_nota = None        # (cierre leido, cierre del detalle, seccion): se resuelve despues de probar las filas
    sections, sec_start, ccy, sec_ccy = [], 0, None, None
    pares_impresos = []            # (saldo inicial, saldo de cierre) que imprime el resumen de arriba, por cuenta
    cur = None
    last_page = 0
    in_head = False
    repeated = _repeated_non_txn_lines(lines, year, mdy)     # page footers/running headers are never a description
    pending_run = []               # renglones de texto que pertenecen al movimiento de abajo, todavia sin leer
    resumen_pend = None            # rotulos de un resumen de cuenta ('Saldo anterior ... Saldo final') sin sus importes
    row_at = {}                    # li del renglon de importes -> fila, para pegarle el texto impreso arriba
    page_of = [pno for pno, _ in lines]
    mov = _movement_lines(lines, year, mdy)                  # unicos destinos posibles de un renglon de texto
    mov_idx = sorted(mov)
    lim = _gap_limit(lines)                                  # hasta donde dos renglones son del mismo bloque
    head_block = True               # entre el encabezado de la tabla y el primer movimiento, en un extracto que
                                    # imprime la descripcion debajo de los importes, hay encabezado y no descripcion:
                                    # titulos de cuenta y pedazos del propio encabezado caen ahi
    lado = _desc_side(lines, mov, mov_idx, page_of, lim, repeated, year, mdy)   # donde imprime la descripcion
    closed = False                 # after the printed closing balance the rest is informational (taxes, legales)
    # El documento no es 'de tarjeta' porque traiga una seccion de tarjeta: un resumen de cuenta real trae
    # cuenta sueldo, cuenta corriente, caja de ahorro y tarjetas en el mismo PDF. Lo que define el tratamiento es
    # la SECCION: los totales y las cuotas no son movimientos dentro de la seccion de tarjeta, y si lo son en
    # una cuenta (un movimiento que dice 'cuotas' es un movimiento).
    en_tarjeta = False
    cols_tarjeta = False           # las columnas vigentes son las de la tabla de consumos (sin saldo)
    tarjeta_total = None           # total de consumos que imprime el resumen: contra eso se prueba la suma
    dolar = False                  # la fila que se esta armando tiene su importe en la columna de dolares
    sec_titulo = ""                # el titulo que imprime la seccion ('Movimientos en pesos', 'Tarjetas')
    resumen_tarjeta = 0
    # Un extracto que imprime el saldo de cierre una vez por dia (y no por fila) repite esa linea: si aparece mas
    # de una vez con su fecha y su importe, no es el cierre del documento sino el de cada jornada.
    cierres_dia = {}
    cierres_seq = []               # (fecha, saldo) de cada cierre impreso, en el orden del documento
    cierres_por_dia = sum(
        1 for _, ws in lines
        if close_re.search(norm(" ".join(w["text"] for w in ws)))
        and re.match(r"^\d{1,2}[/\-.]\d{1,2}(?:[/\-.]\d{2,4})?$", ws[0]["text"].strip())
        and any(looks_like_amount(w["text"]) for w in ws)) >= 2
    importe_arriba = None        # (linea, importes, letra de signo) del renglon que precede a su propia fila
    for li, (pno, ws) in enumerate(lines):
        if pno != last_page:
            last_page, in_head = pno, True      # page header: skip until the column header or a dated row
        if not ws:                                   # la normalizacion puede dejar el renglon sin nada
            continue
        text = " ".join(w["text"] for w in ws)
        amounts = [w for w in ws if looks_like_amount(w["text"])]
        kinds = (ai_kinds or {}).get(li) or _header_kinds(ws)
        noise = bool(NOISE_RE.search(norm(text))) or norm(text).strip() in repeated
        d, used = _first_date(ws, year, mdy, rango_impreso)
        if d is None and day_only and period and re.fullmatch(r"\d{1,2}", ws[0]["text"]) and 1 <= int(ws[0]["text"]) <= 31:
            dd = int(ws[0]["text"])
            if dd < last_day:
                period = (period[0] + (period[1] == 12), period[1] % 12 + 1)
            try:
                d, used, last_day = date(period[0], period[1], dd), 1, dd
            except ValueError:
                pass
        if d is None and cols and "date" in cols:
            # fecha en su columna, no al principio del renglon: HSBC imprime cuenta, referencia, narrativa y
            # recien despues la fecha. El renglon empieza con numeros de referencia, pero la fecha esta donde
            # el encabezado la nombra y hay un importe o un saldo alineado con su columna: es un movimiento.
            cand = next((w for w in ws if abs(w["x0"] - cols["date"][0]) <= 45
                         and parse_date(w["text"], year, mdy)), None)
            cols_imp = [k for k in ("amount", "credit", "debit", "balance") if k in cols]
            if cand and any(abs(w["x0"] - cols[k][0]) <= 45 for w in ws for k in cols_imp):
                d = _fecha_por_periodo(cand["text"], year, mdy, rango_impreso)
                ws = [w for w in ws if w is not cand]      # la fecha ya se leyo: no entra en la descripcion
                used = 0
                text = " ".join(w["text"] for w in ws)
                amounts = [w for w in ws if looks_like_amount(w["text"])]
        # encabezado de seccion: 'Movimientos en pesos', 'Movimientos en dolares', 'Tarjetas', 'Tarjeta Santander'
        m_sec = SECCION_RE.match(norm(text).strip())
        if m_sec and d is None and not amounts:
            if len(raw) > sec_start:
                sections.append({"opening": opening, "closing": closing, "raw": raw[sec_start:], "ccy": sec_ccy,
                                 "title": sec_titulo})
                sec_start, opening, closing = len(raw), None, None
            sec_titulo = text.strip()
            en_tarjeta = "tarjeta" in norm(text)
            cur = None
            continue
        if en_tarjeta and not amounts and d is None and re.match(r"^(impuestos?|pagos|consumos)\b", norm(text).strip()) \
                and len(norm(text).split()) <= 4:
            # titulo de otra tabla del resumen de tarjeta ('Impuestos', 'Pagos'): lo que sigue no son consumos
            if "consumo" not in norm(text):
                cols_tarjeta = False
            cur = None
            continue
        if en_tarjeta and re.search(r"consumos?\s+totales", norm(text)) and amounts:
            # 'Consumos totales $ 1.379.747,27': no es un movimiento, es el numero contra el que se prueba la suma
            try:
                tarjeta_total = abs(parse_amount(amounts[0]["text"], dec))
            except ValueError:
                tarjeta_total = None
            cur = None
            continue
        if en_tarjeta and d is not None and _renglon_de_resumen_tarjeta(text):
            # totales de consumo, cuotas con la tasa, pago mínimo: son del resumen, no movimientos
            resumen_tarjeta += 1
            cur = None
            continue
        if any(len(w["text"]) > 60 for w in ws):
            cur = None
            continue                     # sello digital o QR: una cadena sin espacios de mas de 60 caracteres no es
                                         # un movimiento (Sabadell Mexico imprime '25-05-31T07:06:43|SST...|...' y
                                         # esa cadena se leia como una fila con fecha y sin importe)
        if d is not None and PERIOD_RANGE_RE.search(norm(text)):
            cur = None                                   # '1 June 2026 to 30 June 2026': a period line, not a movement
            continue
        if d is None and len(ws) >= 2 and rango_impreso is not None \
                and re.fullmatch(r"\d{1,2}", ws[0]["text"]) and re.fullmatch(r"\d{1,2}", ws[1]["text"]):
            # Banco Popular (Colombia) imprime la fecha como dos numeros sueltos ('12 01' = 1 de diciembre) y el
            # anio solo en el periodo de la cabecera. Se arma con el periodo impreso y no se inventa: sin periodo
            # no hay fecha y el renglon queda sin leer.
            cand = _fecha_por_periodo(f"{ws[0]['text']}/{ws[1]['text']}", year, mdy, rango_impreso)
            if cand is not None:
                d, used, ws = cand, 2, ws[2:]
                text = " ".join(w["text"] for w in ws)
                amounts = [w for w in ws if looks_like_amount(w["text"])]
        noyear = d is not None and parse_date(" ".join(w["text"] for w in ws[:used]), None, mdy) is None
        if prof:
            nt = norm(text)
            if any(nt.startswith(norm(x)) for x in prof["stop"]):
                closed, cur = True, None          # tabla de otra cuenta, impuestos o legales: no son movimientos
                continue
            if any(nt.startswith(norm(x)) for x in prof["skip_rows"]):
                cur = None
                continue
            if not amounts and d is None:
                pc = _profile_cols(ws, prof)
                if pc:
                    cols, closed, in_head = pc, False, False
                    if cur is None or not cur.get("pending"):
                        cur = None
                    continue
        # Encabezado de una tabla de periodos ('Mes | Saldo inicial | Depositos | Retiros | Saldo final'): sus
        # renglones son meses, no movimientos. Se decide antes de la pelea por encabezados, porque una tabla de
        # resumen anterior deja columnas que hacen perder esa pelea al encabezado de verdad.
        period_table = (not amounts and d is None and len(kinds) >= 2
                        and open_re.search(norm(text)) and close_re.search(norm(text)))
        choque = [] if not cols else [k for k in kinds if k in cols and abs(kinds[k]["x0"] - cols[k][0]) > 40]
        # una linea con dos o tres palabras de encabezado es prosa; un encabezado de verdad nombra fecha, debito y
        # credito juntos aunque la tabla nueva tenga menos columnas que la anterior (Credicoop cambia de tabla en
        # cada seccion y el documento se leia con las columnas de la tabla de arriba)
        # una tabla de consumos de tarjeta nombra fecha y dos monedas y nada mas: es un encabezado completo aunque
        # no tenga debito ni credito, y no puede perder contra la tabla de arriba (la de pagos del resumen)
        monedas = sum(1 for w in ws if norm(w["text"]).strip(":.") in ("pesos", "dolares", "usd"))
        cuotas = any(norm(w["text"]).strip(":.") == "cuota" for w in ws)
        # las seis columnas de la tabla de consumos: fecha, comprobante, descripcion, cuota y las dos monedas. La
        # tabla de pagos del resumen tiene fecha, descripcion y las dos monedas pero no cuota, y no es esta.
        tabla_tarjeta = not amounts and d is None and "date" in kinds and monedas >= 2 and cuotas
        encabezado_completo = ({"debit", "credit"} <= set(kinds) and len(kinds) >= 3) or tabla_tarjeta
        if choque and len(kinds) <= cols_kinds and not encabezado_completo:
            # Una frase con palabras de encabezado ('Depósito de intereses por saldo Periodo') movia las columnas a
            # donde estaban esas palabras y descolocaba los importes de las filas siguientes. Cuando dos lineas se
            # pelean por ser el encabezado gana la que nombra mas columnas: la de verdad nombra cuatro o cinco, la
            # frase nombra dos. Si no gana, se sigue como texto.
            kinds = {}
        if period_table:
            closed, cur = True, None     # se saltean sus renglones hasta que otra tabla de movimientos la reabra
            resumen_pend = ws            # los importes del resumen ('Saldo anterior ... Saldo final') vienen abajo
            continue
        if not amounts and d is None and len(kinds) >= 2 and ("balance" in kinds or "debit" in kinds
                                                             or "amount" in kinds or "credit" in kinds):
            new = {k: (w["x0"], w["x1"]) for k, w in kinds.items()}
            if not choque:                             # un encabezado corrido es otra tabla: no hereda columnas
                for k, v in cols.items():              # repeated header may be garbled: keep columns seen before
                    if k not in new and not any(abs(v[0] - n[0]) < 6 for n in new.values()):
                        new[k] = v
            cols = new
            cols_tarjeta = tabla_tarjeta   # solo la tabla de consumos: la de pagos y la de impuestos no lo son
            # Un encabezado que abre OTRA tabla reabre el extracto: lo que cerraba era la tabla anterior ('Total',
            # 'Legales') y despues el documento puede imprimir otra tabla de movimientos (los consumos de la
            # tarjeta). Un encabezado repetido de la misma tabla no reabre nada: son los pies de pagina.
            if choque or tabla_tarjeta:
                closed = False
            cols_kinds = len(kinds)
            head_mov = "date" in new and any(k in new for k in ("amount", "debit", "credit", "balance"))
            tgroup += 1
            # el renglon de arriba suele ser el titulo de la tabla ('TRANSFERENCIAS PESOS del: ...'): sirve para
            # decir de que tabla salieron las filas que se descartan por ser el detalle de otras
            for atras in (1, 2):
                if li - atras >= 0:
                    prev = " ".join(w["text"] for w in lines[li - atras][1]).strip()
                    if 3 < len(prev) <= 90 and re.search(r"[A-Za-zÁÉÍÓÚÑ]{3}", prev) \
                            and not any(looks_like_amount(w["text"]) for w in lines[li - atras][1]):
                        nombre_tabla[tgroup] = prev
                        break
            head_block = True
            if "balance" in kinds:
                closed = False          # a new table with its own balance column opens a new block
            # 'DIA' como columna: va a la izquierda de la tabla, no en una frase ('Saldo no disponible al dia')
            if any(norm(w["text"]).strip(":.") in ("dia", "diaconcepto") and i <= 2 for i, w in enumerate(ws)):
                day_only = True                        # 'DIA' column: day number only, month from the period header
            if cur is None or not cur.get("pending"):
                cur = None
            in_head = False
            continue
        if d is None and CCY_RE.search(norm(text)):
            ccy = "USD" if re.search(r"d[oó]lar|usd|u\$s", norm(text)) else "ARS" if re.search(r"pesos|\bars\b", norm(text)) else ccy
        # Resumen de la tabla que acaba de terminar: los rotulos ('Saldo anterior ... Saldo final') van en un
        # renglon y los importes en el siguiente. El primero es el saldo inicial de ESA tabla y el ultimo su saldo
        # final: lo que viene despues es otra cuenta, no la continuacion de esta.
        if resumen_pend is not None and d is None:
            vals = [w for w in _join_split_cents(ws, {"amount": (0, 10000)}, dec) if looks_like_amount(w["text"])]
            if len(vals) >= 2:
                op_res, cl_res = _amt_or_none(vals[:1], dec), _amt_or_none(vals[-1:], dec)
                if len(raw) > sec_start:
                    sections.append({"opening": op_res, "closing": cl_res, "raw": raw[sec_start:], "ccy": sec_ccy})
                    sec_start, opening, closing = len(raw), None, None
                else:
                    opening, closing = op_res, cl_res
                    if op_res is not None:
                        aperturas_impresas.append(op_res)
            resumen_pend, cur = None, None
            continue
        if resumen_pend is not None and (d is not None or amounts):
            resumen_pend = None
        if open_re.search(norm(text)) and not amounts and CLOSING_RE.search(norm(text)):
            resumen_pend = ws                 # los importes de este resumen vienen en el renglon de abajo
            continue
        if open_re.search(norm(text)) and amounts:
            amounts = _not_pct(ws, amounts)
            if len(raw) == sec_start and opening is not None:
                # un resumen que trae dos cuentas antes del detalle: cada par (inicial, cierre) queda anotado para
                # poder controlar el detalle contra el suyo y no contra el de la cuenta de al lado
                pares_impresos.append((opening, closing))
            if len(raw) > sec_start:                     # a new account/currency block starts: close the previous one
                sections.append({"opening": opening, "closing": closing, "raw": raw[sec_start:], "ccy": sec_ccy,
                     "title": sec_titulo})
                sec_start, closing = len(raw), None
            opening = _amt_or_none([_amount_after_label(ws, amounts, open_re)], dec)
            if opening is not None:
                aperturas_impresas.append(opening)
            if len(amounts) > 1 and CLOSING_RE.search(norm(text)):
                closing = _amt_or_none(amounts[-1:], dec)      # 'Saldo inicial X Saldo final Y' on one line
            sec_ccy = ccy
            cur = None
            closed = False
            head_block = False
            continue
        # 'SALDO' a secas tambien cierra el dia cuando el extracto imprime un cierre por jornada
        es_cierre = bool(close_re.search(norm(text))) or bool(
            cierres_por_dia and re.match(r"^\d{1,2}[/\-.]\d{1,2}(?:[/\-.]\d{2,4})?\s+saldo\b", norm(text)))
        if es_cierre and amounts:
            amounts = _not_pct(ws, amounts)
            v = _amt_or_none(amounts[-1:], dec)
            if v is not None:
                closing = v
            cur = None
            if cierres_por_dia and d is not None and v is not None:
                # El saldo de cierre se imprime al pie de CADA dia (Itau Brasil: 'SALDO FINAL DISP CREDOR' y
                # 'SALDO' al final de la jornada). No cierra el documento: cierra el dia, y el extracto sigue.
                cierres_dia[d] = v
                cierres_seq.append((d, v))
                continue
            closed = not (prof and prof.get("closing_marker"))   # 'SALDO FINAL AL DIA' se repite: es checkpoint
            continue
        # el total al pie de la tabla se captura antes de END_RE: 'TOTALES' cierra el bloque de movimientos y
        # ademas es la suma contra la que se prueban las filas de esa tabla
        if d is None and amounts and TOTAL_RE.match(norm(text)):
            # el importe del total no es el conteo de movimientos: BBVA imprime 'TOTAL IMPORTE CARGOS
            # 9,519,529.20 TOTAL MOVIMIENTOS CARGOS 5' y tomar el ultimo numero dejaba el total en 5, asi que
            # la tabla nunca sumaba. Si hay importes con decimales, el total es el ultimo de esos.
            con_decimales = [w for w in amounts if re.search(r"[.,]\d{2}$", w["text"].strip())]
            monto = parse_amount((con_decimales or amounts)[-1]["text"], dec)
            if sec_sign:
                totals[grp] = monto
            # El total de la tabla se imprime una vez, al pie de su ultima pagina. Despues vienen los cuadros
            # de resumen de la cuenta siguiente ('Total Comisiones 0.00'), que no son el total de esta tabla:
            # pisaban el total leido y dejaban la tabla sin prueba (BBVA Universidad de Guadalajara 12/2024).
            if tgroup and tgroup not in tot_tabla and not TOTAL_NO_TABLA_RE.search(norm(text)):
                tot_tabla[tgroup] = monto
            cur = None
            continue
        if END_RE.search(norm(text)) and d is None:
            cur = None
            in_head = False
            continue
        if d is None and not amounts and len(kinds) < 2 and SEC_IN_RE.search(norm(text)) and len(ws) <= 6:
            sec_sign, grp, cur = 1, grp + (0 if sec_sign == 1 and 'continu' in norm(text) else 1), None            # 'DEPOSITOS Y ABONOS': the heading sets the sign below
            continue
        if d is None and not amounts and len(kinds) < 2 and SEC_OUT_RE.search(norm(text)) and len(ws) <= 6:
            sec_sign, grp, cur = -1, grp + (0 if sec_sign == -1 and 'continu' in norm(text) else 1), None
            continue
        if d is None and amounts and not noise:
            # Banco Pichincha imprime cada movimiento en dos renglones: el de arriba trae concepto, tipo y monto, y
            # el de abajo la fecha y el saldo. Se guarda el importe de arriba con su linea y solo se usa si la linea
            # siguiente trae fecha y saldo y ningun importe propio, que es exactamente esa forma. Va antes del salto
            # de encabezado de pagina: el primer renglon de cada pagina puede ser justamente ese importe, y
            # saltearlo dejaba el primer movimiento de la pagina emparejado con el de la siguiente.
            importe_arriba = (li, _row_amounts(ws, cols, dec), _letra_signo(ws, cols))
        if in_head and d is None:
            continue
        in_head = False
        if closed and d is not None:
            continue                                   # informational table after the closing balance
        if d is not None and (amounts or cur is None or True):
            head_block = False
            rest = ws[used:]
            if rest and parse_date(rest[0]["text"], year, mdy) and not looks_like_amount(rest[0]["text"]):
                rest = rest[1:]                       # value date column: keep operation date only
            am = _row_amounts(rest, cols, dec)
            marker = _dr_marker(rest, cols)
            marks = {id(w) for w in rest if marker and w["text"].strip().upper() in ("D", "DR", "CR")}
            # lo que esta a la derecha de la columna de saldo no es descripcion: son las columnas que vienen
            # despues (HSBC imprime hora y fecha posterior al saldo, y se colaban en la descripcion del movimiento)
            fuera = cols["balance"][0] + 20 if cols and "balance" in cols else None
            desc = CUT_RE.sub("", " ".join(w["text"] for w in rest
                                            if w not in am and id(w) not in marks and not w.get("_joined")
                                            and not CCY_ONLY_RE.match(w["text"])
                                            and not (fuera is not None and w["x0"] > fuera))).strip()
            prev_desc, pending_run = " ".join(pending_run), []
            if prev_desc:
                desc = (prev_desc + " " + desc).strip()
            if not am:
                if not re.search(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]{3}", desc):
                    continue                           # '1/1 0076132 7': a page marker, not a movement
                cur = {"date": d, "desc": desc, "cells": {}, "page": pno, "pending": True, "raw": text, "noyear": noyear, "sec_sign": sec_sign, "grp": grp, "tgroup": tgroup}
                row_at[li] = cur
                raw.append(cur)
                continue
            dolar = False
            if en_tarjeta and "amount" in cols:
                # en la tabla de consumos el importe esta en su columna: un numero que cae en la descripcion
                # ('Db.rg 5617 30% ( 2034,56 )') es parte del texto, no el importe del consumo
                en_pesos = [w for w in am if cols["amount"][0] - 30 <= w["x0"] <= cols["amount"][1] + 10]
                if not en_pesos and am:
                    # consumo hecho en dolares: el importe esta en la columna de la otra moneda. Se incluye como
                    # fila con su importe en dolares, pero no entra en la suma en pesos contra el total impreso.
                    en_pesos = [max(am, key=lambda w: w["x0"])]
                    dolar = True
                am = en_pesos
            cells = _assign(am, cols, dec)
            if ("balance" in cells and not any(k in cells for k in ("amount", "debit", "credit"))
                    and importe_arriba and importe_arriba[0] == li - 1):
                # el importe de esta fila esta impreso en el renglon de arriba: se toma ese, con su letra de signo,
                # y la fila se queda con la fecha y el saldo que imprime en el suyo
                arriba = _assign(importe_arriba[1], cols, dec)
                arriba.pop("balance", None)
                if any(k in arriba for k in ("amount", "debit", "credit")):
                    arriba["balance"] = cells["balance"]
                    if importe_arriba[2]:
                        arriba["dbcr"] = importe_arriba[2]
                    cells = arriba
            letra = _letra_signo(ws, cols)
            if letra:
                cells.setdefault("dbcr", letra)
            if en_tarjeta and "balance" not in cols:
                # la tabla de consumos no tiene columna de saldo: la de dolares no es un saldo
                cells.pop("balance", None)
            balance_only = "balance" in cells and not any(k in cells for k in ("amount", "debit", "credit"))
            if marker and "balance" in cells:
                v = parse_amount(cells["balance"], dec)
                if (v < 0) != (marker < 0):
                    cells["balance"] = ("-" + cells["balance"].lstrip("-+")) if marker < 0 else cells["balance"].lstrip("-+")
            # las alternativas son los importes del renglon menos el que se leyo como saldo: el saldo no es un
            # candidato a importe, y tomarlo como tal hacia "cerrar" cualquier fila contra si misma
            cur = {"date": d, "desc": desc, "cells": cells,
                   "alt": [w["text"] for w in am if w["text"] != cells.get("balance")], "page": pno, "raw": text, "noyear": noyear, "sec_sign": sec_sign, "grp": grp, "tgroup": tgroup}
            if en_tarjeta and cols_tarjeta and "amount" in cells:
                # fila de la tabla de consumos: se prueba contra el total impreso. La tabla de impuestos tiene las
                # mismas columnas y no es la de consumos: su titulo la delata.
                titulo = norm(nombre_tabla.get(tgroup, ""))
                if "impuesto" not in titulo:
                    cur["consumo_tarjeta"] = True
                    if dolar:
                        cur["consumo_en_dolares"] = True
            if balance_only:                     # amount printed on the next line: keep the row open
                cur["pending"] = True
            if prev_desc:
                cur["desc_prev"] = True
            row_at[li] = cur
            raw.append(cur)
        elif cur is not None and not noise and amounts and cur.get("pending"):
            filled = _assign(amounts, cols, dec)
            for k, v in cur["cells"].items():
                filled.setdefault(k, v)          # keep a balance already printed on the row itself
            cur["cells"] = filled
            cur.pop("pending")
            cur["desc"] += " " + " ".join(w["text"] for w in ws if w not in amounts)
        elif not noise and not amounts and len(kinds) < 2 and not (
                head_block and (lado == "arriba" or li + 1 not in mov)):
            owner = _desc_owner(li, mov, mov_idx, page_of, lines, lim, lado)
            if owner is None:                    # sin renglones de movimiento reconocibles: regla de siempre
                if cur is None and _desc_belongs_to_next_row(lines, li, year, mdy):
                    pending_run = [text]
                elif cur is not None:
                    cur["desc"] += " " + text
            elif owner > li:                     # el movimiento esta abajo: la descripcion se imprime arriba
                pending_run.append(text)
            elif owner < li:                     # el movimiento esta arriba: continua su descripcion
                r = row_at.get(owner)
                if r is not None:
                    r["desc"] = (r["desc"] + " " + text).strip()
            else:
                cur["desc"] += " " + text
        elif noise and cur is not None and not cur.get("pending"):
            cur = None

    _fix_years(raw, years)
    for r in raw:
        if not r["cells"]:
            r["cells"] = {"unreadable": ""}          # dated row with no readable amount: keep it visible
    sections.append({"opening": opening, "closing": closing, "raw": raw[sec_start:], "ccy": sec_ccy,
                     "title": sec_titulo})
    # un extracto impreso al reves termina con el 'saldo anterior': esa linea abre una seccion vacia cuyo saldo
    # es el inicial del bloque de arriba, no una cuenta nueva
    if len(sections) > 1 and not sections[-1]["raw"] and sections[-1]["opening"] is not None:
        if sections[-2]["opening"] is None:
            sections[-2]["opening"] = sections[-1]["opening"]
        sections.pop()
    nota_bloque_saldo = _saldo_por_bloque(lines, sections)
    txns, summaries = [], []
    for n, sec in enumerate(sections):
        pre = f"[sección {n + 1}] " if len(sections) > 1 else ""
        n_antes = len(warnings)
        part, warns, desc = _reconcile(sec["raw"], sec["opening"], dec)
        warnings += [pre + w for w in warns]
        # Los consumos de la tarjeta no tienen saldo por fila: lo que se prueba es que sumen el total impreso.
        consumos = [t for t in part if "consumo_tarjeta" in t.flags and "consumo_en_dolares" not in t.flags]
        if tarjeta_total is not None and consumos:
            suma = sum((abs(t.amount) for t in consumos), Decimal(0))
            if suma == tarjeta_total:
                for t in consumos:
                    t.flags = [f for f in t.flags if f != "sin_prueba"] + ["cubierto_por_total_seccion"]
                warnings.append(f"los {len(consumos)} consumos de la tarjeta suman {_money(tarjeta_total, dec)}, "
                                f"el total que imprime el resumen: se prueban por el total de la tabla")
            else:
                # No cierran contra el total impreso: no se entrega un archivo con consumos que no cuadran con el
                # resumen. Se dicen los dos numeros y la diferencia, y las filas no salen.
                warnings.append(f"los {len(consumos)} consumos de la tarjeta suman {_money(suma, dec)} y el resumen "
                                f"imprime un total de {_money(tarjeta_total, dec)}: la diferencia es "
                                f"{_money(suma - tarjeta_total, dec)}. No se incluyen hasta que cuadren")
                part = [t for t in part if "consumo_tarjeta" not in t.flags]
        for t in part:
            t.section, t.currency = n, sec["ccy"]
            t.section_name = sec.get("title") or f"seccion {n + 1}"
        # en un extracto descendente la primera fila impresa es la mas nueva: el saldo inicial esta al final
        first = part[-1] if (desc and part) else (part[0] if part else None)
        last = part[0] if (desc and part) else (part[-1] if part else None)
        o, c = sec["opening"], sec["closing"]
        derived_opening = False
        if o is not None and first is not None and first.balance is not None and o + first.amount != first.balance:
            # El documento imprime mas de un 'saldo inicial' y el que se leyo no cierra con la primera fila
            # (Autofin: 'Saldo al Inicio' del DETALLE DE INVERSIONES, una cuenta de inversion vacia, pisa al
            # 'Saldo Inicial' de la cuenta). Si entre los que imprime hay uno que si cierra, se usa ese: es un
            # numero del documento, no uno derivado, y es el que hace consistente el detalle. Hay que volver a
            # conciliar, porque el saldo inicial es contra lo que se prueba la primera fila.
            otros = [v for v in aperturas_impresas if v != o and v + first.amount == first.balance]
            if len(set(otros)) == 1:
                part2, warns2, desc2 = _reconcile(sec["raw"], otros[0], dec)
                if part2:
                    warnings = warnings[:n_antes] + [pre + w for w in warns2]
                    part, desc = part2, desc2
                    for t in part:
                        t.section, t.currency = n, sec["ccy"]
                        t.section_name = sec.get("title") or f"seccion {n + 1}"
                    first = part[-1] if desc else part[0]
                    last = part[0] if desc else part[-1]
                    nota_apertura = (f"el extracto imprime más de un saldo inicial: se usa "
                                     f"{_money(otros[0], dec)}, que es el que cierra con la primera fila"
                                     + (f" (sección {n + 1})" if len(sections) > 1 else ""))
                    o = otros[0]
        if o is None and first is not None and first.balance is not None:
            o = first.balance - first.amount
            derived_opening = True
        if c is None and last is not None and last.balance is not None:
            c = last.balance
        if c is not None and last is not None and last.balance is not None and c != last.balance:
            propio = [q for q in pares_impresos if q[0] == o and q[1] == last.balance]
            if propio:                                   # el cierre de esta cuenta, no el de la de al lado
                c = propio[0][1]
                warnings.append("el resumen imprime más de una cuenta: el detalle se controla contra el saldo "
                                "inicial y el cierre de la suya")
            elif c in aperturas_impresas and len(pares_impresos) <= 1:
                # El cierre que se leyo es, ademas, un saldo inicial que el documento imprime en otra tabla
                # (Autofin: el 0,00 del DETALLE DE INVERSIONES, que esta vacia). No es el cierre de esta cuenta:
                # manda el del detalle y el otro se nombra en la nota.
                nota_cierre = (f"el cierre que imprime el resumen es {_money(c, dec)}, que es el saldo inicial de "
                               f"otra tabla del extracto; el detalle cierra en {_money(last.balance, dec)} y se usa "
                               f"ese, que es el que cierra contra sus filas"
                               + (f" (sección {n + 1})" if len(sections) > 1 else ""))
                c = last.balance
            elif c == o:
                # El unico cierre que se leyo es el mismo saldo con el que abre la cuenta, y las filas no suman
                # cero: ese numero no es el cierre de esta cuenta (Autofin imprime el 'Saldo al Final' de su
                # DETALLE DE INVERSIONES, una cuenta de inversion vacia, y el de la cuenta esta en otra tabla).
                # Se decide despues de probar las filas: si todas cierran contra su saldo, el cierre del detalle
                # manda y el otro se nombra en la nota; si alguna no cierra, sigue siendo una advertencia, porque
                # entonces el que puede estar mal leido es el detalle.
                cierre_para_nota = (c, last.balance, n)
                c = last.balance
            else:
                # El resumen imprime un cierre que no es el del detalle (Actinver: su 'saldo final' es la cartera
                # de fondos mas la cuenta eje) y el del detalle no aparece impreso en ningun lado. No se emparejan:
                # se muestra el cierre del detalle, que es el ultimo saldo impreso de sus filas, y la advertencia
                # dice cual imprime el resumen.
                warnings.append(f"el resumen imprime un saldo final de {c} que no es el del detalle: el detalle "
                                f"cierra en {last.balance} y el extracto se queda con el del detalle"
                                + (f" (sección {n + 1})" if len(sections) > 1 else ""))
                c = last.balance
        summaries.append({"section": n, "currency": sec["ccy"], "opening": o, "closing": c, "rows": len(part),
                          "opening_derived": derived_opening})
        txns += part
    for g in {t.group for t in txns if "sign_por_seccion" in t.flags}:
        rows = [t for t in txns if t.group == g]
        if g in totals and sum(abs(t.amount) for t in rows) == abs(totals[g]):
            for t in rows:
                t.flags.append("cubierto_por_total")
        else:
            for t in rows:
                t.flags.append("sin_prueba")
            warnings.append("sección sin total impreso que cuadre con la suma de sus filas" if g in totals else "sección sin total impreso: signos no verificables")
    # Un anexo (tabla sin saldo cuyos renglones repiten fecha e importe de otra tabla del mismo archivo) no es un
    # movimiento: se detecta antes de probar por total, para no avisar por una tabla que despues se descarta.
    por_tabla = {}
    for t in txns:
        por_tabla.setdefault(t.tgroup, []).append(t)
    anexos = set()
    for g, filas in por_tabla.items():
        if not filas or any(t.balance is not None for t in filas):
            continue
        otras = [t for t in txns if t.tgroup != g]
        if otras and all(any(o.date == t.date and o.amount == t.amount for o in otras) for t in filas):
            anexos.add(g)
    for g, total in tot_tabla.items():
        if g in anexos:
            continue                       # se descarta: probarlo o avisar por el no dice nada
        filas = [t for t in txns if t.tgroup == g]
        if len(filas) == 1 and filas[0].balance is None and row_level(filas[0].flags) == "sin_prueba":
            warnings.append("la tabla de una sola fila imprime su total, pero ese total repite el importe de la fila: "
                            "confirma el importe, no la asociación entre renglón e importe, así que no se prueba por total")
            continue
        if len(filas) < 2 or any(t.balance is not None for t in filas):
            continue                       # con saldo propio manda el saldo
        # solo se sube a las filas que hoy no tienen ninguna prueba: una fila ya probada por su saldo (o por el
        # total de su seccion con signo de encabezado) no se rebaja a este nivel por sumar tambien su tabla.
        if any(row_level(t.flags) != "sin_prueba" for t in filas):
            continue
        if sum(abs(t.amount) for t in filas) == abs(total):
            for t in filas:
                t.flags = [f for f in t.flags if f != "sin_prueba"]
                t.flags.append("cubierto_por_total_seccion")
        else:
            warnings.append(f"la tabla {g} no suma su total impreso: sus filas quedan sin prueba")
    # Un movimiento repetido con la misma fecha, importe y saldo es una pagina duplicada, no dos movimientos:
    # dos movimientos distintos no pueden dejar el mismo saldo en el mismo punto. La prueba fila por fila no lo
    # ve, porque cada bloque repetido encadena consigo mismo y cierra.
    vistos, repetidos = {}, 0
    for t in txns:
        if t.balance is None:
            continue
        clave = (t.date, t.amount, t.balance, t.description[:40])
        if clave in vistos:
            for q in (vistos[clave], t):
                if "movimiento_repetido" not in q.flags:
                    q.flags.append("movimiento_repetido")
            repetidos += 1
        else:
            vistos[clave] = t
    if repetidos:
        warnings.append(f"{cant(repetidos, 'movimiento')} {verbo(repetidos, 'aparece', 'aparecen')} dos veces "
                        f"iguales (misma fecha, importe y saldo): el archivo puede tener una página repetida")
    # Una tabla cuyos renglones ya estan en otra tabla del mismo extracto (misma fecha y mismo importe, y sin saldo
    # propio) es el detalle de esos movimientos, no movimientos nuevos: Credicoop imprime 'TRANSFERENCIAS PESOS' con
    # los originantes de transferencias que ya figuran en la tabla de movimientos, y contarlas otra vez duplicaba
    # siete importes en el archivo que se descarga.
    nota_anexo = None
    if anexos:
        quitados = [t for t in txns if t.tgroup in anexos]
        txns = [t for t in txns if t.tgroup not in anexos]
        # la nota tiene que dejar verificar a ojo: cuantos renglones, de que tabla salieron y cuanto sumaban
        suma = sum((t.amount for t in quitados), Decimal(0))
        g = sorted(anexos)[0]
        de = _titulo_legible(nombre_tabla.get(g))
        impreso = tot_tabla.get(g)
        hoja = quitados[0].page if quitados else 0
        nota_anexo = (f"{cant(len(quitados), 'movimiento')} ({_money(abs(suma), dec)}) "
                      f"{verbo(len(quitados), 'era', 'eran')} el detalle de otros que ya están en la tabla de "
                      f"movimientos (misma fecha y mismo importe): no se cuentan dos veces. "
                      + (f"Son de la tabla que encabeza «{de}»" if de else f"Son de la tabla de la hoja {hoja}")
                      + (f", que imprime un total de {_money(abs(impreso), dec)}" if impreso is not None else ""))
    _card_signs(txns, all_text, cols, warnings)
    con_filas = [s for s in summaries if s["rows"]] or summaries
    opening, closing = con_filas[0]["opening"], con_filas[-1]["closing"]
    rotas = _chain_sections(txns)
    proof = _prove_by_totals_o_parcial(txns, summaries, warnings)
    por_bloque = _prove_by_blocks(txns, cierres_seq, opening, dec, warnings)
    if por_bloque:
        proof = por_bloque
        warnings[:] = [w for w in warnings if "no hay contra qué probar" not in w
                       and "sin saldo ni signo explícito" not in w]
    if cierre_para_nota:
        impreso, del_detalle, n_sec = cierre_para_nota
        if proof.get("level") == "fila_por_fila" and not proof.get("rows_descuadran"):
            nota_cierre = (f"el cierre que imprime el resumen es {_money(impreso, dec)}, el mismo saldo con el que "
                           f"abre la cuenta; el detalle cierra en {_money(del_detalle, dec)} y se usa ese, que es "
                           f"el que cierra contra sus filas"
                           + (f" (sección {n_sec + 1})" if len(summaries) > 1 else ""))
        else:
            warnings.append(f"el resumen imprime un saldo final de {impreso} que no es el del detalle: el detalle "
                            f"cierra en {del_detalle} y el extracto se queda con el del detalle"
                            + (f" (sección {n_sec + 1})" if len(summaries) > 1 else ""))
    if rotas:
        # El saldo no encadena de una tabla a la siguiente de la misma cuenta: falta contenido en el medio (una
        # hoja que no esta, una tabla cortada). Cada fila puede cerrar contra su propio saldo y el archivo igual
        # no ser el que el banco emitio, asi que no se puede presentar como verificado.
        for n, saldo_prev, primera, esperado in rotas:
            warnings.append("el saldo de una tabla no encadena con el último de la anterior"
                            + (f" (sección {n + 1})" if n else "")
                            + f": después de {saldo_prev} y un movimiento de {primera.amount} el saldo "
                              f"impreso es {primera.balance}, no {esperado}. Falta contenido en el medio")
        if proof.get("level") in (None, "fila_por_fila", "por_total_extracto"):
            proof["level"] = "cadena_cortada"
            proof["rows_cadena_cortada"] = len(rotas)
    # Un documento que no es un extracto no se convierte en movimientos. Si ninguna fila trae saldo propio,
    # ninguna seccion imprime saldo inicial ni final, el documento no imprime un total de movimientos y ninguna
    # fila tiene su signo tomado de una columna de debito/credito, lo que hay adentro no es una cuenta: es un
    # reporte. Inventar filas ahi es peor que decir que no se reconoce, porque el usuario no tiene como notarlo.
    # Un documento que no es un extracto no se convierte en movimientos: si ninguna fila trae saldo propio,
    # ninguna seccion imprime saldo inicial ni final, no hay total impreso de ninguna tabla y el documento no se
    # nombra a si mismo como extracto (no dice 'extracto', 'estado de cuenta', 'resumen de cuenta', 'cartola' ni
    # 'movimientos'), lo que hay adentro no es una cuenta: es un reporte. Inventar filas ahi es peor que decir que
    # no se reconoce, porque el usuario no tiene como notarlo.
    # el documento tiene que nombrarse a si mismo como extracto, en cualquiera de los idiomas que se leen
    _se_nombra = re.search(r"extracto|estado\s+de\s+cuenta|resumen|cartola|movimientos|movements|"
                           r"relev[eé]|statement|extrato|kontoauszug|movimenti|conta\s+corrente|"
                           r"iban|n[.º°]?\s*de\s+cuenta|n[uú]mero\s+de\s+cuenta",
                           # en la cabecera, no en cualquier lado: el documento dice lo que es arriba, y una
                           # planilla de productos puede nombrar 'numero de cuenta' en una fila cualquiera
                           norm(first_text or all_text)) \
        or re.search(r"\bsaldos?\b|\bbalance\b", norm(all_text))   # columna de saldo en cualquier tabla
    if txns and tarjeta_total is None and not tot_tabla \
            and not any(s.get("opening") is not None and not s.get("opening_derived") for s in summaries) \
            and not _se_nombra:
        warnings.append("el documento no imprime saldos ni totales de movimientos: no se reconoce como extracto")
        txns = []
        proof = {"level": "sin_prueba", "estado": "formato_no_reconocido"}
    if proof["level"] == "sin_prueba" and txns and all(t.balance is None for t in txns):
        # sin saldo en ninguna fila no hay contra que probar ningun importe: se lee, no se prueba. Decirlo con
        # todas las letras es la diferencia entre "no pude" y "el extracto no lo trae".
        warnings.append("el extracto no imprime saldo por fila: no hay contra qué probar los importes")
    if not txns:
        # Tres cosas distintas que no se pueden decir igual: un extracto que se leyó y no tenía movimientos, uno
        # cuya tabla existe pero no se pudo leer, y un documento cuyo formato no se reconoce. Decir "no hubo
        # movimientos" cuando la tabla no se pudo leer es una afirmación falsa sobre el archivo del usuario.
        posibles = _renglones_de_datos(lines)   # filas de la tabla que no se pudieron convertir en movimientos
        if proof.get("estado") == "formato_no_reconocido":
            proof["sin_tabla"] = True        # ya se decidio que el documento no es un extracto: eso manda
        elif posibles:
            proof["estado"] = "tabla_no_leida"
            warnings.append(f"no se pudo leer la tabla del extracto: hay {posibles} renglón(es) con fecha y ninguno "
                            f"se pudo convertir en un movimiento")
        elif head_mov:
            proof["estado"] = "sin_movimientos"
            proof["sin_movimientos"] = True
            warnings.append("el extracto trae la tabla de movimientos vacía: no hubo movimientos en el período")
        else:
            proof["estado"] = "formato_no_reconocido"
            proof["sin_tabla"] = True
            warnings.append("no se reconoció el formato del extracto: no se encontró una lista de movimientos")
    if resumen_tarjeta:
        warnings.append(f"{resumen_tarjeta} renglón(es) del resumen de tarjeta (totales de consumo, cuotas con la "
                        f"tasa, pago mínimo o saldos del resumen) no son movimientos: no se cuentan")
    if any(x.get("opening_derived") for x in summaries):
        proof["opening_derived"] = True      # el extracto no imprime el saldo inicial: se calcula del primer renglon
    # el periodo impreso solo se usa cuando no hay filas: con filas mandan las fechas leidas, y una linea
    # 'PERIODO ...' suelta puede referirse a otra cosa (Credicoop imprime un sub-periodo que no es el del extracto)
    notas = [n for n in (nota_banco, nota_anexo, nota_cierre, nota_apertura, nota_bloque_saldo) if n]
    st = Statement(bank, dec, opening, closing, txns, warnings, proof=proof, notes=notas,
                   periodo_impreso=None if txns else _periodo_impreso(lines, year))
    st.sections = summaries
    if prof:
        st.profile, st.profile_validated = prof["slug"], bool(prof.get("validated"))
        for t in txns:
            t.flags.append("perfil_no_validado" if not prof.get("validated") else "perfil_validado")
    return st


WEAK_FLAGS = ("balance_mismatch", "sin_prueba_monto_ilegible", "amount_from_balance", "sin_prueba_saldo_inicial")


def _titulo_legible(titulo):
    """El titulo de una tabla tal como se puede leer en una nota.

    Hay extractos que imprimen letra por letra ('D E T A L L E   D E ...'): pegado no dice nada y con espacios
    ocupa media nota, asi que en ese caso se prefiere nombrar la tabla por la hoja donde esta."""
    if not titulo:
        return None
    palabras = titulo.split()
    if not palabras:
        return None
    sueltas = sum(1 for w in palabras if len(w) == 1)
    return None if sueltas > 0.4 * len(palabras) else titulo


def _money(v, dec=","):
    """1234.5 -> '1.234,50' con el separador del documento, para que la nota se pueda comparar con el PDF."""
    miles, coma = (".", ",") if dec != "." else (",", ".")
    entero, _, frac = f"{abs(v):.2f}".partition(".")
    return f"{int(entero):,}".replace(",", miles) + coma + frac


def _chain_sections(txns):
    """Mira si el saldo encadena de una tabla a la siguiente de la misma cuenta.

    Un extracto puede venir en varias tablas (una por hoja, o una por bloque). Dentro de una tabla cada fila cierra
    contra su saldo, y eso no alcanza: si se pierde una hoja del medio, cada bloque sigue cerrando consigo mismo y
    el archivo queda 'verificado' con menos movimientos de los que el banco imprimio. La prueba que falta es la
    union: el primer saldo impreso de una tabla tiene que ser el ultimo saldo de la tabla anterior mas los importes
    que van en el medio. Cuando no da, falta algo en el medio.

    Se compara por cuenta (`section`), nunca entre cuentas: un archivo con dos cuentas legitimas tiene dos
    cadenas. La primera tabla de cada cuenta no se compara con nada, porque no hay contra que. Si en el medio hay
    una fila cuyo importe no se pudo probar, la cadena no se puede calcular y no se acusa: una regla que acusa sin
    evidencia marcaria en falso los extractos legitimos.

    Devuelve [(seccion, saldo_anterior, primera_fila, saldo_esperado)] por cada corte.
    """
    rotas = []
    for n in sorted({t.section for t in txns}):
        tablas = []
        for t in txns:
            if t.section != n:
                continue
            if not tablas or tablas[-1][0] != t.tgroup:
                tablas.append((t.tgroup, []))
            tablas[-1][1].append(t)
        anterior, acum, dudoso = None, Decimal(0), False
        for i, (_g, filas) in enumerate(tablas):
            chequeado = False
            for t in filas:
                if t.balance is None:
                    acum += t.amount
                    if row_level(t.flags) not in ("verificada", "signo_del_saldo", "por_total_seccion"):
                        dudoso = True
                    continue
                if i > 0 and not chequeado and anterior is not None and not dudoso:
                    chequeado = True
                    esperado = anterior + acum + t.amount      # el saldo de la fila es el de despues del movimiento
                    if esperado != t.balance:
                        rotas.append((n, anterior, t, esperado))
                anterior, acum, dudoso = t.balance, Decimal(0), False
    return rotas


def _renglones_de_datos(lines):
    """Renglones que parecen filas de una tabla de movimientos aunque no se hayan podido leer: empiezan con una
    fecha (o con los dos numeros sueltos de la fecha) y traen un importe. No cuentan los rellenos ('Sin cargos |
    No aplica | 0.00') ni los renglones de un resumen por meses, que no son movimientos."""
    n = 0
    for _, ws in lines:
        if len(ws) < 3:
            continue
        texto = " ".join(w["text"] for w in ws)
        # 'Sin cargos | No aplica | 0.00' puede venir con la fecha adelante: el relleno se busca en toda la linea
        if re.search(r"sin\s+(?:cargos|movimientos|operaciones)|no\s+aplica", norm(texto)) \
                or TOTAL_RE.match(norm(texto)):
            continue
        primero = ws[0]["text"].strip()
        fecha = bool(re.match(r"^\d{1,2}[/\-.]\d{1,2}(?:[/\-.]\d{2,4})?$", primero))
        if not fecha and re.fullmatch(r"\d{1,2}", primero) and re.fullmatch(r"\d{1,2}", ws[1]["text"].strip()):
            fecha = True
        if fecha:
            n += 1
    return n


def _prove_by_blocks(txns, cierres_seq, opening, dec, warnings):
    """Prueba por bloque: saldo impreso al cierre del bloque anterior + la suma de los movimientos del bloque =
    saldo impreso al cierre de ese bloque.

    El bloque es lo que el banco cierra de una vez: normalmente una jornada, pero puede cubrir varios dias (Itau
    Brasil cierra el 31/08 los movimientos del 22/08 en adelante). Es un nivel propio y mas debil que fila por
    fila: prueba el bloque, no cada renglon, asi que no detecta dos montos intercambiados dentro del bloque ni
    atribuye el saldo a una fila. Un bloque con un movimiento cuyo importe no se leyo no se puede probar: no se
    suma lo que se pudo leer y se da el bloque por bueno.
    """
    if not cierres_seq or not txns or any(t.balance is not None for t in txns):
        return None                      # sin cierres impresos, o el extracto imprime saldo por fila: manda esa
    bloques = []
    asignados = 0
    for fecha, valor in cierres_seq:
        filas = [t for t in txns[asignados:] if t.date <= fecha]
        asignados += len(filas)
        bloques.append((fecha, valor, filas))
    sueltos = txns[asignados:]           # movimientos despues del ultimo cierre impreso
    if not bloques:
        return None
    prev = opening
    probados, fallados = [], []
    for fecha, cierre, filas in bloques:
        if not filas:
            prev = cierre if prev is None else prev
            continue
        ilegible = [t for t in filas if t.amount is None or any(
            f.startswith(("amount_from_balance", "repaired_by_model", "sin_importe", "importe_ilegible"))
            for f in t.flags)]
        suma = sum((t.amount for t in filas), Decimal(0))
        if ilegible:
            for t in filas:
                if "dia_con_importe_ilegible" not in t.flags:
                    t.flags.append("dia_con_importe_ilegible")
            fallados.append((fecha, suma, cierre, f"{cant(len(ilegible), 'movimiento')} del bloque sin importe legible"))
            prev = cierre
            continue
        if prev is None:
            fallados.append((fecha, suma, cierre, "no hay saldo de apertura impreso para encadenar"))
            prev = cierre
            continue
        if prev + suma != cierre:
            for t in filas:
                if "dia_no_cuadra" not in t.flags:
                    t.flags.append("dia_no_cuadra")
            fallados.append((fecha, suma, cierre, None))
            prev = cierre
            continue
        for t in filas:
            t.flags = [f for f in t.flags if f != "sin_prueba"]
            t.flags.append("probado_por_bloque")
        probados.append(fecha)
        prev = cierre
    for t in sueltos:                    # movimientos que quedan despues del ultimo cierre: no hay contra que probar
        if "sin_cierre_posterior" not in t.flags:
            t.flags.append("sin_cierre_posterior")
        fallados.append((t.date, None, None, "quedan movimientos después del último saldo impreso"))
    if not probados and not fallados:
        return None
    if fallados:
        detalle = []
        for fecha, suma, cierre, motivo in fallados[:6]:
            if motivo:
                detalle.append(f"{fecha.strftime('%d/%m/%Y')} ({motivo})")
            else:
                implicado = (cierre - (suma or Decimal(0)))
                detalle.append(f"{fecha.strftime('%d/%m/%Y')}: lo leído suma {_money(suma, dec)} y el saldo impreso "
                               f"al cierre implica {_money(implicado, dec)}")
        warnings.append(f"{len(fallados)} de {cant(len(bloques), 'bloque')} "
                        f"{verbo(len(bloques), 'no se puede', 'no se pueden')} probar contra su saldo impreso: "
                        + "; ".join(detalle))
        return None
    warnings.append(f"el extracto imprime el saldo una vez por bloque, no por fila: "
                    f"{cant(len(probados), 'bloque')} {verbo(len(probados), 'se prueba', 'se prueban')} contra el "
                    f"saldo impreso al cierre de cada uno ({cant(len(txns), 'movimiento')}), no fila por fila")
    return {"level": "por_bloque", "opening": opening, "sum": None, "closing": prev, "difference": None,
            "rows_sin_prueba": 0, "bloques_probados": len(probados), "bloques": len(bloques)}


def _marcar_parcial(d, txns):
    """Nivel propio para el extracto que prueba casi todas sus filas y deja una o dos afuera.

    Antes, un extracto con 400 de 401 filas cerradas decia 'sin prueba', que se lee como que no se probo nada y es
    falso. El nivel 'parcial' dice lo que paso: hay filas probadas contra el saldo impreso y hay filas que no, y el
    numero va siempre con el nivel. Sigue sin ser 'verificado': el verde es la promesa de que cada fila cerro.
    Cuando la unica que queda afuera es la mas vieja, el motivo se anota: el documento no imprime el saldo
    anterior a esa fila, asi que no hay contra que probarla."""
    probadas = [t for t in txns if row_level(t.flags) == "verificada"]
    if not probadas:
        return d                                  # nada probado: 'sin prueba' es la verdad
    d["level"] = "parcial"
    d["rows_parcial"] = len(probadas)
    afuera = [t for t in txns if row_level(t.flags) != "verificada"]
    if afuera and all("sin_prueba_saldo_inicial" in t.flags for t in afuera):
        d["motivo_parcial"] = "sin_saldo_anterior"
    return d


def _prove_by_totals(txns, summaries, warnings):
    """Prueba a nivel extracto: inicial impreso + suma de los montos = final impreso.

    Es mas debil que la prueba fila por fila: demuestra el conjunto (cualquier monto mal leido cambia la suma),
    pero no detecta dos montos intercambiados entre filas ni atribuye el saldo a cada renglon. Por eso el
    extracto NO queda 'verificado' y las filas afectadas se marcan cubierto_por_total_extracto.
    """
    d = {"level": "sin_prueba", "opening": None, "sum": None, "closing": None, "difference": None, "rows_sin_prueba": 0}
    niveles = [(t, row_level(t.flags)) for t in txns]
    por_seccion = [t for t, n in niveles if n == "por_total_seccion"]
    unproven = [t for t, n in niveles if n == "sin_prueba"]
    signo = [t for t, n in niveles if n == "signo_del_saldo"]
    otras = [t for t, n in niveles if n == "otra"]
    # una fila que no se pudo probar (sin saldo previo impreso, importe ilegible) deja el extracto sin nivel,
    # aunque las demas se hayan probado: el nivel es del extracto, no de la mayoria de sus filas
    sin_probar = [t for t in txns if any(f.startswith(("sin_prueba", "amount_from_balance", "repaired_by_model"))
                                         for f in t.flags)]
    if txns and not unproven:
        if otras:
            # Cualquier fila que no cierre contra el saldo impreso, o que tenga una marca que no prueba nada, deja
            # el extracto sin nivel: el nivel es del extracto, no de la mayoria de sus filas. Antes se miraba solo
            # la marca 'sin_prueba', asi que un extracto con 48 de 51 filas descuadradas salia 'fila_por_fila'.
            d["rows_descuadran"] = len(otras)
            return d
        if por_seccion and not otras and not sin_probar:
            # probado por el total impreso de su tabla: demuestra que las filas suman lo que el banco imprime, no
            # que cada fila sea la que el banco imprimio. Es un nivel propio y nunca se presenta como verificado.
            d["level"] = "por_total_seccion"
            d["rows_por_total_seccion"] = len(por_seccion)
            warnings.append(f"{len(por_seccion)} de {cant(len(txns), 'movimiento')} "
                            f"{verbo(len(txns), 'se prueba', 'se prueban')} por el total impreso de su tabla, no por "
                            f"un saldo propio: el extracto no queda verificado fila por fila")
            return d
        if signo and not sin_probar:
            # El importe de esas filas se probo contra el saldo impreso (|saldo - saldo anterior| = importe), pero
            # el signo no esta impreso: sale de la direccion en que se movio el saldo. Es un nivel aparte y no se
            # presenta como verificado: la prueba es de magnitud, no del renglon tal como lo imprime el banco.
            d["level"] = "signo_del_saldo"
            d["rows_signo_del_saldo"] = len(signo)
            warnings.append(f"{len(signo)} de {cant(len(txns), 'movimiento')} "
                            f"{verbo(len(txns), 'se imprime', 'se imprimen')} sin signo: el importe se probó contra "
                            f"el saldo impreso y el signo sale de la dirección en que se movió el saldo")
            return d
        if signo:
            # hay filas con el signo tomado del saldo y ademas alguna que no se pudo probar: el extracto entero
            # queda sin nivel, y cada fila dice en que quedo
            d["rows_signo_del_saldo"] = len(signo)
            return d
        d["level"] = "fila_por_fila"
        return d
    if not txns or not unproven:
        return d
    d["rows_sin_prueba"] = len(unproven)
    secs = [x for x in summaries if x["rows"]]
    if len(secs) != 1:            # varias cuentas/monedas: el total del extracto no prueba ninguna seccion sola
        return d
    opening, closing = secs[0]["opening"], secs[0]["closing"]
    if opening is None or closing is None or warnings:
        return d
    if any(f.startswith(WEAK_FLAGS) for t in txns for f in t.flags):
        return d
    total = sum((t.amount for t in txns), Decimal(0))
    d.update(opening=opening, sum=total, closing=closing, difference=opening + total - closing)
    if opening + total != closing:
        return d
    for t in unproven:
        t.flags = ["cubierto_por_total_extracto" if f == "sin_prueba" else f for f in t.flags]
    d["level"] = "por_total_extracto"
    warnings.append(f"{cant(len(unproven), 'movimiento')} sin saldo propio: el extracto cuadra por total "
                    f"(saldo inicial impreso {opening} + suma {total} = saldo final impreso {closing}); "
                    f"prueba global del conjunto, no fila por fila")
    return d


def _prove_by_totals_o_parcial(txns, summaries, warnings):
    """`_prove_by_totals`, y si no alcanzo ningun nivel pero hay filas probadas, el extracto queda en 'parcial'."""
    d = _prove_by_totals(txns, summaries, warnings)
    if d.get("level") == "sin_prueba":
        _marcar_parcial(d, txns)
    return d


CARD_RE = re.compile(r"tarjeta\s+de\s+cr[eé]dito|resumen\s+de\s+tarjeta|credit\s+card|card\s+statement|"
                      r"mastercard|american\s+express|\bamex\b|\bvisa\b|previous\s+balance", re.I)


TARJETA_RE = re.compile(r"resumen\s+de\s+tarjeta|tarjeta\s+de\s+cr[eé]dito|\bvisa\b|mastercard|american\s+express|"
                        r"\bamex\b|pago\s+m[ií]nimo|consumos\s+del\s+mes|\bTNA\b|\bTEA\b", re.I)
CUENTA_RE = re.compile(r"cuenta\s+corriente|caja\s+de\s+ahorro|cuenta\s+de\s+ahorro|cuenta\s+sueldo|"
                       r"saldo\s+en\s+cuenta|extracto\s+de\s+cuenta", re.I)


SECCION_RE = re.compile(r"^(movimientos\s+en\s+(pesos|d[oó]lares|dolares)|tarjetas?\b)")


def _tipo_documento(texto):
    """'tarjeta' o 'cuenta'. El resumen de tarjeta y el de cuenta no se leen igual: el de tarjeta trae totales de
    consumo y renglones de cuotas con la tasa, que no son movimientos."""
    n = norm(texto)
    t = len(TARJETA_RE.findall(n))
    c = len(CUENTA_RE.findall(n))
    if t >= 2 and t > c:
        return "tarjeta"
    if c and c > t:
        return "cuenta"
    return None


def _renglon_de_resumen_tarjeta(texto):
    """Renglones de un resumen de tarjeta que no son movimientos: totales de consumo, cuotas con la tasa, pago
    mínimo y los saldos del resumen."""
    n = norm(texto)
    if re.search(r"\btna\b|\btea\b", n) and re.search(r"cuota|consumo|financ", n):
        return True
    # el renglon puede empezar con la fecha, asi que estas frases se buscan en cualquier posicion; 'saldo
    # anterior' no se toca: es el saldo inicial del resumen y lo lee la regla de apertura
    if re.search(r"consumos?\s+del\s+mes|total\s+consumos?|pago\s+m[ií]nimo", n):
        return True
    return False


def _card_signs(txns, all_text, cols, warnings):
    """A credit card statement prints charges as money owed. When most amounts are printed without a sign the
    statement uses the 'charges positive' convention, so every amount is flipped and the rows say so."""
    if "balance" in cols or not txns or not CARD_RE.search(norm(all_text)):
        return
    pos = sum(1 for t in txns if t.amount > 0)
    neg = sum(1 for t in txns if t.amount < 0)
    if pos <= neg:
        return                                            # charges already come out negative: nothing to flip
    for t in txns:
        t.amount = -t.amount
        t.flags.append("signo_convencion_tarjeta")
    warnings.append("tarjeta de crédito: los importes venían con los consumos en positivo, se invirtió el signo "
                    "(sin saldo corriente, sin verificar)")


def _fix_years(raw, years):
    """Dates printed without a year take the document year. If months run backwards by 6+ (Dec -> Jan) the year
    steps forward from there. With a single year in the document it is taken as the END year (statement issue year),
    so rows before the rollover get year-1. Descending statements are left untouched."""
    groups = {}
    for r in raw:
        if r.get("noyear"):
            groups.setdefault(r.get("grp", 0), []).append(r)
    for rows in groups.values():
        _fix_years_rows(rows, years)


def _fix_years_rows(rows, years):
    if len(rows) < 2:
        return
    ms = [r["date"].month for r in rows]
    drops = [i for i in range(1, len(ms)) if ms[i - 1] - ms[i] >= 6]
    climbs = [i for i in range(1, len(ms)) if ms[i] - ms[i - 1] >= 6]
    if len(drops) + len(climbs) != 1:
        return                                                        # no rollover, or messy order: leave as printed
    ys = sorted(int(y) for y in years)
    base_end = max(ys) if ys else rows[0]["date"].year
    start_year = base_end - 1 if len(set(ys)) <= 1 else min(ys)
    cut = (drops or climbs)[0]
    from datetime import date as _d
    for i, r in enumerate(rows):
        if drops:                                                     # ascending: Dec ... Jan
            y = start_year if i < cut else start_year + 1
        else:                                                         # descending: Jan ... Dec, newest first
            y = start_year + 1 if i < cut else start_year
        try:
            r["date"] = _d(y, r["date"].month, r["date"].day)
        except ValueError:
            pass


WHOLE_RE = re.compile(r"^-?\d{1,7}$|^-?\d{1,7}[.,]\d$")     # importes sin decimales o con uno solo


def _col_boxes(cols):
    """Caja de cada columna para ubicar un numero: va desde la izquierda de su encabezado hasta la izquierda de la
    columna siguiente. Los importes se imprimen alineados a la derecha, asi que su borde derecho se pasa del borde
    derecho del encabezado ('IMPORTE' termina en 431 y el valor en 441); con la caja del encabezado sola, un
    importe corto como '9,5' o '63' quedaba afuera y la fila terminaba con el monto deducido del saldo."""
    out = {}
    for k, h in cols.items():
        sig = min([o[0] for o in cols.values() if o[0] > h[1]], default=None)
        der = h[1] + 12 if sig is None else min(sig - 2, h[1] + 12)   # el valor se pasa un poco del encabezado
        out[k] = (h[0] - 2, der)
    return out


def _join_split_cents(rest, cols, dec=","):
    """Une '4,250,000' + '00' cuando las dos palabras caen en la misma columna de importe.

    La union es posicional y con forma completa del campo: la primera palabra tiene que ser un entero (con o sin
    separador de miles) y la segunda exactamente dos digitos, las dos dentro de la MISMA columna. Unir por "el
    ultimo espacio" del renglon romperia una descripcion que termina en numero, que es justo lo que no puede pasar.
    """
    if not cols:
        return rest
    claves = [k for k in ("debit", "credit", "balance", "amount", "balance_op") if k in cols]
    if not claves:
        return rest
    # La caja de un importe va de su encabezado a la izquierda del encabezado siguiente: el valor se imprime
    # alineado a la derecha y se pasa del encabezado ('Débito' 350-370 con el valor terminando en 407). El ultimo
    # importe de la tabla no tiene vecino y su caja se extiende sola.
    inicios = sorted(o[0] for o in cols.values())
    def caja(h):
        sig = next((x for x in inicios if x > h[0]), None)
        return (h[0] - 2, (sig - 1) if sig is not None else h[1] + 60)
    cols_ok = [caja(cols[k]) for k in claves]
    dentro = lambda w, h: h[0] <= (w["x0"] + w["x1"]) / 2 <= h[1]
    res, i = [], 0
    while i < len(rest):
        w = rest[i]
        if i + 1 < len(rest):
            n = rest[i + 1]
            entero = re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+|\d+", w["text"])
            if entero and re.fullmatch(r"\d{2}", n["text"]) and n["x0"] - w["x1"] <= 8.0:
                caja = next((h for h in cols_ok if dentro(w, h)), None)
                if caja is not None and dentro(n, caja):
                    # el campo se rearma con la convencion del documento: los miles del propio campo no son la
                    # marca decimal ('7,916,358' + '95' es 7916358.95, no 7916358,95 ni 791633728)
                    entero = re.sub(r"[.,]", "", w["text"])
                    # se une sobre la MISMA palabra: la descripcion del renglon descarta los importes por identidad,
                    # y un diccionario nuevo dejaba los numeros pegados a la descripcion ('SISPAG FORNECEDORES
                    # 8219 1.599.608 00')
                    w["text"] = entero + dec + n["text"]
                    w["x1"] = n["x1"]
                    n["_joined"] = True          # los centavos ya estan en la palabra de arriba: no son descripcion
                    res.append(w)
                    i += 2
                    continue
        res.append(w)
        i += 1
    return res


def _row_amounts(rest, cols, dec=","):
    """Tokens de importe de un renglon, con los que el PDF parte en dos palabras unidos por columna.

    Banco Popular (Colombia) imprime '4,250,000 00': los miles en una palabra y los centavos en otra. Unir por
    "el ultimo espacio" romperia cualquier descripcion que termina en numero, asi que la union es posicional: las
    dos palabras tienen que caer en la MISMA columna de importe, la primera tiene que ser un entero con separador
    de miles (o un entero suelto dentro de esa columna) y la segunda exactamente dos digitos. El numero que sale
    es el que el banco imprimio; si no fuera asi, la prueba contra el saldo lo marca.

    Un importe impreso sin decimales ('219', '-200000') tampoco se reconoce por si solo, pero si cae dentro de la
    columna de importe o de saldo lo es: la prueba contra el saldo impreso decide despues si el numero leido es el
    correcto, y si no cuadra la fila queda marcada.
    """
    rest = _join_split_cents(rest, cols, dec)
    out = [w for w in rest if looks_like_amount(w["text"])]
    vistos = {id(w) for w in out}
    cajas = _col_boxes(cols or {})
    cols_ok = [cajas[k] for k in ("debit", "credit", "balance", "amount") if k in cajas]
    if cols_ok:
        for w in rest:
            if id(w) in vistos or not WHOLE_RE.match(w["text"]):
                continue
            xc = (w["x0"] + w["x1"]) / 2
            if any(h[0] <= xc <= h[1] for h in cols_ok):
                out.append(w)
                vistos.add(id(w))
        out.sort(key=lambda w: w["x0"])
    return out


def _assign(am, cols, dec):
    """Map amount tokens to columns by header x-position; fallback by order."""
    cells = {}
    usado = {}
    usable = {k: v for k, v in cols.items() if k in ("debit", "credit", "balance", "balance_op", "amount")}
    if usable:
        for w in am:
            xc = (w["x0"] + w["x1"]) / 2
            hit = [k for k, h in usable.items() if w["x0"] < h[1] + 2 and w["x1"] > h[0] + 1]
            if len(hit) == 1:                       # overlaps exactly one header: unambiguous
                k = hit[0]
            else:
                free = [h for h in hit if h not in cells]      # una columna que esta fila todavia no uso
                pool = free or hit or [k for k in usable if k not in cells]
                if not pool:
                    continue            # un importe en una columna que no es ninguna de las conocidas (garantia,
                                        # disponible/total): no se le asigna a una columna ya leida, porque la pisa
                left = [k for k in pool if usable[k][0] - 2 <= xc]
                k = max(left, key=lambda k: usable[k][0]) if left else min(pool, key=lambda k: usable[k][0])
            cells[k] = w["text"]
            usado[k] = w
        cells.pop("balance_op", None)
        # El saldo es el ultimo numero del renglon. Si el encabezado tiene columnas que no nombra (saldo en
        # garantia, disponible, total) el saldo asignado puede ser el de una de ellas: manda el de mas a la derecha.
        if "balance" in cells and "balance" in usado and am[-1]["x1"] > usado["balance"]["x1"] + 2:
            cells["balance"] = am[-1]["text"]
        # Si el encabezado no cayo sobre los valores (columnas impresas corridas), la fila queda sin saldo o sin
        # importe aunque los dos numeros esten: se completan por posicion, el de mas a la derecha es el saldo.
        if len(am) >= 2:
            # Un importe que ya cayo en la columna de abonos o de cargos no es el saldo: hay extractos que imprimen
            # el saldo solo en el segundo renglon del movimiento (Monex casa de bolsa) y ahi el ultimo numero del
            # primer renglon es el cargo 0.00. Inventarle un saldo ahi es peor que dejarlo vacio: sin saldo propio
            # la fila se prueba contra el saldo del renglon siguiente.
            ya_es_importe = any(usado.get(k) is am[-1] for k in ("debit", "credit"))
            if (cells.get("balance") is None or cells.get("balance") == cells.get("amount")) and not ya_es_importe:
                cells["balance"] = am[-1]["text"]    # el numero de mas a la derecha es el saldo
            if (cells.get("amount") is None or cells.get("amount") == cells.get("balance")) \
                    and not ({"debit", "credit"} & set(cells)):
                cells["amount"] = am[-2]["text"]     # solo si el layout no separa debito y credito
        return cells
    if len(am) >= 2:
        cells["balance"] = am[-1]["text"]
        cells["amount"] = am[-2]["text"]
    else:
        cells["amount"] = am[0]["text"]
    return cells


def _norm_words(ws):
    """Normalizacion de un renglon: glifos sin mapear afuera, duplicados colapsados, fecha pegada partida,
    moneda y partes de importe unidas. La usan el recorrido y la busqueda de renglones de movimiento, asi los dos
    ven exactamente el mismo texto."""
    return _merge_spaced_letters(_merge_number_parts(_merge_bare_separator(_merge_currency(
        _split_glued_date(_collapse_doubled(_strip_pua(ws)))))))


def _own_desc(ws, year, mdy):
    """True si el renglon del movimiento trae descripcion propia y no solo fecha, importes y una referencia."""
    d, used = _first_date(ws, year, mdy)
    rest = ws[used:] if d is not None else ws
    if rest and parse_date(rest[0]["text"], year, mdy) and not looks_like_amount(rest[0]["text"]):
        rest = rest[1:]                                   # columna de fecha valor
    toks = [w["text"] for w in rest
            if not looks_like_amount(w["text"]) and not CCY_ONLY_RE.match(w["text"])
            and w["text"].strip().upper() not in ("D", "DR", "CR")]
    if not toks or _looks_like_reference(toks):
        return False
    return bool(re.search(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]{3}", " ".join(toks)))


def _movement_lines(lines, year, mdy):
    """Renglones que son un movimiento: fecha y al menos un importe. La descripcion de un movimiento puede estar
    impresa arriba o abajo de su renglon de importes, asi que estos son los unicos destinos posibles de un
    renglon de texto. Devuelve {li: (top, trae_descripcion_propia)}."""
    out = {}
    for li, (_pno, ws) in enumerate(lines):
        if not ws:
            continue
        t = norm(" ".join(w["text"] for w in ws))
        if NOISE_RE.search(t) or TOTAL_RE.match(t) or END_RE.search(t):
            continue
        if SEC_IN_RE.search(t) or SEC_OUT_RE.search(t):
            continue
        if _first_date(ws, year, mdy)[0] is None:
            continue
        if not any(looks_like_amount(w["text"]) for w in ws):
            continue
        out[li] = (ws[0]["top"], _own_desc(ws, year, mdy))
    return out


def _gap_limit(lines):
    """Separacion vertical maxima entre dos renglones del mismo bloque: la mediana de las separaciones de la
    pagina, con un piso. Un pie de pagina, un recuadro de resumen o el encabezado de la tabla quedan separados
    por mucho mas que eso, y entonces no se pegan a la descripcion de ningun movimiento."""
    gaps = {}
    for i in range(1, len(lines)):
        (p0, w0), (p1, w1) = lines[i - 1], lines[i]
        if p0 != p1 or not w0 or not w1:
            continue
        g = w1[0]["top"] - w0[0]["top"]
        if g > 0:
            gaps.setdefault(p0, []).append(g)
    lim = {}
    for pno, gs in gaps.items():
        gs.sort()
        lim[pno] = max(16.0, 1.6 * gs[len(gs) // 2])
    return lim


def _same_block(lines, a, li, lim, page_of):
    """True si entre el renglon de texto y el del movimiento no hay un salto vertical grande: la descripcion se
    imprime pegada a su renglon, no separada por un blanco."""
    lo, hi = (a, li) if a < li else (li, a)
    tope = lim.get(page_of[li], 16.0)
    for j in range(lo, hi):
        if lines[j + 1][1][0]["top"] - lines[j][1][0]["top"] > tope:
            return False
    return True


def _desc_side(lines, mov, mov_idx, page_of, lim, repeated, year, mdy):
    """De que lado de su renglon de importes imprime el banco la descripcion de un movimiento.

    Cada banco usa una sola convencion en todo el extracto: la descripcion va arriba del renglon de importes
    (layout 'descripcion y despues los numeros') o debajo (el renglon de importes abre el bloque). Se decide una
    vez, contando de que lado cae cada renglon de texto que tiene un movimiento arriba y otro abajo. Decidirlo por
    renglon seria adivinar: entre dos movimientos el texto puede pertenecer a cualquiera de los dos."""
    arriba = abajo = 0
    for li, (pno, ws) in enumerate(lines):
        if not ws or li in mov:
            continue
        if any(looks_like_amount(w["text"]) for w in ws) or _first_date(ws, year, mdy)[0] is not None:
            continue
        t = norm(" ".join(w["text"] for w in ws))
        if NOISE_RE.search(t) or t.strip() in repeated or SEC_IN_RE.search(t) or SEC_OUT_RE.search(t):
            continue
        if TOTAL_RE.match(t) or END_RE.search(t):
            continue
        k = bisect.bisect_left(mov_idx, li)
        prev = mov_idx[k - 1] if k else None
        nxt = mov_idx[k] if k < len(mov_idx) else None
        if prev is None or nxt is None or page_of[prev] != pno or page_of[nxt] != pno:
            continue
        if not (_same_block(lines, prev, li, lim, page_of) and _same_block(lines, nxt, li, lim, page_of)):
            continue
        dp, dn = ws[0]["top"] - mov[prev][0], mov[nxt][0] - ws[0]["top"]
        if dp < dn - 1:                          # pegado al de arriba: el texto es de ese movimiento
            arriba += 1
        elif dn < dp - 1:                        # pegado al de abajo: el texto es del de abajo
            abajo += 1
    if not arriba and not abajo:
        # ningun renglon de texto entre dos movimientos: no hay geometria que votar. Si los movimientos traen su
        # propia descripcion en su renglon, el bloque sigue abajo y el texto es del de arriba; si traen solo una
        # referencia, su descripcion esta impresa arriba y el texto es del de abajo
        propias = sum(1 for _top, propia in mov.values() if propia)
        return "arriba" if propias * 2 >= len(mov) else "abajo"
    return "arriba" if arriba >= abajo else "abajo"


def _desc_owner(li, mov, mov_idx, page_of, lines, lim, lado):
    """A que movimiento pertenece un renglon de texto.

    Primero manda el renglon de arriba: si trae su propia descripcion, el bloque sigue abajo y el texto es su
    continuacion. Si no la trae, decide la convencion del extracto (`lado`): el mismo banco imprime la descripcion
    siempre del mismo lado de los importes. Decidirlo renglon por renglon seria adivinar, porque entre dos
    movimientos el texto puede pertenecer a cualquiera de los dos.

    En los dos casos el movimiento elegido tiene que estar en el mismo bloque: un blanco grande de por medio es un
    pie de pagina, un recuadro de resumen o el encabezado de la tabla, no una descripcion."""
    k = bisect.bisect_left(mov_idx, li)
    prev = mov_idx[k - 1] if k else None
    nxt = mov_idx[k] if k < len(mov_idx) else None
    if prev is not None and page_of[prev] != page_of[li]:
        prev = None
    if nxt is not None and page_of[nxt] != page_of[li]:
        nxt = None
    cerca = lambda a: a is not None and _same_block(lines, a, li, lim, page_of)
    if cerca(prev) and mov[prev][1]:
        return prev                      # el de arriba ya trae descripcion propia: esto la continua
    for a in ((prev, nxt) if lado == "arriba" else (nxt, prev)):
        if cerca(a):
            return a
    return None


def _desc_belongs_to_next_row(lines, li, year, mdy):
    """A line with no date and no amount that sits right above a dated row whose own text is short: layouts that
    print the description above the movement (the row keeps the reference)."""
    if li + 1 >= len(lines):
        return False
    nws = _merge_number_parts(_merge_currency(lines[li + 1][1]))
    d, used = _first_date(nws, year, mdy)
    if d is None:
        return False
    am = [w for w in nws if looks_like_amount(w["text"])]
    if not am:
        return False
    rest = nws[used:]
    if rest and parse_date(rest[0]["text"], year, mdy) and not looks_like_amount(rest[0]["text"]):
        rest = rest[1:]
    own = [w["text"] for w in rest if w not in am]
    return _looks_like_reference(own)


def _looks_like_reference(tokens):
    """'UTR 610112100001', 'REF 8842': the row's own text is a reference, so the real description sits above it."""
    if not tokens or len(tokens) > 3:
        return False
    if any(re.fullmatch(r"\d{5,}", t) for t in tokens):
        return True
    return bool(re.match(r"^(?:utr|ref|op|nro|nro\.|n[°º]|id|doc|comprobante|referencia)\b",
                         " ".join(tokens), re.I))


def _dr_marker(ws, cols):
    """A lone 'D'/'DR' (or 'CR') right of the balance column: the printed balance is a debit (negative) balance."""
    bal = cols.get("balance")
    if not bal:
        return 0
    for w in ws:
        t = w["text"].strip().upper()
        if w["x0"] >= bal[0] + 8 and t in ("D", "DR"):
            return -1
        if w["x0"] >= bal[0] + 8 and t == "CR":
            return 1
    return 0


def _mismatches(txns):
    return sum(1 for t in txns if any(f.startswith("balance_mismatch") for f in t.flags))


def _importe_por_saldos_vecinos(part, desc, warnings):
    """Un renglon con fecha cuyo importe no se pudo leer no queda en cero ni desaparece: si entre el saldo de
    arriba y el de abajo hay exactamente ese renglon, su importe es la diferencia entre los dos saldos, descontado
    el importe del renglon de arriba. Se marca como deducido del saldo (nunca como leido) y el descuadre falso del
    renglon de arriba se retira, porque la causa era este. Si no hay saldos a los dos lados, o hay mas de un
    renglon ilegible seguido, no se inventa nada: la fila queda ilegible y sin importe (no un cero)."""
    n = 0
    for i, t in enumerate(part):
        if "sin_prueba_monto_ilegible" not in t.flags:
            continue
        if i == 0 or i + 1 >= len(part):
            continue
        a, b = part[i - 1], part[i + 1]
        if a.balance is None or b.balance is None or a.amount is None or b.amount is None:
            continue
        if "sin_prueba_monto_ilegible" in b.flags:
            continue                        # dos ilegibles seguidos: la diferencia no se puede repartir
        x = (a.balance - a.amount - b.balance) if desc else (b.balance - a.balance - b.amount)
        t.amount = x
        t.flags = [f for f in t.flags if f not in ("sin_prueba_monto_ilegible", "sin_prueba")] + ["amount_from_balance"]
        t.balance = (a.balance - a.amount) if desc else (a.balance + a.amount)
        delta = b.balance - a.balance
        a.flags = [f for f in a.flags
                   if not (f.startswith("balance_mismatch") and abs(Decimal(f.split(":", 1)[1])) == abs(delta))]
        n += 1
    if n:
        warnings.append(f"{n} renglón(es) con el importe ilegible se completaron con la diferencia entre los "
                        f"saldos de arriba y de abajo: el importe está deducido, no leído")
    return n


def _saldo_por_bloque(lines, sections):
    """Algunos bancos imprimen la columna de saldo aparte: un bloque con el encabezado 'Saldo' y un importe por
    movimiento, en el mismo orden en que estan impresos (Unicaja: la pagina 1 trae los movimientos y la 2 el
    bloque de saldos). Si la cantidad de saldos coincide exactamente con la de filas, se emparejan por posicion y
    las filas quedan marcadas `saldo_por_bloque`; despues el juez de siempre decide que cierra. Si la cantidad no
    coincide no se empareja nada: media columna de saldos corrida un lugar es peor que no tener saldos, porque
    probaria cada fila contra el saldo de otra."""
    filas = [r for sec in sections for r in sec["raw"] if "amount" in r["cells"]]
    if not filas or any("balance" in r["cells"] for r in filas):
        return False
    por_pagina = {}
    for pno, ws in lines:
        por_pagina.setdefault(pno, []).append(ws)
    for pno in sorted(por_pagina):
        bloque, en_bloque = [], False
        for ws in por_pagina[pno]:
            textos = [w["text"] for w in ws]
            if not en_bloque:
                if len(textos) <= 2 and re.fullmatch(r"saldos?", norm(textos[0]).strip(" .:")):
                    en_bloque = True                # encabezado del bloque ('Saldo Divisa')
                continue
            if _first_date(ws, None, False)[0] is not None:
                break                               # volvio una fecha: el bloque termino
            amts = [t for t in textos if looks_like_amount(t)]
            if len(amts) != 1:
                break                               # una linea que no es un saldo cierra el bloque
            bloque.append(amts[0])
        if len(bloque) == len(filas):
            for r, txt in zip(filas, bloque):
                r["cells"]["balance"] = txt
                r["bloque_saldo"] = True
            # Es un dato del documento, no una advertencia: si el emparejamiento estuviera corrido la cadena no
            # cerraria y las filas quedarian marcadas. Una nota no le quita el veredicto a un extracto cuyas filas
            # cerraron, igual que la nota del banco detectado por el codigo de la cuenta.
            return (f"el documento imprime la columna de saldo en un bloque aparte: se emparejaron "
                    f"{cant(len(filas), 'fila')} con {cant(len(bloque), 'saldo')} por el orden impreso")
    return None


def _reconcile(raw, opening, dec):
    """Reconcilia la cadena de saldos. Algunos bancos (BBVA Espana) imprimen lo mas nuevo primero: ahi la
    relacion impresa es saldo[fila] = saldo[fila de abajo] + importe[fila], que es la misma cuenta leida al
    reves. Se prueba esa lectura solo si la normal deja filas sin cuadrar, y se toma unicamente si cierra
    perfecto y sin tener que inventar el signo de ninguna fila (si hay que inventarlo, el extracto no se da por
    bueno). Devuelve (txns en el orden impreso, warnings, descendente)."""
    txns, warns = _reconcile_dir(raw, opening, dec)
    mal = _mismatches(txns)
    if len(raw) >= 3 and mal:
        # el 'saldo anterior' impreso es el que corresponde a la fila mas vieja: sirve de arranque al reves
        rev, warns2 = _reconcile_dir(list(reversed(raw)), opening, dec)
        mal_rev = _mismatches(rev)
        # Se toma la lectura al reves cuando deja menos filas sin cerrar que la normal y sin deducir ningun monto.
        # Un extracto impreso al reves en el que el banco mismo no
        # cierra una fila no cierra de ninguna de las dos formas: quedarse con la normal marcaria las 50 filas
        # restantes con el importe y el signo corridos, y eso es peor que marcar la que no cierra. La fila que no
        # cierre queda marcada igual, y con una sola fila marcada el extracto no tiene nivel.
        # Un monto o un signo deducido del saldo queda MARCADO en la fila (amount_from_balance, sign_inferred,
        # signo_del_saldo) y una fila marcada nunca deja el extracto verificado, asi que no es motivo para descartar
        # la lectura al reves: lo que importa es que deje menos filas sin cerrar que la normal. Antes se exigia que
        # no hubiera ningun monto deducido, y un solo renglon ilegible tumbaba la lectura entera de un documento
        # impreso al reves (Pichincha: 164 de 169 filas cerraban al reves y se entregaba la normal con 117 rotas).
        limpio = mal_rev < mal
        if limpio:
            for t in rev:
                t.flags.append("cadena_descendente")
            rev.reverse()
            _tras_derivar_ilegibles(rev, True, warns2, dec)
            return rev, warns2, True
    _tras_derivar_ilegibles(txns, False, warns, dec)
    return txns, warns, False


def _tras_derivar_ilegibles(txns, desc, warns, dec):
    """Completa los importes ilegibles con la diferencia de saldos y rehace el aviso de descuadres: el descuadre
    que provocaba el renglon ilegible deja de figurar cuando el importe ya se dedujo."""
    if not _importe_por_saldos_vecinos(txns, desc, warns):
        return
    warns[:] = [w for w in warns if "no cuadran con el saldo impreso" not in w]
    bad = [(t, f.split(":", 1)[1]) for t in txns for f in t.flags if f.startswith("balance_mismatch")]
    if bad:
        det = "; ".join(f"{t.date:%d/%m/%Y} {t.description[:40]}: leido {t.amount}, el saldo implica {d}"
                        for t, d in bad[:5])
        warns.append(f"{len(bad)} de {cant(len(txns), 'movimiento')} {verbo(len(bad), 'no cuadra', 'no cuadran')} "
                     f"con el saldo impreso ({cant(len(txns) - len(bad), 'fila')} "
                     f"{verbo(len(txns) - len(bad), 'cierra', 'cierran')} contra su saldo): {det}"
                     + ("" if len(bad) <= 5 else f" (y {len(bad) - 5} mas)"))


def _dbcr_sign(r):
    """-1 / +1 si la fila imprime DB/DR (cargo) o CR (abono) al lado del importe; 0 si no dice nada."""
    txt = " ".join(str(v) for v in r["cells"].values()) + " " + str(r.get("raw", ""))
    if re.search(r"\b(?:DB|DR)\b", txt, re.I):
        return -1
    if re.search(r"\bCR\b", txt, re.I):
        return 1
    return 0


def _letra_signo(ws, cols):
    """La letra del signo en su propia columna ('Tipo: D / C'), si la tabla tiene una: 'D'/'C'/'DB'/'CR'/'DR'.
    Cadena vacia cuando no hay columna de tipo o la celda no es una letra de signo, asi una columna 'Tipo' con
    palabras no inventa un signo."""
    if not cols or "dbcr" not in cols:
        return ""
    h = _col_boxes(cols)["dbcr"]
    for w in ws:
        t = w["text"].strip().upper()
        if t in ("D", "C", "DB", "CR", "DR") and h[0] <= (w["x0"] + w["x1"]) / 2 <= h[1]:
            return t
    return ""


def _prints_negatives(raw) -> bool:
    """True cuando el extracto imprime el signo de los cargos ('-45,90', '(45,90)'). En ese caso un importe sin
    signo es un credito por convencion del banco, no una adivinanza. Si no imprime ninguno, el signo de todos los
    importes sale del saldo y las filas lo dicen (signo_del_saldo)."""
    for r in raw:
        cell = r["cells"].get("amount") or ""
        fila = " ".join(str(v) for v in r["cells"].values()) + " " + str(r.get("raw", ""))
        if re.search(r"^\s*[-\u2212(]|^\s*\$\s*[-\u2212(]|\d\s*-\s*$", cell):
            return True
        if re.search(r"\b(?:DB|DR)\b", fila, re.I):      # '250,50 DB' / '3.000,00 CR'
            return True
    return False


# filas de relleno de las tablas de resumen ('Sin cargos | No aplica | 0.00'): no son movimientos
FILLER_RE = re.compile(r"^\s*(?:sin\s+(?:cargos|movimientos|operaciones)|no\s+aplica)\b", re.I)


def _importe_que_cierra(alternativas, delta, dec):
    """Entre los importes impresos en el renglon, el que hace que el saldo se mueva exactamente 'delta'."""
    for alt in alternativas or []:
        try:
            v = parse_amount(alt, dec)
        except (ValueError, ArithmeticError):
            continue
        for cand in (v, -v):
            if cand == delta:
                return cand
    return None


def _reconcile_dir(raw, opening, dec):
    txns, warnings = [], []
    prev = opening
    unsigned_unverified = 0
    neg_printed = _prints_negatives(raw)
    for r in raw:
        c = r["cells"]
        if "amount" not in c and FILLER_RE.match(str(r.get("desc", "")).strip()):
            continue                                  # 'Sin cargos No aplica': relleno, no un movimiento
        flags = ["desc_linea_previa"] if r.get("desc_prev") else []
        if r.get("bloque_saldo"):
            flags.append("saldo_por_bloque")
        bal = None
        if "balance" in c:
            try:
                bal = parse_amount(c["balance"], dec)
            except ValueError:
                flags.append("sin_prueba_saldo_ilegible")   # un saldo raro marca la fila, no tumba el extracto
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
            marca = _dbcr_sign(r)
            tipo = str(c.get("dbcr", "")).strip().upper()
            signo_tipo = -1 if tipo in ("D", "DB", "DR") else (1 if tipo in ("C", "CR") else 0)
            if signo_tipo and not explicit_sign:
                # el signo lo imprime el banco en la columna del tipo: se lee, no se adivina ni se deduce del saldo
                amt = signo_tipo * abs(amt)
                flags.append("sign_por_dbcr")
            elif marca and not explicit_sign:
                # el banco imprime el signo como DB/CR al lado del importe: se lee, no se adivina
                amt = marca * abs(amt)
                flags.append("sign_por_dbcr")
            elif r.get("sec_sign") and not explicit_sign:
                amt = r["sec_sign"] * abs(amt)
                flags.append("sign_por_seccion")
            elif not explicit_sign:
                flags.append("sign_inferred")
        if bal is not None and prev is None and "sign_inferred" in flags:
            flags.append("sin_prueba_saldo_inicial")       # no opening balance: the first sign is a guess
        if bal is not None and prev is not None:
            delta = bal - prev
            if amt is None:
                amt, flags = delta, flags + ["amount_from_balance"]
            elif delta == amt:
                if "sign_inferred" in flags and not neg_printed:
                    # ningun importe del extracto trae signo: este lo confirma el saldo, no el renglon
                    flags = [f for f in flags if f != "sign_inferred"] + ["signo_del_saldo"]
                elif "sign_inferred" in flags:
                    flags = [f for f in flags if f != "sign_inferred"]   # sin '-' es credito, por convencion
            elif delta == -amt and amt != 0 and sign_mode:
                amt = delta
                flags = [f for f in flags if f != "sign_inferred"] + ["sign_fixed_by_balance", "signo_del_saldo"]
            else:
                # El saldo es el juez: si el renglon trae mas de un importe impreso (dos subcolumnas de la misma
                # cuenta, una de ellas vacia), el importe de la fila es el que hace cerrar el saldo. Se elige entre
                # numeros IMPRESOS en el renglon; si ninguno cierra, la fila queda marcada con el saldo antes y
                # despues, para que se vea por que.
                elegido = _importe_que_cierra(r.get("alt"), delta, dec)
                if elegido is not None:
                    amt = elegido
                    flags = [f for f in flags if f != "sign_inferred"] + ["importe_elegido_por_saldo"]
                else:
                    flags.append(f"balance_mismatch:{delta}")
        elif bal is None and "sign_inferred" in flags:
            unsigned_unverified += 1
        if amt is None and "unreadable" in c:
            amt = Decimal(0)
        if amt is None:
            continue
        if r.get("consumo_tarjeta"):
            flags = flags + ["consumo_tarjeta"]
        if r.get("consumo_en_dolares"):
            flags = flags + ["consumo_en_dolares"]
        txns.append(Txn(r["date"], re.sub(r"\s+", " ", CUT_RE.sub("", r["desc"])).strip(), amt, bal, r["page"], flags,
                        raw=r.get("raw", ""), group=r.get("grp", 0), tgroup=r.get("tgroup", 0)))
        prev = bal if bal is not None else (prev + amt if prev is not None else None)
    # rows without their own balance are proven by the next checkpoint that matches
    pending = []
    for t in txns:
        if t.balance is None and "sign_por_seccion" in t.flags:
            continue                                      # proven by its section total instead (checked after reconcile)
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
        warnings.append(f"{cant(unsigned_unverified, 'movimiento')} sin saldo ni signo explícito: "
                        f"signo no verificable")
    bad = [(t, f.split(":", 1)[1]) for t in txns for f in t.flags if f.startswith("balance_mismatch")]
    if bad:
        # decir cual es la fila y que monto implica el saldo: con eso el usuario la encuentra y decide
        det = "; ".join(f"{t.date:%d/%m/%Y} {t.description[:40]}: leido {t.amount}, el saldo implica {d}"
                        for t, d in bad[:5])
        # cuantas filas cierran y cuantas no: con 781 filas, "algo no cierra" no le sirve a nadie; con la fila
        # señalada y el resto contado, el usuario va y la mira
        warnings.append(f"{len(bad)} de {cant(len(txns), 'movimiento')} {verbo(len(bad), 'no cuadra', 'no cuadran')} "
                        f"con el saldo impreso ({cant(len(txns) - len(bad), 'fila')} "
                        f"{verbo(len(txns) - len(bad), 'cierra', 'cierran')} contra su saldo): {det}"
                        + ("" if len(bad) <= 5 else f" (y {len(bad) - 5} mas)"))
    rebuilt = sum(1 for t in txns if "amount_from_balance" in t.flags)
    if rebuilt:
        # El monto se dedujo del saldo, no se leyó del renglón: si además faltara una fila, ese salto se come
        # los dos movimientos y el extracto cerraría igual. Por eso no se da por verificado.
        warnings.append(f"{cant(rebuilt, 'movimiento')} con monto deducido del saldo (no leído del renglón): "
                        f"revisar esas filas, el extracto no se da por verificado")
    return txns, warnings

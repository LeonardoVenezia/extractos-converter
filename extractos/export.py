import csv
import io

from openpyxl import Workbook

HEAD = ["fecha", "descripcion", "monto", "saldo", "verificacion", "nota", "moneda", "seccion"]
# la seccion va con su nombre, no con un numero: un archivo con cuenta en pesos, dolares y tarjeta mezclados no se
# puede auditar si el usuario tiene que adivinar que 'seccion 2' es la de dolares.

# Lo que el usuario tiene que ver al abrir el archivo, en castellano y en la fila: una marca técnica como
# 'amount_from_balance' no dice nada a quien abre el CSV en Excel.
NOTAS = (
    ("amount_from_balance", "importe deducido del saldo, no leído del renglón"),
    ("importe_elegido_por_saldo", "importe elegido entre los impresos en el renglón porque es el que hace "
                                  "cerrar el saldo"),
    ("repaired_by_model", "importe propuesto por el modelo de reparación"),
    ("sin_prueba_monto_ilegible", "monto ilegible en el renglón"),
    ("importe_ilegible", "monto ilegible en el renglón"),
    ("balance_mismatch", "no cuadra con el saldo impreso"),
    ("dia_no_cuadra", "el bloque del día no cuadra con su saldo impreso"),
    ("dia_con_importe_ilegible", "el bloque del día tiene un movimiento sin importe legible"),
    ("sin_cierre_posterior", "quedó después del último saldo impreso: no hay contra qué probarlo"),
    ("movimiento_repetido", "aparece dos veces igual: puede ser una página repetida"),
    ("signo_del_saldo", "signo tomado del saldo (el banco no lo imprime)"),
)


def nota(t) -> str:
    """Qué le pasó a esta fila, en castellano, para la columna 'nota' del archivo."""
    marcas = list(t.flags)
    dichos = []
    for clave, texto in NOTAS:
        if any(f == clave or f.startswith(clave + ":") or f.startswith(clave) and clave.endswith("ilegible")
               for f in marcas):
            dichos.append(texto)
    return "; ".join(dict.fromkeys(dichos))


def _seccion(t):
    return getattr(t, "section_name", "") or f"seccion {t.section + 1}"


def _monto(t):
    """Cero es un dato ('no hubo movimiento'); una celda vacía es 'no lo sé'. Un renglón cuyo importe no se pudo
    leer ni deducir del saldo no sale con 0,00, porque alguien lo va a sumar: sale vacío y la nota dice por qué."""
    return "" if "sin_prueba_monto_ilegible" in t.flags else str(t.amount)


def _row(t):
    return [t.date.isoformat(), t.description, _monto(t), "" if t.balance is None else str(t.balance),
            ";".join(t.flags) or "ok", nota(t), t.currency or "", _seccion(t)]


def to_csv(st) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(HEAD)
    for t in st.txns:
        w.writerow(_row(t))
    return buf.getvalue()


def to_xlsx(st, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Movimientos"
    ws.append(HEAD)
    for t in st.txns:
        ws.append([t.date, t.description, _monto(t), None if t.balance is None else float(t.balance),
                   ";".join(t.flags) or "ok", nota(t), t.currency or "", _seccion(t)])
    for r in ws.iter_rows(min_row=2, min_col=1, max_col=1):
        r[0].number_format = "yyyy-mm-dd"
    ws2 = wb.create_sheet("Resumen")
    for k, v in [("banco", st.bank), ("periodo", st.periodo), ("saldo inicial", st.opening), ("saldo final", st.closing),
                 ("movimientos", len(st.txns)), ("verificado contra saldos", st.verified),
                 ("prueba", st.proof_level),
                 ("perfil de layout", st.profile or ""),
                 ("perfil validado con PDF real del banco", "" if st.profile is None else st.profile_validated),
                 ("advertencias", "; ".join(st.warnings))]:
        ws2.append([k, float(v) if hasattr(v, "quantize") else v])
    wb.save(path)


def to_csv_split(st) -> str:
    """CSV con debito y credito en columnas separadas (valores positivos)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["fecha", "descripcion", "debito", "credito", "saldo", "verificacion", "nota", "moneda", "seccion"])
    for t in st.txns:
        w.writerow([t.date.isoformat(), t.description, str(-t.amount) if t.amount < 0 else "",
                    str(t.amount) if t.amount > 0 else "", "" if t.balance is None else str(t.balance),
                    ";".join(t.flags) or "ok", nota(t), t.currency or "", _seccion(t)])
    return buf.getvalue()


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fitid(t, i):
    import hashlib
    return hashlib.sha1(f"{t.date}|{t.amount}|{t.description}|{i}".encode()).hexdigest()[:24]


def to_ofx(st, acct_id: str = "0000") -> str:
    """OFX 1.0.2 (SGML) para importar en contabilidad/finanzas personales. Una cuenta por seccion.
    Sin moneda detectada se usa XXX (sin moneda) en vez de adivinar."""
    out = ["OFXHEADER:100", "DATA:OFXSGML", "VERSION:102", "SECURITY:NONE", "ENCODING:USASCII", "CHARSET:1252",
           "COMPRESSION:NONE", "OLDFILEUID:NONE", "NEWFILEUID:NONE", "", "<OFX>", "<SIGNONMSGSRSV1><SONRS>",
           "<STATUS><CODE>0<SEVERITY>INFO</STATUS>", "<DTSERVER>20000101000000", "<LANGUAGE>SPA", "</SONRS></SIGNONMSGSRSV1>",
           "<BANKMSGSRSV1>"]
    secs = st.sections or [{"section": 0, "currency": None, "opening": st.opening, "closing": st.closing}]
    for sec in secs:
        rows = [(i, t) for i, t in enumerate(st.txns) if t.section == sec["section"]]
        if not rows:
            continue
        ds = [t.date for _, t in rows]
        out += ["<STMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><STMTRS>",
                f"<CURDEF>{sec['currency'] or 'XXX'}",
                f"<BANKACCTFROM><BANKID>{_esc(st.bank)[:9]}<ACCTID>{acct_id}-{sec['section'] + 1}<ACCTTYPE>CHECKING</BANKACCTFROM>",
                f"<BANKTRANLIST><DTSTART>{min(ds):%Y%m%d}<DTEND>{max(ds):%Y%m%d}"]
        for i, t in rows:
            out += ["<STMTTRN>", f"<TRNTYPE>{'CREDIT' if t.amount > 0 else 'DEBIT'}", f"<DTPOSTED>{t.date:%Y%m%d}",
                    f"<TRNAMT>{t.amount}", f"<FITID>{_fitid(t, i)}", f"<NAME>{_esc(t.description)[:32]}",
                    f"<MEMO>{_esc(t.description)[:255]}", "</STMTTRN>"]
        out.append("</BANKTRANLIST>")
        last = next((t.balance for _, t in reversed(rows) if t.balance is not None), None)
        if last is not None:
            out.append(f"<LEDGERBAL><BALAMT>{last}<DTASOF>{max(ds):%Y%m%d}</LEDGERBAL>")
        out.append("</STMTRS></STMTTRNRS>")
    out += ["</BANKMSGSRSV1>", "</OFX>", ""]
    return "\n".join(out)


def to_qif(st) -> str:
    """QIF (fechas MM/DD/YYYY, el formato que esperan Quicken y la mayoria de los importadores)."""
    out = ["!Type:Bank"]
    for t in st.txns:
        out += [f"D{t.date:%m/%d/%Y}", f"T{t.amount}", f"P{t.description}", "^"]
    return "\n".join(out) + "\n"

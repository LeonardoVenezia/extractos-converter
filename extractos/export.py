import csv
import io

from openpyxl import Workbook

HEAD = ["fecha", "descripcion", "monto", "saldo", "verificacion", "moneda", "seccion"]


def _row(t):
    return [t.date.isoformat(), t.description, str(t.amount), "" if t.balance is None else str(t.balance),
            ";".join(t.flags) or "ok", t.currency or "", t.section + 1]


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
        ws.append([t.date, t.description, float(t.amount), None if t.balance is None else float(t.balance),
                   ";".join(t.flags) or "ok", t.currency or "", t.section + 1])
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
    w.writerow(["fecha", "descripcion", "debito", "credito", "saldo", "verificacion", "moneda", "seccion"])
    for t in st.txns:
        w.writerow([t.date.isoformat(), t.description, str(-t.amount) if t.amount < 0 else "",
                    str(t.amount) if t.amount > 0 else "", "" if t.balance is None else str(t.balance),
                    ";".join(t.flags) or "ok", t.currency or "", t.section + 1])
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

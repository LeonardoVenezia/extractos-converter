import csv
import io

from openpyxl import Workbook

HEAD = ["fecha", "descripcion", "monto", "saldo", "verificacion"]


def _row(t):
    return [t.date.isoformat(), t.description, str(t.amount), "" if t.balance is None else str(t.balance),
            ";".join(t.flags) or ("ok" if t.balance is not None else "sin_saldo")]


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
                   ";".join(t.flags) or ("ok" if t.balance is not None else "sin_saldo")])
    for r in ws.iter_rows(min_row=2, min_col=1, max_col=1):
        r[0].number_format = "yyyy-mm-dd"
    ws2 = wb.create_sheet("Resumen")
    for k, v in [("banco", st.bank), ("saldo inicial", st.opening), ("saldo final", st.closing),
                 ("movimientos", len(st.txns)), ("verificado contra saldos", st.verified),
                 ("advertencias", "; ".join(st.warnings))]:
        ws2.append([k, float(v) if hasattr(v, "quantize") else v])
    wb.save(path)

"""Prueba de fail-safe: renglones mal leidos sobre un extracto sintetico. Uso: python -m bench.failsafe_bench

Genera un extracto valido, y despues cambia lo que el conversor *lee* (no el PDF), que es como se rompe en la vida
real: un signo que se pierde, un monto que sale x10, una fila que no se ve, una fila que se ve dos veces, dos montos
intercambiados, un saldo corrido un centavo, el ultimo saldo que falta, un monto ilegible.

La propiedad que se comprueba: si el conversor da el extracto por verificado, los montos son los del original y toda
reconstruccion quedo marcada. Un "verificado" con un monto equivocado es el peor resultado posible: el usuario recibe
un CSV con un error y ninguna advertencia.
"""
import os
import tempfile
from decimal import Decimal as D

import pdfplumber
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from extractos.numbers import looks_like_amount
from extractos.parser import _lines, parse_lines

HEADER = ["Fecha", "Descripcion", "Importe", "Saldo"]
XS = [40, 110, 420, 545]


def fmt(v):
    s = f"{abs(D(v)):,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def base_rows():
    """(fecha, descripcion, monto con signo) de un extracto inventado."""
    movs = [(-4500, "COMPRA SUPERMERCADO"), (250000, "TRANSFERENCIA RECIBIDA"), (-1200.75, "COMISION MANTENIMIENTO"),
            (-38000, "DEBITO AUTOMATICO SEGURO"), (-9800.10, "PAGO SERVICIOS LUZ"), (12500, "DEPOSITO EFECTIVO"),
            (-2300, "COMPRA FARMACIA"), (-15000, "PAGO TARJETA"), (8000, "REINTEGRO"), (-640, "IMPUESTO SELLADO")]
    return [(f"{1 + i:02d}/10/26", d, D(str(m))) for i, (m, d) in enumerate(movs)]


def build(path, rows, opening=D("152340.50")):
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "Banco Sintetico - Cuenta corriente")
    y = H - 90; c.setFont("Helvetica-Bold", 9)
    for h, x in zip(HEADER, XS):
        c.drawString(x, y, h)
    c.setFont("Helvetica", 9); y -= 16
    c.drawString(110, y, "SALDO ANTERIOR"); c.drawRightString(560, y, fmt(opening)); y -= 14
    bal = D(opening)
    for d, desc, amt in rows:
        bal += D(amt)
        c.drawString(XS[0], y, d); c.drawString(XS[1], y, desc)
        c.drawRightString(480, y, ("-" if amt < 0 else "") + fmt(amt))
        c.drawRightString(560, y, fmt(bal))
        y -= 14
    c.save()


def _lines_from(path):
    with pdfplumber.open(path) as pdf:
        return _lines(pdf)


def _clone(lines):
    return [(pno, [dict(w) for w in ws]) for pno, ws in lines]


def _row_index(lines, n):
    seen = -1
    for i, (pno, ws) in enumerate(lines):
        if ws and len(ws[0]["text"]) == 8 and ws[0]["text"][2] == "/":
            seen += 1
            if seen == n:
                return i
    raise IndexError(n)


def _amount_words(ws):
    return [w for w in ws if looks_like_amount(w["text"])]


def mutate(lines, kind):
    out = _clone(lines)
    if kind == "signo_perdido":
        am = _amount_words(out[_row_index(out, 3)][1])[0]
        am["text"] = am["text"].lstrip("-")
    elif kind == "monto_x10":
        am = _amount_words(out[_row_index(out, 2)][1])[0]
        am["text"] = "-12.007,50" if am["text"].startswith("-") else "1.200.750,00"
    elif kind == "fila_borrada":
        del out[_row_index(out, 4)]
    elif kind == "fila_duplicada":
        i = _row_index(out, 4); out.insert(i + 1, out[i])
    elif kind == "montos_intercambiados":
        i, j = _row_index(out, 1), _row_index(out, 6)
        a, b = _amount_words(out[i][1])[0], _amount_words(out[j][1])[0]
        a["text"], b["text"] = b["text"], a["text"]
    elif kind == "monto_ilegible":
        am = _amount_words(out[_row_index(out, 3)][1])[0]
        am["text"] = "12O,OO"
    elif kind == "saldo_corrido":
        am = _amount_words(out[_row_index(out, 5)][1])[-1]
        v = D(am["text"].replace(".", "").replace(",", "."))
        am["text"] = fmt(v + D("0.01"))
    elif kind == "ultimo_saldo_faltante":
        ws = out[_row_index(out, len(base_rows()) - 1)][1]
        ws.remove(_amount_words(ws)[-1])
    elif kind == "monto_ilegible_mas_fila_borrada":
        i = _row_index(out, 4)
        am = _amount_words(out[i + 1][1])[0]                  # el saldo de esa fila tapa dos movimientos
        am["text"] = "12O,OO"
        del out[i]
    return out


CASES = [("base (sin mutar)", True, None),
         ("signo_perdido", True, "sign_fixed_by_balance"),
         ("monto_ilegible", False, "amount_from_balance"),
         ("monto_x10", False, None),
         ("fila_borrada", False, None),
         ("fila_duplicada", False, None),
         ("montos_intercambiados", False, None),
         ("saldo_corrido", False, None),
         ("ultimo_saldo_faltante", False, None),
         ("monto_ilegible_mas_fila_borrada", False, None)]


def main():
    rows = base_rows()
    truth = [D(a) for _, _, a in rows]
    d = tempfile.mkdtemp()
    p = os.path.join(d, "base.pdf")
    build(p, rows)
    lines = _lines_from(p)
    bad = 0
    print(f"{'caso':32s} {'filas':>5s}  verificado  esperado  montos  bandera")
    for name, want, flag in CASES:
        st = parse_lines(_clone(lines) if name.startswith("base") else mutate(lines, name), "")
        amounts_ok = [t.amount for t in st.txns] == truth
        has_flag = flag is None or any(flag in t.flags for t in st.txns)
        ok = st.verified == want and (not st.verified or amounts_ok) and (not st.verified or has_flag)
        bad += 0 if ok else 1
        print(f"{name:32s} {len(st.txns):5d}  {str(st.verified):10s}  {str(want):8s}  "
              f"{'ok' if amounts_ok else '--':6s}  {'' if has_flag else 'falta'}{'' if ok else '   <-- FALLA'}")
    print(f"\n{len(CASES)} casos, {bad} falsos resultados. Propiedad: si el extracto se da por verificado, los montos "
          f"son los del original y toda reconstruccion quedo marcada.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

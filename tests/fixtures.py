"""Synthetic statements (fake data, invented layouts) for tests. Not real bank formats."""
from decimal import Decimal as D
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def fmt(v, dec):
    s = f"{abs(v):,.2f}"
    if dec == ",":
        s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return s


def make(path, title, header, rows, xs, right_cols, dec, opening, opening_label, per_page=22, date_fn=None):
    """rows: list of (date_str, desc, [cell strings per amount col], extra_desc or None)."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    y = 0
    def page_head(first):
        nonlocal y
        c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, title)
        c.setFont("Helvetica", 8)
        c.drawString(40, H - 56, "Resumen de cuenta - periodo octubre 2026" if first else "")
        y = H - 90
        c.setFont("Helvetica-Bold", 9)
        for h, x, r in zip(header, xs, right_cols):
            (c.drawRightString if r else c.drawString)(x, y, h)
        y -= 16
        c.setFont("Helvetica", 9)
    page_head(True)
    if opening is not None:
        c.drawString(xs[0], y, opening_label)
        c.drawRightString(xs[-1], y, opening); y -= 14
    n = 0; pg = 1
    for r in rows:
        if n and n % per_page == 0:
            c.setFont("Helvetica", 7); c.drawString(40, 30, f"Pagina {pg}"); pg += 1
            c.showPage(); page_head(False)
        date_s, desc, cells, extra = r
        # first col(s): date (+ optional value date handled by caller in desc col layout)
        c.drawString(xs[0], y, date_s)
        c.drawString(xs[1], y, desc)
        for cell, x, rr in zip(cells, xs[2:], right_cols[2:]):
            if cell:
                (c.drawRightString if rr else c.drawString)(x, y, cell)
        y -= 13
        if extra:
            c.drawString(xs[1], y, extra); y -= 13
        n += 1
    c.setFont("Helvetica", 7); c.drawString(40, 30, f"Pagina {pg}")
    c.save()


def ar_statement(path):
    """AR-like: dd/mm/yy, Debito/Credito/Saldo, 1.234,56, multi-line descriptions, 2 pages."""
    dec = ","
    bal = D("152340.50")
    moves = [(-4500, "COMPRA SUPERMERCADO"), (250000, "TRANSFERENCIA RECIBIDA"), (-1200.75, "COMISION MANTENIMIENTO"),
             (-38000, "DEBITO AUTOMATICO SEGURO"), (-9800.1, "PAGO SERVICIOS LUZ")] * 6
    rows, truth = [], []
    opening = bal
    for i, (m, desc) in enumerate(moves):
        m = D(str(m)); bal += m
        d = f"{1 + i:02d}/10/26"
        deb = fmt(m, dec) if m < 0 else ""
        cre = fmt(m, dec) if m > 0 else ""
        rows.append((d, desc, [deb, cre, fmt(bal, dec)], "REF 00%d TARJETA" % i if i % 4 == 0 else None))
        truth.append((d, m, bal))
    make(path, "Banco Galicia - sintetico", ["Fecha", "Descripcion", "Debito", "Credito", "Saldo"], rows,
         [40, 110, 380, 450, 530], [0, 0, 1, 1, 1], dec, fmt(opening, dec), "SALDO ANTERIOR", per_page=14)
    return truth, opening


def mx_statement(path):
    """MX-like: '02 OCT' dates, Cargos/Abonos/Saldo, 1,234.56."""
    dec = "."
    bal = D("20500.00"); opening = bal
    rows, truth = [], []
    for i, (m, desc) in enumerate([(-899, "NETFLIX"), (15000, "DEPOSITO NOMINA"), (-2300.4, "OXXO"), (-12000, "SPEI ENVIADO")] * 3):
        m = D(str(m)); bal += m
        d = f"{2 + i:02d} OCT"
        rows.append((d, desc, [fmt(m, dec) if m < 0 else "", fmt(m, dec) if m > 0 else "", fmt(bal, dec)], None))
        truth.append((d, m, bal))
    make(path, "Banorte - sintetico 2026", ["Fecha", "Descripcion", "Cargos", "Abonos", "Saldo"], rows,
         [40, 100, 360, 440, 520], [0, 0, 1, 1, 1], dec, fmt(opening, dec), "SALDO INICIAL")
    return truth, opening


def es_statement(path):
    """ES-like: single signed Importe column + Saldo, minus sign."""
    dec = ","
    bal = D("3200.10"); opening = bal
    rows, truth = [], []
    for i, (m, desc) in enumerate([(-45.9, "RECIBO GAS NATURAL"), (1800, "NOMINA EMPRESA SL"), (-120, "CAJERO AUTOMATICO"), (-9.99, "COMISION")] * 3):
        m = D(str(m)); bal += m
        d = f"{3 + i:02d}/10/2026"
        s = ("-" if m < 0 else "") + fmt(m, dec)
        rows.append((d, desc, [s, fmt(bal, dec)], None))
        truth.append((d, m, bal))
    make(path, "Banco Santander, S.A. sintetico", ["Fecha", "Concepto", "Importe", "Saldo"], rows,
         [40, 110, 430, 520], [0, 0, 1, 1], dec, fmt(opening, dec), "SALDO ANTERIOR")
    return truth, opening


def cl_statement(path):
    """CL/CO-like: fecha operacion + fecha valor, Cargos/Abonos with '$' prefix, no thousand sep issues, DB/CR style absent."""
    dec = ","
    bal = D("1500000"); opening = bal
    rows, truth = [], []
    for i, (m, desc) in enumerate([(-45990, "COMPRA COMERCIO SANTIAGO"), (850000, "TRANSF DE TERCEROS"), (-120000, "GIRO CAJERO"), (-3500, "COMISION")] * 3):
        m = D(str(m)); bal += m
        d = f"{4 + i:02d}/10/2026"
        rows.append((d, desc, [fmt(m, dec) if m < 0 else "", fmt(m, dec) if m > 0 else "", fmt(bal, dec)], None))
        truth.append((d, m, bal))
    make(path, "Banco de Chile sintetico", ["Fecha", "Descripcion", "Cargos", "Abonos", "Saldo"], rows,
         [40, 110, 360, 440, 520], [0, 0, 1, 1, 1], dec, fmt(opening, dec), "SALDO INICIAL")
    return truth, opening


def crdb_statement(path):
    """Single 'Importe' column with DB/CR suffix, dd-mmm-yy dates, Saldo with CR suffix."""
    dec = ","
    bal = D("9000.00"); opening = bal
    rows, truth = [], []
    for i, (m, desc) in enumerate([(-250.5, "PAGO TARJETA"), (3000, "DEPOSITO"), (-75.25, "IMPUESTO")] * 3):
        m = D(str(m)); bal += m
        d = f"{5 + i:02d}-oct-26"
        rows.append((d, desc, [fmt(m, dec) + (" DB" if m < 0 else " CR"), fmt(bal, dec) + " CR"], None))
        truth.append((d, m, bal))
    make(path, "Banco Macro sintetico", ["Fecha", "Concepto", "Importe", "Saldo"], rows,
         [40, 110, 430, 520], [0, 0, 1, 1], dec, fmt(opening, dec) + " CR", "SALDO ANTERIOR")
    return truth, opening

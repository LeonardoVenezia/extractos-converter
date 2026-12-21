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


def mx2_statement(path):
    """BBVA-MX-like (own synthetic): OPER/LIQ dates, Cargos/Abonos, two saldo columns,
    saldo printed only on some rows, a row split across the page break, page header repeated, glossary at the end."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4

    def head(n):
        c.setFont("Helvetica-Bold", 11); c.drawString(46, H - 40, "BBVA MEXICO"); c.drawRightString(570, H - 40, f"PAGINA {n} / 2")
        c.setFont("Helvetica", 9); c.drawString(46, H - 56, "Estado de Cuenta"); c.drawString(310, H - 70, "Periodo DEL 01/01/2026 AL 31/01/2026")
        c.drawString(310, H - 84, "No. de Cuenta 0000000000")
        y = H - 120
        c.setFont("Helvetica-Bold", 8)
        for t, x in [("OPER", 18), ("LIQ", 60), ("COD.", 90), ("DESCRIPCION", 125), ("CARGOS", 330), ("ABONOS", 400), ("OPERACION", 465)]:
            c.drawString(x, y, t)
        c.drawString(540, y, "LIQUIDACION"); c.setFont("Helvetica", 8)
        return y - 18

    y = head(1)
    c.drawString(310, H - 98, "Saldo de Liquidacion Inicial"); c.drawRightString(594, H - 98, "10,000.00")
    bal = D("10000.00")
    rows = [("05/ENE", "N06", "NOMINA", D("5000.00"), False, "ABONO NOMINA MN 00"),
            ("05/ENE", "W02", "PAGO TARJETA", D("-1250.50"), True, "COMPRA MN 00"),
            ("07/ENE", "W41", "SPEI ENVIADO", D("-2000.00"), False, "FACTURA 1042"),
            ("07/ENE", "W02", "TIENDA ELECTRONICA", D("-349.99"), True, None),   # printed on page 2
            ("10/ENE", "W02", "SPEI RECIBIDO", D("3200.00"), True, "Ref. 0001"),
            ("12/ENE", "N48", "COMISION", D("-50.00"), False, None),
            ("12/ENE", "N49", "IVA COMISION", D("-8.00"), True, "MN 00")]
    truth = []
    for i, (d, cod, desc, m, show_bal, extra) in enumerate(rows):
        bal += m; truth.append((d, m, bal))
        if i == 3:
            c.drawString(10, y, d); c.drawString(53, y, d); c.drawString(90, y, cod); c.drawString(125, y, "MERCADO PAGO *")
            c.setFont("Helvetica", 7); c.drawString(40, 30, "continua"); c.showPage(); y = head(2); c.setFont("Helvetica", 8)
            c.drawString(125, y, desc)
        else:
            c.drawString(10, y, d); c.drawString(53, y, d); c.drawString(90, y, cod); c.drawString(125, y, desc)
        amt = fmt(m, ".")
        (c.drawRightString(398, y, amt) if m < 0 else c.drawRightString(456, y, amt))
        if show_bal:
            c.drawRightString(526, y, fmt(bal, ".")); c.drawRightString(594, y, fmt(bal, "."))
        y -= 12
        if extra:
            c.drawString(125, y, extra); y -= 12
        y -= 6
    c.drawString(10, y - 20, "Glosario de Abreviaturas")
    c.save()
    return truth, D("10000.00")


def ar2_statement(path):
    """AR-like (own synthetic): Credito before Debito, '$ ' as a separate token, negative balance ('-$ 1.234,56'),
    Origen column text, dd/mm/aaaa dates."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 11); c.drawString(40, H - 40, "Banco Santander Argentina - Resumen sintetico")
    y = H - 90; c.setFont("Helvetica-Bold", 8)
    for t, x in [("Fecha", 40), ("Descripcion", 100), ("Origen", 250), ("Creditos", 340), ("Debitos", 410), ("Saldo", 490)]:
        c.drawString(x, y, t)
    y -= 16; c.setFont("Helvetica", 8)
    c.drawString(40, y, "Saldo anterior"); c.drawRightString(560, y, "$ 1.000,00"); y -= 14
    bal = D("1000.00"); truth = []
    for i, (m, desc, org) in enumerate([(-2500, "COMPRA DEBITO", "Comercio"), (4000, "TRANSFERENCIA", "Banco X"), (-3000.55, "PAGO SERVICIO", "Link"), (150.05, "REINTEGRO", "Promo")]):
        m = D(str(m)); bal += m; d = f"{10 + i:02d}/11/2026"; truth.append((d, m, bal))
        c.drawString(40, y, d); c.drawString(100, y, desc); c.drawString(250, y, org)
        a = fmt(m, ",")
        if m > 0: c.drawString(335, y, "$"); c.drawRightString(385, y, a)
        else: c.drawString(405, y, "$"); c.drawRightString(455, y, a)
        s = fmt(bal, ",")
        c.drawString(485, y, "-$" if bal < 0 else "$"); c.drawRightString(560, y, s)
        y -= 14
    c.save()
    return truth, D("1000.00")


def mx3_statement(path):
    """Santander-MX-like (own synthetic): opening line 'SALDO FINAL DEL PERIODO ANTERIOR', DEPOSITO/RETIRO/SALDO,
    dd-MMM-aaaa dates, a row split across pages, page-2 header whose last word is glued to 'Pagina N de 2',
    and page-header text printed on the same visual line as transaction rows."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 10); c.drawString(40, H - 40, "Banco Santander Mexico, S.A.")
    c.setFont("Helvetica", 8)
    y = H - 100
    c.drawString(40, y, "SALDO FINAL DEL PERIODO ANTERIOR: $5,000.00"); y -= 16
    for t, x in [("FECHA", 40), ("DESCRIPCION", 130), ("DEPOSITO", 330), ("RETIRO", 400), ("SALDO", 480)]:
        c.setFont("Helvetica-Bold", 8); c.drawString(x, y, t)
    c.setFont("Helvetica", 8); y -= 16
    bal = D("5000.00"); truth = []
    rows = [("03-ENE-2026", "ABONO NOMINA", D("2000.00")), ("04-ENE-2026", "COMPRA TIENDA", D("-350.25")),
            ("09-ENE-2026", "DOMICILIACION TELEFONIA", D("-99.00")), ("11-ENE-2026", "COMISION CUENTA", D("-60.00")),
            ("11-ENE-2026", "IVA POR COMISION", D("-9.60"))]
    for i, (d, desc, m) in enumerate(rows):
        bal += m; truth.append((d, m, bal))
        if i == 2:
            c.drawString(40, y, d); c.drawString(130, y, "DOMICILIACION")
            c.showPage(); c.setFont("Helvetica", 8)
            c.drawString(40, H - 40, "Banco Santander Mexico, S.A.")
            yy = H - 70
            c.setFont("Helvetica-Bold", 8)
            for t, x in [("FECHA", 40), ("DESCRIPCION", 130), ("DEPOSITO", 330), ("RETIRO", 400)]:
                c.drawString(x, yy, t)
            c.drawString(480, yy, "Pagina2 de 2")      # glued: SALDO header unreadable on this page
            c.setFont("Helvetica", 8); y = yy - 16
            c.drawString(130, y, "TELEFONIA")
        else:
            c.drawString(40, y, d); c.drawString(130, y, desc)
        a = fmt(m, ".")
        (c.drawRightString(445, y, a) if m < 0 else c.drawRightString(375, y, a))
        c.drawRightString(540, y, fmt(bal, "."))
        if i == 3:
            c.drawString(560, y, "PERIODO DEL 01-ENE-2026")     # page header text on the same visual line
        y -= 14
    c.save()
    return truth, D("5000.00")


def co_statement(path):
    """CO-like (own synthetic): dates 'd/mm' without year (year only in header), single 'Valor' column with sign,
    'Saldo' column, 1,234.56 style, columns: FECHA DESCRIPCION SUCURSAL VALOR SALDO."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 10); c.drawString(40, H - 40, "Bancolombia - extracto sintetico")
    c.setFont("Helvetica", 8); c.drawString(40, H - 54, "DESDE: 2026/10/01 HASTA: 2026/10/31")
    y = H - 100
    c.setFont("Helvetica-Bold", 8)
    for t, x in [("FECHA", 40), ("DESCRIPCION", 90), ("SUCURSAL", 270), ("VALOR", 380), ("SALDO", 470)]:
        c.drawString(x, y, t)
    c.setFont("Helvetica", 8); y -= 16
    c.drawString(40, y, "SALDO ANTERIOR"); c.drawRightString(520, y, "1,200,000.00"); y -= 14
    bal = D("1200000.00"); truth = []
    for i, (m, desc, br) in enumerate([(-35000, "COMPRA EN TIENDA", "CENTRO"), (2500000, "ABONO NOMINA", "BOGOTA"), (-4500.5, "IVA", "VIRTUAL"), (-120000, "RETIRO CAJERO", "NORTE")]):
        m = D(str(m)); bal += m; d = f"{i + 5}/10"; truth.append((d, m, bal))
        c.drawString(40, y, d); c.drawString(90, y, desc); c.drawString(270, y, br)
        c.drawRightString(425, y, ("-" if m < 0 else "") + fmt(m, ".")); c.drawRightString(520, y, fmt(bal, "."))
        y -= 14
    c.save()
    return truth, D("1200000.00")


def co_rollover_statement(path):
    """Like co_statement but dates d/mm without year, running 28/12 -> 3/01; doc mentions only 2027 (issue year)."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 10); c.drawString(40, H - 40, "Bancolombia - extracto sintetico")
    c.setFont("Helvetica", 8); c.drawString(40, H - 54, "Fecha de emision: 2027/01/05")
    y = H - 100
    c.setFont("Helvetica-Bold", 8)
    for t, x in [("FECHA", 40), ("DESCRIPCION", 90), ("VALOR", 380), ("SALDO", 470)]:
        c.drawString(x, y, t)
    c.setFont("Helvetica", 8); y -= 16
    c.drawString(40, y, "SALDO ANTERIOR"); c.drawRightString(520, y, "100,000.00"); y -= 14
    bal = D("100000.00"); truth = []
    for d, m, desc in [("28/12", D("-1000"), "COMPRA"), ("30/12", D("5000"), "ABONO"), ("2/01", D("-250.5"), "IVA"), ("3/01", D("-99"), "COMISION")]:
        bal += m; truth.append((d, m, bal))
        c.drawString(40, y, d); c.drawString(90, y, desc)
        c.drawRightString(425, y, ("-" if m < 0 else "") + fmt(m, ".")); c.drawRightString(520, y, fmt(bal, "."))
        y -= 14
    c.save()
    return truth, D("100000.00")


def es2_statement(path):
    """ES-like (own synthetic): F.OPERACION + F.VALOR (two dates), Concepto, Importe with sign, Saldo."""
    dec = ","
    bal = D("1000.00"); opening = bal
    rows, truth = [], []
    for i, (m, desc) in enumerate([(-30.5, "RECIBO LUZ"), (1500, "TRANSFERENCIA NOMINA"), (-12.99, "COMPRA ONLINE")] * 3):
        m = D(str(m)); bal += m
        d = f"{2 + i:02d}/11/2026"; v = f"{3 + i:02d}/11/2026"
        rows.append((d + "  " + v, desc, [("-" if m < 0 else "") + fmt(m, dec), fmt(bal, dec)], None))
        truth.append((d, m, bal))
    make(path, "BBVA Espana - sintetico", ["F.Operacion F.Valor", "Concepto", "Importe", "Saldo"], rows,
         [40, 150, 430, 520], [0, 0, 1, 1], dec, fmt(opening, dec), "SALDO ANTERIOR")
    return truth, opening


def card_statement(path):
    """Credit card statement: no running balance; installments 'Cuota 02/06' inside the description."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 10); c.drawString(40, H - 40, "Banco Galicia - Resumen de tarjeta VISA (sintetico)")
    y = H - 90; c.setFont("Helvetica-Bold", 8)
    for t, x in [("Fecha", 40), ("Descripcion", 100), ("Pesos", 480)]:
        c.drawString(x, y, t)
    c.setFont("Helvetica", 8); y -= 16
    for d, desc, m in [("03/11/26", "SUPERMERCADO COTO Cuota 02/06", D("-12500.40")), ("10/11/26", "SU PAGO EN PESOS", D("30000.00")),
                       ("15/11/26", "NETFLIX.COM", D("-9999.99"))]:
        c.drawString(40, y, d); c.drawString(100, y, desc); c.drawRightString(540, y, fmt(m, ",") if m > 0 else "-" + fmt(m, ","))
        y -= 14
    c.save()


def multi_statement(path):
    """AR-like (own synthetic): two blocks in one PDF, PESOS then DOLARES, each with its own SALDO ANTERIOR."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 10); c.drawString(40, H - 40, "Banco Galicia - Resumen consolidado (sintetico)")
    y = H - 80; truth = []
    for title, opening, moves, sym in [("CAJA DE AHORRO EN PESOS", D("50000.00"), [(-1500, "COMPRA"), (20000, "TRANSFERENCIA")], "ARS"),
                                       ("CAJA DE AHORRO EN DOLARES", D("300.00"), [(-20, "COMISION"), (100, "DEPOSITO")], "USD")]:
        c.setFont("Helvetica-Bold", 9); c.drawString(40, y, title); y -= 16
        for t, x in [("Fecha", 40), ("Descripcion", 100), ("Debito", 380), ("Credito", 450), ("Saldo", 520)]:
            c.setFont("Helvetica-Bold", 8); c.drawString(x, y, t)
        c.setFont("Helvetica", 8); y -= 14
        c.drawString(40, y, "SALDO ANTERIOR"); c.drawRightString(560, y, fmt(opening, ",")); y -= 14
        bal = opening
        for i, (m, desc) in enumerate(moves):
            m = D(str(m)); bal += m; d = f"{3 + i:02d}/11/26"; truth.append((d, m, bal, sym))
            c.drawString(40, y, d); c.drawString(100, y, desc)
            (c.drawRightString(415, y, fmt(m, ",")) if m < 0 else c.drawRightString(485, y, fmt(m, ",")))
            c.drawRightString(560, y, fmt(bal, ",")); y -= 14
        c.drawString(40, y, "SALDO FINAL"); c.drawRightString(560, y, fmt(bal, ",")); y -= 30
    c.save()
    return truth


def dayonly_statement(path, glued=True):
    """Invented layout: day-only date column, month from the period line, glued header, opening+closing on one line."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "BANCO NACIONAL DE FANTASIA")
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 56, "del 01 al 31 de JULIO 2026")
    c.drawString(40, H - 70, "Saldo inicial = $1,000.00   Saldo final = $1,450.00")
    y = H - 100
    c.setFont("Helvetica-Bold", 9)
    if glued:
        c.drawString(40, y, "DIACONCEPTO")
    else:
        c.drawString(40, y, "DIA"); c.drawString(80, y, "CONCEPTO")
    c.drawRightString(380, y, "CARGOS"); c.drawRightString(450, y, "ABONOS"); c.drawRightString(530, y, "SALDO")
    c.setFont("Helvetica", 9); y -= 16
    for day, desc, cargo, abono, saldo in [("03", "DEPOSITO", "", "500.00", "1,500.00"),
                                          ("11", "PAGO SERVICIO", "200.00", "", "1,300.00"),
                                          ("28", "TRANSFERENCIA RECIBIDA", "", "150.00", "1,450.00")]:
        c.drawString(40, y, day); c.drawString(80, y, desc)
        if cargo: c.drawRightString(380, y, cargo)
        if abono: c.drawRightString(450, y, abono)
        c.drawRightString(530, y, saldo); y -= 14
    c.save()


def english_statement(path, with_opening=True):
    """Invented: English headings, 'Balance Brought Forward', overdrawn balance with trailing minus."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "FANTASY BANK")
    c.setFont("Helvetica-Bold", 9); y = H - 80
    c.drawString(40, y, "Date"); c.drawString(110, y, "Description")
    c.drawRightString(380, y, "Withdrawal (-)"); c.drawRightString(450, y, "Deposit (+)"); c.drawRightString(530, y, "Balance (SGD)")
    c.setFont("Helvetica", 9); y -= 16
    if with_opening:
        c.drawString(110, y, "Balance Brought Forward"); c.drawRightString(530, y, "300.00"); y -= 14
    for d, desc, w, dep, bal in [("01/05/2026", "SHOP A", "350.00", "", "50.00-"),
                                 ("02/05/2026", "SALARY", "", "1,000.00", "950.00")]:
        c.drawString(40, y, d); c.drawString(110, y, desc)
        if w: c.drawRightString(380, y, w)
        if dep: c.drawRightString(450, y, dep)
        c.drawRightString(530, y, bal); y -= 14
    c.save()


def sections_statement(path, total_out="450,00"):
    """Invented: no balance column; sign set by section headings; section totals; month-first dates without year."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "BANCO DE FANTASIA   dic 6, 2026 a ene 5, 2027")
    y = H - 80
    def block(title, rows, total_label, total):
        nonlocal y
        c.setFont("Helvetica-Bold", 9); c.drawString(40, y, title); y -= 14
        c.drawString(40, y, "FECHA"); c.drawString(110, y, "DESCRIPCION"); c.drawRightString(530, y, "IMPORTE"); y -= 14
        c.setFont("Helvetica", 9)
        for d, desc, a in rows:
            c.drawString(40, y, d); c.drawString(110, y, desc); c.drawRightString(530, y, a); y -= 13
        c.drawString(40, y, total_label); c.drawRightString(530, y, total); y -= 22
    block("DEPOSITOS Y ABONOS", [("12/07", "SUELDO", "1.000,00"), ("01/03", "INTERESES", "50,00")], "Total depositos y abonos", "1.050,00")
    block("RETIROS Y CARGOS", [("12/08", "SUPERMERCADO", "300,00"), ("12/20", "SERVICIOS", "150,00")], "Total retiros y cargos", total_out)
    c.save()


def footer_statement(path, footer="Member FDIC - Electronic statement"):
    """Invented: a running footer line and 'Continued on next page' at the bottom of every page."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    bal = D("1000.00"); opening = bal
    rows = [("10/01/2026", "SHOP A", D("-10.00")), ("10/02/2026", "SHOP B", D("-20.00")),
            ("10/03/2026", "SALARY", D("500.00")), ("10/04/2026", "SHOP C", D("-30.00")),
            ("10/05/2026", "SHOP D", D("-40.00"))]
    truth = []
    per_page = 3
    y = None
    for i, (ds, desc, amt) in enumerate(rows):
        if i % per_page == 0:
            if i:
                c.setFont("Helvetica", 7)
                c.drawString(40, 60, footer)
                c.drawString(40, 45, "Continued on next page")
                c.drawString(40, 30, "Pagina %d" % (1 + i // per_page))
                c.showPage()
            c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "FANTASY BANK")
            c.setFont("Helvetica-Bold", 9); y = H - 90
            c.drawString(40, y, "Date"); c.drawString(110, y, "Description")
            c.drawRightString(450, y, "Amount"); c.drawRightString(530, y, "Balance")
            c.setFont("Helvetica", 9); y -= 16
            if not i:
                c.drawString(110, y, "BEGINNING BALANCE"); c.drawRightString(530, y, fmt(opening, "."))
                y -= 14
        bal += amt
        c.drawString(40, y, ds); c.drawString(110, y, desc)
        c.drawRightString(450, y, fmt(amt, ".")); c.drawRightString(530, y, fmt(bal, "."))
        y -= 14
        truth.append((ds, desc, amt, bal))
    c.setFont("Helvetica", 7)
    c.drawString(40, 60, footer)
    c.drawString(40, 45, "Continued on next page")
    c.drawString(40, 30, "Pagina 2")
    c.save()
    return truth, opening


def uk_like_statement(path):
    """Invented: 'Paid out'/'Paid in' columns, a period line, and 'D' marking an overdrawn (debit) balance."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "FANTASY BANK plc - Current account")
    c.setFont("Helvetica", 8); c.drawString(40, H - 56, "1 June 2026 to 30 June 2026")
    y = H - 90; c.setFont("Helvetica-Bold", 9)
    for t, x in [("Date", 40), ("Payment details", 95), ("Paid out", 364), ("Paid in", 450), ("Balance", 525)]:
        c.drawString(x, y, t)
    c.setFont("Helvetica", 9); y -= 16
    c.drawString(40, y, "01 Jun"); c.drawString(95, y, "BALANCE BROUGHT FORWARD"); c.drawRightString(560, y, "2,450.10"); y -= 14
    bal = D("2450.10")
    truth = []
    for d, desc, amt in [("01 Jun", "PHARMACY", D("-1784.82")), ("01 Jun", "CITY TRANSIT", D("-1740.34")),
                         ("02 Jun", "PAYROLL ACME LTD", D("2383.49")), ("03 Jun", "GROCERY MART", D("-365.31"))]:
        bal += amt
        c.drawString(40, y, d); c.drawString(95, y, desc)
        if amt < 0:
            c.drawRightString(400, y, fmt(-amt, "."))
        else:
            c.drawRightString(480, y, fmt(amt, "."))
        c.drawRightString(560, y, fmt(abs(bal), "."))
        if bal < 0:
            c.drawString(570, y, "D")
        y -= 14
        truth.append((d, desc, amt, bal))
    c.save()
    return truth, D("2450.10")


def fr_like_statement(path):
    """Invented: French headings, space as thousands separator ('1 554,17'), debit/credit columns."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "Banque Exemple - Relevé de compte")
    y = H - 80; c.setFont("Helvetica-Bold", 9)
    for t, x in [("Date", 40), ("Libellé", 105), ("Débit", 400), ("Crédit", 500)]:
        c.drawString(x, y, t)
    c.setFont("Helvetica", 9); y -= 16
    truth = []
    for d, desc, amt in [("01/02/2026", "CITY TRANSIT", D("-1554.17")), ("02/02/2026", "TRANSFER FROM SAVINGS", D("685.18")),
                         ("03/02/2026", "PHARMACY", D("-2129.24"))]:
        c.drawString(40, y, d); c.drawString(105, y, desc)
        s = fmt(abs(amt), ",")                     # 1 554,17
        s = s.replace(".", " ")
        if amt < 0:
            c.drawRightString(470, y, s)
        else:
            c.drawRightString(545, y, s)
        y -= 14
        truth.append((d, desc, amt))
    c.save()
    return truth


def us_card_statement(path):
    """Invented: credit card with charges printed positive and the payment negative (US convention)."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "Example Card Services - Credit card statement")
    c.setFont("Helvetica", 8); c.drawString(40, H - 56, "Statement period 08/2026 - Previous Balance $1,204.18")
    y = H - 90; c.setFont("Helvetica-Bold", 9)
    for t, x in [("Post Date", 40), ("Description", 185), ("Amount", 520)]:
        c.drawString(x, y, t)
    c.setFont("Helvetica", 9); y -= 16
    truth = []
    for d, desc, amt in [("08/01", "CITY TRANSIT", D("-1734.00")), ("08/02", "GROCERY MART", D("-813.14")),
                         ("08/03", "TRANSFER FROM SAVINGS", D("1058.78"))]:
        c.drawString(40, y, d); c.drawString(185, y, desc)
        v = -amt                                        # printed the other way round: charges positive
        c.drawRightString(560, y, ("-" if v < 0 else "") + fmt(abs(v), "."))
        y -= 14
        truth.append((d, desc, amt))
    c.save()
    return truth


def desc_above_statement(path):
    """Invented: the description sits on the line above, the dated row carries only a reference."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "Sample Savings Bank - Account statement")
    y = H - 90; c.setFont("Helvetica-Bold", 9)
    for t, x, r in [("DATE", 40, 0), ("DESCRIPTION", 95, 0), ("DEPOSIT", 380, 1), ("WITHDRAWAL", 460, 1), ("BALANCE", 560, 1)]:
        (c.drawRightString if r else c.drawString)(x, y, t)
    c.setFont("Helvetica", 9); y -= 16
    bal = D("31842.10")
    truth = []
    rows = [("PHARMACY", "01-02-2026", "UTR 610112100001", D("-2089.68")),
            ("RENT NORTH ST 14", "02-02-2026", "UTR 610112100002", D("-1438.27")),
            ("PAYROLL ACME LTD", "03-02-2026", "UTR 610112100003", D("380.61"))]
    for desc, d, ref, amt in rows:
        c.drawString(95, y, desc); y -= 14
        bal += amt
        c.drawString(40, y, d); c.drawString(95, y, ref)
        (c.drawRightString(460, y, fmt(-amt, ".")) if amt < 0 else c.drawRightString(395, y, fmt(amt, ".")))
        c.drawRightString(560, y, fmt(bal, "."))
        y -= 14
        truth.append((d, f"{desc} {ref}", amt, bal))
    c.save()
    return truth, D("31842.10")


def balance_then_amount_statement(path):
    """Invented: the row prints the balance, the amount sits on the line below, and a category column in between."""
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "Sample Direct Bank - 360 Checking")
    c.setFont("Helvetica", 8); c.drawString(40, H - 56, "Mar 1 - Mar 31, 2026")
    y = H - 90; c.setFont("Helvetica-Bold", 9)
    for t, x in [("DATE", 40), ("DESCRIPTION", 95), ("CATEGORY", 370), ("AMOUNT", 450), ("BALANCE", 521)]:
        c.drawString(x, y, t)
    c.setFont("Helvetica", 9); y -= 16
    bal = D("2750.00")
    truth = []
    for d, desc, cat, amt, below in [("Mar 3", "ATM CASH 2291", "Debit", D("-936.67"), True),
                                     ("Mar 5", "ONLINE SHOP", "Debit", D("-1730.46"), False)]:
        bal += amt
        c.drawString(40, y, d); c.drawString(95, y, desc); c.drawString(370, y, cat)
        if below:
            c.drawRightString(560, y, fmt(bal, "."))
            y -= 14
            c.drawString(95, y, "PAYMENT"); c.drawRightString(500, y, "-" + fmt(-amt, "."))
            truth.append((d, f"{desc} {cat} PAYMENT", amt, bal))
        else:
            c.drawRightString(500, y, "-" + fmt(-amt, ".")); c.drawRightString(560, y, fmt(bal, "."))
            truth.append((d, f"{desc} {cat}", amt, bal))
        y -= 14
    c.save()
    return truth, D("2750.00")


def tracked_header_statement(path):
    """Real-world AR corporate layout (own synthetic data): column headers printed letter by letter, unicode
    minus '−' for negatives, balance printed only on some rows, a closing 'SALDO AL dd/mm/yy' line, a page
    marker '1/1 0076132 7' above the table, and an informational TRANSFERENCIAS table after the closing
    balance that must not become movements."""
    dec = ","
    opening = D("-10499.55")
    moves = [("03/02/25", "DEBITO", D("-4690.00")), ("03/02/25", "CREDITO", D("15000.00")),
             ("03/02/25", "DEBITO", D("-28.14")), ("04/02/25", "CREDITO", D("6000.00")),
             ("10/02/25", "CREDITO", D("77502.22")), ("10/02/25", "DEBITO", D("-387.51")),
             ("10/02/25", "DEBITO", D("-465.01")), ("10/02/25", "DEBITO", D("-2.33")),
             ("12/02/25", "DEBITO", D("-75000.00")), ("28/02/25", "DEBITO", D("-24000.00")),
             ("28/02/25", "DEBITO", D("-720.00")), ("28/02/25", "DEBITO", D("-5040.00")),
             ("28/02/25", "DEBITO", D("-56.48")), ("28/02/25", "DEBITO", D("-1.04")),
             ("28/02/25", "DEBITO", D("-5.93")), ("28/02/25", "DEBITO", D("-178.95"))]
    printed = {2, 3, 7, 8, 15}                       # rows that also print the running balance
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica", 7); c.drawString(30, H - 28, "1/1 0076132 7")
    c.setFont("Helvetica-Bold", 11); c.drawString(40, H - 50, "Banco Credicoop sintetico")
    c.setFont("Helvetica", 8); c.drawString(40, H - 66, "Cuenta Corriente Comercial   del: 01/02/2025   al: 28/02/2025")

    def tracked(text, x, y):
        for ch in text:                              # one letter per word, as the real PDF prints it
            if ch != " ":
                c.drawString(x, y, ch); x += 9
            else:
                x += 26
        return x

    y = H - 100
    c.setFont("Helvetica-Bold", 8)
    for label, x in (("FECHA", 25), ("COMBTE", 72), ("DESCRIPCION", 178), ("DEBITO", 363),
                     ("CREDITO", 458), ("SALDO", 563)):
        tracked(label, x, y)
    y -= 16
    c.setFont("Helvetica", 9)
    c.drawString(25, y, "SALDO ANTERIOR"); c.drawRightString(569, y, "−" + fmt(abs(opening), dec)); y -= 14
    bal, truth = opening, []
    for i, (d, kind, amt) in enumerate(moves):
        bal += amt
        c.drawString(25, y, d); c.drawString(72, y, f"{250344 + i}")
        c.drawString(109, y, f"MOVIMIENTO SINTETICO {i + 1}")
        (c.drawRightString(396 if kind == "DEBITO" else 486, y, "−" + fmt(abs(amt), dec) if amt < 0 else fmt(amt, dec)))
        if i in printed:
            c.drawRightString(569, y, ("−" if bal < 0 else "") + fmt(abs(bal), dec))
        y -= 14
        truth.append((d, amt, bal))
    c.drawString(25, y - 6, "SALDO AL 28/02/25"); c.drawRightString(569, y - 6, "−" + fmt(abs(bal), dec))
    y -= 40
    # informational table after the closing balance: not account movements
    c.drawString(25, y, "TRANSFERENCIAS PESOS del: 01/02/2025 al: 28/02/2025"); y -= 14
    for label, x in (("FECHA", 25), ("ORIGINANTE", 109), ("REFERENCIA", 241), ("DEBITO", 431), ("CREDITO", 537)):
        c.drawString(x, y, label)
    y -= 14
    c.drawString(25, y, "03/02/25"); c.drawString(109, y, "SINTETICO TAIL SA"); c.drawRightString(574, y, "15.000,00")
    y -= 14
    c.drawString(25, y, "TOTALES"); c.drawRightString(574, y, "98.502,22")
    c.save()
    return truth, opening


# --- Layouts declarados por perfil (NO VALIDADOS) --------------------------------------------
# Estos PDFs NO son extractos de ningún banco: se generan a partir de la descripción de layout
# que publica el repo MIT javiergradiche/extractos-ar-claude-plugin (formats/<banco>.json).
# Sirven para probar que el parser mapea las columnas que el perfil declara y no inventa filas.

PROFILE_X = {  # columna -> (x, alineación): las numéricas se imprimen a derecha, como el banco
    "date": (30, "left"), "desc": (95, "left"), "ref": (250, "left"), "skip": (250, "left"),
    "debit": (420, "right"), "credit": (500, "right"), "balance": (585, "right"),
}
PROFILE_MOVES = [("03/06/26", "DEBITO", D("-15200.00")), ("03/06/26", "CREDITO", D("48000.00")),
                 ("05/06/26", "DEBITO", D("-1250.75")), ("08/06/26", "DEBITO", D("-3200.00")),
                 ("12/06/26", "CREDITO", D("15000.00")), ("18/06/26", "DEBITO", D("-845.10")),
                 ("24/06/26", "DEBITO", D("-41000.00")), ("28/06/26", "CREDITO", D("2500.00"))]


def _pnum(v, dec=","):
    s = f"{abs(v):,.2f}"
    if dec == ",":
        s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return s


def profile_statement(path, profile):
    """PDF sintético dibujado con el layout que declara el perfil: encabezado, fila de salto,
    marcador de cierre (si el banco lo repite), cierre y una tabla posterior que no son movimientos."""
    from extractos import profiles as P
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 11); c.drawString(30, H - 40, profile["bank"])
    c.setFont("Helvetica", 8); c.drawString(30, H - 56, "Extracto SINTETICO generado desde el layout declarado")
    c.drawString(30, H - 68, "Cuenta Corriente en pesos - periodo 01/06/2026 al 30/06/2026")
    y = H - 100
    c.setFont("Helvetica-Bold", 8)
    for kind, name in profile["columns"]:
        x, align = PROFILE_X[kind]
        (c.drawRightString if align == "right" else c.drawString)(x, y, name)
    y -= 16
    c.setFont("Helvetica", 9)

    def cell(kind, text):
        x, align = PROFILE_X[kind]
        (c.drawRightString if align == "right" else c.drawString)(x, y, text)

    opening = D("100000.00")
    label = {"macro": "SALDO ULTIMO EXTRACTO AL 31/05/2026"}.get(profile["slug"], "SALDO ANTERIOR")
    cell("date", label); cell("balance", _pnum(opening))
    y -= 14
    bal, truth = opening, []
    marker_at = 3 if profile.get("closing_marker") else None
    for i, (d, kind, amt) in enumerate(PROFILE_MOVES):
        if marker_at is not None and i == marker_at:      # el banco repite este marcador por día
            cell("date", f"SALDO FINAL AL DIA 18/06/2026"); cell("balance", _pnum(bal)); y -= 14
        bal += amt
        cell("date", d); cell("desc", f"MOVIMIENTO SINTETICO {i + 1}")
        if profile["columns"][2][0] == "ref":
            cell("ref", f"{1000 + i}")
        cell("debit" if amt < 0 else "credit", _pnum(amt))
        cell("balance", _pnum(bal))
        y -= 14
        if profile["slug"] == "nacion" and i == 2:        # corte de página: no es un movimiento
            cell("desc", "TRANSPORTE"); cell("balance", _pnum(bal)); y -= 14
        truth.append((d, amt, bal))
    closing_label = {"macro": "SALDO FINAL AL DIA 30/06/2026", "santander": "Total",
                     "nacion": "SALDO FINAL"}.get(profile["slug"])
    if closing_label:
        cell("date", closing_label); cell("balance", _pnum(bal)); y -= 14
    y -= 24
    if profile["stop"]:                                   # tabla posterior: no son movimientos de esta cuenta
        c.drawString(30, y, profile["stop"][0]); y -= 14
        for i in range(2):
            cell("date", "30/06/26"); cell("desc", f"SINTETICO FUERA DE TABLA {i + 1}")
            cell("credit", _pnum(D("999.00"))); cell("balance", _pnum(D("999.00")))
            y -= 14
    c.save()
    return truth, opening


def tabla_con_total_statement(path, total="6.077.786,44", filas=None):
    """Inventado: una tabla sin saldo por fila (detalle de transferencias recibidas) con su propio encabezado y
    el total de la tabla impreso al pie. Ninguna fila trae saldo propio: lo unico que las prueba es la suma."""
    filas = filas if filas is not None else [
        ("02/09/24", "VALERI N Y BERTINO", "1.437.344,13"),
        ("11/09/24", "GALLO ALEJANDRO FA", "1.367.058,18"),
        ("16/09/24", "GRUPO AUSTRAL CHUB", "3.200.000,00"),
        ("17/09/24", "GRUPO AUSTRAL CHUB", "73.384,13"),
    ]
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "BANCO DE FANTASIA")
    y = H - 80
    c.setFont("Helvetica-Bold", 9)
    c.drawString(40, y, "DETALLE DE TRANSFERENCIAS RECIBIDAS")
    y -= 14
    c.drawString(40, y, "FECHA"); c.drawString(110, y, "ORIGINANTE")
    c.drawRightString(430, y, "DEBITO"); c.drawRightString(530, y, "CREDITO")
    y -= 14
    c.setFont("Helvetica", 9)
    for d, desc, a in filas:
        c.drawString(40, y, d); c.drawString(110, y, desc); c.drawRightString(530, y, a); y -= 13
    c.drawString(40, y, "TOTALES"); c.drawRightString(530, y, total)
    c.save()


def hora_detalle_statement(path):
    """Inventado: la fila de un deposito y, debajo, su detalle con la hora de la operacion ('19/ENE 09:15 ...'),
    sin importe propio. Es el detalle del movimiento de arriba, no un movimiento nuevo sin importe."""
    dec = ","
    bal = D("1000.00"); opening = bal
    moves = [(-100.00, "DEPOSITO INMEDIATO EN CTA. DE TERCEROS", "19/ENE 09:15 Red:CREDICOOP Term:832151"),
             (-50.00, "COMISION POR TRANSFERENCIA", None),
             (-25.00, "I.V.A. - DEBITO FISCAL 21%", None)]
    rows, truth = [], []
    for i, (m, desc, extra) in enumerate(moves):
        m = D(str(m)); bal += m
        d = f"{19 + i:02d}/01/24"
        rows.append((d, desc, [fmt(m, dec), "", fmt(bal, dec)], extra))
        truth.append((d, m, bal))
    make(path, "Banco Credicoop - sintetico", ["Fecha", "Descripcion", "Debito", "Credito", "Saldo"], rows,
         [40, 110, 380, 450, 530], [0, 0, 1, 1, 1], dec, fmt(opening, dec), "SALDO ANTERIOR")
    return truth, opening


def fecha_en_columna_statement(path):
    """Inventado: la fecha no abre el renglon. Antes vienen la cuenta, la narrativa y la referencia, y despues de
    la fecha vienen el importe y el saldo. A la derecha del saldo hay otra columna (hora) que no es descripcion."""
    dec = "."
    filas = [("5549", "DEP. EFEC. ETV", "4100000020", "01/03/2016", "115,217.00", "10:03"),
             ("5549", "DEP. EFEC. ETV", "4100000021", "01/03/2016", "168,913.00", "10:04"),
             ("5629", "TRANSF SOL X HSBCNET", "A2000 09004", "01/03/2016", "-4,050,000.00", "11:56")]
    bal = D("37000000.00"); opening = bal
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12); c.drawString(40, H - 40, "HSBC Mexico")
    y = H - 62
    c.setFont("Helvetica", 8); c.drawString(40, y, "Balance brought forward"); c.drawRightString(600, y, fmt(bal, dec))
    y = H - 80
    c.setFont("Helvetica-Bold", 8)
    for x, t in ((40, "Cuenta"), (110, "Narrativa adicional"), (260, "Referencia del cliente"),
                 (380, "Fecha valor"), (470, "Importe"), (560, "Saldo"), (610, "Hora")):
        c.drawString(x, y, t)
    y -= 14
    c.setFont("Helvetica", 8)
    for cuenta, desc, ref, f, imp, hora in filas:
        bal += D(imp.replace(",", ""))
        c.drawString(40, y, cuenta); c.drawString(110, y, desc); c.drawString(260, y, ref)
        c.drawString(380, y, f); c.drawRightString(530, y, imp); c.drawRightString(600, y, fmt(bal, dec))
        c.drawString(610, y, hora)
        y -= 12
    c.save()
    return opening, bal

import os, tempfile, unittest
from datetime import date
from decimal import Decimal as D
from extractos.numbers import parse_amount, parse_date, looks_like_amount, guess_decimal_sep
from extractos.parser import parse_pdf
from extractos.export import to_csv, to_xlsx
from tests import fixtures as F


class Numbers(unittest.TestCase):
    def test_amounts(self):
        self.assertEqual(parse_amount("1.234,56", ","), D("1234.56"))
        self.assertEqual(parse_amount("1,234.56", "."), D("1234.56"))
        self.assertEqual(parse_amount("-1.234,56", ","), D("-1234.56"))
        self.assertEqual(parse_amount("1.234,56-", ","), D("-1234.56"))
        self.assertEqual(parse_amount("(1,234.56)", "."), D("-1234.56"))
        self.assertEqual(parse_amount("$ 10,00".replace(" ", ""), ","), D("10.00"))
        self.assertEqual(parse_amount("500,00 DB", ","), D("-500.00"))
        self.assertEqual(parse_amount("500,00 CR", ","), D("500.00"))
    def test_not_amounts(self):
        for t in ["2026", "12.345", "0012345678", "31/10/26", "ABC"]:
            self.assertFalse(looks_like_amount(t), t)
    def test_sep(self):
        self.assertEqual(guess_decimal_sep(["1.234,56", "10,00"]), ",")
        self.assertEqual(guess_decimal_sep(["1,234.56", "10.00"]), ".")
    def test_dates(self):
        from datetime import date
        self.assertEqual(parse_date("31/10/26"), date(2026, 10, 31))
        self.assertEqual(parse_date("02 OCT", 2026), date(2026, 10, 2))
        self.assertEqual(parse_date("05-sep-2026"), date(2026, 9, 5))
        self.assertIsNone(parse_date("1.234,56"))


class Pdfs(unittest.TestCase):
    def check(self, fn, bank):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.pdf")
            truth, opening = fn(p)
            st = parse_pdf(p)
            self.assertEqual(len(st.txns), len(truth))
            for t, (ds, amt, bal) in zip(st.txns, truth):
                self.assertEqual(t.amount, amt, (t, ds))
                if t.balance is not None:
                    self.assertEqual(t.balance, bal, (t, ds))
            self.assertEqual(st.opening, opening)
            self.assertEqual(st.closing, truth[-1][2])
            self.assertTrue(st.verified, st.warnings)
            self.assertEqual(st.bank, bank)
            csv_text = to_csv(st)
            self.assertEqual(len(csv_text.strip().splitlines()), len(truth) + 1)
            to_xlsx(st, os.path.join(d, "s.xlsx"))
            return st
    def test_ar(self):
        st = self.check(F.ar_statement, "Galicia")
        self.assertTrue(any("REF" in t.description for t in st.txns))   # continuation lines kept
        self.assertTrue(len({t.page for t in st.txns}) > 1)
    def test_mx(self): self.check(F.mx_statement, "Banorte")
    def test_es(self): self.check(F.es_statement, "Santander (ES)")
    def test_cl(self): self.check(F.cl_statement, "Banco de Chile")
    def test_mx2_checkpoint_balances_and_page_split(self):
        st = self.check(F.mx2_statement, "BBVA (MX)")
        self.assertEqual(len(st.txns), 7)
        self.assertIn("cubierto_por_saldo_posterior", st.txns[0].flags)
        self.assertNotIn("Glosario", " ".join(t.description for t in st.txns))
    def test_ar2_credit_first_currency_symbol_negative_balance(self):
        st = self.check(F.ar2_statement, "Santander (AR)")
        self.assertEqual(st.txns[0].balance, D("-1500.00"))
    def test_mx3_glued_header_and_interleaved_page_text(self):
        st = self.check(F.mx3_statement, "Santander (MX)")
        self.assertEqual(st.opening, D("5000.00"))
        self.assertEqual(st.closing, D("6481.15"))
        self.assertNotIn("PERIODO", " ".join(t.description for t in st.txns))
    def test_co_dates_without_year_and_branch_column(self):
        st = self.check(F.co_statement, "Bancolombia")
        self.assertEqual(st.txns[0].date.year, 2026)
    def test_year_rollover_without_year_in_dates(self):
        from datetime import date
        st = self.check(F.co_rollover_statement, "Bancolombia")
        self.assertEqual([t.date for t in st.txns],
                         [date(2026, 12, 28), date(2026, 12, 30), date(2027, 1, 2), date(2027, 1, 3)])
    def test_es2_operation_and_value_date(self):
        st = self.check(F.es2_statement, "BBVA (ES)")
        self.assertEqual(st.txns[0].date.day, 2)          # operation date kept, value date dropped
    def test_card_statement_is_read_but_never_called_verified(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.pdf"); F.card_statement(p)
            st = parse_pdf(p)
            self.assertEqual([t.amount for t in st.txns], [D("-12500.40"), D("30000.00"), D("-9999.99")])
            self.assertIn("Cuota 02/06", st.txns[0].description)
            self.assertFalse(st.verified)
    def test_two_currency_blocks_in_one_pdf(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "m.pdf"); truth = F.multi_statement(p)
            st = parse_pdf(p)
            self.assertEqual([(t.amount, t.balance, t.currency) for t in st.txns], [(a, b, c) for _, a, b, c in truth])
            self.assertEqual([t.section for t in st.txns], [0, 0, 1, 1])
            self.assertTrue(st.verified, st.warnings)
            self.assertEqual([(x["currency"], x["opening"], x["closing"]) for x in st.sections],
                             [("ARS", D("50000.00"), D("68500.00")), ("USD", D("300.00"), D("380.00"))])
    def test_crdb(self): self.check(F.crdb_statement, "Macro")


class Proof(unittest.TestCase):
    def test_tampered_balance_is_flagged(self):
        from extractos.parser import parse_lines
        from extractos.parser import _lines
        import pdfplumber
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.pdf"); F.es_statement(p)
            with pdfplumber.open(p) as pdf: lines = _lines(pdf)
            # corrupt one balance token
            for _, ws in lines:
                for w in ws:
                    if w["text"] == "3.200,10": pass
            n = 0
            for _, ws in lines:
                if ws and ws[0]["text"] == "05/10/2026":
                    ws[-1]["text"] = "9.999,99"; n += 1
            self.assertEqual(n, 1)
            st = parse_lines(lines, "Banco Santander, S.A.")
            self.assertFalse(st.verified)
            self.assertTrue(any("no cuadran" in w for w in st.warnings))


@unittest.skipUnless(__import__("shutil").which("ocrmypdf"), "ocrmypdf no instalado")
class Scanned(unittest.TestCase):
    def test_scanned_ar_roundtrip(self):
        import fitz
        with tempfile.TemporaryDirectory() as d:
            src, scan = os.path.join(d, "a.pdf"), os.path.join(d, "scan.pdf")
            truth, opening = F.ar_statement(src)
            doc, out = fitz.open(src), fitz.open()
            for p in doc:
                pg = out.new_page(width=p.rect.width, height=p.rect.height)
                pg.insert_image(pg.rect, pixmap=p.get_pixmap(dpi=200))
            out.save(scan)
            st = parse_pdf(scan)
            self.assertEqual([t.amount for t in st.txns], [a for _, a, _b in truth])
            for t, (_, _a, b) in zip(st.txns, truth):       # a balance OCR could not read is None, never a wrong number
                self.assertIn(t.balance, (None, b))
            self.assertTrue(any("OCR" in w for w in st.warnings))


class Repair(unittest.TestCase):
    def _bad_stmt(self):
        from extractos.parser import _lines, parse_lines
        import pdfplumber
        d = tempfile.mkdtemp(); p = os.path.join(d, "s.pdf"); F.es_statement(p)
        with pdfplumber.open(p) as pdf: lines = _lines(pdf)
        for _, ws in lines:
            if ws and ws[0]["text"] == "05/10/2026": ws[-2]["text"] = "-9,99"
        return parse_lines(lines, "Banco Santander, S.A.")
    def test_accepts_only_proven_amount(self):
        from extractos.repair import repair
        st = self._bad_stmt(); self.assertFalse(st.verified)
        self.assertEqual(repair(st, lambda p: "no se"), 0)          # garbage reply: nothing changes
        self.assertEqual(repair(st, lambda p: '{"amount": "-1"}'), 0)   # wrong amount: balance rejects it
        self.assertFalse(st.verified)
        self.assertEqual(repair(st, lambda p: '{"amount": "-120.00"}'), 1)
        # el monto lo propuso el modelo y el saldo lo confirma, pero no se leyo del renglon: nunca verificado
        self.assertFalse(st.verified)
        self.assertEqual(st.proof_level, "sin_prueba")
        self.assertIn("repaired_by_model", st.txns[2].flags)


class ConsumosDeTarjeta(unittest.TestCase):
    """La tabla de consumos de la tarjeta no imprime saldo por fila: lo que se prueba es que sume el total que
    imprime el resumen. La tabla de impuestos tiene las mismas columnas y no es la de consumos."""

    @staticmethod
    def _w(text, x0):
        return {"text": text, "x0": x0, "x1": x0 + 6.0 * len(text), "top": 100.0}

    def _lines(self, con_impuestos=True):
        L = [
            (1, [self._w(t, x) for t, x in [("Movimientos", 23), ("en", 60), ("pesos", 80)]]),
            (1, [self._w(t, x) for t, x in [("Saldo", 40), ("Inicial", 90), ("1000.00", 500)]]),
            (1, [self._w(t, x) for t, x in [("Fecha", 40), ("Movimiento", 150), ("Importe", 400), ("Saldo", 500)]]),
            (1, [self._w(t, x) for t, x in [("01/07/26", 40), ("Pago", 150), ("-100.00", 400), ("900.00", 500)]]),
            (1, [self._w("Tarjeta", 23)]),
            (1, [self._w(t, x) for t, x in [("Consumos", 23), ("del", 96), ("mes", 120)]]),
            (1, [self._w(t, x) for t, x in [("Fecha", 25), ("Comprobante", 80), ("Descripcion", 145),
                                            ("Cuota", 351), ("Pesos", 447), ("Dolares", 513)]]),
            (1, [self._w(t, x) for t, x in [("02/07/26", 25), ("001", 80), ("Compra", 145), ("uno", 190),
                                            ("500.00", 447)]]),
            (1, [self._w(t, x) for t, x in [("03/07/26", 25), ("002", 80), ("Compra", 145), ("dos", 190),
                                            ("300.00", 447)]]),
            (1, [self._w(t, x) for t, x in [("05/07/26", 25), ("003", 80), ("Compra", 145), ("en", 190),
                                            ("dolares", 210), ("1.36", 513)]]),
            (1, [self._w(t, x) for t, x in [("Consumos", 23), ("totales", 60), ("800.00", 430)]]),
        ]
        if con_impuestos:
            L += [
                (1, [self._w("Impuestos", 23)]),
                (1, [self._w(t, x) for t, x in [("Fecha", 25), ("Descripcion", 83), ("Pesos", 447),
                                                ("Dolares", 513)]]),
                (1, [self._w(t, x) for t, x in [("04/07/26", 25), ("Percepcion", 83), ("50.00", 441)]]),
                (1, [self._w(t, x) for t, x in [("Total", 330), ("50.00", 443)]]),
            ]
        return L

    def test_los_consumos_suman_el_total_impreso_y_entran_probados(self):
        from extractos.parser import parse_lines
        st = parse_lines(self._lines(), "")
        consumos = [t for t in st.txns if "consumo_tarjeta" in t.flags and "consumo_en_dolares" not in t.flags]
        self.assertEqual(len(consumos), 2)      # el consumo en dolares no entra en la suma en pesos
        dolares = [t for t in st.txns if "consumo_en_dolares" in t.flags]
        self.assertEqual(len(dolares), 1)       # pero si es una fila del archivo: es un gasto real
        self.assertEqual(sum(abs(t.amount) for t in consumos), D("800.00"))
        self.assertTrue(all("cubierto_por_total_seccion" in t.flags for t in consumos))
        self.assertTrue(any("consumos de la tarjeta suman" in w for w in st.warnings))

    def test_la_tabla_de_impuestos_no_es_la_de_consumos(self):
        from extractos.parser import parse_lines
        st = parse_lines(self._lines(), "")
        consumos = [t for t in st.txns if "consumo_tarjeta" in t.flags]
        self.assertFalse(any(abs(t.amount) == D("50.00") for t in consumos))

    def test_si_no_suman_el_total_no_entran(self):
        from extractos.parser import parse_lines
        L = self._lines()
        for _, ws in L:
            for w in ws:
                if w["text"] == "300.00":
                    w["text"] = "350.00"          # la suma da 850 contra un total impreso de 800
        st = parse_lines(L, "")
        self.assertFalse(any("consumo_tarjeta" in t.flags for t in st.txns))
        self.assertTrue(any("no suman" in w or "No se incluyen" in w for w in st.warnings))


class NoEsUnExtracto(unittest.TestCase):
    """Un documento con fechas e importes que no es un extracto no se convierte en movimientos. Inventar filas es
    peor que decir que no se reconoce: el usuario no tiene como darse cuenta de que le devolvieron otra cosa."""

    def _pdf(self, titulo, filas, encabezado):
        import tempfile, os
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import A4
        W, H = A4
        d = tempfile.mkdtemp(); path = os.path.join(d, "doc.pdf")
        c = canvas.Canvas(path, pagesize=A4)
        c.setFont("Helvetica-Bold", 11); c.drawString(40, H - 40, titulo)
        c.setFont("Helvetica-Bold", 9); y = H - 70
        for t, x in encabezado:
            c.drawString(x, y, t)
        c.setFont("Helvetica", 9); y -= 16
        for fila in filas:
            for (t, x), valor in zip(encabezado, fila):
                if isinstance(valor, str) and any(ch.isdigit() for ch in valor) and "," in valor:
                    c.drawRightString(x + 80, y, valor)
                else:
                    c.drawString(x, y, valor)
            y -= 14
        c.save()
        return path

    def test_una_constancia_de_retenciones_no_es_un_extracto(self):
        from extractos.parser import parse_pdf
        path = self._pdf("CONSTANCIA DE RETENCIONES PRACTICADAS",
                         [("01/03/2025", "Retencion IVA", "12.500,00"),
                          ("15/04/2025", "Retencion Ganancias", "8.300,00")],
                         [("Fecha", 40), ("Concepto", 120), ("Importe", 460)])
        st = parse_pdf(path, ocr=False)
        self.assertEqual(len(st.txns), 0)
        self.assertEqual(st.proof.get("estado"), "formato_no_reconocido")

    def test_una_planilla_de_facturas_no_es_un_extracto(self):
        from extractos.parser import parse_pdf
        path = self._pdf("LISTADO DE FACTURAS - EJERCICIO 2025",
                         [("12/01/2025", "A-0001-00001234", "Proveedor Uno SA", "100.000,00", "21.000,00"),
                          ("18/01/2025", "A-0001-00001235", "Proveedor Dos SRL", "55.000,00", "11.550,00")],
                         [("Fecha", 40), ("Comprobante", 110), ("Proveedor", 200), ("Neto", 400), ("IVA", 480)])
        st = parse_pdf(path, ocr=False)
        self.assertEqual(len(st.txns), 0)
        self.assertEqual(st.proof.get("estado"), "formato_no_reconocido")

    def test_un_extracto_sin_saldo_por_fila_sigue_leyendose(self):
        # el limite: una cuenta que no imprime saldo por fila pero se nombra como extracto no se rechaza
        from extractos.parser import parse_lines
        def w(text, x0):
            return {"text": text, "x0": x0, "x1": x0 + 6.0 * len(text), "top": 100.0}
        L = [
            (1, [w(t, x) for t, x in [("Extracto", 40), ("de", 90), ("cuenta", 110)]]),
            (1, [w(t, x) for t, x in [("Fecha", 40), ("Concepto", 120), ("Importe", 460)]]),
            (1, [w(t, x) for t, x in [("01/03/2025", 40), ("Pago", 120), ("-100.00", 460)]]),
            (1, [w(t, x) for t, x in [("02/03/2025", 40), ("Pago", 120), ("-200.00", 460)]]),
        ]
        st = parse_lines(L, "Extracto de cuenta")
        self.assertEqual(len(st.txns), 2)


class RespaldoPorVision(unittest.TestCase):
    """Determinista primero; si no prueba el documento, respaldo por imagen juzgado con el mismo saldo."""

    def test_cuando_el_texto_no_prueba_entra_la_vision_y_cierra(self):
        import json, tempfile, os
        from extractos.parser import parse_pdf_auto
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cc.pdf"); F.card_statement(p)
            def ask(partes):
                return json.dumps({"rows": [
                    {"date": "03/11/2026", "description": "SUPERMERCADO", "amount": "-12500.40", "balance": "87500.00"},
                    {"date": "10/11/2026", "description": "SU PAGO", "amount": "30000.00", "balance": "117500.00"},
                ]})
            st, via = parse_pdf_auto(p, vision_ask=ask)
            self.assertEqual(via, "vision")
            self.assertEqual(len(st.txns), 2)
            self.assertTrue(st.verified, st.warnings)
            self.assertTrue(any("visión" in n for n in st.notes))

    def test_si_la_vision_no_mejora_se_queda_la_lectura_de_texto(self):
        import json, tempfile, os
        from extractos.parser import parse_pdf_auto
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cc.pdf"); F.card_statement(p)
            def ask(partes):
                return json.dumps({"rows": []})       # no propone nada
            st, via = parse_pdf_auto(p, vision_ask=ask)
            self.assertEqual(via, "texto")
            self.assertEqual(len(st.txns), 3)
            self.assertTrue(any("no propuso" in n for n in st.notes))

    def test_una_fila_de_vision_sin_saldo_no_se_inventa(self):
        import json, tempfile, os
        from extractos.parser import parse_pdf_auto
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cc.pdf"); F.card_statement(p)
            def ask(partes):
                return json.dumps({"rows": [
                    {"date": "03/11/2026", "description": "SUPERMERCADO", "amount": "-12500.40", "balance": "87500.00"},
                    {"date": "10/11/2026", "description": "SIN SALDO", "amount": "30000.00", "balance": None},
                ]})
            st, via = parse_pdf_auto(p, vision_ask=ask)
            self.assertEqual(via, "vision")
            self.assertFalse(st.verified)          # la segunda fila no tiene saldo contra que probarla


class Garbled(unittest.TestCase):
    def _lines(self, fn, ):
        import pdfplumber
        from extractos.parser import _lines
        d = tempfile.mkdtemp(); p = os.path.join(d, "s.pdf"); fn(p)
        with pdfplumber.open(p) as pdf:
            return _lines(pdf)
    def test_garbled_amount_with_balance_is_recovered_and_flagged(self):
        from extractos.parser import parse_lines
        L = self._lines(F.es_statement)
        for _, ws in L:
            if ws and ws[0]["text"] == "05/10/2026": ws[-2]["text"] = "12O,00"
        st = parse_lines(L, "")
        self.assertEqual(len(st.txns), 12)
        self.assertEqual(st.txns[2].amount, D("-120.00"))
        self.assertIn("amount_from_balance", st.txns[2].flags)
    def test_garbled_amount_without_its_own_balance_comes_from_the_neighbours(self):
        # Tres renglones con saldo propio y el del medio con el importe pisado y sin saldo legible: el importe sale
        # de la diferencia entre el saldo de arriba y el de abajo, se marca como deducido y el descuadre falso del
        # renglon de arriba se retira.
        from extractos.parser import parse_lines
        def w(text, x0):
            return {"text": text, "x0": x0, "x1": x0 + 6.0 * len(text), "top": 100.0}
        L = [
            (1, [w(t, x) for t, x in [("Fecha", 40), ("Descripcion", 150), ("Importe", 400), ("Saldo", 500)]]),
            (1, [w(t, x) for t, x in [("01/01/2026", 40), ("PAGO", 150), ("-100.00", 400), ("900.00", 500)]]),
            (1, [w(t, x) for t, x in [("02/01/2026", 40), ("TRANSFERENCIA", 150), ("9OO.OO", 400)]]),
            (1, [w(t, x) for t, x in [("03/01/2026", 40), ("PAGO", 150), ("-200.00", 400), ("600.00", 500)]]),
        ]
        st = parse_lines(L, "")
        self.assertEqual(len(st.txns), 3)
        fila = st.txns[1]
        self.assertIn("amount_from_balance", fila.flags)
        self.assertEqual(fila.amount, D("-100.00"))
        self.assertFalse(any(f.startswith("balance_mismatch") for f in st.txns[0].flags))
        self.assertFalse(st.verified)
    def test_garbled_amount_is_never_dropped_nor_left_as_zero(self):
        from extractos.parser import parse_lines
        L = self._lines(F.mx2_statement)
        for _, ws in L:
            for w in ws:
                if w["text"] == "2,000.00": w["text"] = "2,OOO.00"
        st = parse_lines(L, "BBVA MEXICO")
        self.assertEqual(len(st.txns), 7)
        self.assertFalse(st.verified)
        # El importe no se leyo. Si hay saldos a los dos lados se deduce de la diferencia y la fila lo dice; si no,
        # queda ilegible. Lo que no puede pasar es que desaparezca ni que salga como un movimiento de cero.
        fila = st.txns[2]
        self.assertTrue("sin_prueba_monto_ilegible" in fila.flags or "amount_from_balance" in fila.flags)
        self.assertNotEqual(fila.amount, D("0.00"))
    def test_wrong_column_is_not_masked_by_sign_fix(self):
        from extractos.parser import parse_lines
        L = self._lines(F.ar_statement)      # debit/credit columns: a sign error must stay a mismatch
        for _, ws in L:
            if ws and ws[0]["text"] == "01/10/26": ws[-2]["x0"] += 70; ws[-2]["x1"] += 70
        st = parse_lines(L, "")
        self.assertFalse(st.verified)


class Exports(unittest.TestCase):
    def _st(self):
        d = tempfile.mkdtemp(); p = os.path.join(d, "m.pdf"); F.multi_statement(p)
        return parse_pdf(p)
    def test_split_csv(self):
        import csv, io
        from extractos.export import to_csv_split
        rows = list(csv.DictReader(io.StringIO(to_csv_split(self._st()))))
        self.assertEqual(rows[0]["debito"], "1500.00"); self.assertEqual(rows[0]["credito"], "")
        self.assertEqual(rows[1]["credito"], "20000.00"); self.assertEqual(rows[2]["moneda"], "USD")
    def test_ofx_structure(self):
        from extractos.export import to_ofx
        x = to_ofx(self._st())
        self.assertEqual(x.count("<STMTTRNRS>"), 2); self.assertEqual(x.count("<STMTTRN>"), 4)
        self.assertIn("<CURDEF>ARS", x); self.assertIn("<CURDEF>USD", x)
        self.assertIn("<TRNAMT>-1500.00", x); self.assertIn("<DTPOSTED>20261103", x)
        self.assertEqual(len({l for l in x.splitlines() if l.startswith("<FITID>")}), 4)   # unique ids
        self.assertIn("<LEDGERBAL><BALAMT>68500.00", x)
    def test_ofx_escapes_and_unknown_currency(self):
        from extractos.export import to_ofx
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); F.es_statement(p)
        st = parse_pdf(p); st.txns[0].description = "A&B <X>"
        x = to_ofx(st); self.assertIn("A&amp;B &lt;X&gt;", x); self.assertIn("<CURDEF>XXX", x)
    def test_qif(self):
        from extractos.export import to_qif
        q = to_qif(self._st()); self.assertTrue(q.startswith("!Type:Bank")); self.assertEqual(q.count("^"), 4)
        self.assertIn("D11/03/2026", q); self.assertIn("T-1500.00", q)


if __name__ == "__main__":
    unittest.main()


class DayOnly(unittest.TestCase):
    def _run(self, glued):
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); F.dayonly_statement(p, glued)
        return parse_pdf(p)
    def test_glued_and_plain_header(self):
        for glued in (True, False):
            st = self._run(glued)
            self.assertTrue(st.verified, glued)
            self.assertEqual([str(t.date) for t in st.txns], ["2026-07-03", "2026-07-11", "2026-07-28"])
            self.assertEqual(str(st.closing), "1450.00")
    def test_nacional_is_not_nacion(self):
        self.assertNotEqual(self._run(False).bank, "Nación")


class English(unittest.TestCase):
    def _run(self, op):
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); F.english_statement(p, op)
        return parse_pdf(p)
    def test_opening_and_trailing_minus(self):
        st = self._run(True)
        self.assertTrue(st.verified)
        self.assertEqual([str(t.amount) for t in st.txns], ["-350.00", "1000.00"])
        self.assertEqual(str(st.txns[0].balance), "-50.00")
    def test_without_opening_signs_come_from_columns(self):
        self.assertEqual([str(t.amount) for t in self._run(False).txns], ["-350.00", "1000.00"])


class Sections(unittest.TestCase):
    def _run(self, **kw):
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); F.sections_statement(p, **kw)
        return parse_pdf(p)
    def test_sign_by_heading_proven_by_totals(self):
        st = self._run()
        self.assertTrue(st.verified)
        got = sorted((str(t.date), str(t.amount)) for t in st.txns)
        self.assertEqual(got, [("2026-12-07", "1000.00"), ("2026-12-08", "-300.00"), ("2026-12-20", "-150.00"), ("2027-01-03", "50.00")])
    def test_wrong_total_is_not_verified(self):
        st = self._run(total_out="451,00")
        self.assertFalse(st.verified)


class TablaConTotal(unittest.TestCase):
    """Filas sin saldo propio que suman el total impreso de su tabla: nivel propio, nunca fila por fila."""
    def _run(self, **kw):
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); F.tabla_con_total_statement(p, **kw)
        return parse_pdf(p)
    def test_las_filas_que_suman_el_total_de_su_tabla_tienen_nivel_propio(self):
        st = self._run()
        self.assertEqual(st.proof_level, "por_total_seccion")
        self.assertFalse(st.verified)                       # por total no es fila por fila, aunque sume perfecto
        self.assertEqual(st.row_counts()["por_total_seccion"], 4)
        self.assertEqual([str(t.amount) for t in st.txns],
                         ["1437344.13", "1367058.18", "3200000.00", "73384.13"])
        self.assertTrue(any("no queda verificado fila por fila" in w for w in st.warnings))
    def test_la_suma_se_toma_del_total_impreso_no_al_reves(self):
        # con el total cambiado en un centavo las filas no se prueban: no hay saldo ni otro total que las sostenga
        st = self._run(total="6.077.786,45")
        self.assertEqual(st.proof_level, "sin_prueba")
        self.assertTrue(all("cubierto_por_total_seccion" not in t.flags for t in st.txns))
        self.assertTrue(any("no suma su total impreso" in w for w in st.warnings))
    def test_una_sola_fila_no_se_prueba_por_el_total(self):
        st = self._run(filas=[("02/09/24", "VALERI N Y BERTINO", "1.437.344,13")], total="1.437.344,13")
        self.assertEqual(st.proof_level, "sin_prueba")     # el total repite el importe de la fila: no prueba asociación
        self.assertTrue(any("tabla de una sola fila" in w for w in st.warnings), st.warnings)


class HoraEnElDetalle(unittest.TestCase):
    """'19/ENE 09:15 Red:CREDICOOP Term:832151' es el detalle del movimiento de arriba, no un movimiento sin importe."""
    def _run(self):
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); truth, opening = F.hora_detalle_statement(p)
        return parse_pdf(p), truth
    def test_la_hora_del_detalle_no_es_un_movimiento_nuevo(self):
        st, truth = self._run()
        self.assertEqual(len(st.txns), len(truth))            # sin la fila fantasma de importe 0,00
        self.assertEqual([t.amount for t in st.txns], [amt for _, amt, _ in truth])
        self.assertTrue(st.txns[0].description.endswith("Term:832151"), st.txns[0].description)
        self.assertTrue(st.verified, st.warnings)


class FechaEnSuColumna(unittest.TestCase):
    """La fecha no abre el renglon: viene despues de la cuenta, la narrativa y la referencia."""
    def _run(self):
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); F.fecha_en_columna_statement(p)
        return parse_pdf(p)
    def test_la_fecha_en_su_columna_abre_el_movimiento(self):
        st = self._run()
        self.assertEqual(len(st.txns), 3)                       # antes: cero movimientos, la fecha no estaba al principio
        self.assertEqual([str(t.amount) for t in st.txns], ["115217.00", "168913.00", "-4050000.00"])
        self.assertTrue(st.verified, st.warnings)
        self.assertEqual(st.txns[2].description, "5629 TRANSF SOL X HSBCNET A2000 09004")
    def test_lo_que_esta_a_la_derecha_del_saldo_no_es_descripcion(self):
        st = self._run()
        for t in st.txns:
            self.assertNotIn("10:0", t.description)              # la columna Hora no se cuela en la descripcion
            self.assertNotIn("01/03/2016", t.description)        # ni la fecha, que ya se leyo como fecha


class Footers(unittest.TestCase):
    def _run(self, **kw):
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); truth, opening = F.footer_statement(p, **kw)
        return parse_pdf(p), truth, opening
    def test_running_footer_is_not_part_of_the_description(self):
        st, truth, opening = self._run()
        # este extracto inventado imprime los importes sin signo: el saldo los confirma, nivel signo_del_saldo
        self.assertIn(st.proof_level, ("fila_por_fila", "signo_del_saldo"), st.warnings)
        self.assertEqual(len(st.txns), len(truth))
        self.assertEqual([t.description for t in st.txns], [desc for _, desc, _, _ in truth])
        self.assertEqual([t.amount for t in st.txns], [amt for _, _, amt, _ in truth])
        self.assertTrue(len({t.page for t in st.txns}) > 1)
    def test_a_line_repeated_on_two_pages_is_dropped_even_if_it_is_not_a_known_word(self):
        st, truth, _ = self._run(footer="Su consulta al 0800-000-0000")
        self.assertIn(st.proof_level, ("fila_por_fila", "signo_del_saldo"), st.warnings)
        self.assertEqual([t.description for t in st.txns], [desc for _, desc, _, _ in truth])


class ColumnasCorridas(unittest.TestCase):
    """Encabezado que no cae sobre los valores: los dos numeros estan, hay que asignarlos por posicion."""

    def test_sin_saldo_en_el_encabezado_el_saldo_es_el_numero_de_la_derecha(self):
        from extractos.parser import _assign
        cols = {"amount": (400, 460), "balance": (470, 520)}      # el encabezado cae sobre el numero equivocado
        am = [{"text": "-453.108,49", "x0": 400, "x1": 460},
              {"text": "15.238,11", "x0": 470, "x1": 520}]
        cells = _assign(am, {"amount": (330, 400)}, ",")          # solo hay columna de importe declarada
        self.assertEqual(cells["amount"], "-453.108,49")
        self.assertEqual(cells["balance"], "15.238,11")

    def test_sin_columnas_declaradas_sigue_ganando_el_orden(self):
        from extractos.parser import _assign
        am = [{"text": "-1.000,00", "x0": 400, "x1": 460},
              {"text": "5.000,00", "x0": 470, "x1": 520}]
        cells = _assign(am, {}, ",")
        self.assertEqual((cells["amount"], cells["balance"]), ("-1.000,00", "5.000,00"))


class ImportesSinDecimales(unittest.TestCase):
    """Bancos que imprimen importes sin parte decimal ('219', '-200000') en la columna del importe."""

    def test_un_entero_en_la_columna_del_importe_es_un_importe(self):
        from extractos.parser import _row_amounts
        cols = {"amount": (300, 380), "balance": (400, 480)}
        ws = [{"text": "31/12/2024", "x0": 40, "x1": 110},
              {"text": "Traspaso", "x0": 120, "x1": 200},
              {"text": "219", "x0": 330, "x1": 370},
              {"text": "236588,35", "x0": 405, "x1": 478}]
        self.assertEqual([w["text"] for w in _row_amounts(ws, cols)], ["219", "236588,35"])

    def test_un_importe_con_un_solo_decimal_tambien(self):
        from extractos.parser import _row_amounts
        cols = {"amount": (300, 380), "balance": (400, 480)}
        ws = [{"text": "29/08/2024", "x0": 40, "x1": 110},
              {"text": "119,7", "x0": 330, "x1": 370},
              {"text": "669898,3", "x0": 405, "x1": 478}]
        self.assertEqual([w["text"] for w in _row_amounts(ws, cols)], ["119,7", "669898,3"])

    def test_un_entero_fuera_de_las_columnas_no_es_importe(self):
        from extractos.parser import _row_amounts
        cols = {"amount": (300, 380), "balance": (400, 480)}
        ws = [{"text": "219", "x0": 120, "x1": 160},          # numero de referencia, no importe
              {"text": "236588,35", "x0": 405, "x1": 478}]
        self.assertEqual([w["text"] for w in _row_amounts(ws, cols)], ["236588,35"])


class VariasColumnasDeSaldo(unittest.TestCase):
    """Encabezados con mas de una columna de saldo: gana la del saldo de la cuenta, no la de garantia."""

    def _words(self, textos):
        return [{"text": t, "x0": 100 * i, "x1": 100 * i + 80, "top": 0} for i, t in enumerate(textos)]

    def test_gana_saldo_total_sobre_saldo_en_garantia(self):
        from extractos.parser import _header_kinds
        k = _header_kinds(self._words(["Fechas", "Descripción", "Referencia", "Abonos", "Cargos", "Movimiento",
                                       "garantia", "Saldo", "en", "garantia", "Saldo", "disponible", "Saldo", "total"]))
        self.assertEqual(k["balance"]["text"], "Saldo")
        self.assertIn(k["balance"]["x0"], (100 * 10, 100 * 12))   # 'Saldo disponible' o 'Saldo total', nunca la de garantia
        self.assertEqual(k["debit"]["text"], "Cargos")
        self.assertEqual(k["credit"]["text"], "Abonos")

    def test_no_gana_saldo_anterior(self):
        from extractos.parser import _header_kinds
        k = _header_kinds(self._words(["Fecha", "Concepto", "Importe", "Saldo", "anterior", "Saldo", "actual"]))
        self.assertEqual(k["balance"]["x0"], 100 * 5)     # la de 'Saldo actual'


class SignoDelSaldo(unittest.TestCase):
    """Extracto que no imprime el signo en ningun renglon: el importe se prueba contra el saldo, el signo no."""

    def _run(self):
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); truth, opening = F.footer_statement(p)
        return parse_pdf(p), truth

    def test_nivel_propio_y_nunca_verificado(self):
        st, truth = self._run()
        self.assertEqual(st.proof_level, "signo_del_saldo")
        self.assertFalse(st.verified)
        self.assertEqual([t.amount for t in st.txns], [amt for _, _, amt, _ in truth])

    def test_el_resumen_cuenta_las_filas_de_cada_nivel(self):
        st, _ = self._run()
        c = st.row_counts()
        self.assertEqual(c["signo_del_saldo"], len(st.txns))
        self.assertEqual(c["verificadas"], 0)
        self.assertEqual(c["sin_prueba"] + c["otras"], 0)


class Locales(unittest.TestCase):
    def test_month_names_in_several_languages_and_orders(self):
        from extractos.numbers import parse_date
        self.assertEqual(str(parse_date("Mar 1", 2026)), "2026-03-01")      # month first
        self.assertEqual(str(parse_date("1 mei", 2026)), "2026-05-01")      # Dutch
        self.assertEqual(str(parse_date("01 Jun", 2026)), "2026-06-01")
        self.assertEqual(str(parse_date("3 März 2026")), "2026-03-03")      # German
        self.assertEqual(str(parse_date("2026/05/01")), "2026-05-01")       # slashes
        self.assertIsNone(parse_date("MAY 2026", 2026))                     # not a day
    def test_space_thousands_and_whole_number_amounts(self):
        from extractos.numbers import looks_like_amount, parse_amount, as_decimal_amount, INT_AMOUNT_RE
        self.assertTrue(looks_like_amount("1 554,17"))
        self.assertEqual(parse_amount("1 554,17", ","), D("1554.17"))
        self.assertTrue(INT_AMOUNT_RE.match("194,453"))
        self.assertEqual(parse_amount(as_decimal_amount("194,453"), "."), D("194453"))
        self.assertEqual(parse_amount(as_decimal_amount("1,091,750-"), "."), D("-1091750"))
        self.assertFalse(looks_like_amount("12.345"))                       # no decimals: not an amount by default


class Layouts(unittest.TestCase):
    def test_period_line_and_debit_balance_marker(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "uk.pdf"); truth, opening = F.uk_like_statement(p)
            st = parse_pdf(p)
            self.assertEqual(len(st.txns), len(truth))                      # the period line is not a movement
            self.assertEqual([t.amount for t in st.txns], [amt for _, _, amt, _ in truth])
            self.assertEqual([t.balance for t in st.txns], [bal for _, _, _, bal in truth])
            self.assertTrue(st.verified, st.warnings)
    def test_credit_card_charges_printed_positive_are_flipped(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cc.pdf"); truth = F.us_card_statement(p)
            st = parse_pdf(p)
            self.assertEqual([t.amount for t in st.txns], [amt for _, _, amt in truth])
            self.assertIn("signo_convencion_tarjeta", st.txns[0].flags)
            self.assertFalse(st.verified)
    def test_space_thousands_separator(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "fr.pdf"); truth = F.fr_like_statement(p)
            st = parse_pdf(p)
            self.assertEqual([t.amount for t in st.txns], [amt for _, _, amt in truth])
    def test_slash_and_valor_headings(self):
        from extractos.parser import _header_kinds
        def w(text, x=0.0):
            return {"text": text, "x0": x, "x1": x + 40.0}
        hsbc = _header_kinds([w("Día", 60), w("Descripción", 77), w("Retiro/Cargo", 350),
                              w("Depósito/Abono", 420), w("Saldo", 520)])
        self.assertEqual({k for k in hsbc}, {"date", "desc", "debit", "credit", "balance"})
        co = _header_kinds([w("FECHA", 40), w("DESCRIPCION", 90), w("VALOR", 380), w("SALDO", 470)])
        self.assertIn("amount", co)                        # 'VALOR' is the amount column
        es = _header_kinds([w("Fecha", 40), w("Fecha valor", 120), w("Descripción", 200), w("Saldo", 500)])
        self.assertNotIn("amount", es)                     # 'fecha valor' is a date, not an amount

    def test_japanese_and_dutch_headings_are_recognised(self):
        from extractos.parser import _header_kinds
        def w(text, x=0.0):
            return {"text": text, "x0": x, "x1": x + 20.0}
        jp = _header_kinds([w("日付", 40), w("摘要", 110), w("お支払金額", 355), w("お預り金額", 435), w("差引残高", 524)])
        self.assertEqual({k for k in jp}, {"date", "desc", "debit", "credit", "balance"})
        uk = _header_kinds([w("Date", 40), w("Payment", 95), w("details", 135), w("Paid", 364), w("out", 386),
                            w("Paid", 450), w("in", 471), w("Balance", 525)])
        self.assertIn("debit", uk)
        self.assertIn("credit", uk)
        self.assertIn("desc", uk)


class Descriptions(unittest.TestCase):
    def test_description_printed_above_a_reference_row(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.pdf"); truth, opening = F.desc_above_statement(p)
            st = parse_pdf(p)
            self.assertTrue(st.verified, st.warnings)
            self.assertEqual([t.description for t in st.txns], [desc for _, desc, _, _ in truth])
            self.assertEqual([t.amount for t in st.txns], [amt for _, _, amt, _ in truth])
            self.assertIn("desc_linea_previa", st.txns[0].flags)
    def test_amount_printed_below_a_balance_only_row(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "b.pdf"); truth, opening = F.balance_then_amount_statement(p)
            st = parse_pdf(p)
            self.assertEqual([t.amount for t in st.txns], [amt for _, _, amt, _ in truth])
            self.assertEqual([t.description for t in st.txns], [desc for _, desc, _, _ in truth])
            self.assertEqual([t.balance for t in st.txns], [bal for _, _, _, bal in truth])


class FailSafe(unittest.TestCase):
    def _garbled(self):
        import pdfplumber
        from extractos.parser import _lines, parse_lines
        d = tempfile.mkdtemp(); p = os.path.join(d, "s.pdf"); F.es_statement(p)
        with pdfplumber.open(p) as pdf:
            L = _lines(pdf)
        for _, ws in L:
            if ws and ws[0]["text"] == "05/10/2026":
                ws[-2]["text"] = "12O,00"
        return parse_lines(L, "")
    def test_amount_deduced_from_the_balance_blocks_verification(self):
        """El monto deducido del saldo puede tapar una fila que no se leyó: no se da por verificado."""
        st = self._garbled()
        self.assertFalse(st.verified)
        self.assertTrue(any("deducido del saldo" in w for w in st.warnings), st.warnings)
        self.assertTrue(any("amount_from_balance" in t.flags for t in st.txns))


class Cli(unittest.TestCase):
    def test_la_linea_dice_por_que_no_quedo_verificado(self):
        """'prueba=fila_por_fila verificado=False' sin motivo se lee como que el programa no se decide."""
        from datetime import date
        from decimal import Decimal as D
        from extractos.__main__ import motivo_sin_verificar
        from extractos.model import Statement, Txn
        fila = Txn(date(2026, 10, 3), "PAGO", D("-10.00"), D("90.00"))
        ok = Statement("X", ",", D("100.00"), D("90.00"), [fila])
        self.assertEqual(motivo_sin_verificar(ok), "")                      # verificado: no hay motivo que decir
        con_aviso = Statement("X", ",", D("100.00"), D("90.00"), [fila], warnings=["una advertencia"])
        self.assertEqual(motivo_sin_verificar(con_aviso), " motivo=advertencia")
        vacio = Statement("X", ",", None, None, [])
        self.assertEqual(motivo_sin_verificar(vacio), " motivo=sin_movimientos")
        marcada = Statement("X", ",", D("100.00"), D("90.00"),
                            [Txn(date(2026, 10, 3), "PAGO", D("-10.00"), D("90.00"), flags=["sin_prueba"])])
        self.assertEqual(motivo_sin_verificar(marcada), " motivo=fila_marcada")

    def test_not_a_pdf_is_a_clean_error(self):
        from extractos.__main__ import main
        d = tempfile.mkdtemp(); p = os.path.join(d, "x.pdf"); open(p, "w").write("<html>no</html>")
        self.assertEqual(main([p]), 1)
        self.assertEqual(main([os.path.join(d, "missing.pdf")]), 1)


class Descending(unittest.TestCase):
    def test_newest_first_rollover(self):
        from datetime import date
        from extractos.parser import _fix_years
        rows = [{"noyear": True, "date": date(2027, m, d)} for m, d in [(1, 3), (1, 2), (12, 30), (12, 28)]]
        _fix_years(rows, {"2027": 3})
        self.assertEqual([str(r["date"]) for r in rows], ["2027-01-03", "2027-01-02", "2026-12-30", "2026-12-28"])
    def test_ascending_still_works_and_flat_untouched(self):
        from datetime import date
        from extractos.parser import _fix_years
        rows = [{"noyear": True, "date": date(2027, m, 1)} for m in (3, 4, 5)]
        _fix_years(rows, {"2027": 3})
        self.assertEqual([r["date"].year for r in rows], [2027] * 3)


class RealWorldLayout(unittest.TestCase):
    """Traits that only show up on statements printed by a real bank, not by this repo's own generator."""

    def test_unicode_minus(self):
        self.assertEqual(parse_amount("\u221222.572,72", ","), D("-22572.72"))
        self.assertTrue(looks_like_amount("\u221210.499,55"))

    def test_tracked_header_unicode_minus_and_tail_after_closing(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.pdf")
            truth, opening = F.tracked_header_statement(p)
            st = parse_pdf(p)
            self.assertEqual(len(st.txns), len(truth), [t.description for t in st.txns])
            for t, (ds, amt, bal) in zip(st.txns, truth):
                self.assertEqual(t.amount, amt, (t.description, t.amount, amt))
            self.assertEqual(st.opening, opening)
            self.assertEqual(st.closing, truth[-1][2])
            self.assertTrue(st.verified, st.warnings)
            self.assertFalse(any("SINTETICO TAIL" in t.description for t in st.txns))
            self.assertFalse(any(t.description.startswith("0076132") for t in st.txns))


class PerfilesNoValidados(unittest.TestCase):
    """Perfiles escritos desde el layout que declara un repo público (MIT), no desde un PDF del banco.
    El PDF de cada test es SINTÉTICO: se dibuja con ese mismo layout declarado. Prueban que el parser
    mapea las columnas declaradas, no inventa filas y cierra contra un saldo. NO prueban que el banco
    esté soportado: eso necesita un PDF emitido por el banco."""

    def _parse(self, slug, **kw):
        from extractos import profiles as P
        prof = P.get(slug)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.pdf")
            truth, opening = F.profile_statement(path, prof)
            st = parse_pdf(path, **kw)
            return prof, truth, opening, st

    def check(self, slug, sin_perfil_no_cierra):
        prof, truth, opening, st = self._parse(slug)
        self.assertFalse(prof["validated"], "sin PDF real del banco el perfil no puede estar validado")
        self.assertEqual(st.profile, slug)                  # se elige por el banco que detecta el PDF
        self.assertFalse(st.profile_validated)
        self.assertEqual(len(st.txns), len(truth), [t.description for t in st.txns])
        for t, (ds, amt, bal) in zip(st.txns, truth):
            self.assertEqual(t.amount, amt, t.description)
            self.assertEqual(t.balance, bal, t.description)
        self.assertEqual(st.opening, opening)
        self.assertEqual(st.closing, truth[-1][2])
        self.assertTrue(st.verified, st.warnings)
        self.assertTrue(all("perfil_no_validado" in t.flags for t in st.txns))
        self.assertFalse(any("FUERA DE TABLA" in t.description for t in st.txns))
        self.assertFalse(any("TRANSPORTE" in t.description for t in st.txns))
        if sin_perfil_no_cierra:                            # el perfil es lo que cambia el resultado
            _, _, _, sin = self._parse(slug, profile=False)
            self.assertFalse(sin.verified, "sin el perfil este PDF sintético no debería cerrar")

    def test_sintetico_galicia_no_inventa_filas_y_cierra(self): self.check("galicia", True)
    def test_sintetico_santander_no_inventa_filas_y_cierra(self): self.check("santander", True)
    def test_sintetico_macro_no_inventa_filas_y_cierra(self): self.check("macro", True)
    def test_sintetico_nacion_no_inventa_filas_y_cierra(self): self.check("nacion", False)

    def test_sintetico_encabezado_declarado_define_las_columnas(self):
        from extractos import profiles as P
        from extractos.parser import _profile_cols
        for slug, prof in P.PROFILES.items():
            ws, x = [], 20
            for kind, name in prof["columns"]:
                for word in name.split():          # 'Saldo en cuenta' son tres palabras en el PDF
                    ws.append({"text": word, "x0": x, "x1": x + 40})
                    x += 45
                x += 25
            cols = _profile_cols(ws, prof)
            self.assertIsNotNone(cols, slug)
            for kind, _ in prof["columns"]:
                if kind in ("date", "desc", "debit", "credit", "balance"):
                    self.assertIn(kind, cols, (slug, kind))
            self.assertNotIn("ref", cols)
            self.assertNotIn("skip", cols)


class PeriodSummary(unittest.TestCase):
    """Una tabla de periodos ('Mes | Saldo inicial | Depósitos | Retiros | Saldo final') no es una lista de
    movimientos: sus renglones son meses, no operaciones. Leerlos como movimientos inventaba trece filas en el
    estado de cuenta de casa de bolsa de Monex, que no trae ni un movimiento."""

    @staticmethod
    def _w(text, x0):
        return {"text": text, "x0": x0, "x1": x0 + 6.0 * len(text), "top": 100.0}

    def _lines(self, head):
        out = [(1, [self._w(t, x) for t, x in head])]
        for mes, vals in [("ENERO", ("0.00", "0.00", "0.00", "0.00")),
                          ("JUNIO", ("4,703,334.53", "2,297,603.98", "0.00", "7,041,887.78")),
                          ("JULIO", ("7,041,887.78", "2,114,009.80", "4,617,198.22", "4,587,769.70"))]:
            ws = [self._w("01", 40), self._w(mes, 70), self._w("2025", 120)]
            ws += [self._w(v, 260 + 100 * i) for i, v in enumerate(vals)]
            out.append((1, ws))
        return out

    def test_month_rows_are_not_movements(self):
        from extractos.parser import parse_lines
        head = [("Mes", 40), ("Saldo", 120), ("inicial", 175), ("Depósitos", 260), ("Retiros", 360),
                ("Saldo", 450), ("final", 505)]
        st = parse_lines(self._lines(head), "Banco Monex")
        self.assertEqual(len(st.txns), 0)
        self.assertEqual(st.proof_level, "sin_prueba")
        self.assertTrue(any("no se encontró una lista de movimientos" in w for w in st.warnings))

    def test_the_same_rows_under_a_movements_header_are_read(self):
        from extractos.parser import parse_lines
        head = [("Fecha", 40), ("Concepto", 120), ("Importe", 260), ("Saldo", 450)]
        st = parse_lines(self._lines(head), "Banco Monex")
        self.assertEqual(len(st.txns), 3)


class MesSinMovimientos(unittest.TestCase):
    """Un mes sin movimientos trae la tabla vacía y, debajo, la sección 'Cargos objetados por el cliente' con el
    renglón de relleno 'Sin cargos | No aplica | 0.00'. Ese renglón no es un movimiento: si entra, el extracto queda
    dado por verificado con una fila inventada."""

    @staticmethod
    def _w(text, x0):
        return {"text": text, "x0": x0, "x1": x0 + 6.0 * len(text), "top": 100.0}

    def _lines(self, cierre):
        return [
            (1, [self._w(t, x) for t, x in [("Saldo", 55), ("inicial", 100), ("0.00", 519)]]),
            (1, [self._w(t, x) for t, x in [("Fecha", 55), ("Referencia", 131), ("Descripción", 244),
                                            ("Retiros", 362), ("Depósitos", 427), ("Saldo", 510)]]),
            (1, [self._w(t, x) for t, x in [("Suma", 55), ("de", 78), ("retiros", 89), ("y", 114),
                                            ("depósitos", 120), ("0.00", 389), ("0.00", 459)]]),
            (1, [self._w(t, x) for t, x in cierre]),
            (1, [self._w(t, x) for t, x in [("Cargos", 232), ("objetados", 265), ("por", 311), ("el", 327),
                                            ("cliente", 338)]]),
            (1, [self._w(t, x) for t, x in [("Fecha", 45), ("Referencia", 171), ("Descripción", 339),
                                            ("Importe", 496)]]),
            (1, [self._w(t, x) for t, x in [("30/04/2025", 35), ("Sin", 160), ("cargos", 174), ("No", 270),
                                            ("aplica", 282), ("0.00", 514)]]),
        ]

    def test_el_relleno_de_cargos_objetados_no_es_un_movimiento(self):
        from extractos.parser import parse_lines
        cierre = [("Saldo", 55), ("a", 78), ("fecha", 84), ("de", 106), ("corte", 117), ("0.00", 519)]
        st = parse_lines(self._lines(cierre), "Banca Mifel")
        self.assertEqual(len(st.txns), 0)
        # el extracto sí trae su tabla de movimientos: viene vacía, y el aviso lo dice con esas palabras
        self.assertTrue(any("tabla de movimientos vacía" in w for w in st.warnings), st.warnings)


class SaldoInicial(unittest.TestCase):
    """El saldo inicial es el importe de su etiqueta, no siempre el último del renglón."""

    @staticmethod
    def _w(text, x0):
        return {"text": text, "x0": x0, "x1": x0 + 6.0 * len(text), "top": 100.0}

    def _lines(self, fila):
        return [
            (1, [self._w(t, x) for t, x in fila]),
            (1, [self._w(t, x) for t, x in [("Fecha", 40), ("Descripción", 150), ("Depósito", 400),
                                            ("Retiro", 480), ("Saldo", 560)]]),
            (1, [self._w(t, x) for t, x in [("01/08/2025", 40), ("PAGO", 150), ("1,000.00", 420), ("9,000.00", 560)]]),
        ]

    def test_importe_pegado_a_la_etiqueta(self):
        from extractos.parser import parse_lines
        fila = [("Saldo", 40), ("inicial", 70), ("de$34,732,400.28", 120), ("Otros", 468),
                ("cargos", 489), ("$21,182,751.47", 515)]
        st = parse_lines(self._lines(fila), "Banco Santander")
        self.assertEqual(st.opening, D("34732400.28"))

    def test_importes_seguidos_son_columnas_y_manda_el_ultimo(self):
        from extractos.parser import parse_lines
        fila = [("Saldo", 467), ("inicial:", 487), ("0.00", 595), ("988.40", 665), ("988.40", 742)]
        st = parse_lines(self._lines(fila), "Banco Monex")
        self.assertEqual(st.opening, D("988.40"))


class ResumenDeDosCuentas(unittest.TestCase):
    """El resumen imprime dos cuentas antes del detalle. El detalle se controla contra el saldo inicial y el cierre
    de su cuenta; si no se pueden separar, el archivo se rechaza con el motivo escrito."""

    @staticmethod
    def _w(text, x0):
        return {"text": text, "x0": x0, "x1": x0 + 6.0 * len(text), "top": 100.0}

    def _lines(self, saldo_fila, cierre_cuenta1="86.346,66"):
        return [
            (1, [self._w(t, x) for t, x in [("Saldo", 40), ("inicial", 70), ("86.339,23", 120)]]),
            (1, [self._w(t, x) for t, x in [("Saldo", 40), ("final", 70), (cierre_cuenta1, 110)]]),
            (1, [self._w(t, x) for t, x in [("Saldo", 40), ("inicial", 70), ("0,00", 120)]]),          # segunda cuenta
            (1, [self._w(t, x) for t, x in [("Saldo", 40), ("final", 70), ("0,00", 100)]]),
            (1, [self._w(t, x) for t, x in [("Saldo", 40), ("final", 70), ("del", 110), ("periodo", 130),
                                            ("anterior", 190), ("86.339,23", 260)]]),                  # vuelve a la primera
            (1, [self._w(t, x) for t, x in [("Fecha", 40), ("Descripción", 150), ("Depósito", 400),
                                            ("Retiro", 470), ("Saldo", 560)]]),
            (1, [self._w(t, x) for t, x in [("03/11/2025", 40), ("PAGO", 150), ("7,43", 420), (saldo_fila, 560)]]),
        ]

    def test_el_detalle_cierra_contra_el_cierre_de_su_cuenta(self):
        from extractos.parser import parse_lines
        st = parse_lines(self._lines("86.346,66"), "Banco Santander")
        self.assertEqual(len(st.txns), 1)
        self.assertEqual(st.proof_level, "fila_por_fila")
        self.assertEqual(st.closing, D("86346.66"))
        self.assertTrue(any("más de una cuenta" in w for w in st.warnings))

    def test_si_no_se_pueden_separar_se_rechaza_con_el_motivo(self):
        from extractos.parser import parse_lines
        # la fila cierra contra 99.999,00, que no es el cierre impreso de ninguna de las dos cuentas
        st = parse_lines(self._lines("99.999,00", cierre_cuenta1="98.000,00"), "Banco Santander")
        self.assertNotEqual(st.proof_level, "fila_por_fila")
        self.assertTrue(any("no es el del detalle" in w and "se queda con el del detalle" in w for w in st.warnings),
                        st.warnings)
        self.assertEqual(st.closing, D("99999.00"))     # el cierre del detalle, no el del resumen


class FechaPegadaAReferencia(unittest.TestCase):
    """'07-FEB-25002601002502070000643528': la fecha pegada a una referencia numérica no se leía y la fila se
    perdía (Banorte 02 y 03/2025 mostraban dos de sus tres movimientos y el saldo no cerraba)."""

    def test_parte_la_fecha_cuando_atras_vienen_digitos(self):
        from extractos.parser import _split_glued_date
        ws = [{"text": "07-FEB-25002601002502070000643528", "x0": 40, "x1": 240, "top": 100.0}]
        self.assertEqual([w["text"] for w in _split_glued_date(ws)],
                         ["07-FEB-25", "002601002502070000643528"])

    def test_no_parte_una_fecha_pegada_a_un_importe(self):
        from extractos.parser import _split_glued_date
        ws = [{"text": "07-FEB-25755,377.00", "x0": 40, "x1": 200, "top": 100.0}]
        self.assertEqual([w["text"] for w in _split_glued_date(ws)], ["07-FEB-25755,377.00"])


class EncabezadoCorrido(unittest.TestCase):
    """Una tabla nueva con las columnas corridas y sin columna de saldo (Credicoop cambia de tabla en cada
    sección): el encabezado nuevo manda y no hereda la columna de saldo de la tabla de arriba, que si no se come
    el importe de la fila."""

    @staticmethod
    def _w(text, x0):
        return {"text": text, "x0": x0, "x1": x0 + 6.0 * len(text), "top": 100.0}

    def _lines(self):
        return [
            (1, [self._w(t, x) for t, x in [("Fecha", 31), ("Descripción", 178), ("Débito", 363),
                                            ("Crédito", 458), ("Saldo", 564)]]),
            (1, [self._w(t, x) for t, x in [("02/01/24", 25), ("SALDO", 73), ("INICIAL", 120),
                                            ("288.183,33", 560)]]),
            (1, [self._w(t, x) for t, x in [("Fecha", 31), ("Referencia", 242), ("Débito", 432),
                                            ("Crédito", 537)]]),
            (1, [self._w(t, x) for t, x in [("02/01/24", 25), ("SOSTEN", 73), ("MUTUO", 110), ("011−000", 321),
                                            ("861189", 363), ("80.000,00", 553)]]),
        ]

    def test_el_encabezado_corrido_manda_y_no_hereda_el_saldo(self):
        from extractos.parser import parse_lines
        st = parse_lines(self._lines(), "")
        fila = [t for t in st.txns if "SOSTEN" in (t.description or "")]
        self.assertEqual(len(fila), 1, [(t.description, t.amount) for t in st.txns])
        self.assertEqual(fila[0].amount, D("80000.00"))


class PeriodoImpreso(unittest.TestCase):
    """Un extracto sin movimientos no tiene fechas en las filas: el periodo esta en la cabecera del documento."""

    def _st(self, lines):
        from tests.test_realworld import _l
        from extractos.parser import parse_lines
        return parse_lines([(1, _l(("ESTADO", 40), ("DE", 90), ("CUENTA", 120)))] + lines)

    def test_periodo_en_la_cabecera(self):
        from tests.test_realworld import _l
        from datetime import date
        st = self._st([(1, _l(("Periodo", 40), ("DEL", 90), ("01/11/2024", 130), ("AL", 210),
                               ("30/11/2024", 240)))])
        self.assertEqual(st.txns, [])
        self.assertEqual(st.periodo_impreso, (date(2024, 11, 1), date(2024, 11, 30)))
        self.assertEqual(st.periodo, "noviembre 2024")

    def test_periodo_con_dia_mes_ano_en_tres_partes(self):
        """Actinver imprime 'Periodo: Del 01/SEP/2024 al 30/SEP/2024': la fecha corta con el mes en letras no la
        leia ninguno de los dos patrones anteriores y el documento se quedaba sin rango impreso."""
        from tests.test_realworld import _l
        from datetime import date
        st = self._st([(1, _l(("Periodo:", 40), ("Del", 90), ("01/SEP/2024", 120), ("al", 210),
                               ("30/SEP/2024", 230)))])
        self.assertEqual(st.periodo_impreso, (date(2024, 9, 1), date(2024, 9, 30)))

    def test_periodo_con_meses_en_letras(self):
        from tests.test_realworld import _l
        from datetime import date
        st = self._st([(1, _l(("PERIODO", 40), ("Del", 100), ("1", 130), ("Junio", 145), ("2025", 190),
                               ("al", 240), ("30", 260), ("junio", 275), ("2025", 320)))])
        self.assertEqual(st.periodo_impreso, (date(2025, 6, 1), date(2025, 6, 30)))

    def test_con_filas_el_periodo_impreso_no_se_usa(self):
        """Credicoop imprime un 'PERIODO DEL 27/09/24 AL 29/09/24' que no es el del extracto: con filas
        mandan las fechas de las filas y ese dato no se guarda."""
        from tests.test_realworld import _l
        st = self._st([(1, _l(("PERIODO", 40), ("DEL", 100), ("27/09/24", 140), ("AL", 200), ("29/09/24", 230))),
                       (1, _l(("FECHA", 40), ("DESCRIPCION", 120), ("IMPORTE", 300), ("SALDO", 400))),
                       (1, _l(("02/09/24", 40), ("DEPOSITO", 120), ("1.000,00", 300), ("1.000,00", 400)))])
        self.assertEqual(len(st.txns), 1)
        self.assertIsNone(st.periodo_impreso)
        self.assertEqual(st.periodo, "septiembre 2024")


RANGO = (date(2024, 9, 1), date(2024, 9, 30))     # 'Del 01/SEP/2024 al 30/SEP/2024', como lo imprime Actinver


class FechaPorPeriodo(unittest.TestCase):
    """El rango impreso decide el orden de la fecha cuando los dos ordenes dan una fecha valida."""

    def test_mes_dia_con_periodo_de_septiembre(self):
        from datetime import date
        from extractos.parser import _fecha_por_periodo
        # Actinver: el detalle imprime mes/dia ('09/13' = 13 de septiembre) en un extracto de septiembre
        self.assertEqual(_fecha_por_periodo("09/13", 2024, False, RANGO), date(2024, 9, 13))
        # '09/03' es valido en los dos ordenes: gana el que cae en el periodo
        self.assertEqual(_fecha_por_periodo("09/03", 2024, False, RANGO), date(2024, 9, 3))
        # y el anexo del mismo documento imprime dia/mes: ahi el orden que cae en el periodo es el otro
        self.assertEqual(_fecha_por_periodo("03/09/24", 2024, False, RANGO), date(2024, 9, 3))

    def test_sin_periodo_no_se_toca_el_orden_del_documento(self):
        from datetime import date
        from extractos.parser import _fecha_por_periodo
        self.assertEqual(_fecha_por_periodo("09/03", 2024, False, None), date(2024, 3, 9))
        self.assertEqual(_fecha_por_periodo("09/03", 2024, True, None), date(2024, 9, 3))

    def test_un_renglon_que_el_orden_equivocado_perdia(self):
        """Con el orden equivocado '09/13' no es una fecha y el movimiento se perdia sin aviso."""
        from datetime import date
        from extractos.parser import _fecha_por_periodo
        self.assertIsNone(_fecha_por_periodo("09/13", 2024, False, None))
        self.assertEqual(_fecha_por_periodo("09/13", 2024, False, RANGO), date(2024, 9, 13))


class TotalDeLaTabla(unittest.TestCase):
    """El total de una tabla se imprime una vez; los cuadros de resumen de la cuenta siguiente no lo pisan."""

    def test_el_total_de_la_tabla_no_lo_pisa_el_resumen_de_la_cuenta_siguiente(self):
        from tests.test_realworld import _l
        from extractos.parser import parse_lines
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCIÓN", 120), ("CARGOS", 300), ("ABONOS", 380))),
            (1, _l(("06/12/2024", 40), ("TRASPASO", 120), ("1.000,00", 300))),
            (1, _l(("06/12/2024", 40), ("SPEI", 120), ("2.500,00", 300))),
            (1, _l(("Total", 40), ("de", 70), ("Movimientos", 90))),
            (1, _l(("TOTAL", 40), ("IMPORTE", 90), ("CARGOS", 160), ("3.500,00", 300),
                   ("TOTAL", 380), ("MOVIMIENTOS", 440), ("CARGOS", 520), ("2", 590))),
            # cuadro de resumen de la cuenta siguiente: no es el total de esta tabla
            (1, _l(("Total", 40), ("Comisiones", 80), ("0.00", 300))),
        ]
        st = parse_lines(lines)
        self.assertEqual(len(st.txns), 2)
        self.assertTrue(all("cubierto_por_total_seccion" in t.flags for t in st.txns), [t.flags for t in st.txns])
        self.assertEqual(st.proof_level, "por_total_seccion")
        self.assertFalse(st.verified)          # probado por el total de su tabla, nunca fila por fila


class MovimientoRepetido(unittest.TestCase):
    """Una pagina duplicada repite los movimientos con la misma fecha, importe y saldo: no son dos movimientos."""

    def test_una_pagina_repetida_no_queda_verificada(self):
        from tests.test_realworld import _l
        from extractos.parser import parse_lines
        fila = lambda d, desc, imp, saldo: (1, _l((d, 40), (desc, 120), (imp, 300), (saldo, 400)))
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCIÓN", 120), ("IMPORTE", 300), ("SALDO", 400))),
            fila("05/03/2025", "SPEI RECIBIDO", "1.000,00", "11.000,00"),
            fila("18/03/2025", "SPEI RECIBIDO", "500,00", "11.500,00"),
            # la pagina se repite: los mismos dos movimientos, con los mismos saldos
            fila("05/03/2025", "SPEI RECIBIDO", "1.000,00", "11.000,00"),
            fila("18/03/2025", "SPEI RECIBIDO", "500,00", "11.500,00"),
        ]
        st = parse_lines(lines)
        self.assertEqual(len(st.txns), 4)
        self.assertTrue(all("movimiento_repetido" in t.flags for t in st.txns), [t.flags for t in st.txns])
        self.assertFalse(st.verified)
        self.assertTrue(any("aparecen dos veces iguales" in w for w in st.warnings), st.warnings)


class SignoEnSuPropiaColumna(unittest.TestCase):
    """Banco Pichincha (Ecuador) imprime el signo como una letra suelta en su columna ('Tipo: D / C'), no pegado al
    importe. Se lee de ahi; si la columna no es de letras, no da signo y la fila lo dice."""

    def _tabla(self, tipos):
        from tests.test_realworld import _l
        lineas = [(1, _l(("FECHA", 40), ("CONCEPTO", 150), ("TIPO", 420), ("MONTO", 690), ("SALDO", 750)))]
        for (d, desc, monto, saldo), t in zip([("24/12/2024", "DEPOSITO", "10.00", "10.00"),
                                               ("23/12/2024", "TRANSFERENCIA", "4.00", "6.00")], tipos):
            lineas.append((1, _l((d, 40), (desc, 150), (t, 420), (monto, 690), (saldo, 750))))
        return lineas

    def test_la_letra_de_la_columna_da_el_signo(self):
        from extractos.parser import parse_lines
        st = parse_lines(self._tabla(["C", "D"]))
        self.assertEqual([t.amount for t in st.txns], [10, -4])
        self.assertTrue(all("sign_por_dbcr" in t.flags for t in st.txns), [t.flags for t in st.txns])
        self.assertTrue(st.verified, st.warnings)

    def test_una_columna_tipo_con_palabras_no_da_signo(self):
        """'Tipo' con palabras no es una columna de signo: la fila queda sin signo y el extracto lo dice."""
        from extractos.parser import parse_lines
        st = parse_lines(self._tabla(["CREDITO", "DEBITO"]))
        self.assertFalse(any("sign_por_dbcr" in t.flags for t in st.txns), [t.flags for t in st.txns])

    def test_el_signo_impreso_en_el_importe_manda_sobre_la_letra(self):
        """Si el importe ya trae su signo, la letra de la columna no lo pisa."""
        from tests.test_realworld import _l
        from extractos.parser import parse_lines
        lineas = [(1, _l(("FECHA", 40), ("CONCEPTO", 150), ("TIPO", 420), ("MONTO", 690), ("SALDO", 750))),
                  (1, _l(("24/12/2024", 40), ("DEPOSITO", 150), ("D", 420), ("-10.00", 690), ("10.00", 750)))]
        st = parse_lines(lineas)
        self.assertEqual([t.amount for t in st.txns], [-10])
        self.assertNotIn("sign_por_dbcr", st.txns[0].flags)


class ImporteArribaDeSuPropioRenglon(unittest.TestCase):
    """Banco Pichincha imprime cada movimiento en dos renglones: concepto, tipo y monto arriba; fecha y saldo abajo.
    El importe de arriba es el de esa fila, no el de la siguiente."""

    def _lineas(self, primera_pagina=1):
        from tests.test_realworld import _l
        return [
            (1, _l(("FECHA", 40), ("CONCEPTO", 150), ("TIPO", 420), ("MONTO", 690), ("SALDO", 750))),
            (1, _l(("SALDO", 150), ("100.00", 750))),                       # saldo inicial impreso
            (1, _l(("TRANSFERENCIA", 150), ("D", 420), ("10.00", 690))),
            (primera_pagina, _l(("24/12/2024", 40), ("SALDO", 150), ("90.00", 750))),
            (primera_pagina, _l(("DEPOSITO", 150), ("C", 420), ("20.00", 690))),
            (primera_pagina, _l(("23/12/2024", 40), ("SALDO", 150), ("110.00", 750))),
        ]

    def test_el_monto_de_arriba_va_con_la_fecha_de_abajo(self):
        from datetime import date
        from extractos.parser import parse_lines
        st = parse_lines(self._lineas())
        self.assertEqual([(t.date, t.amount) for t in st.txns],
                         [(date(2024, 12, 24), -10), (date(2024, 12, 23), 20)])
        self.assertTrue(all("sign_por_dbcr" in t.flags for t in st.txns), [t.flags for t in st.txns])
        self.assertTrue(st.verified, st.warnings)

    def test_el_primer_renglon_de_una_pagina_tambien_se_empareja(self):
        """El salto de encabezado de pagina se comia el importe: la primera fila de la pagina quedaba corrida."""
        from datetime import date
        from extractos.parser import parse_lines
        st = parse_lines(self._lineas(primera_pagina=2))
        self.assertEqual([(t.date, t.amount) for t in st.txns],
                         [(date(2024, 12, 24), -10), (date(2024, 12, 23), 20)])


class CuantasReglasPideCadaBanco(unittest.TestCase):
    """La medicion de reuso de reglas: una regla que usan cinco bancos se paga sola, una que usa un solo banco no."""

    def test_las_dos_clases_de_regla_no_se_pisan(self):
        from bench import reglas
        self.assertFalse(reglas.CONVENCION & reglas.LAYOUT)
        # las marcas que el lector deja hoy tienen que caer en una de las dos clases, o la tabla miente
        from extractos.model import MARCAS_QUE_PRUEBAN, SIN_PRUEBA_FUERTE
        conocidas = reglas.CONVENCION | reglas.LAYOUT
        for m in ("sign_por_dbcr", "cadena_descendente", "desc_linea_previa", "sign_inferred"):
            self.assertIn(m, conocidas)
        self.assertTrue(set(SIN_PRUEBA_FUERTE) & conocidas)

    def test_el_cache_evita_volver_a_parsear(self):
        """La pasada determinista tarda minutos: con --vision hay que poder reusarla sin repetirla."""
        import json, os, tempfile
        from tests import fixtures as F
        from bench import reglas
        d = tempfile.mkdtemp(); pdf = os.path.join(d, "a.pdf"); F.es_statement(pdf)
        man = os.path.join(d, "m.json"); cache = os.path.join(d, "c.json")
        json.dump({"archivos": [{"archivo": "sintetico", "path": pdf, "fuente": "https://ejemplo.invalid/a.pdf",
                                 "movimientos": 12, "prueba": "fila_por_fila"}]},
                  open(man, "w", encoding="utf-8"))
        self.assertEqual(reglas.main(["--manifest", man, "--cache", cache]), 0)
        self.assertTrue(os.path.exists(cache))
        original = reglas.parse_pdf
        def no_llamar(*a, **k):
            raise AssertionError("volvio a parsear aunque habia cache")
        reglas.parse_pdf = no_llamar
        try:
            self.assertEqual(reglas.main(["--manifest", man, "--cache", cache]), 0)
        finally:
            reglas.parse_pdf = original

    def test_corre_sobre_un_documento_y_cuenta_las_marcas(self):
        import json, os, tempfile
        from tests import fixtures as F
        from bench import reglas
        d = tempfile.mkdtemp(); pdf = os.path.join(d, "a.pdf"); F.es_statement(pdf)
        man = os.path.join(d, "m.json")
        json.dump({"archivos": [{"archivo": "sintetico", "path": pdf, "fuente": "https://ejemplo.invalid/a.pdf",
                                 "movimientos": 12, "prueba": "fila_por_fila"}]},
                  open(man, "w", encoding="utf-8"))
        salida = os.path.join(d, "r.json")
        self.assertEqual(reglas.main(["--manifest", man, "--json-out", salida]), 0)
        docs = json.load(open(salida, encoding="utf-8"))
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0]["prueba"], "fila_por_fila")


class ConjuntoDeDocumentosDesconocidos(unittest.TestCase):
    """La tabla que se mira para decidir si el conversor sirve con un documento que nunca vio. El manifest dice que
    espera hoy de cada archivo, asi una mejora o una rotura se ven de una linea a la otra."""

    def test_el_manifest_dice_lo_que_hace_falta(self):
        import json, os
        p = os.path.join(os.path.dirname(__file__), "..", "bench", "desconocidos.json")
        man = json.load(open(p, encoding="utf-8"))
        self.assertTrue(man["archivos"], "el conjunto no puede estar vacio")
        for e in man["archivos"]:
            for campo in ("archivo", "path", "fuente", "titular", "movimientos", "prueba"):
                self.assertIn(campo, e, e)
            self.assertTrue(e["path"].endswith(".pdf"), e)
            self.assertTrue(e["fuente"].startswith("http"), e)
            # quien figura como cliente: si no es una entidad publica, no entra al conjunto
            self.assertTrue(e["titular"].strip(), e)

    def test_la_corrida_avisa_cuando_el_documento_cambio(self):
        import json, os, tempfile
        from tests import fixtures as F
        from bench import desconocidos
        d = tempfile.mkdtemp(); pdf = os.path.join(d, "a.pdf"); F.es_statement(pdf)
        base = {"archivo": "sintetico", "path": pdf, "fuente": "https://ejemplo.invalid/a.pdf",
                "titular": "entidad publica de prueba"}
        for esperado, codigo in (((12, "fila_por_fila"), 0), ((99, "fila_por_fila"), 1)):
            man = os.path.join(d, f"m{esperado[0]}.json")
            json.dump({"archivos": [{**base, "movimientos": esperado[0], "prueba": esperado[1]}]},
                      open(man, "w", encoding="utf-8"))
            self.assertEqual(desconocidos.main(["--manifest", man, "--sin-ocr"]), codigo, esperado)


class NivelParcial(unittest.TestCase):
    """Un extracto con casi todas las filas cerradas no puede decir 'sin prueba': eso se lee como que no se probó
    nada. Dice 'parcial' con el número, y sigue sin ser 'verificado'."""

    def _st(self, flags_ultima):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        from extractos.parser import _prove_by_totals_o_parcial
        txns = [Txn(date(2026, 10, 2), "PAGO", D("-10.00"), D("90.00")),
                Txn(date(2026, 10, 1), "SALDO", D("100.00"), D("100.00"), flags=flags_ultima)]
        warns = []
        st = Statement("X", ",", D("0.00"), D("90.00"), txns)
        st.proof = _prove_by_totals_o_parcial(txns, [], warns)
        return st

    def test_casi_todas_probadas_da_parcial_con_el_numero(self):
        st = self._st(["sin_prueba_saldo_inicial"])
        self.assertEqual(st.proof_level, "parcial")
        self.assertEqual(st.proof["rows_parcial"], 1)
        self.assertFalse(st.verified)                      # el verde sigue siendo para el extracto perfecto
        self.assertEqual(st.proof.get("motivo_parcial"), "sin_saldo_anterior")

    def test_sin_ninguna_fila_probada_sigue_siendo_sin_prueba(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        from extractos.parser import _prove_by_totals_o_parcial
        txns = [Txn(date(2026, 10, 1), "SALDO", D("100.00"), D("100.00"), flags=["sin_prueba"])]
        st = Statement("X", ",", None, None, txns)
        st.proof = _prove_by_totals_o_parcial(txns, [], [])
        self.assertEqual(st.proof_level, "sin_prueba")

    def test_la_pantalla_dice_parcial_con_el_numero_y_el_motivo(self):
        from extractos import web
        st = self._st(["sin_prueba_saldo_inicial"])
        page = web._summary_page(st, "tok", "a.csv", {})
        self.assertIn("Parcialmente verificado", page)
        self.assertIn("parcial, 1 de 2 filas probadas", page)     # 'parcial' nunca solo
        self.assertIn("la más vieja queda afuera porque el documento no imprime el saldo anterior", page)
        self.assertNotIn("Verificado fila por fila", page)       # una fila marcada no es verde


class LosTextosConcuerdanConLaCantidad(unittest.TestCase):
    """Una pantalla que dice '1 movimientos' se lee como un producto a medio hacer: el plural sale de la cantidad."""

    def test_el_plural_y_el_verbo_salen_de_la_cantidad(self):
        from extractos.model import cant, verbo
        self.assertEqual(cant(1, "movimiento"), "1 movimiento")
        self.assertEqual(cant(0, "fila"), "0 filas")
        self.assertEqual(cant(3, "advertencia"), "3 advertencias")
        self.assertEqual(cant(1, "página"), "1 página")
        self.assertEqual(verbo(1, "no cuadra", "no cuadran"), "no cuadra")
        self.assertEqual(verbo(2, "no cuadra", "no cuadran"), "no cuadran")

    def test_un_movimiento_repetido_lo_dice_en_singular(self):
        from tests.test_realworld import _l
        from extractos.parser import parse_lines
        fila = lambda d, desc, imp, saldo: (1, _l((d, 40), (desc, 120), (imp, 300), (saldo, 400)))
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCIÓN", 120), ("IMPORTE", 300), ("SALDO", 400))),
            fila("05/03/2025", "SPEI RECIBIDO", "1.000,00", "11.000,00"),
            fila("05/03/2025", "SPEI RECIBIDO", "1.000,00", "11.000,00"),      # el mismo, repetido una vez
        ]
        st = parse_lines(lines)
        repetido = [w for w in st.warnings if "dos veces iguales" in w]
        self.assertTrue(repetido, st.warnings)
        self.assertTrue(repetido[0].startswith("1 movimiento aparece"), repetido[0])

    def test_una_fila_que_no_cuadra_cuenta_las_que_si(self):
        """'1 de 2 movimientos no cuadran (1 fila cierra contra su saldo)': la cuenta del paréntesis concuerda."""
        from tests.test_realworld import _l
        from extractos.parser import parse_lines
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCIÓN", 120), ("IMPORTE", 300), ("SALDO", 400))),
            (1, _l(("05/03/2025", 40), ("SPEI RECIBIDO", 120), ("1.000,00", 300), ("11.000,00", 400))),
            (1, _l(("18/03/2025", 40), ("SPEI RECIBIDO", 120), ("500,00", 300), ("12.000,00", 400))),
        ]
        st = parse_lines(lines)
        texto = " ".join(st.warnings)
        self.assertIn("1 de 2 movimientos no cuadra con el saldo impreso", texto)   # el sujeto es "1", no "2"
        self.assertIn("1 fila cierra contra su saldo", texto)


class DosEstadosDeCuentaEnUnArchivo(unittest.TestCase):
    """Un segundo encabezado de estado de cuenta: otra cuenta o otro periodo se separa; el mismo, se avisa."""

    def _hoja(self, periodo, cuenta, filas, pag=1):
        from tests.test_realworld import _l
        out = [(pag, _l(("ESTADO", 40), ("DE", 90), ("CUENTA", 120))),
               (pag, _l(("Periodo", 40), ("Del", 100), (periodo[0], 130), ("al", 220), (periodo[1], 250))),
               (pag, _l(("No.", 40), ("de", 70), ("Cuenta", 90), (cuenta, 150))),
               (pag, _l(("FECHA", 40), ("DESCRIPCIÓN", 120), ("IMPORTE", 300), ("SALDO", 400)))]
        out += [(pag, _l((d, 40), (desc, 120), (imp, 300), (saldo, 400))) for d, desc, imp, saldo in filas]
        return out

    def test_el_mismo_estado_de_cuenta_dos_veces_se_avisa(self):
        from extractos.parser import parse_lines
        filas = [("05/03/2025", "SPEI", "1.000,00", "11.000,00")]
        lines = self._hoja(("01/03/2025", "31/03/2025"), "0110217948", filas, pag=1) + \
                self._hoja(("01/03/2025", "31/03/2025"), "0110217948", filas, pag=3)
        st = parse_lines(lines)
        self.assertFalse(st.verified)
        self.assertTrue(any("el mismo estado de cuenta" in w for w in st.warnings), st.warnings)

    def test_dos_cuentas_distintas_no_se_avisan(self):
        from extractos.parser import parse_lines
        lines = self._hoja(("01/03/2025", "31/03/2025"), "0110217948",
                           [("05/03/2025", "SPEI", "1.000,00", "11.000,00")], pag=1) + \
                self._hoja(("01/04/2025", "30/04/2025"), "0199999999",
                           [("07/04/2025", "SPEI", "2.000,00", "22.000,00")], pag=3)
        st = parse_lines(lines)
        self.assertFalse(any("estado de cuenta" in w for w in st.warnings), st.warnings)
        self.assertEqual(len(st.txns), 2)                            # las dos cuentas se leen


class PruebaPorBloque(unittest.TestCase):
    """El saldo impreso una vez por jornada, no por fila: se prueba bloque por bloque, y es un nivel propio."""

    CAB = (("Data", 40), ("Lançamento", 91), ("Valor", 383), ("(R$)", 407), ("Saldo", 505), ("(R$)", 532))

    def _lineas(self, cierres):
        from tests.test_realworld import _l
        return [
            (1, _l(("Extrato", 171), ("de", 203), ("conta", 216), ("corrente", 241), ("-", 277),
                   ("31/07/2024", 283), ("a", 332), ("31/08/2024", 339))),
            (1, _l(*self.CAB)),
            (1, _l(("19/07", 40), ("SALDO", 91), ("ANTERIOR", 125), ("0,00", 532))),
            (1, _l(("31/07", 40), ("INT", 91), ("APLICACAO", 109), ("FIC40135", 164), ("4175", 289),
                   ("280.990,10-", 379))),
            (1, _l(("31/07", 40), ("SISPAG", 91), ("FORNECEDORES", 128), ("8219", 289), ("1.599.608,00-", 371))),
            (1, _l(("31/07", 40), ("SALDO", 91), ("FINAL", 125), ("DISP", 165), ("CREDOR", 196),
                   (cierres[0], 532))),
            (1, _l(("01/08", 40), ("INT", 91), ("RESGATE", 109), ("FIC40135", 164), ("4175", 289),
                   ("1.880.598,10", 371))),
            (1, _l(("01/08", 40), ("SALDO", 91), ("FINAL", 125), ("DISP", 165), ("CREDOR", 196),
                   (cierres[1], 532))),
        ]

    def test_cierra_por_bloque_y_no_se_presenta_como_verificado(self):
        from extractos.parser import parse_lines
        st = parse_lines(self._lineas(["-1.880.598,10", "0,00"]), "")
        self.assertEqual(len(st.txns), 3)
        self.assertEqual(st.proof_level, "por_bloque")
        self.assertFalse(st.verified)                    # probado por jornada, nunca fila por fila
        self.assertTrue(all("probado_por_bloque" in t.flags for t in st.txns), [t.flags for t in st.txns])
        self.assertEqual(st.row_counts()["por_bloque"], 3)

    def test_un_bloque_que_no_cierra_deja_el_extracto_sin_nivel(self):
        from extractos.parser import parse_lines
        st = parse_lines(self._lineas(["-1.880.598,09", "0,00"]), "")
        self.assertEqual(st.proof_level, "sin_prueba")
        self.assertTrue(any("no se pueden probar" in w and "31/07/2024" in w for w in st.warnings), st.warnings)
        self.assertTrue(any("dia_no_cuadra" in t.flags for t in st.txns))


class NotaDelBancoDetectado(unittest.TestCase):
    """Si el banco sale del pie y no del encabezado, la pantalla lo dice: el usuario confía en esa etiqueta."""

    def test_la_nota_dice_que_salio_del_pie(self):
        from tests.test_realworld import _l
        from extractos.parser import parse_lines
        lines = [(1, _l(("Extrato", 40), ("de", 90), ("conta", 120), ("corrente", 150), ("-", 180),
                        ("31/07/2024", 190), ("a", 240), ("31/08/2024", 250))),
                 (1, _l(("Data", 40), ("Lançamento", 91), ("Valor", 383), ("Saldo", 505))),
                 (1, _l(("31/07", 40), ("SISPAG", 91), ("280.990,10-", 379))),
                 (1, _l(("31/07", 40), ("SALDO", 91), ("FINAL", 125), ("CREDOR", 196), ("0,00", 532))),
                 (1, _l(("Legenda:", 40))),
                 (1, _l(("Itau", 40)))]
        st = parse_lines(lines, "")
        self.assertEqual(st.bank, "Itaú (BR)")
        self.assertIn("Banco detectado por el nombre impreso en el pie del documento, no en el encabezado.",
                      st.notes)


class TresEstadosSinFilas(unittest.TestCase):
    """Un extracto sin filas puede ser tres cosas distintas, y ninguna puede decirse con las palabras de otra."""

    def _lineas(self, cabecera, filas):
        from tests.test_realworld import _l
        out = [(1, _l(*cabecera))] if cabecera else []
        out += [(1, _l(*f)) for f in filas]
        return out

    def test_la_tabla_que_no_se_pudo_leer_no_es_un_extracto_sin_movimientos(self):
        from extractos.parser import parse_lines
        # las filas están y empiezan con algo que parece fecha, pero la fecha no existe (capa de texto rota):
        # el conversor no puede armar ni un movimiento, y eso no es un extracto sin movimientos
        lines = self._lineas((("Fecha", 40), ("Concepto", 120), ("Importe", 300)),
                             [(("31/02/2025", 40), ("PAGO", 120), ("1.500,00", 300)),
                              (("45/13/2025", 40), ("COBRO", 120), ("2.000,00", 300))])
        st = parse_lines(lines, "")
        self.assertEqual(len(st.txns), 0)
        self.assertEqual(st.proof.get("estado"), "tabla_no_leida")
        self.assertFalse(any("no hubo movimientos" in w for w in st.warnings), st.warnings)
        self.assertTrue(any("no se pudo leer la tabla" in w for w in st.warnings), st.warnings)

    def test_un_documento_sin_tabla_ni_filas_no_dice_sin_movimientos(self):
        from extractos.parser import parse_lines
        lines = self._lineas((("RESUMEN", 40), ("DE", 120), ("CUENTA", 160)),
                             [(("Total", 40), ("1.500,00", 300))])
        st = parse_lines(lines, "")
        self.assertEqual(st.proof.get("estado"), "formato_no_reconocido")
        self.assertFalse(any("no hubo movimientos" in w for w in st.warnings), st.warnings)


class ResumenDeTarjeta(unittest.TestCase):
    """El resumen de tarjeta no es un resumen de cuenta: sus totales y sus cuotas no son movimientos."""

    def _lineas(self, filas):
        from tests.test_realworld import _l
        cab = [("RESUMEN DE TARJETA DE CREDITO VISA", 40), ("Vencimiento", 400), ("Pago mínimo", 460)]
        head = [("Fecha", 40), ("Comprobante", 100), ("Movimiento", 200), ("Débito", 380), ("Crédito", 440),
                ("Saldo", 520)]
        out = [(1, _l(*cab)), (1, _l(("Tarjetas", 40))), (1, _l(*head)),
               (1, _l(("Saldo", 40), ("anterior", 90), ("1.000,00", 520)))]
        out += [(1, _l(*f)) for f in filas]
        return out

    def test_los_totales_y_las_cuotas_no_son_movimientos(self):
        from extractos.parser import parse_lines
        lines = self._lineas([
            (("07/07/2026", 40), ("12345678", 100), ("Consumo en comercio", 200), ("", 380), ("1.500,00", 440),
             ("2.500,00", 520)),
            (("09/07/2026", 40), ("Consumos", 100), ("del", 140), ("mes", 160), ("Total", 200), ("consumos", 230),
             ("2.500,00", 520)),
            (("06/08/2026", 40), ("cuotas", 100), ("de", 140), ("(TNA", 160), ("Fija:", 190), ("77,900%", 220),
             ("-", 260), ("TEA:", 270), ("112,776%)", 300)),
        ])
        st = parse_lines(lines, "")
        self.assertEqual(len(st.txns), 1)                  # solo el consumo
        self.assertTrue(any("no son movimientos" in w for w in st.warnings), st.warnings)

    def test_un_resumen_de_cuenta_no_pierde_renglones_por_esto(self):
        from extractos.parser import parse_lines
        from tests.test_realworld import _l
        lines = [(1, _l(("CUENTA CORRIENTE", 40), ("Caja", 150), ("de", 180), ("ahorro", 200))),
                 (1, _l(("Fecha", 40), ("Concepto", 120), ("Importe", 300), ("Saldo", 420))),
                 (1, _l(("01/07/2026", 40), ("Pago", 120), ("de", 160), ("cuotas", 180), ("1.000,00", 300),
                        ("9.000,00", 420)))]
        st = parse_lines(lines, "")
        self.assertEqual(len(st.txns), 1)


class ImporteElegidoPorElSaldo(unittest.TestCase):
    """Con dos subcolumnas de importe, el que vale es el que hace cerrar el saldo."""

    def test_entre_los_impresos_gana_el_que_cierra(self):
        from decimal import Decimal as D
        from extractos.parser import _importe_que_cierra
        self.assertEqual(_importe_que_cierra(["1.000,00", "2.500,00"], D("-2500.00"), ","), D("-2500.00"))
        self.assertIsNone(_importe_que_cierra(["1.000,00", "2.500,00"], D("-999.00"), ","))
        self.assertIsNone(_importe_que_cierra([], D("10"), ","))

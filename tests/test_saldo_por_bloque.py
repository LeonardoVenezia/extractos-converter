"""El saldo impreso en un bloque aparte se empareja por el orden impreso, y solo si la cantidad coincide.

Unicaja imprime los movimientos en una pagina y la columna de saldo en la siguiente: un encabezado 'Saldo' y un
importe por movimiento. Antes esas filas quedaban sin saldo y el extracto sin prueba; ahora se emparejan por
posicion y la cadena decide que cierra. Si la cantidad de saldos no coincide con la de filas no se empareja nada:
un saldo corrido un lugar probaria cada fila contra el saldo de otra.
"""
import os
import tempfile
import unittest

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from extractos.parser import parse_pdf

FILAS = [("04/12/2024", "CERTIFICADOS DIVERSOS", "3,63"),
         ("04/12/2024", "CERTIFICADOS DIVERSOS", "-3,63"),
         ("24/10/2024", "AYUNTAMIENTO DE TERUEL", "200.000,00")]
SALDOS = ["917.551,16", "917.547,53", "1.117.547,53"]   # cada saldo menos el importe de su fila da el de abajo


def _pdf(path, saldos, saldo_inicial=None):
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12)
    c.drawString(40, H - 40, "UNICAJA BANCO n.º cuenta IBAN: ES** 2103 ******** **** 5967")
    c.setFont("Helvetica-Bold", 9)
    for x, t in ((40, "Fecha"), (110, "Valor"), (200, "Observaciones"), (450, "Importe"), (520, "Divisa")):
        c.drawString(x, H - 70, t)
    c.setFont("Helvetica", 9)
    y = H - 88
    if saldo_inicial:
        c.drawString(200, y, "Saldo inicial"); c.drawString(450, y, saldo_inicial); y -= 14
    for f, d, imp in FILAS:
        c.drawString(40, y, f); c.drawString(110, y, f); c.drawString(200, y, d)
        c.drawString(450, y, imp); c.drawString(520, y, "EUR")
        y -= 14
    c.showPage()
    c.setFont("Helvetica-Bold", 9)
    c.drawString(40, H - 70, "Saldo")
    c.drawString(120, H - 70, "Divisa")
    c.setFont("Helvetica", 9)
    y = H - 88
    for s in saldos:
        c.drawString(40, y, s); c.drawString(120, y, "EUR")
        y -= 14
    c.save()


class SaldoPorBloque(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_empareja_por_orden_y_prueba_lo_que_cierra(self):
        p = os.path.join(self.dir, "a.pdf")
        _pdf(p, SALDOS)
        st = parse_pdf(p, ocr=False)
        self.assertEqual(len(st.txns), 3)
        self.assertEqual([str(t.balance) for t in st.txns], ["917551.16", "917547.53", "1117547.53"])
        self.assertTrue(all("saldo_por_bloque" in t.flags for t in st.txns))
        # la primera fila impresa es la mas nueva: la cadena se lee al reves y la mas vieja queda sin saldo anterior
        self.assertEqual(st.proof_level, "parcial")
        self.assertEqual(st.proof["rows_parcial"], 2)

    def test_con_saldo_inicial_impreso_cierra_y_la_nota_no_le_quita_el_verde(self):
        p = os.path.join(self.dir, "c.pdf")
        _pdf(p, SALDOS, saldo_inicial="917.547,53")
        st = parse_pdf(p, ocr=False)
        self.assertEqual(st.proof_level, "fila_por_fila")
        self.assertTrue(st.verified)
        self.assertTrue(any("bloque aparte" in n for n in st.notes))   # el dato queda dicho, en nota
        self.assertEqual(st.warnings, [])

    def test_si_la_cantidad_no_coincide_no_empareja_nada(self):
        p = os.path.join(self.dir, "b.pdf")
        _pdf(p, SALDOS[:2])
        st = parse_pdf(p, ocr=False)
        self.assertEqual(len(st.txns), 3)
        self.assertTrue(all(t.balance is None for t in st.txns))
        self.assertNotIn("saldo_por_bloque", [f for t in st.txns for f in t.flags])

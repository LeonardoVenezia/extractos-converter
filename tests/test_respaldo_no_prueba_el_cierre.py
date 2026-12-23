"""El respaldo por vision no puede probar la ultima fila con el saldo de cierre impreso.

Decision del 23/12: el saldo de cierre no vale como saldo de la ultima fila. Si el documento imprime el saldo una vez
por dia (Itau) o solo el total (BBVA Mexico), marcarlo verificado fila por fila seria mentir sobre lo que probamos.
El lector de texto no lo hace; el modelo a veces se lo pega a la ultima fila, y con eso el respaldo subia el nivel de
un documento que el texto dejaba en "por total". Ahora ese saldo se descarta antes de juzgar y el extracto se queda
con la lectura de texto.
"""
import json
import os
import tempfile
import unittest

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from extractos.parser import parse_pdf, parse_pdf_auto


def _pdf(path):
    c = canvas.Canvas(path, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica-Bold", 12)
    c.drawString(40, H - 40, "Estado de Cuenta BBVA BANCOMER")
    c.setFont("Helvetica-Bold", 9)
    for x, t in ((40, "FECHA"), (120, "DESCRIPCION"), (380, "CARGOS"), (440, "ABONOS"), (520, "SALDO")):
        c.drawString(x, H - 70, t)
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 88, "Saldo Inicial"); c.drawString(520, H - 88, "0.00")
    c.drawString(40, H - 102, "05/06/25"); c.drawString(120, H - 102, "SPEI RECIBIDO")
    c.drawString(440, H - 102, "1,607,504.41"); c.drawString(520, H - 102, "1,607,504.41")
    c.drawString(40, H - 116, "06/06/25"); c.drawString(120, H - 116, "RETIRO POR FIDUCIARIO")
    c.drawString(380, H - 116, "1,607,504.41")
    c.drawString(40, H - 130, "Saldo Final"); c.drawString(520, H - 130, "0.00")
    c.save()


RESPUESTA = {"rows": [
    {"date": "05/06/2025", "description": "SPEI RECIBIDO", "amount": "1607504.41", "balance": "1607504.41"},
    {"date": "06/06/2025", "description": "RETIRO POR FIDUCIARIO", "amount": "-1607504.41", "balance": "0.00"},
]}


class RespaldoNoPruebaElCierre(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.pdf = os.path.join(self.dir, "a.pdf")
        _pdf(self.pdf)

    def test_el_texto_lo_deja_por_total(self):
        st = parse_pdf(self.pdf, ocr=False)
        self.assertEqual(len(st.txns), 2)
        self.assertEqual(st.proof_level, "por_total_extracto")

    def test_el_respaldo_no_lo_sube_a_fila_por_fila(self):
        st, via = parse_pdf_auto(self.pdf, vision_ask=lambda partes: json.dumps(RESPUESTA), ocr=False)
        self.assertEqual(via, "texto")
        self.assertEqual(st.proof_level, "por_total_extracto")
        self.assertFalse(st.verified)

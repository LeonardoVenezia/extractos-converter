"""Cuando la capa de texto esta pero no se puede leer: hay que OCR, no devolver basura."""
import os
import tempfile
import unittest

from extractos import ocr
from extractos.ocr import readable

BASURA_PDFIUM = ("ˆ(cid:228)¯(cid:213)ª`@(cid:201)(cid:213)ª¯˙(cid:217)`(cid:211)\n"
                 "¯¢£(cid:129)(cid:132)(cid:150)@(cid:132)(cid:133)@ˆ⁄(cid:133)(cid:149)£(cid:129)\n"
                 "ˆ(cid:217)K(cid:240)(cid:240)(cid:242)(cid:240)(cid:244)\n")
BASURA_LATIN1 = "ÃäÅÕãÁ@ÉÕãÅÇÙÁÓ Å¢£@ Ã¤ ÔäÕÉÃÉ×ÉÖ@ÄÅ@ãÓÁÑÖÔäÓÃÖ@ÄÅ@éäiÉÇÁk"


class Legibilidad(unittest.TestCase):
    def test_un_extracto_real_es_legible(self):
        for t in ("CUENTA EMPRESARIAL AZTECA 01720133526108 PERIODO: DEL 01 AL 31 DE OCTUBRE 2025 "
                  "SALDO INICIAL DEL PERIODO: 2,355,877.51",
                  "Date Description Debit Credit Balance 05/10/2026 Opening balance 1,000.00",
                  "Estado de cuenta Banco Credicoop cuenta corriente saldo al 31/03/2020"):
            self.assertTrue(readable(t), t)

    def test_una_capa_con_la_codificacion_rota_no_es_legible(self):
        self.assertFalse(readable(BASURA_LATIN1))
        self.assertFalse(readable(BASURA_PDFIUM))

    def test_un_texto_corto_no_dispara_ocr(self):
        # no hay con que decidir en dos lineas, y OCR sobre un PDF bueno lo empeora
        self.assertTrue(readable("SALDO 1.000,00"))


class Tope(unittest.TestCase):
    def test_sin_tiempo_no_arranca_el_ocr(self):
        """La web le pasa un tope; el CLI no. Con el tope vencido se corta antes de rasterizar una sola pagina."""
        from tests import fixtures as F
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "a.pdf")
            F.es_statement(src)
            with self.assertRaises(ocr.OcrTimeout):
                ocr.ocr_pdf(src, os.path.join(d, "out.pdf"), timeout=0)


if __name__ == "__main__":
    unittest.main()

"""Cosas que solo aparecen en PDFs reales, reproducidas con listas de palabras (sin PDF ni datos de nadie).

Cada caso salio de un extracto emitido por un banco: el PDF se leyo a mano, se identifico el detalle del
formato y aca se reconstruye el layout minimo para que el test no dependa del archivo original.
"""
import unittest
from decimal import Decimal as D

from extractos.parser import parse_lines


def _w(text, x0, width=None):
    return {"text": text, "x0": x0, "x1": x0 + (width if width is not None else 6.0 * max(len(text), 3)),
            "top": 100.0}


def _l(*pairs):
    return [_w(t, x) for t, x in pairs]


def _d(s):
    """El banco imprime cada glifo dos veces."""
    return "".join(ch * 2 for ch in s)


class DoubledGlyphs(unittest.TestCase):
    """Santander Mexico: el PDF imprime el encabezado y las filas con cada glifo duplicado
    ('FFEECCHHAA', '0011--AABBRR--22002255', '77..4433')."""

    def test_doubled_header_and_row(self):
        lines = [
            (1, _l(("FFEECCHHAA", 40), ("FFOOLLIIOO", 110), ("DDEESSCCRRIIPPCCIIOONN", 190),
                   ("DDEEPPOOSSIITTOO", 380), ("RREETTIIRROO", 450), ("SSAALLDDOO", 520))),
            (1, _l(("SALDO", 40), ("FINAL", 70), ("DEL", 100), ("PERIODO", 130), ("ANTERIOR:", 180),
                   (_d("86287.94"), 500))),
            (1, _l((_d("01-ABR-2025"), 40), (_d("0000ABO"), 110), (_d("PAGO DE INTERESES"), 190),
                   (_d("7.43"), 380), (_d("86295.37"), 520))),
            (1, _l(("SALDO", 40), ("FINAL", 70), ("DEL", 100), ("PERIODO:", 130), ("86295.37", 500))),
        ]
        st = parse_lines(lines, "Banco Santander Mexico, S.A. ESTADO DE CUENTA")
        self.assertEqual(len(st.txns), 1, [t.description for t in st.txns])
        t = st.txns[0]
        self.assertEqual(t.amount, D("7.43"))
        self.assertEqual(t.balance, D("86295.37"))
        self.assertEqual(t.date.isoformat(), "2025-04-01")
        self.assertEqual(st.opening, D("86287.94"))
        self.assertEqual(st.closing, D("86295.37"))
        self.assertTrue(st.verified, st.warnings)
        self.assertEqual(st.proof_level, "fila_por_fila")


class PercentOnTheBalanceLine(unittest.TestCase):
    """BBVA Bancomer: el cuadro resumen imprime 'Saldo Final 121,988.82 99.66 %': el porcentaje va pegado al
    saldo y el parser tomaba 99.66 como saldo final."""

    def test_percentage_is_not_a_balance(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCION", 120), ("CARGOS", 380), ("ABONOS", 440), ("SALDO", 520))),
            (1, _l(("Saldo", 40), ("Inicial", 70), ("102,561.01", 400), ("83.79", 470), ("%", 500))),
            (1, _l(("01/02/25", 40), ("INTERESES GANADOS", 120), ("0.65", 440), ("102,561.66", 520))),
            (1, _l(("Saldo", 40), ("Final", 70), ("102,561.66", 400), ("99.66", 470), ("%", 500))),
        ]
        st = parse_lines(lines, "Estado de Cuenta CASH MANAGEMENT")
        self.assertEqual(st.opening, D("102561.01"))
        self.assertEqual(st.closing, D("102561.66"))
        self.assertTrue(st.verified, st.warnings)


class GluedMonthDayContinuation(unittest.TestCase):
    """BBVA Bancomer: la segunda linea de una descripcion empieza con 'FEB07 15:41 ...' y se tomaba como
    una fila nueva con fecha 7 de febrero."""

    def test_continuation_is_not_a_row(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCION", 120), ("CARGOS", 380), ("ABONOS", 440), ("SALDO", 520))),
            (1, _l(("SALDO", 40), ("ANTERIOR", 70), ("0.00", 520))),
            (1, _l(("15/02/25", 40), ("DEPOSITO DE TERCERO", 120), ("62,395.44", 440))),
            (1, _l(("FEB07", 40), ("15:41", 80), ("PRAC", 120), ("4201", 160), ("FOLIO:0834", 200))),
            (1, _l(("15/02/25", 40), ("DEPOSITO DE TERCERO", 120), ("1,322.40", 440), ("63,717.84", 520))),
        ]
        st = parse_lines(lines, "Estado de Cuenta CASH MANAGEMENT")
        self.assertEqual(len(st.txns), 2, [t.description for t in st.txns])
        self.assertNotIn("sin_prueba_monto_ilegible", st.txns[0].flags)
        self.assertIn("FEB07", st.txns[0].description)
        self.assertTrue(st.verified, st.warnings)


class UnmappedFontGlyph(unittest.TestCase):
    """Santander Mexico imprime el simbolo de moneda con un glifo de fuente sin mapear ('\\ue024'): el importe
    llegaba con ese caracter pegado y no se reconocia."""

    def test_pua_glyph_does_not_break_the_amount(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCION", 120), ("ABONOS", 440), ("SALDO", 520))),
            (1, _l(("SALDO", 40), ("ANTERIOR", 70), ("1.000,00", 520))),
            (1, _l(("01/03/25", 40), ("DEPOSITO", 120), ("\ue0241.234,56", 440), ("2.234,56", 520))),
        ]
        st = parse_lines(lines, "Banco Santander Mxico, S.A. ESTADO DE CUENTA")
        self.assertEqual(len(st.txns), 1)
        self.assertEqual(st.txns[0].amount, D("1234.56"))
        self.assertTrue(st.verified, st.warnings)


class MismatchSaysWhichRow(unittest.TestCase):
    """Una fila que no cierra tiene que decir cual es y que monto implica el saldo: el banco imprime encima del
    importe y el OCR lee solo la cola visible (Santander Mexico 02/2024)."""

    def test_warning_names_the_row_and_the_implied_amount(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCION", 120), ("CARGOS", 380), ("SALDO", 520))),
            (1, _l(("SALDO", 40), ("ANTERIOR", 70), ("1000,00", 520))),
            (1, _l(("19/02/24", 40), ("CARGO POR PAGO IMSS", 120), ("602,96", 380), ("-122602,96", 520))),
        ]
        st = parse_lines(lines, "ESTADO DE CUENTA")
        self.assertFalse(st.verified)
        self.assertTrue(any("el saldo implica" in w and "19/02/2024" in w for w in st.warnings), st.warnings)


class ProofByStatementTotals(unittest.TestCase):
    """BBVA Mexico: la ultima fila no tiene saldo propio, pero el extracto imprime saldo inicial y final.
    El conjunto cuadra: se informa como prueba por total, no como verificado fila por fila."""

    def _lines(self):
        return [
            (1, _l(("FECHA", 40), ("DESCRIPCION", 120), ("CARGOS", 380), ("ABONOS", 440), ("SALDO", 520))),
            (1, _l(("Saldo", 40), ("Inicial", 70), ("0.00", 520))),
            (1, _l(("05/06/25", 40), ("SPEI RECIBIDO", 120), ("1,607,504.41", 440), ("1,607,504.41", 520))),
            (1, _l(("06/06/25", 40), ("RETIRO POR FIDUCIARIO", 120), ("1,607,504.41", 380))),
            (1, _l(("Saldo", 40), ("Final", 70), ("0.00", 520))),
        ]

    def test_totals_prove_the_set_not_each_row(self):
        st = parse_lines(self._lines(), "Estado de Cuenta BBVA BANCOMER")
        self.assertEqual(len(st.txns), 2)
        self.assertFalse(st.verified)                      # no se presenta como verificado
        self.assertEqual(st.proof_level, "por_total_extracto")
        self.assertIn("cubierto_por_total_extracto", st.txns[1].flags)
        self.assertEqual(st.proof["opening"] + st.proof["sum"], st.proof["closing"])

    def test_a_wrong_amount_is_not_covered(self):
        lines = self._lines()
        lines[3] = (1, _l(("06/06/25", 40), ("RETIRO POR FIDUCIARIO", 120), ("1,600,000.00", 380)))
        st = parse_lines(lines, "Estado de Cuenta BBVA BANCOMER")
        self.assertEqual(st.proof_level, "sin_prueba")
        self.assertFalse(st.verified)


if __name__ == "__main__":
    unittest.main()

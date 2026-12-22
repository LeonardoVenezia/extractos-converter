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


def _lt(top, *pairs):
    """Como _l pero con altura: hace falta cuando la posicion vertical decide a que movimiento va cada renglon."""
    return [{**_w(t, x), "top": float(top)} for t, x in pairs]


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
        self.assertEqual(st.proof_level, "parcial")        # una fila cierra y otra no: parcial, nunca verde
        self.assertFalse(st.verified)


if __name__ == "__main__":
    unittest.main()


class GluedDateAndReference(unittest.TestCase):
    """Banorte: la fecha se imprime pegada a la referencia del movimiento
    ('07-MAY-2520250507400140BET0000484235120') y la descripcion sigue en las lineas de abajo."""

    def test_row_with_the_date_glued_to_the_reference(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCIÓN", 87), ("MONTO", 353), ("DEL", 377), ("DEPOSITO", 390),
                   ("MONTO", 431), ("DEL", 454), ("RETIRO", 467), ("SALDO", 533))),
            (1, _l(("30-ABR-25", 53), ("SALDO", 85), ("ANTERIOR", 104), ("1,000.00", 519))),
            (1, _l(("07-MAY-2520250507400140BET0000484235120", 53), ("SPEI", 190), ("RECIBIDO,", 203),
                   ("661.20", 386), ("1,661.20", 519))),
            (1, _l(("CLIENTE", 85), ("MUNICIPIO", 108), ("DE", 139), ("PUERTO", 148), ("VALLARTA", 170))),
        ]
        st = parse_lines(lines, "BANCO MERCANTIL DEL NORTE, S.A. BANORTE ESTADO DE CUENTA")
        self.assertEqual(len(st.txns), 1, [(str(t.date), t.description) for t in st.txns])
        t = st.txns[0]
        self.assertEqual(t.date.isoformat(), "2025-05-07")
        self.assertEqual(t.amount, D("661.20"))
        self.assertEqual(t.balance, D("1661.20"))
        self.assertIn("SPEI", t.description)
        self.assertIn("MUNICIPIO", t.description)
        self.assertTrue(st.verified, st.warnings)

    def test_a_four_digit_year_is_not_split(self):
        from extractos.parser import _split_glued_date
        got = [w["text"] for w in _split_glued_date([_w("01-ABR-2025", 40), _w("PAGO", 90)])]
        self.assertEqual(got, ["01-ABR-2025", "PAGO"])


class ProseWithTheWordDia(unittest.TestCase):
    """Banorte imprime 'Saldo no disponible al día' en el resumen. Esa palabra no es una columna DIA: si se toma
    como tal, los numeros de las notas ('1 Antes de Impuestos') se vuelven filas con fecha inventada."""

    def test_footnote_markers_are_not_rows(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCIÓN", 87), ("DEPOSITO", 390), ("SALDO", 533))),
            (1, _l(("30-ABR-25", 53), ("SALDO", 85), ("ANTERIOR", 104), ("1,000.00", 519))),
            (1, _l(("Saldo", 40), ("no", 70), ("disponible", 90), ("al", 130), ("día", 145), ("0.00", 519))),
            (1, _l(("07-MAY-25", 53), ("SPEI", 190), ("661.20", 386), ("1,661.20", 519))),
            (1, _l(("1", 50), ("Antes", 53), ("de", 73), ("Impuestos", 82))),
            (1, _l(("2", 50), ("La", 53), ("GAT", 62), ("REAL", 75), ("es", 92))),
        ]
        st = parse_lines(lines, "BANORTE ESTADO DE CUENTA")
        self.assertEqual(len(st.txns), 1, [(str(t.date), t.description) for t in st.txns])
        self.assertTrue(st.verified, st.warnings)


class LooseClosingParen(unittest.TestCase):
    """Banorte imprime el saldo inicial con el parentesis de cierre suelto ('(Saldo inicial de $101,698.09)').
    Un token asi tumbaba el extracto entero con ValueError."""

    def test_amount_with_a_loose_closing_paren(self):
        from extractos.numbers import parse_amount
        self.assertEqual(parse_amount("$101,698.09)", "."), D("101698.09"))

    def test_statement_still_reads(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCIÓN", 87), ("DEPOSITO", 390), ("SALDO", 533))),
            (1, _l(("Saldo", 40), ("inicial", 70), ("del", 100), ("periodo", 130), ("$", 300),
                   ("101,698.09)", 310))),
            (1, _l(("31-JUL-25", 53), ("LIQ.INT", 190), ("19.27", 386), ("101,717.36", 519))),
            (1, _l(("Saldo", 40), ("final", 70), ("$", 300), ("101,717.36", 310))),
        ]
        st = parse_lines(lines, "BANORTE")
        self.assertEqual(st.opening, D("101698.09"))
        self.assertTrue(st.verified, st.warnings)


class SantanderArgentinaLayout(unittest.TestCase):
    """Santander Argentina, contrastado con dos lectores publicos del mismo layout (no es evidencia de
    compatibilidad: no hay PDF del banco). El encabezado es 'Fecha | Comprobante | Movimiento | Debito |
    Credito | Saldo en cuenta', la fila 'Saldo Inicial' trae fecha, cada cuenta cierra con 'Total' y el
    extracto con 'SALDO TOTAL', y 'Total en pesos' abre el cuadro de resumen: nada de eso es un movimiento."""

    def test_saldo_total_cierra_y_total_en_pesos_corta(self):
        lines = [
            (1, _l(("FECHA", 40), ("COMPROBANTE", 100), ("MOVIMIENTO", 190), ("DÉBITO", 380),
                   ("CRÉDITO", 450), ("SALDO", 530), ("EN", 560), ("CUENTA", 585))),
            (1, _l(("30/08/25", 40), ("Saldo", 100), ("Inicial", 140), ("$", 480), ("2.548.842,58", 500))),
            (1, _l(("01/09/25", 40), ("0001234", 100), ("PAGO", 190), ("PROVEEDOR", 240),
                   ("$", 360), ("-15.200,00", 380), ("2.533.642,58", 500))),
            (1, _l(("Total", 40), ("2.533.642,58", 500))),
            (1, _l(("Total", 40), ("en", 70), ("pesos", 90), ("2.533.642,58", 500))),
            (1, _l(("01/09/25", 40), ("FUERA", 190), ("DE", 240), ("TABLA", 260), ("1,00", 380))),
        ]
        st = parse_lines(lines, "Banco Santander Argentina S.A. RESUMEN DE CUENTA")
        self.assertEqual(st.profile, "santander")
        self.assertEqual(len(st.txns), 1, [(str(t.date), t.description) for t in st.txns])
        self.assertEqual(st.opening, D("2548842.58"))
        self.assertTrue(st.verified, st.warnings)


class NumbersSplitByThePrinter(unittest.TestCase):
    """HSBC México imprime los importes partidos: '$134, 155.88' (espacio después del separador de miles),
    '$17 4,885.25' (el corte cae dentro del número) y '$201 , 132.59' (el separador como palabra suelta).
    Leídos por partes el saldo cambia y la fila no cuadra."""

    def _merge(self, words):
        from extractos.parser import _merge_bare_separator, _merge_currency, _merge_number_parts
        got = _merge_number_parts(_merge_bare_separator(_merge_currency(words)))
        return [w["text"] for w in got]

    def test_space_after_the_thousands_separator(self):
        self.assertEqual(self._merge([_w("$", 300, 3.6), _w("134,", 304, 12.0), _w("155.88", 320, 20.0)]),
                         ["$134,155.88"])

    def test_cut_inside_the_number(self):
        self.assertEqual(self._merge([_w("$17", 300, 14.0), _w("4,885.25", 317, 26.0)]), ["$174,885.25"])

    def test_separator_as_its_own_word(self):
        self.assertEqual(self._merge([_w("$201", 300, 18.0), _w(",", 320, 2.0), _w("132.59", 324, 22.0)]),
                         ["$201,132.59"])

    def test_space_thousands_keeps_its_space(self):
        self.assertEqual(self._merge([_w("$1", 300, 8.0), _w("283.46", 306, 24.0)]), ["$1 283.46"])


class BankNameOnlyInTheFooter(unittest.TestCase):
    """Scotiabank México no imprime el banco en la primera página: el nombre está en el pie legal de una
    posterior. Sin buscarlo ahí el extracto quedaba como banco desconocido aunque las filas cerraran."""

    def test_detects_bank_from_a_later_page(self):
        lines = [
            (1, _l(("FECHA", 40), ("CONCEPTO", 90), ("DEPÓSITO", 360), ("RETIRO", 450), ("SALDO", 545))),
            (1, _l(("02/05/25", 40), ("SALDO", 90), ("ANTERIOR", 130), ("1.000,00", 545))),
            (1, _l(("08/05/25", 40), ("TRASPASO", 90), ("100,00", 450), ("900,00", 545))),
            (3, _l(("Scotiabank", 40), ("Inverlat", 90), ("S.A.", 140))),
        ]
        st = parse_lines(lines, "ESTADO DE CUENTA CHEQUES PAGINA 1 DE 3")
        self.assertEqual(st.bank, "Scotiabank (MX)")
        self.assertEqual(len(st.txns), 1, [t.description for t in st.txns])
        self.assertTrue(st.verified, st.warnings)


class SameSeparatorForThousandsAndDecimals(unittest.TestCase):
    """Banco de Chile imprime '8.161.000.00': el punto hace de separador de miles y de decimales porque el PDF
    perdió la coma. Sin normalizarlo, el importe no parsea y el extracto entero se caía."""

    def test_dots_for_both(self):
        from extractos.numbers import parse_amount
        self.assertEqual(parse_amount("8.161.000.00", "."), D("8161000.00"))
        self.assertEqual(parse_amount("1.223.553,00", ","), D("1223553.00"))   # el formato normal sigue igual

    def test_an_unreadable_balance_marks_the_row_instead_of_crashing(self):
        from datetime import date
        from extractos.parser import _reconcile
        raw = [{"date": date(2025, 6, 2), "desc": "PAGO", "cells": {"debit": "100,00", "balance": "no-es-importe"},
                "page": 1, "raw": "02/06/25 PAGO 100,00 no-es-importe"}]
        txns, _, _desc = _reconcile(raw, D("1000.00"), ",")
        self.assertEqual(len(txns), 1)
        self.assertIn("sin_prueba_saldo_ilegible", txns[0].flags)
        self.assertEqual(txns[0].amount, D("-100.00"))


class CurrencyAfterTheAmount(unittest.TestCase):
    """BBVA España imprime el símbolo detrás del número ('75,29 €', '159.028,14 €') y el '€' del importe queda
    pegado al número del saldo: el saldo caía en la columna del importe y la fila quedaba sin saldo. También
    imprime la fecha como 'F. OPERACIÓN', que no es una columna de saldo."""

    def test_amount_and_balance_land_in_their_columns(self):
        lines = [
            (1, _l(("F.", 40), ("OPERACIÓN", 50), ("CONCEPTO", 200), ("IMPORTE", 377), ("SALDO", 482))),
            (1, [_w("30/06/2026", 40), _w("LIQUIDACION", 120), _w("REMESA", 200),
                 _w("75,29", 384, 30.0), _w("€159.028,14", 412, 78.0), _w("€", 522, 8.0)]),
            (1, [_w("30/06/2026", 40), _w("CARGO", 120), _w("IMPUESTOS", 200),
                 _w("810,00", 384, 32.0), _w("€158.952,85", 414, 76.0), _w("€", 522, 8.0)]),
        ]
        st = parse_lines(lines, "AYUNTAMIENTO DE TERUEL ESTADO DE CUENTA")
        self.assertEqual([t.amount for t in st.txns], [D("75.29"), D("810.00")])
        self.assertEqual([t.balance for t in st.txns], [D("159028.14"), D("158952.85")])

    def test_operating_date_header_is_a_date(self):
        from extractos.parser import _header_kinds
        def w(text, x):
            return {"text": text, "x0": x, "x1": x + 20.0}
        k = _header_kinds([w("F.", 40), w("OPERACIÓN", 50), w("CONCEPTO", 200), w("IMPORTE", 377),
                           w("SALDO", 482)])
        self.assertIn("date", k)


class DescendingStatement(unittest.TestCase):
    """BBVA España imprime lo más nuevo primero: saldo[fila] = saldo[fila de abajo] + importe[fila]. Se
    reconcilia leyendo la lista al revés, y solo si eso no obliga a inventar ningún signo ni ningún monto."""

    def test_newest_first_chain_reconciles(self):
        lines = [
            (1, _l(("F.", 40), ("OPERACIÓN", 50), ("CONCEPTO", 200), ("IMPORTE", 380), ("SALDO", 500))),
            (1, _l(("05/06/2026", 40), ("COBRO", 200), ("1.000,00", 380), ("3.000,00", 500))),
            (1, _l(("04/06/2026", 40), ("PAGO", 200), ("-500,00", 380), ("2.000,00", 500))),
            (1, _l(("03/06/2026", 40), ("COBRO", 200), ("250,00", 380), ("2.500,00", 500))),
            (1, _l(("SALDO", 40), ("ANTERIOR", 90), ("2.250,00", 500))),
        ]
        st = parse_lines(lines, "AYUNTAMIENTO ESTADO DE CUENTA")
        self.assertEqual([str(t.date) for t in st.txns], ["2026-06-05", "2026-06-04", "2026-06-03"])
        self.assertEqual([t.amount for t in st.txns], [D("1000.00"), D("-500.00"), D("250.00")])
        self.assertEqual(st.opening, D("2250.00"))
        self.assertEqual(st.closing, D("3000.00"))
        self.assertTrue(st.verified, st.warnings)
        self.assertTrue(all("cadena_descendente" in t.flags for t in st.txns))

    def test_no_se_da_vuelta_si_hay_que_deducir_un_monto(self):
        # una fila sin importe legible: al revés "cerraría" deduciéndolo del saldo, y eso no se acepta
        lines = [
            (1, _l(("FECHA", 40), ("CONCEPTO", 200), ("IMPORTE", 380), ("SALDO", 500))),
            (1, _l(("05/06/2026", 40), ("COBRO", 200), ("1.000,00", 380), ("3.000,00", 500))),
            (1, _l(("04/06/2026", 40), ("PAGO", 200), ("2.000,00", 500))),
            (1, _l(("03/06/2026", 40), ("COBRO", 200), ("250,00", 380), ("2.500,00", 500))),
        ]
        st = parse_lines(lines, "ESTADO DE CUENTA")
        self.assertFalse(st.verified)


class RepeatedDescriptionIsNotAPageFooter(unittest.TestCase):
    """Monex: el mismo pagador aparece en varias paginas, con el bloque de descripcion repetido palabra por
    palabra. Un pie de pagina se repite a la misma altura; una descripcion repetida cae donde cae el movimiento.
    Antes se descartaban las dos y los movimientos quedaban sin descripcion."""

    HEADER = (("FECHA", 40), ("DESCRIPCION", 120), ("ABONOS", 400), ("SALDO", 520))
    BLOQUE = ("MUNICIPIO DE TLAJOMULCO", "TRANSFERENCIA DEL CLIENTE")

    def _bloque(self, top, page=1):
        return [(page, _lt(top, ("MUNICIPIO", 120), ("DE", 190), ("TLAJOMULCO", 210))),
                (page, _lt(top + 10, ("TRANSFERENCIA", 120), ("DEL", 250), ("CLIENTE", 275)))]

    def _row(self, top, day, amount, balance, page=1):
        return (page, _lt(top, (day, 40), ("ABONO", 120), (amount, 400), (balance, 520)))

    def _lines(self, con_pie=False):
        lines = [(1, _lt(100, *self.HEADER)), (1, _lt(120, ("Saldo", 40), ("inicial:", 70), ("1.000,00", 520))),
                 self._row(140, "01/12/2025", "100,00", "1.100,00")]
        lines += self._bloque(150)
        lines += [self._row(170, "02/12/2025", "200,00", "1.300,00"),
                  (2, _lt(300, *self.HEADER)),
                  self._row(320, "03/12/2025", "300,00", "1.600,00", page=2)]
        lines += self._bloque(330, page=2)
        lines += [self._row(350, "04/12/2025", "400,00", "2.000,00", page=2)]
        if con_pie:                                  # mismo pie, a la misma altura en las dos paginas
            lines += [(1, _lt(700, ("Miembro", 40), ("FDIC", 90))),
                      (2, _lt(700, ("Miembro", 40), ("FDIC", 90)))]
        return lines

    def test_repeated_block_is_kept(self):
        st = parse_lines(self._lines(), "Estado de cuenta")
        self.assertEqual([t.amount for t in st.txns], [D("100.00"), D("200.00"), D("300.00"), D("400.00")])
        for t in (st.txns[0], st.txns[2]):           # el bloque va debajo de su movimiento, en las dos paginas
            self.assertIn("MUNICIPIO", t.description)
            self.assertIn("TRANSFERENCIA", t.description)

    def test_footer_at_the_same_height_is_dropped(self):
        st = parse_lines(self._lines(con_pie=True), "Estado de cuenta")
        self.assertEqual(len(st.txns), 4)
        for t in st.txns:
            self.assertNotIn("FDIC", t.description)


class UnmappedColumnDoesNotOverwriteAReadAmount(unittest.TestCase):
    """Monex: la fila trae seis numeros (abono, cargo, garantia, saldo en garantia, disponible, total) y solo tres
    columnas se conocen. El 0,00 de una columna desconocida se asignaba a 'cargo' y pisaba el 5,80 que estaba
    leido: la fila quedaba con importe 0,00 y no cuadraba contra el saldo."""

    def test_debit_survives_an_unknown_column(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCION", 120), ("ABONOS", 338), ("CARGOS", 420),
                   ("GARANTIA", 500), ("SALDO", 624))),
            (1, _l(("01/12/2025", 40), ("COMISION", 120), ("0.00", 353), ("5.80", 433),
                   ("0.00", 519), ("1,000.00", 645))),
        ]
        st = parse_lines(lines, "Estado de cuenta")
        self.assertEqual([t.amount for t in st.txns], [D("-5.80")])


class RightmostNumberIsTheBalance(unittest.TestCase):
    """Monex: la fila imprime saldo en garantia, disponible y total, y el encabezado solo nombra uno. El saldo de
    la fila es el ultimo numero; si el que se tomo queda a la izquierda de otro, gana el de mas a la derecha."""

    def test_last_balance_column_wins(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCION", 120), ("ABONOS", 338), ("CARGOS", 420),
                   ("GARANTIA", 500), ("SALDO", 624))),
            (1, _l(("01/12/2025", 40), ("DEPOSITO", 120), ("49.21", 349), ("0.00", 433),
                   ("0.00", 519), ("0.00", 595), ("1,031.81", 659), ("1,031.81", 736))),
        ]
        st = parse_lines(lines, "Estado de cuenta")
        self.assertEqual([t.amount for t in st.txns], [D("49.21")])
        self.assertEqual([t.balance for t in st.txns], [D("1031.81")])


class ProseWithHeaderWordsDoesNotMoveTheColumns(unittest.TestCase):
    """Monex: 'Depósito de intereses por saldo Periodo ...' es una descripcion, pero tiene palabras que el parser
    conoce como encabezado ('Depósito' = abono, 'saldo' = saldo). Tomada como encabezado, movia las columnas a
    donde estaban esas palabras y las filas siguientes se leian contra columnas falsas."""

    def test_prose_line_keeps_the_columns(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCION", 120), ("ABONOS", 338), ("CARGOS", 420), ("SALDO", 624))),
            (1, _l(("01/12/2025", 40), ("DEPOSITO", 120), ("100.00", 349), ("0.00", 433), ("1,100.00", 645))),
            (1, _l(("Depósito", 108), ("de", 129), ("intereses", 149), ("por", 181), ("saldo", 194),
                   ("Periodo", 213))),
            (1, _l(("02/12/2025", 40), ("RETIRO", 120), ("0.00", 349), ("25.00", 433), ("1,075.00", 645))),
        ]
        st = parse_lines(lines, "Estado de cuenta")
        self.assertEqual([t.amount for t in st.txns], [D("100.00"), D("-25.00")])
        self.assertEqual([t.balance for t in st.txns], [D("1100.00"), D("1075.00")])


class AStatementWithRowsThatDoNotReconcileHasNoLevel(unittest.TestCase):
    """El nivel es del extracto: si una fila no cierra, el extracto no es 'fila_por_fila' (antes un extracto con 48
    de 51 filas descuadradas salía verde). Tampoco dice 'sin prueba', que sería falso cuando las demás cerraron:
    dice 'parcial', con el número, y nunca se da por verificado."""

    def test_mismatching_row_drops_the_level(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCION", 120), ("ABONOS", 400), ("SALDO", 520))),
            (1, _l(("Saldo", 40), ("inicial:", 70), ("1.000,00", 520))),
            (1, _l(("01/12/2025", 40), ("ABONO", 120), ("100,00", 400), ("1.100,00", 520))),
            (1, _l(("02/12/2025", 40), ("ABONO", 120), ("250,00", 400), ("1.300,00", 520))),
        ]
        st = parse_lines(lines, "Estado de cuenta")
        self.assertEqual(st.proof_level, "parcial")
        self.assertEqual(st.proof.get("rows_descuadran"), 1)
        self.assertFalse(st.verified)


class AnUnknownRowMarkIsNotProof(unittest.TestCase):
    """La regla es "cualquier fila que no cierre o no se pruebe baja el nivel", no una lista de estados: si mañana
    alguien agrega una marca nueva y se olvida de clasificarla, la fila no puede pasar como probada."""

    def test_unknown_flag_leaves_the_row_out(self):
        from datetime import date
        from extractos.model import Statement, Txn, row_level
        self.assertEqual(row_level([]), "verificada")
        self.assertEqual(row_level(["desc_linea_previa"]), "verificada")
        self.assertEqual(row_level(["marca_del_futuro"]), "otra")
        txns = [Txn(date(2025, 12, 1), "OK", D("100"), D("1100")),
                Txn(date(2025, 12, 2), "RARA", D("50"), D("1150"), flags=["marca_del_futuro"])]
        st = Statement("Banco", ".", D("1000"), D("1150"), txns, warnings=[])
        self.assertEqual(st.proof_level, "sin_prueba")
        self.assertFalse(st.verified)
        self.assertEqual(st.row_counts()["otras"], 1)


class DescendingStatementWithOneBadRow(unittest.TestCase):
    """Bankinter imprime lo más nuevo primero y sin signos. Si además una fila no cierra contra su saldo, la
    lectura normal marca todas las filas con el importe y el signo corridos: hay que quedarse con la lectura al
    revés, que explica el documento salvo esa fila, y marcar solo esa."""

    def test_reversed_reading_is_taken_when_it_explains_the_document(self):
        lines = [
            (1, _l(("FECHA", 40), ("DESCRIPCION", 200), ("IMPORTE", 390), ("SALDO", 470))),
            (1, _l(("31/12/2024", 40), ("MOV", 200), ("50,00", 400), ("1.200,00", 480))),
            (1, _l(("30/12/2024", 40), ("MOV", 200), ("40,00", 400), ("1.150,00", 480))),
            (1, _l(("29/12/2024", 40), ("MOV", 200), ("100,00", 400), ("1.100,00", 480))),
            (1, _l(("28/12/2024", 40), ("MOV", 200), ("100,00", 400), ("1.000,00", 480))),
        ]
        st = parse_lines(lines, "Estado de cuenta")
        self.assertEqual(len(st.txns), 4)
        marcadas = [t for t in st.txns if any(f.startswith("balance_mismatch") for f in t.flags)]
        self.assertEqual(len(marcadas), 1, [(t.date, t.amount, t.flags) for t in st.txns])
        self.assertEqual(st.proof_level, "sin_prueba")
        self.assertFalse(st.verified)


class AnexoQueRepiteMovimientos(unittest.TestCase):
    """Credicoop: despues de la tabla de movimientos imprime el 'DETALLE DE TRANSFERENCIAS RECIBIDAS' con las
    mismas transferencias, el originante y el CUIT al lado, y su renglon TOTALES.

    Ese anexo no trae movimientos nuevos: cada renglon repite fecha e importe de un renglon que ya esta en la
    tabla principal. Contarlo otra vez metia en el CSV importes que el banco ya habia contado (en el 03/2025 de
    verdad, siete renglones y 12.722.000,00 de mas). La prueba de que es un detalle y no movimientos nuevos es la
    cadena de la tabla principal: si esos importes fueran movimientos propios, el saldo no cerraria.
    """

    CAB = (("FECHA", 40), ("DESCRIPCION", 120), ("DEBITO", 300), ("CREDITO", 400), ("SALDO", 520))

    def _lineas(self):
        return [
            (1, _l(*self.CAB)),
            (1, _l(("SALDO", 40), ("ANTERIOR", 75), ("-1.000,00", 520))),
            (1, _l(("05/03/25", 40), ("Transferencia", 120), ("Inmediata", 200), ("25.000,00", 400),
                   ("24.000,00", 520))),
            (1, _l(("06/03/25", 40), ("Transf.", 120), ("Interbanking", 165), ("650.000,00", 400),
                   ("674.000,00", 520))),
            (1, _l(("07/03/25", 40), ("Comision", 120), ("500,00", 300), ("673.500,00", 520))),
            # el anexo: titulo, encabezado sin columna de saldo, dos renglones que ya estan arriba y su total
            (2, _l(("TRANSFERENCIAS", 40), ("PESOS", 120), ("del:", 180), ("05/03/2025", 215),
                   ("al:", 280), ("31/03/2025", 305))),
            (2, _l(("FECHA", 40), ("ORIGINANTE", 120), ("CUIT", 240), ("ORIG.", 270), ("REFERENCIA", 320),
                   ("DEBITO", 450), ("CREDITO", 520))),
            (2, _l(("05/03/25", 40), ("SOSTEN", 120), ("MUTUO", 165), ("SRL", 205), ("30714678619", 240),
                   ("VAR", 320), ("25.000,00", 520))),
            (2, _l(("06/03/25", 40), ("SOSTEN", 120), ("MUTUO", 165), ("SRL", 205), ("30714678619", 240),
                   ("VAR", 320), ("650.000,00", 520))),
            (2, _l(("TOTALES", 40), ("675.000,00", 520))),
        ]

    def test_el_anexo_no_suma_movimientos(self):
        st = parse_lines(self._lineas(), "Banco Credicoop Cooperativo Limitado")
        self.assertEqual([t.amount for t in st.txns], [D("25000.00"), D("650000.00"), D("-500.00")],
                         [t.description for t in st.txns])
        # el importe de cada transferencia aparece una sola vez: el anexo no lo vuelve a contar
        self.assertEqual([t.amount for t in st.txns].count(D("25000.00")), 1)
        self.assertEqual([t.amount for t in st.txns].count(D("650000.00")), 1)
        self.assertEqual(sum(t.amount for t in st.txns), D("674500.00"))
        self.assertTrue(st.verified, st.warnings)
        self.assertEqual(st.proof_level, "fila_por_fila")

    def test_la_nota_deja_verificar_a_ojo(self):
        st = parse_lines(self._lineas(), "Banco Credicoop Cooperativo Limitado")
        nota = " ".join(st.notes)
        self.assertIn("2 movimientos", nota)          # cuantos renglones se descartaron
        self.assertIn("675.000,00", nota)             # cuanto sumaban
        self.assertIn("TRANSFERENCIAS", nota)         # de que tabla salieron
        self.assertIn("imprime un total de", nota)    # el total impreso, para compararlo con el PDF

"""El juez y el comparador del bench: lo que cuenta como fila probada y como fila exacta.

Sin estos tests, un lector que devuelve la fecha sin anio (porque el documento solo imprime dia y mes) figuraba
como 30 fechas mal leidas, y las bandas que se solapan figuraban como filas nuevas.
"""
import unittest
from datetime import date
from decimal import Decimal

from bench.estrategias import _anio_de, _fecha, comparar, juez


class T:
    def __init__(self, dia, amount, balance=None):
        self.date, self.amount, self.balance = dia, Decimal(amount), balance


class BenchEstrategias(unittest.TestCase):
    def test_la_fecha_sin_anio_sale_del_documento(self):
        self.assertIsNone(_fecha("02/01"))
        self.assertEqual(_fecha("02/01", 2024), date(2024, 1, 2))
        self.assertEqual(_fecha("2-1-24"), date(2024, 1, 2))

    def test_el_anio_es_el_que_imprime_el_documento(self):
        ref = [T(date(2024, 1, 2), "1"), T(date(2024, 1, 3), "2"), T(date(2023, 12, 31), "3")]
        self.assertEqual(_anio_de(ref), 2024)

    def test_una_fila_sin_saldo_previo_no_se_prueba(self):
        rows = [{"date": "02/01", "amount": "100", "balance": "100"},
                {"date": "03/01", "amount": "-20", "balance": "80"}]
        self.assertEqual(juez(rows), {"filas": 2, "con_saldo": 2, "probadas": 1})

    def test_la_fila_repetida_del_solape_no_cuenta_dos_veces(self):
        ref = [T(date(2024, 1, 2), "100", Decimal("100")), T(date(2024, 1, 3), "-20", Decimal("80"))]
        rows = [{"date": "02/01/2024", "amount": "100", "balance": "100"},
                {"date": "03/01/2024", "amount": "-20", "balance": "80"},
                {"date": "03-01-2024", "amount": "-20.00", "balance": "80.00"}]   # la misma fila, otra vez
        c = comparar(rows, ref, 2024)
        self.assertEqual((c["exactas"], c["repetidas"], c["faltantes"]), (2, 1, 0))

    def test_el_importe_mal_leido_se_nombra(self):
        ref = [T(date(2024, 1, 2), "100", Decimal("100")), T(date(2024, 1, 3), "-20", Decimal("80"))]
        rows = [{"date": "02/01", "amount": "100", "balance": "100"},
                {"date": "03/01", "amount": "-200", "balance": "80"}]     # importe con un cero de mas
        c = comparar(rows, ref, 2024)
        self.assertEqual((c["exactas"], c["importe_mal"], c["faltantes"]), (1, 1, 1))

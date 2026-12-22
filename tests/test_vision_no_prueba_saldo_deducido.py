"""El respaldo por vision no puede probar la primera fila contra un saldo inicial deducido de ella misma.

Si el documento no imprime el saldo anterior, la primera fila no se prueba, y el extracto queda en parcial con su
numero, igual que en la lectura de texto. Antes la vision deducia el saldo inicial (b - a) y lo usaba para probar,
asi que la misma fila se probaba contra si misma y el extracto salia verificado fila por fila: un verde que el
documento no respalda.
"""
import unittest
from datetime import date
from decimal import Decimal

from extractos.parser import statement_from_rows


def _r(dia, amount, balance):
    cells = {"amount": str(amount)}
    if balance is not None:
        cells["balance"] = str(balance)
    return {"date": dia, "desc": "movimiento", "cells": cells, "alt": [str(amount)], "page": 1, "raw": "",
            "noyear": False, "sec_sign": None, "grp": 0, "tgroup": 0}


FILAS = [_r(date(2025, 8, 12), "1000.00", "5000.00"),
         _r(date(2025, 9, 23), "-1000.00", "4000.00"),
         _r(date(2025, 10, 28), "-10.53", "3989.47")]


class VisionSinSaldoAnterior(unittest.TestCase):
    def test_sin_saldo_impreso_la_primera_fila_no_se_prueba(self):
        st = statement_from_rows([dict(r) for r in FILAS], dec=".", bank="Cajamar")
        self.assertEqual(len(st.txns), 3)
        self.assertEqual(st.proof_level, "parcial")
        self.assertFalse(st.verified)
        self.assertEqual(st.proof["motivo_parcial"], "sin_saldo_anterior")
        self.assertEqual(st.proof["rows_sin_prueba"], 1)

    def test_el_saldo_deducido_se_muestra_pero_no_prueba(self):
        st = statement_from_rows([dict(r) for r in FILAS], dec=".", bank="Cajamar")
        self.assertEqual(st.opening, Decimal("4000.00"))     # b - a del primer renglon, para mostrar
        self.assertTrue(st.proof.get("opening_derived"))
        self.assertNotEqual(st.proof_level, "fila_por_fila")

    def test_con_saldo_impreso_si_se_prueba(self):
        st = statement_from_rows([dict(r) for r in FILAS], opening=Decimal("4000.00"), dec=".", bank="Cajamar")
        self.assertEqual(st.proof_level, "fila_por_fila")
        self.assertTrue(st.verified)
        self.assertNotIn("opening_derived", st.proof)

"""El parser nunca deriva un importe: si no lo leyo del renglon, la fila lo dice y el extracto no verifica.

Estos tests no prueban los dos casos de hoy: recorren el codigo y revientan si aparece un camino nuevo que
asigne un monto sin marcarlo, o si alguien le saca la marca a uno de los que ya estan.
"""
import os
import re
import unittest

from extractos import parser, repair

# marcas que dicen que el monto (o su signo) no salio del renglon tal como lo imprime el banco
MARCAS = ("amount_from_balance", "repaired_by_model", "signo_del_saldo", "sign_fixed_by_balance",
          "sign_por_dbcr", "sign_por_seccion", "signo_convencion_tarjeta", "importe_elegido_por_saldo")
# lineas que no derivan nada: leen el monto de una celda del PDF o de la respuesta del modelo, o dejan el
# valor en neutro antes de decidir
LECTURAS = ("parse_amount", "json.loads")
NEUTRAS = re.compile(r"=\s*(?:None|Decimal\(0\))\s*$")


def _fuentes():
    for mod in (parser, repair):
        with open(mod.__file__, encoding="utf-8") as f:
            yield os.path.basename(mod.__file__), f.read().splitlines()


class NingunImporteDerivadoSinMarca(unittest.TestCase):
    def test_cada_asignacion_de_importe_tiene_su_marca(self):
        sin_marca = []
        for nombre, lineas in _fuentes():
            for i, linea in enumerate(lineas):
                if not re.match(r"\s*(?:amt|amount|t\.amount)\b[^=]*=(?!=)", linea):
                    continue
                if any(x in linea for x in LECTURAS) or NEUTRAS.search(linea):
                    continue
                contexto = " ".join(lineas[i:i + 2])          # la marca se pone en la misma linea o al lado
                if not any(m in contexto for m in MARCAS):
                    sin_marca.append(f"{nombre}:{i + 1}: {linea.strip()}")
        self.assertEqual(sin_marca, [],
                         "estas asignaciones de importe no marcan la fila como derivada:\n" + "\n".join(sin_marca))

    def test_los_caminos_conocidos_siguen_marcando(self):
        """Si alguien borra la marca de uno de los caminos que ya existen, esto falla aunque el codigo compile."""
        codigo = "\n".join("\n".join(l) for _, l in _fuentes())
        for marca, contexto in (("amount_from_balance", "flags + [\"amount_from_balance\"]"),
                                ("repaired_by_model", '"repaired_by_model"'),
                                ("signo_convencion_tarjeta", '"signo_convencion_tarjeta"'),
                                ("sign_por_dbcr", '"sign_por_dbcr"'),
                                ("sign_por_seccion", '"sign_por_seccion"')):
            self.assertIn(contexto, codigo, marca)


class LaMarcaBloqueaElVeredicto(unittest.TestCase):
    """Comportamiento: una fila marcada nunca deja el extracto verificado, aunque todo cuadre."""

    def _stmt(self, flag):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        return Statement("Banco X", ",", D("100.00"), D("90.00"),
                         [Txn(date(2026, 10, 3), "PAGO", D("-10.00"), D("90.00"), flags=[flag])])

    def test_ninguna_marca_deja_pasar_el_extracto(self):
        for marca in ("amount_from_balance", "repaired_by_model", "signo_del_saldo",
                      "balance_mismatch:1.00", "sin_prueba"):
            st = self._stmt(marca)
            self.assertFalse(st.verified, marca)
            self.assertNotEqual(st.proof_level, "fila_por_fila", marca)
            self.assertGreater(st.row_counts()["otras"] + st.row_counts()["sin_prueba"] + st.row_counts()["signo_del_saldo"],
                               0, marca)


if __name__ == "__main__":
    unittest.main()

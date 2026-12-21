"""El registro de compatibilidad no puede decir mas de lo que prueba."""
import unittest

from extractos import compat, profiles


class Registro(unittest.TestCase):
    def test_vocabulario(self):
        for fila in compat.filas():
            self.assertIn(fila["nivel"], compat.NIVELES)
            for e in fila["archivos"]:
                self.assertIn(e["prueba"], compat.NIVELES, e)
                self.assertIn(e["prueba"], ("verificado", "signo_del_saldo", "por_total_seccion", "cuadra_por_total",
                                           "sin_movimientos"), e)

    def test_cada_archivo_tiene_fuente_y_movimientos(self):
        for banco, evidencias in compat.BANCOS.items():
            self.assertTrue(evidencias, banco)
            for e in evidencias:
                self.assertTrue(e["fuente"].startswith("http"), e)
                if e["prueba"] == "sin_movimientos":
                    self.assertEqual(e["movimientos"], 0, e)     # un resumen no trae movimientos, y se dice
                else:
                    self.assertGreater(e["movimientos"], 0, e)
                self.assertRegex(e["fecha"], r"^\d{4}-\d{2}-\d{2}$")

    def test_nivel_es_el_mejor_archivo(self):
        for banco, evidencias in compat.BANCOS.items():
            pruebas = {e["prueba"] for e in evidencias}
            esperado = next(n for n in compat.ORDEN if n in pruebas)
            self.assertEqual(compat.nivel_banco(banco), esperado, banco)

    def test_un_banco_no_es_verificado_sin_archivo_verificado(self):
        for fila in compat.filas():
            if fila["nivel"] == "verificado":
                self.assertTrue(any(e["prueba"] == "verificado" for e in fila["archivos"]), fila["banco"])

    def test_todos_los_perfiles_estan_declarados(self):
        # Todo perfil esta declarado: como hipotesis sin archivo, o como perfil ya probado contra un PDF real
        # (Actinver, que no verifica igual porque su resumen imprime la cartera de fondos como saldo final).
        probados = {p["slug"] for p in profiles.PROFILES.values() if p.get("validated")}
        self.assertEqual(compat.perfiles_declarados() | probados, compat.perfiles_del_parser())

    def test_un_perfil_nunca_cuenta_como_banco_probado(self):
        for banco, slug in compat.PERFILES_SIN_ARCHIVO.items():
            self.assertIn(slug, profiles.PROFILES)
            self.assertNotEqual(compat.nivel_banco(banco), "verificado", banco)
            self.assertFalse(compat.BANCOS.get(banco), banco)

    def test_banco_sin_perfil_ni_archivo_es_sin_evidencia(self):
        self.assertEqual(compat.nivel_banco("Banco Provincia"), "sin_evidencia")

    def test_texto_muestra_los_niveles(self):
        t = compat.texto()
        for nivel in ("verificado", "solo_perfil", "por_total_seccion"):
            self.assertIn(nivel, t)

    def test_cada_nivel_tiene_texto_y_orden(self):
        self.assertEqual(set(compat.NIVELES), set(compat.ORDEN))   # un nivel nuevo no se puede olvidar del orden


if __name__ == "__main__":
    unittest.main()

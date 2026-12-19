"""La deteccion de banco decide que perfil se aplica y con que separador se leen los numeros."""
import unittest

from extractos.banks import detect_bank


class Deteccion(unittest.TestCase):
    def test_banco_del_bajio(self):
        for t in ("BANCO DEL BAJIO S.A., INSTITUCION DE BANCA MULTIPLE.",
                  "BanBajío", "BANCO DEL BAJÍO, S.A."):
            self.assertEqual(detect_bank(t), "Banco del Bajío", t)

    def test_banregio(self):
        self.assertEqual(
            detect_bank("Banco Regional, S.A. Institucion de Banca Multiple, Banregio Grupo Financiero"),
            "Banregio")

    def test_gana_el_que_aparece_primero(self):
        # el banco emisor va en el encabezado; los comercios aparecen despues en los movimientos
        self.assertEqual(detect_bank("BANCO DEL BAJIO S.A. ... PAGO A BBVA BANCOMER"), "Banco del Bajío")
        self.assertEqual(detect_bank("BBVA BANCOMER ... transferencia desde BANCO DEL BAJIO"), "BBVA (MX)")

    def test_sin_banco_es_desconocido(self):
        self.assertEqual(detect_bank("ESTADO DE CUENTA, periodo enero"), "Desconocido")


if __name__ == "__main__":
    unittest.main()

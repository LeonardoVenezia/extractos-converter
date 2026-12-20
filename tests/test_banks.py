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

    def test_banco_azteca(self):
        self.assertEqual(detect_bank("BANCO AZTECA SA INSTITUCION DE BANCA MULTIPLE"), "Banco Azteca")

    def test_una_clave_corta_no_gana_dentro_de_un_qr(self):
        # la cadena base64 del QR de Banco Azteca contiene 'bci' y hacia detectar Banco de Chile
        self.assertEqual(detect_bank("HJFNgqbIAKEKsEpbj35dKC7T+bhJrkkz+xuynOaIxigsNt3fuTbnQJSdJAtSDOJGQF9+p"), "Desconocido")

    def test_bancos_espanoles_que_imprimen_su_nombre(self):
        # el Ayuntamiento de Teruel publica extractos de varios bancos; dos de ellos dicen el nombre y no estaban
        # en la lista, asi que quedaban como Desconocido aunque el nombre este impreso en la primera linea
        self.assertEqual(detect_bank("UNICAJA BANCO n.º cuenta IBAN: ES** 2103 ******** **** 5967"), "Unicaja")
        self.assertEqual(detect_bank("CAJAMAR Número de cuenta: ES******3900*******0013"), "Cajamar")

    def test_un_iban_enmascarado_no_inventa_el_banco(self):
        # Ibercaja 2/2025 no imprime el nombre en ninguna pagina: el banco es Desconocido, no se adivina
        self.assertEqual(detect_bank("Ayuntamiento de Teruel Número de cuenta: 20853852 **8879"), "Desconocido")

    def test_banco_monex(self):
        self.assertEqual(detect_bank("FIDEICOMISO F/3087 BANCO MONEX, S.A INSTITUCION DE BANCA MULTIPLE"), "Banco Monex")

    def test_banco_actinver_gana_sobre_el_monex_del_detalle(self):
        # el estado de cuenta de Actinver imprime su nombre en la cabecera y nombra a Banco Monex recien en el
        # detalle de una transferencia: gana el que aparece primero, que es el emisor
        texto = ("Banco Actinver, S.A. Institución de Banca Múltiple\n"
                 "Cuenta Clabe: 133180000074761531\n"
                 "Emisor: BMONEX, Ordenante: FIDEICOMISO F/3087\nBANCO MONEX, S.A INST")
        self.assertEqual(detect_bank(texto), "Banco Actinver")

    def test_banca_mifel(self):
        self.assertEqual(detect_bank("Banca Mifel, S.A., Institución de Banca Múltiple, Grupo Financiero Mifel"),
                         "Banca Mifel")

    def test_sin_el_nombre_el_iban_dice_el_banco(self):
        # los ayuntamientos publican titular y cuenta, sin el nombre del banco en ninguna pagina
        self.assertEqual(detect_bank("Titular: AYUNTAMIENTO DE TERUEL\nCuenta:  ES**2100***********1280"),
                         "CaixaBank")
        self.assertEqual(detect_bank("Cuenta ES9121000418450200051332 saldo"), "CaixaBank")
        self.assertEqual(detect_bank("IBAN ES**0182***********1234"), "BBVA (ES)")

    def test_sin_banco_es_desconocido(self):
        self.assertEqual(detect_bank("ESTADO DE CUENTA, periodo enero"), "Desconocido")


if __name__ == "__main__":
    unittest.main()

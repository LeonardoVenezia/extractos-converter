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

    def test_la_cuenta_impresa_sin_iban_tambien_dice_la_entidad(self):
        # Ibercaja 2/2024 y 2/2025 no imprimen el nombre del banco en ninguna pagina. Antes quedaban como
        # Desconocido ('no se adivina'), pero la cuenta impresa es un numero espanol y sus cuatro primeros digitos
        # son la entidad (2085 Ibercaja), igual que en el IBAN: es un dato del documento, no una adivinanza.
        # Lo que no se toma es una cuenta corrida de once digitos que empieza igual por casualidad.
        self.assertEqual(detect_bank("Ayuntamiento de Teruel Número de cuenta: 20853852 **8879"), "Ibercaja")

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


class BancoPorEncabezado(unittest.TestCase):
    """El banco del documento se decide por el encabezado y el pie legal, no por un nombre dentro de un movimiento."""

    def test_un_nombre_dentro_de_un_movimiento_no_decide(self):
        from extractos.banks import detect_bank_detalle
        lineas = ["ESTADO DE CUENTA AL 30 DE SEPTIEMBRE DE 2026",
                  "CLIENTE: 144500635",
                  "18 SEP PAGO RECIBIDO DE BANORTE POR",
                  "ORDEN DE INSTITUTO MUNICIPAL DE LA MUJER",
                  "Banamex Resuelve"]
        # 'BANORTE' aparece antes, pero dentro de un movimiento: gana el pie legal
        self.assertEqual(detect_bank_detalle(lineas), ("Banamex", None))

    def test_si_el_unico_indicio_es_un_movimiento_no_se_decide(self):
        from extractos.banks import detect_bank_detalle
        lineas = ["ESTADO DE CUENTA AL 31 DE DICIEMBRE DE 2024",
                  "30-12-2024 TRANSFERENCIA OTRA ENTIDAD DEVOLUCION RECARGO TGSS A IBERCAJA -13.130,56 961134,7"]
        self.assertEqual(detect_bank_detalle(lineas), ("Desconocido", "solo_movimientos"))

    def test_el_extracto_sin_banco_detectado_lo_dice(self):
        from extractos.parser import parse_lines
        from tests.test_realworld import _l
        lines = [(1, _l(("FECHA", 40), ("CONCEPTO", 120), ("IMPORTE", 300), ("SALDO", 400))),
                 (1, _l(("30-12-2024", 40), ("TRANSFERENCIA", 120), ("A", 240), ("IBERCAJA", 270),
                        ("-13.130,56", 300), ("961.134,70", 400)))]
        st = parse_lines(lines, "ESTADO DE CUENTA")
        self.assertEqual(st.bank, "Desconocido")
        self.assertTrue(any("aparece solo dentro de movimientos" in w for w in st.warnings), st.warnings)

    def test_un_encabezado_sigue_ganando(self):
        from extractos.banks import detect_bank_detalle
        lineas = ["ESTADO DE CUENTA / ENLACE GLOBAL PM S/INTERESES",
                  "18 SEP PAGO RECIBIDO DE SANTANDER POR ORDEN DE X",
                  "Banorte, S.A."]
        self.assertEqual(detect_bank_detalle(lineas), ("Banorte", None))


class BancoPorNumeroDeCuenta(unittest.TestCase):
    """Cuando el PDF no imprime el nombre del banco, el numero de cuenta dice la entidad (2085 Ibercaja)."""

    def test_cuenta_espanola_agrupada_dice_la_entidad(self):
        from extractos.banks import detect_bank_detalle
        lineas = ["Ayuntamiento de Teruel", "Número de cuenta: 20853852 **8879",
                  "30-12-2024 TRANSFERENCIA OTRA ENTIDAD DEVOLUCION RECARGO TGSS A IBERCAJA -13.130,56 961134,7"]
        # 'IBERCAJA' aparece solo en un movimiento, pero la cuenta es de Ibercaja (y el motivo lo dice)
        self.assertEqual(detect_bank_detalle(lineas), ("Ibercaja", "cuenta"))

    def test_una_cuenta_corrida_no_se_toma_por_iban_espanol(self):
        from extractos.banks import detect_iban
        # 0049 es Santander en el IBAN espanol: una cuenta mexicana de once digitos que empieza igual no lo es
        self.assertIsNone(detect_iban("Número de cuenta: 0049123456"))
        self.assertIsNone(detect_iban("Número de cuenta: 01234567890"))


class DeDondeSalioElBanco(unittest.TestCase):
    """Cuando el banco sale del codigo de cuenta y no de un nombre impreso, el extracto tiene que decirlo."""

    def test_el_motivo_dice_si_salio_del_iban_o_de_la_cuenta(self):
        from extractos.banks import detect_bank_detalle
        self.assertEqual(detect_bank_detalle(["Ayuntamiento de Teruel", "Número de cuenta: 20853852 **8879"]),
                         ("Ibercaja", "cuenta"))
        self.assertEqual(detect_bank_detalle(["Ayuntamiento de Teruel", "Cuenta IBAN: ES** 2100 **** **** 5967"]),
                         ("CaixaBank", "iban"))

    def test_el_extracto_lo_dice_en_una_nota_que_no_cambia_el_veredicto(self):
        from extractos.parser import parse_lines
        from tests.test_realworld import _l
        lines = [(1, _l(("Número", 40), ("de", 90), ("cuenta:", 110), ("20853852", 170), ("**8879", 230))),
                 (1, _l(("F. OPERACION", 40), ("CONCEPTO", 140), ("IMPORTE", 300), ("SALDO", 400))),
                 (1, _l(("31-12-2024", 40), ("TRANSFERENCIA", 140), ("INTERNA", 240), ("100,00", 300),
                        ("1.100,00", 400)))]
        st = parse_lines(lines, "")
        self.assertEqual(st.bank, "Ibercaja")
        self.assertTrue(any("se detectó por el código de entidad de la cuenta impresa" in n for n in st.notes),
                        st.notes)
        self.assertEqual(st.warnings, [])          # una nota no es una advertencia: no cambia el veredicto


class BancoFueraDelEncabezado(unittest.TestCase):
    """Cuando el nombre no está en el encabezado: qué evidencia alcanza y cuál no."""

    def test_la_marca_en_la_leyenda_del_pie_alcanza(self):
        # Itaú Brasil: el encabezado no nombra el banco, la leyenda del pie sí, una sola vez
        from extractos.banks import detect_bank_detalle
        lineas = ["Extrato de conta corrente - 31/07/2024 a 31/08/2024",
                  "Data Lancamento Valor (R$) Saldo (R$)",
                  "31/07 SISPAG FORNECEDORES 8219 280.990,10-",
                  "Legenda:", "Itau"]
        self.assertEqual(detect_bank_detalle(lineas)[0], "Itaú (BR)")

    def test_el_encabezado_le_gana_a_una_tabla_anexa(self):
        # Monex: el encabezado dice el emisor; mas abajo una tabla anexa nombra BBVA y un renglon dice BANAMEX
        from extractos.banks import detect_bank_detalle
        lineas = ["FIDEICOMISO F/3087 BANCO MONEX, S.A INSTITUCION DE BANCA MULTIPLE,",
                  "30/Abr INT 116013423 0.00 5.80 2,077,129.99",
                  "BBVA MEXICO",
                  "30/Abr BANAMEX 116013423 0.00 5.80 0.00 2,077,129.99"]
        self.assertEqual(detect_bank_detalle(lineas)[0], "Banco Monex")

    def test_dos_bancos_en_el_encabezado_no_deciden(self):
        from extractos.banks import detect_bank_detalle
        lineas = ["ESTADO DE CUENTA BANORTE", "CONVENIO BANAMEX",
                  "30/Abr INT 116013423 0.00 5.80 2,077,129.99"]
        self.assertEqual(detect_bank_detalle(lineas), ("Desconocido", "nombres_en_contradiccion"))

    def test_un_nombre_solo_dentro_de_un_movimiento_no_decide(self):
        from extractos.banks import detect_bank_detalle
        lineas = ["ESTADO DE CUENTA",
                  "30/Abr SPEI RECIBIDO DE BBVA MEXICO 1.000,00"]
        self.assertEqual(detect_bank_detalle(lineas), ("Desconocido", "solo_movimientos"))

    def test_el_motivo_dice_de_donde_salio_el_banco(self):
        from extractos.banks import detect_bank_detalle
        pie = ["Extrato de conta corrente - 31/07/2024 a 31/08/2024",
               "31/07 SISPAG FORNECEDORES 8219 280.990,10-", "Legenda:", "Itau"]
        self.assertEqual(detect_bank_detalle(pie), ("Itaú (BR)", "pie"))
        dominio = ["BANCO POPULAR", "www.bancopopular.com.co", "31/07 MOV 1.000,00"]
        self.assertEqual(detect_bank_detalle(dominio), ("Banco Popular (CO)", "dominio"))

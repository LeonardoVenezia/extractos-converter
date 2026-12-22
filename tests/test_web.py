import os, tempfile, threading, unittest, urllib.request, urllib.error, uuid
from http.server import ThreadingHTTPServer
from extractos import web
from tests import fixtures as F


def post(url, pdf, fmt="csv", ver=False):
    b = uuid.uuid4().hex
    body = (f'--{b}\r\nContent-Disposition: form-data; name="fmt"\r\n\r\n{fmt}\r\n'
            + (f'--{b}\r\nContent-Disposition: form-data; name="ver"\r\n\r\n1\r\n' if ver else '')
            + f'--{b}\r\nContent-Disposition: form-data; name="pdf"; filename="a.pdf"\r\nContent-Type: application/pdf\r\n\r\n').encode() + pdf + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(url, body, {"Content-Type": f"multipart/form-data; boundary={b}"})
    try:
        return urllib.request.urlopen(req)
    except urllib.error.HTTPError as e:
        return e


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}/"
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); F.es_statement(p)
        cls.pdf = open(p, "rb").read()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def setUp(self): web._usage.clear()

    def test_form(self):
        self.assertIn(b"Extracto", urllib.request.urlopen(self.url).read())
    def test_csv_and_xlsx(self):
        r = post(self.url, self.pdf)
        self.assertEqual(r.status, 200); self.assertEqual(r.headers["X-Verificado"], "true")
        self.assertIn("2026-10", r.headers["Content-Disposition"])      # el período queda en el nombre del archivo
        self.assertEqual(len(r.read().decode().strip().splitlines()), 13)
        r = post(self.url, self.pdf, "xlsx")
        self.assertEqual(r.read()[:2], b"PK")
    def test_ofx_qif_split(self):
        self.assertIn(b"<OFX>", post(self.url, self.pdf, "ofx").read())
        self.assertIn(b"!Type:Bank", post(self.url, self.pdf, "qif").read())
        self.assertGreater(len(post(self.url, self.pdf, "csvsplit").read()), 50)
    def test_busy(self):
        old = web._slots; web._slots = threading.BoundedSemaphore(1); web._slots.acquire()
        try: self.assertEqual(post(self.url, self.pdf).code, 503)
        finally: web._slots = old
        self.assertEqual(post(self.url, self.pdf).status, 200)
    def test_si_el_ocr_no_termina_a_tiempo_lo_dice(self):
        """Un pedido de la web no queda colgado: corte limpio y mensaje, nunca un archivo vacio."""
        viejo = web.parse_pdf
        def lento(*a, **k):
            from extractos.ocr import OcrTimeout
            raise OcrTimeout("tarde")
        web.parse_pdf = lento
        try:
            r = post(self.url, self.pdf)
        finally:
            web.parse_pdf = viejo
        self.assertEqual(r.code, 504)
        pagina = r.read().decode()
        self.assertIn("No se pudo convertir", pagina)
        self.assertIn("OCR pasó el límite", pagina)
        self.assertIn("terminal", pagina)

    def test_resumen_antes_de_descargar(self):
        r = post(self.url, self.pdf, ver=True)
        self.assertEqual(r.status, 200)
        page = r.read().decode()
        self.assertIn("Verificado fila por fila", page)
        self.assertIn("12 movimientos", page)
        link = [w for w in page.split("'") if w.startswith("/d/")][0]
        got = urllib.request.urlopen(self.url.rstrip("/") + link)
        self.assertEqual(len(got.read().decode().strip().splitlines()), 13)
        with self.assertRaises(urllib.error.HTTPError) as e:      # el enlace es de un solo uso
            urllib.request.urlopen(self.url.rstrip("/") + link)
        self.assertEqual(e.exception.code, 404)

    def test_resumen_dice_no_verificado_y_por_que(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        st = Statement("Banco X", ",", D("100.00"), D("50.00"),
                       [Txn(date(2026, 10, 3), "PAGO", D("-10.00"), D("90.00"),
                            flags=["balance_mismatch:-50.00"])],
                       warnings=["1 movimientos no cuadran con el saldo impreso"])
        page = web._summary_page(st, "tok", "extracto.csv", {})
        self.assertIn("Sin verificar", page)
        self.assertIn("no cuadran con el saldo impreso", page)
        self.assertIn("/d/tok", page)

    def test_resumen_dice_por_total_de_su_tabla(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        st = Statement("Banco X", ",", None, None,
                       [Txn(date(2026, 9, 2), "VALERI", D("1437344.13"), None, flags=["cubierto_por_total_seccion"]),
                        Txn(date(2026, 9, 11), "GALLO", D("1367058.18"), None, flags=["cubierto_por_total_seccion"])],
                       warnings=["2 de 2 movimientos se prueban por el total impreso de su tabla"],
                       proof={"level": "por_total_seccion"})
        page = web._summary_page(st, "tok", "extracto.csv", {})
        self.assertIn("Parcialmente verificado", page)           # hay prueba: no es "sin verificar"
        self.assertNotIn("Sin verificar", page)
        self.assertIn("por total de su tabla", page)
        self.assertIn("2 filas por el total de su tabla", page)  # el conteo va en la fila Filas, una sola vez
        self.assertIn("Revisá el detalle antes de usarlo.", page)
        self.assertNotIn("revisá las filas marcadas", page)      # en este nivel no hay filas marcadas que revisar
        self.assertNotIn("Verificado fila por fila", page)

    def test_el_nombre_del_archivo_lleva_banco_y_periodo(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        st = Statement("Banco Credicoop", ",", None, None,
                       [Txn(date(2024, 9, 2), "A", D("1")), Txn(date(2024, 9, 30), "B", D("1"))])
        self.assertEqual(web._nombre_archivo(st, "csv"), "extracto-banco-credicoop-2024-09.csv")
        self.assertEqual(web._nombre_archivo(st, "csv", "split"), "extracto-banco-credicoop-2024-09-split.csv")
        cruza = Statement("Banco Credicoop", ",", None, None,
                          [Txn(date(2024, 12, 30), "A", D("1")), Txn(date(2025, 1, 5), "B", D("1"))])
        self.assertEqual(web._nombre_archivo(cruza, "ofx"),
                         "extracto-banco-credicoop-2024-12_a_2025-01.ofx")
        self.assertEqual(st.periodo, "septiembre 2024")
        self.assertEqual(cruza.periodo, "diciembre 2024 - enero 2025")
        self.assertEqual(Statement("X", ",", None, None, []).periodo, "")

    def test_un_mes_sin_movimientos_lleva_el_periodo_en_el_nombre(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement
        mifel = Statement("Banca Mifel", ",", D("0.00"), D("0.00"), [],
                          periodo_impreso=(date(2024, 11, 1), date(2024, 11, 30)))
        self.assertEqual(mifel.periodo, "noviembre 2024")
        self.assertEqual(web._nombre_archivo(mifel, "csv"), "extracto-banca-mifel-2024-11.csv")
        # si el documento no imprime periodo, el nombre no inventa uno
        self.assertEqual(web._nombre_archivo(Statement("Banca Mifel", ",", None, None, []), "csv"),
                         "extracto-banca-mifel.csv")

    def test_sin_movimientos_no_se_inventa_la_fila_de_saldo(self):
        from decimal import Decimal as D
        from extractos.model import Statement
        # el extracto imprime 0.00: se muestra el saldo impreso, una vez, sin flecha de recorrido
        imprime = web._summary_page(Statement("Banca Mifel", ".", D("0.00"), D("0.00"), [],
                                             proof={"sin_movimientos": True}), "t", "a.csv", {})
        self.assertIn("<dt>Saldo</dt><dd>0.00</dd>", imprime)
        self.assertNotIn("0.00 → 0.00", imprime)
        # el extracto no imprime saldo: no hay fila Saldo, y sobre todo no un '— → —' que parezca un dato
        nada = web._summary_page(Statement("Banco Monex", ",", None, None, [],
                                           proof={"sin_movimientos": True}), "t", "a.csv", {})
        self.assertNotIn("<dt>Saldo</dt>", nada)
        self.assertNotIn("→", nada)

    def test_el_periodo_aparece_en_la_tarjeta(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        st = Statement("Banco Credicoop", ",", D("0.00"), D("0.00"),
                       [Txn(date(2024, 9, 2), "A", D("1"), D("1"))])
        page = web._summary_page(st, "t", "extracto.csv", {})
        self.assertIn("Banco Credicoop · septiembre 2024", page)

    def test_un_mes_sin_movimientos_no_sale_en_rojo(self):
        from decimal import Decimal as D
        from extractos.model import Statement
        vacio = web._summary_page(Statement("Banco X", ",", D("0.00"), D("0.00"), [],
                                            warnings=["el extracto trae la tabla de movimientos vacía"],
                                            proof={"sin_movimientos": True}), "t", "a.csv", {})
        self.assertIn("Sin movimientos", vacio)
        self.assertIn("verdict vacio", vacio)                    # gris: no hay nada que probar, no es un fallo
        self.assertNotIn("Sin verificar", vacio)
        self.assertIn("tabla de movimientos vacía", vacio)
        # un documento sin tabla no es un extracto vacío: es un formato que no se reconoció, y sale en rojo
        raro = web._summary_page(Statement("Banco X", ",", None, None, [],
                                           warnings=["no se reconoció el formato del extracto"],
                                           proof={"estado": "formato_no_reconocido"}), "t", "a.csv", {})
        self.assertIn("Formato no reconocido", raro)
        self.assertIn("verdict bad", raro)
        self.assertNotIn("Sin movimientos", raro)
        # una tabla que existe y no se pudo leer tampoco es un extracto sin movimientos
        ilegible = web._summary_page(Statement("Banco X", ",", None, None, [],
                                               warnings=["no se pudo leer la tabla del extracto"],
                                               proof={"estado": "tabla_no_leida"}), "t", "a.csv", {})
        self.assertIn("No se pudo leer la tabla", ilegible)
        self.assertIn("verdict bad", ilegible)
        self.assertNotIn("Sin movimientos", ilegible)
        self.assertIn("No es un extracto sin movimientos", ilegible)

    def test_filas_probadas_con_advertencia_no_dice_que_no_cerraron(self):
        """Si todas las filas cerraron y el extracto dejo una advertencia (por ejemplo, imprime un saldo final que
        no es el del detalle), el detalle no puede decir que las filas no cerraron."""
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        filas = [Txn(date(2024, 9, 3), "A", D("-10.00"), D("90.00")),
                 Txn(date(2024, 9, 4), "B", D("5.00"), D("95.00"))]
        page = web._summary_page(Statement("Banco Actinver", ".", D("100.00"), D("500.00"), filas,
                                          warnings=["saldo final impreso 500.00 distinto del último saldo 95.00"],
                                          proof={"level": "fila_por_fila"}), "t", "a.csv", {})
        self.assertIn("Parcialmente verificado", page)
        self.assertIn("todas las filas cierran contra el saldo impreso", page)
        self.assertNotIn("no todas las filas cerraron", page)

    def test_la_nota_de_como_se_detecto_el_banco_se_muestra(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        st = Statement("CaixaBank", ".", D("100.00"), D("110.00"),
                       [Txn(date(2025, 7, 1), "A", D("10.00"), D("110.00"))],
                       notes=["el documento no imprime el nombre del banco: se detectó por el código de entidad del IBAN"])
        page = web._summary_page(st, "t", "a.csv", {})
        self.assertIn("código de entidad del IBAN", page)
        self.assertIn("Verificado fila por fila", page)      # la nota no le quita el veredicto

    def test_tres_estados_del_veredicto(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        filas = [Txn(date(2026, 9, 2), "OK", D("10.00"), D("90.00")),
                 Txn(date(2026, 9, 3), "MAL", D("-10.00"), D("95.00"), flags=["balance_mismatch:-15.00"])]
        parcial = web._summary_page(Statement("Banco X", ",", D("100.00"), D("95.00"), filas,
                                              warnings=["1 movimiento no cuadra"]), "t", "a.csv", {})
        self.assertIn("Parcialmente verificado", parcial)        # una fila cerrada, otra no: ni verde ni rojo
        self.assertIn("verdict parcial", parcial)
        sin = web._summary_page(Statement("Banco X", ",", None, None,
                                          [Txn(date(2026, 9, 3), "MAL", D("-10.00"), None, flags=["sin_prueba"])],
                                          warnings=["sin saldo"]), "t", "a.csv", {})
        self.assertIn("Sin verificar", sin)                      # ninguna fila probada
        self.assertIn("verdict bad", sin)

    def test_rejects_non_pdf(self):
        self.assertEqual(post(self.url, b"hola").code, 400)
    def test_page_limit(self):
        old = web.MAX_PAGES; web.MAX_PAGES = 0
        try: self.assertEqual(post(self.url, self.pdf).code, 413)
        finally: web.MAX_PAGES = old
    def test_daily_limit(self):
        old = web.DAILY_PAGES; web.DAILY_PAGES = 1
        try:
            self.assertEqual(post(self.url, self.pdf).code, 200)
            self.assertEqual(post(self.url, self.pdf).code, 429)
        finally: web.DAILY_PAGES = old
    def test_size_limit(self):
        old = web.MAX_BYTES; web.MAX_BYTES = 100
        try: self.assertEqual(post(self.url, self.pdf).code, 413)
        finally: web.MAX_BYTES = old


if __name__ == "__main__":
    unittest.main()


class NombreDelArchivoLlevaElVeredicto(unittest.TestCase):
    """El nombre es lo unico que viaja con el archivo cuando la tarjeta ya no esta: uno que no cerro no puede
    llamarse igual que uno verificado. El caso que se escapo fue un ambar con filas sin prueba (Ibercaja), que
    salia sin el sufijo."""

    def _st(self, flags, level, verified_rows=0):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        tx = [Txn(date(2024, 11, 10), "TRANSFERENCIA", D("1928.55"), D("1087147.22"), flags=flags)]
        return Statement("Ibercaja", ".", D("303689.38"), D("1087147.22"), tx, proof={"level": level})

    def test_ambar_con_filas_sin_prueba_lleva_revisar(self):
        st = self._st(["sin_prueba"], "sin_prueba")
        self.assertFalse(st.verified)
        self.assertTrue(web._nombre_archivo(st, "csv").endswith("-revisar.csv"),
                        web._nombre_archivo(st, "csv"))

    def test_verificado_no_lleva_revisar(self):
        st = self._st([], "fila_por_fila")
        self.assertTrue(st.verified)
        self.assertFalse(web._nombre_archivo(st, "csv").endswith("-revisar.csv"),
                         web._nombre_archivo(st, "csv"))


class NombrePorBloque(unittest.TestCase):
    """Un extracto probado por bloque no puede llamarse igual que uno verificado fila por fila."""

    def test_el_nombre_dice_por_bloque(self):
        from decimal import Decimal
        from datetime import date
        from extractos.model import Statement, Txn
        from extractos.web import _nombre_archivo
        t = Txn(date(2024, 8, 1), "SISPAG", Decimal("-10.00"), None, flags=["probado_por_bloque"])
        st = Statement("Itaú", ",", Decimal(0), Decimal(0), [t], [], proof={"level": "por_bloque"})
        self.assertEqual(_nombre_archivo(st, "csv"), "extracto-itau-2024-08-por-bloque.csv")


class NotaEnLaDescarga(unittest.TestCase):
    """Lo que se dedujo del saldo tiene que verse en el archivo, no solo en el conteo de la pantalla."""

    def test_la_fila_dice_que_el_importe_se_dedujo_del_saldo(self):
        import csv as _csv
        import io
        from decimal import Decimal
        from datetime import date
        from extractos.model import Statement, Txn
        from extractos.export import to_csv, to_csv_split, HEAD
        t = Txn(date(2026, 7, 7), "Tu pago en pesos", Decimal("-1000.00"), Decimal("5000.00"),
                flags=["amount_from_balance"])
        st = Statement("Santander (AR)", ",", Decimal(0), Decimal(0), [t])
        rows = list(_csv.DictReader(io.StringIO(to_csv(st))))
        self.assertIn("nota", HEAD)
        self.assertEqual(rows[0]["nota"], "importe deducido del saldo, no leído del renglón")
        split = list(_csv.DictReader(io.StringIO(to_csv_split(st))))
        self.assertEqual(split[0]["nota"], "importe deducido del saldo, no leído del renglón")

    def test_una_fila_limpia_no_lleva_nota(self):
        from decimal import Decimal
        from datetime import date
        from extractos.model import Statement, Txn
        from extractos.export import to_csv
        t = Txn(date(2026, 7, 7), "Consumo", Decimal("-1000.00"), Decimal("5000.00"), flags=[])
        st = Statement("Santander (AR)", ",", Decimal(0), Decimal(0), [t])
        self.assertTrue(to_csv(st).strip().endswith(",ok,,,seccion 1"))


class LaPantallaDiceDeDondeSalieronLasFilas(unittest.TestCase):
    """Cuando el documento salio por imagen, la pantalla lo dice junto al veredicto: las filas se leyeron por
    vision y se probaron contra el saldo. Cuando salio por texto, no lo dice."""

    def _st(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        st = Statement("Banco X", ",", D("1000.00"), D("900.00"),
                       [Txn(date(2026, 10, 3), "PAGO", D("-100.00"), D("900.00"))],
                       proof={"level": "fila_por_fila", "via": "vision", "motivo_respaldo": "sin_prueba"})
        st.notes.append("las filas se leyeron por visión de las páginas y se probaron contra el saldo impreso")
        return st

    def test_salio_por_vision_lo_dice_una_sola_vez(self):
        page = web._summary_page(self._st(), "tok", "extracto.csv", {}, via="vision")
        self.assertIn("Leído por visión", page)
        self.assertEqual(page.count("Leído por visión"), 1)
        self.assertNotIn("cada fila se probó", page)                      # el verde ya lo dice arriba
        self.assertIn("las páginas se leyeron como imagen.", page)
        self.assertNotIn("las filas se leyeron por visión", page)        # esa nota queda para el CLI y el archivo
        self.assertIn("Verificado fila por fila", page)

    def test_si_no_todas_cerraron_no_dice_que_cada_fila_se_probo(self):
        """El renglon del origen no puede prometer mas que el veredicto que tiene al lado."""
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Statement, Txn
        st = Statement("Banco X", ",", D("1000.00"), D("950.00"),
                       [Txn(date(2026, 10, 3), "PAGO", D("-100.00"), D("900.00"), flags=["balance_mismatch:-50.00"])],
                       warnings=["1 movimientos no cuadran con el saldo impreso"], proof={"via": "vision"})
        page = web._summary_page(st, "tok", "extracto.csv", {}, via="vision")
        self.assertIn("Leído por visión", page)
        self.assertIn("Las que cierran contra el saldo impreso quedan probadas y las que no, marcadas", page)
        self.assertNotIn("cada fila se probó", page)
        self.assertIn("Sin verificar", page)

    def test_salio_por_texto_no_lo_dice(self):
        page = web._summary_page(self._st(), "tok", "extracto.csv", {})
        self.assertNotIn("Leído por visión", page)


class LosTextosDeLaPantallaConcuerdanConLaCantidad(unittest.TestCase):
    """Leo ve la pantalla antes que cualquier numero: '1 movimientos' o '0 fila por fila' la descalifican."""

    def _st(self, txns, warnings=None, **kw):
        from extractos.model import Statement
        return Statement("Banco X", ",", kw.pop("opening", None), kw.pop("closing", None), txns,
                         warnings=warnings or [], **kw)

    def test_un_solo_movimiento_va_en_singular(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Txn
        st = self._st([Txn(date(2026, 10, 3), "PAGO", D("-100.00"), D("900.00"))], opening=D("1000.00"))
        page = web._summary_page(st, "tok", "a.csv", {})
        self.assertIn("1 movimiento<small>", page)
        self.assertNotIn("1 movimientos", page)

    def test_la_fila_de_filas_dice_fila_o_filas(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Txn
        st = self._st([Txn(date(2026, 10, 3), "PAGO", D("-100.00"), D("900.00"), flags=["balance_mismatch:-50.00"])],
                      warnings=["1 de 1 movimiento no cuadra con el saldo impreso"], opening=D("1000.00"))
        page = web._summary_page(st, "tok", "a.csv", {})
        self.assertIn("0 filas por fila", page)
        self.assertIn("1 fila con problemas", page)
        self.assertNotIn("0 fila por fila", page)

    def test_una_advertencia_va_en_singular(self):
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Txn
        st = self._st([Txn(date(2026, 10, 3), "PAGO", D("-100.00"), D("900.00"))],
                      warnings=["una sola advertencia"], opening=D("1000.00"))
        page = web._summary_page(st, "tok", "a.csv", {})
        self.assertIn("1 advertencia</summary>", page)

    def test_la_tarjeta_muestra_la_fila_que_no_cuadra_en_singular(self):
        """La fila señalada sale del desplegable también cuando la advertencia está en singular."""
        from datetime import date
        from decimal import Decimal as D
        from extractos.model import Txn
        aviso = ("1 de 1 movimiento no cuadra con el saldo impreso (0 filas cierran contra su saldo): "
                 "03/10/2026 PAGO: leido -100.00, el saldo implica -150.00")
        st = self._st([Txn(date(2026, 10, 3), "PAGO", D("-100.00"), D("900.00"), flags=["balance_mismatch:-50.00"])],
                      warnings=[aviso], opening=D("1000.00"))
        page = web._summary_page(st, "tok", "a.csv", {})
        self.assertIn("class=fila", page)
        self.assertIn("el saldo implica -150.00", page)


class ElEncabezadoDicePorDondeSeLeyo(unittest.TestCase):
    """El archivo que baja el usuario lleva su origen en el encabezado: el nombre no puede cargar con todo."""

    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}/"
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.pdf"); F.es_statement(p)
        with open(p, "rb") as f:
            cls.pdf = f.read()
        from extractos.parser import parse_pdf
        cls.st = parse_pdf(p)

    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def setUp(self): web._usage.clear()

    def test_vision_en_el_encabezado_y_en_la_pantalla(self):
        viejo = web.parse_pdf_auto
        web.parse_pdf_auto = lambda *a, **k: (self.st, "vision")
        os.environ["GEMINI_API_KEY"] = "x"          # alcanza para que la web arme el respaldo; no se llama
        try:
            r = post(self.url, self.pdf)
            page = post(self.url, self.pdf, ver=True).read().decode()
        finally:
            web.parse_pdf_auto = viejo
            os.environ.pop("GEMINI_API_KEY", None)
        self.assertEqual(r.headers["X-Leido-Por"], "vision")
        self.assertEqual(r.headers["X-Verificado"], "true")
        self.assertIn("Leído por visión", page)

    def test_texto_en_el_encabezado(self):
        self.assertEqual(post(self.url, self.pdf).headers["X-Leido-Por"], "texto")

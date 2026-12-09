import os, tempfile, threading, unittest, urllib.request, urllib.error, uuid
from http.server import ThreadingHTTPServer
from extractos import web
from tests import fixtures as F


def post(url, pdf, fmt="csv"):
    b = uuid.uuid4().hex
    body = (f'--{b}\r\nContent-Disposition: form-data; name="fmt"\r\n\r\n{fmt}\r\n'
            f'--{b}\r\nContent-Disposition: form-data; name="pdf"; filename="a.pdf"\r\nContent-Type: application/pdf\r\n\r\n').encode() + pdf + f"\r\n--{b}--\r\n".encode()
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

"""Minimal local web UI (stdlib only). Run: python -m extractos.web [port]

Privacy: the PDF is processed in a temp file that is deleted right after; nothing is stored or logged.
Limits (configurable by env): MAX_MB (default 10), MAX_PAGES (default 10), DAILY_PAGES per client (default 30).
"""
import io
import os
import tempfile
import threading
import time
from collections import defaultdict
from email.parser import BytesParser
from email.policy import default as _policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .export import to_csv, to_csv_split, to_ofx, to_qif, to_xlsx
from .parser import parse_pdf

MAX_BYTES = int(float(os.environ.get("MAX_MB", "10")) * 1024 * 1024)
MAX_PAGES = int(os.environ.get("MAX_PAGES", "10"))
DAILY_PAGES = int(os.environ.get("DAILY_PAGES", "30"))
MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT", "2"))
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)   # OCR/parse is CPU heavy: refuse instead of queueing forever
_usage = defaultdict(list)           # client -> [(ts, pages)]

FORM = """<!doctype html><meta charset=utf-8><title>Extractos a CSV/Excel</title>
<body style="font-family:sans-serif;max-width:560px;margin:3em auto">
<h1>Extracto bancario PDF a CSV / Excel</h1>
<form method=post enctype=multipart/form-data>
<p><input type=file name=pdf accept=application/pdf required>
<p><label><input type=radio name=fmt value=csv checked> CSV</label>
<label><input type=radio name=fmt value=xlsx> Excel</label>
<label><input type=radio name=fmt value=csvsplit> CSV débito/crédito</label>
<label><input type=radio name=fmt value=ofx> OFX</label>
<label><input type=radio name=fmt value=qif> QIF</label>
<p><button>Convertir</button></form>
<p style="color:#555;font-size:.9em">Se procesa y se descarta en el momento. Máx. %d MB y %d páginas por archivo.
Cada fila se prueba contra el saldo impreso; las que no cuadran quedan marcadas.</p>"""


def count_pages(data: bytes) -> int:
    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return len(pdf.pages)


def allowed(client: str, pages: int, now=None) -> bool:
    now = now or time.time()
    _usage[client] = [(t, p) for t, p in _usage[client] if now - t < 86400]
    if sum(p for _, p in _usage[client]) + pages > DAILY_PAGES:
        return False
    _usage[client].append((now, pages))
    return True


def extract_upload(headers, body: bytes):
    """Returns (pdf_bytes, fmt) from a multipart body."""
    raw = b"Content-Type: " + headers["Content-Type"].encode() + b"\r\n\r\n" + body
    msg = BytesParser(policy=_policy).parsebytes(raw)
    pdf, fmt = None, "csv"
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name == "pdf":
            pdf = part.get_payload(decode=True)
        elif name == "fmt":
            fmt = (part.get_payload(decode=True) or b"csv").decode().strip()
    return pdf, (fmt if fmt in ("xlsx", "csvsplit", "ofx", "qif") else "csv")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):          # never log uploads
        pass

    def _send(self, code, ctype, data, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _err(self, code, msg):
        self._send(code, "text/html; charset=utf-8", f"<p>{msg}</p><p><a href=/>Volver</a></p>".encode())

    def do_GET(self):
        self._send(200, "text/html; charset=utf-8", (FORM % (MAX_BYTES // 1048576, MAX_PAGES)).encode())

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BYTES + 65536:
            return self._err(413, f"Archivo demasiado grande (máx. {MAX_BYTES // 1048576} MB).")
        if "multipart/form-data" not in (self.headers.get("Content-Type") or ""):
            return self._err(400, "Pedido inválido.")
        pdf, fmt = extract_upload(self.headers, self.rfile.read(n))
        if not pdf or not pdf.startswith(b"%PDF"):
            return self._err(400, "Subí un archivo PDF.")
        if len(pdf) > MAX_BYTES:
            return self._err(413, f"Archivo demasiado grande (máx. {MAX_BYTES // 1048576} MB).")
        try:
            pages = count_pages(pdf)
        except Exception:
            return self._err(400, "No pude abrir el PDF (¿está protegido con clave?).")
        if pages > MAX_PAGES:
            return self._err(413, f"Máximo {MAX_PAGES} páginas por archivo (este tiene {pages}).")
        if not _slots.acquire(blocking=False):
            return self._err(503, "Hay muchas conversiones en curso. Probá de nuevo en un minuto.")
        try:
            if not allowed(self.client_address[0], pages):
                return self._err(429, "Llegaste al límite diario de páginas.")
            return self._convert(pdf, fmt)
        finally:
            _slots.release()

    def _convert(self, pdf, fmt):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "in.pdf")
            with open(src, "wb") as f:
                f.write(pdf)
            try:
                st = parse_pdf(src)
            except Exception as e:
                return self._err(422, f"No pude leer el extracto: {e}")
            note = {"X-Verificado": str(st.verified).lower(), "X-Prueba": st.proof_level,
                    "X-Advertencias": str(len(st.warnings))}
            if fmt == "xlsx":
                out = os.path.join(d, "out.xlsx")
                to_xlsx(st, out)
                with open(out, "rb") as fh:
                    data = fh.read()
                return self._send(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", data,
                                  {"Content-Disposition": 'attachment; filename="extracto.xlsx"', **note})
            if fmt == "csvsplit":
                return self._send(200, "text/csv; charset=utf-8", to_csv_split(st).encode(),
                                  {"Content-Disposition": 'attachment; filename="extracto_split.csv"', **note})
            if fmt == "ofx":
                return self._send(200, "application/x-ofx", to_ofx(st).encode(),
                                  {"Content-Disposition": 'attachment; filename="extracto.ofx"', **note})
            if fmt == "qif":
                return self._send(200, "application/qif", to_qif(st).encode(),
                                  {"Content-Disposition": 'attachment; filename="extracto.qif"', **note})
            return self._send(200, "text/csv; charset=utf-8", to_csv(st).encode(),
                              {"Content-Disposition": 'attachment; filename="extracto.csv"', **note})


def main(port=8080):
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    import sys
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8080)

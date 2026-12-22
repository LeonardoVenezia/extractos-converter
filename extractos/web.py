"""Minimal local web UI (stdlib only). Run: python -m extractos.web [port]

Privacy: the PDF is processed in a temp file that is deleted right after; nothing is stored or logged.
Limits (configurable by env): MAX_MB (default 10), MAX_PAGES (default 10), DAILY_PAGES per client (default 30).
"""
import io
import os
import re
import secrets
import unicodedata
import tempfile
import threading
import time
from collections import defaultdict
from email.parser import BytesParser
from email.policy import default as _policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .export import to_csv, to_csv_split, to_ofx, to_qif, to_xlsx
from .model import cant, verbo
from .ocr import OcrTimeout
from .parser import parse_pdf, parse_pdf_auto

MAX_BYTES = int(float(os.environ.get("MAX_MB", "10")) * 1024 * 1024)
MAX_PAGES = int(os.environ.get("MAX_PAGES", "10"))
DAILY_PAGES = int(os.environ.get("DAILY_PAGES", "30"))
MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT", "2"))
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)   # OCR/parse is CPU heavy: refuse instead of queueing forever
_usage = defaultdict(list)           # client -> [(ts, pages)]
_results = {}                        # token -> (bytes, ctype, filename, ts): un solo uso, 5 minutos
RESULT_TTL = 300
# Un pedido de la web no puede quedar colgado: el OCR de un escaneo tarda ~20 s por pagina, asi que con el tope
# de 10 paginas podria pasar de los tres minutos. Se corta a los 120 s y se dice que hacer. El CLI no tiene tope.
MAX_VISION_PAGES = int(os.environ.get("MAX_VISION_PAGES", "6"))
OCR_TIMEOUT = float(os.environ.get("OCR_TIMEOUT", "120"))
# Tope de reloj por pedido: si la conversion no termino en este tiempo se contesta 504 en vez de dejar la conexion
# colgada. El OCR ya tiene su propio tope; esto cubre el resto (un PDF enorme, una tabla patologica).
REQUEST_TIMEOUT = float(os.environ.get("REQUEST_TIMEOUT", "90"))
TRUST_PROXY = os.environ.get("TRUST_PROXY", "").strip().lower() in ("1", "true", "yes", "si")

CSS = """
:root{--ok:#0f7b3f;--ok-bg:#e9f6ee;--warn:#8a5300;--warn-bg:#fdf1de;--bad:#a1281d;--bad-bg:#fdecea;
      --ink:#14171a;--muted:#5b6570;
      --line:#e4e7eb;--accent:#0f7b3f}
*{box-sizing:border-box}
body{margin:0;background:#f4f6f8;color:var(--ink);
     font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:620px;margin:0 auto;padding:48px 20px 64px}
.card{background:#fff;border:1px solid var(--line);border-radius:16px;padding:32px;
      box-shadow:0 1px 2px rgba(16,24,40,.04),0 8px 24px rgba(16,24,40,.06)}
.brand{font-size:.78rem;letter-spacing:.09em;text-transform:uppercase;color:var(--muted);margin:0 0 20px}
h1{font-size:2.3rem;line-height:1.15;letter-spacing:-.02em;margin:0;font-weight:700}
h1 small{display:block;font-size:1rem;font-weight:500;color:var(--muted);letter-spacing:0;margin-top:8px}
.verdict{display:inline-flex;align-items:center;gap:10px;margin:20px 0 4px;padding:10px 16px;
         border-radius:999px;font-weight:600;font-size:1rem}
.verdict.ok{background:var(--ok-bg);color:var(--ok)}
.verdict.parcial{background:var(--warn-bg);color:var(--warn)}
.verdict.por_bloque{background:#eef2fb;color:#1f4e8c}
.verdict.bad{background:var(--bad-bg);color:var(--bad)}
.verdict.vacio{background:#eef1f4;color:#42505e}
.dot{width:9px;height:9px;border-radius:50%%;background:currentColor;flex:0 0 auto}
.meta{color:var(--muted);margin:10px 0 0;font-size:.95rem}
.nota{color:var(--muted);margin:8px 0 0;font-size:.85rem;border-left:3px solid var(--line);padding-left:10px}
.origen{background:#eef2fb;color:#1f4e8c;margin:14px 0 0;padding:10px 12px;border-radius:10px;font-size:.9rem}
.origen b{font-weight:600}
.fila{color:var(--bad);background:var(--bad-bg);margin:10px 0 0;font-size:.9rem;border-radius:10px;padding:10px 12px}
dl.facts{display:grid;grid-template-columns:auto 1fr;gap:8px 20px;margin:24px 0 0;font-size:.95rem}
dt{color:var(--muted)}dd{margin:0;font-variant-numeric:tabular-nums}
.btn{display:block;text-align:center;margin:26px 0 0;background:var(--accent);color:#fff;text-decoration:none;
     font-weight:600;padding:14px 20px;border-radius:12px}
.btn:hover{background:#0b6533}
.btn.sec{background:#fff;color:var(--ink);border:1px solid #cbd5e1}
.btn.sec:hover{background:#f8fafc}
.hint{color:var(--muted);font-size:.85rem;text-align:center;margin:10px 0 0}
details{margin:24px 0 0;border-top:1px solid var(--line);padding-top:16px}
summary{cursor:pointer;font-weight:600;font-size:.95rem}
details ul{margin:12px 0 0;padding-left:18px;color:#374151;font-size:.9rem}
details li{margin:8px 0}
.back{display:inline-block;margin:24px 0 0;color:var(--muted);font-size:.9rem;text-decoration:none}
.back:hover{color:var(--ink)}
label{display:block;margin:10px 0;font-size:.95rem}
.file{display:block;margin:18px 0 0;padding:18px 16px;border:1.5px dashed #cbd5e1;border-radius:12px;
      text-align:center;color:var(--muted);font-size:.95rem;cursor:pointer}
.file:hover,.file.over{border-color:var(--accent);color:var(--ink)}
.file b{color:var(--ink);font-weight:600}
.file input{display:none}
.opts{display:grid;grid-template-columns:1fr 1fr;gap:6px 14px}
.opts label{margin:0}
.chk{display:flex;gap:10px;align-items:center;margin:18px 0 0}
button{width:100%%;margin-top:20px;background:var(--accent);color:#fff;border:0;font:inherit;font-weight:600;
       padding:14px 20px;border-radius:12px;cursor:pointer}
button:hover{background:#0b6533}
fieldset{border:1px solid var(--line);border-radius:12px;margin:22px 0 0;padding:8px 16px 14px}
legend{font-size:.85rem;color:var(--muted);padding:0 6px}
.fine{color:var(--muted);font-size:.85rem;margin:22px 0 0}
"""

FORM = """<!doctype html><html lang=es><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>Extractos a CSV / Excel</title>
<style>%(css)s</style>
<div class=wrap><div class=card>
<p class=brand>Extractos bancarios</p>
<h1>PDF a CSV o Excel<small>Cada fila se prueba contra el saldo impreso. Las que no cuadran quedan marcadas, no adivinadas.</small></h1>
<form method=post enctype=multipart/form-data>
<label class=file id=drop><b>Elegí un PDF</b> o arrastralo acá<span id=fn></span>
<input id=pdf type=file name=pdf accept=application/pdf required></label>
<fieldset><legend>Formato</legend><div class=opts>
<label><input type=radio name=fmt value=csv checked> CSV</label>
<label><input type=radio name=fmt value=xlsx> Excel</label>
<label><input type=radio name=fmt value=csvsplit> CSV débito/crédito</label>
<label><input type=radio name=fmt value=ofx> OFX</label>
<label><input type=radio name=fmt value=qif> QIF</label>
</div></fieldset>
<label class=chk><input type=checkbox name=ver value=1 checked> Ver el resumen antes de descargar</label>
<button>Convertir</button></form>
<script>
var i=document.getElementById('pdf'),f=document.getElementById('fn'),l=document.getElementById('drop');
function show(){f.textContent=(i.files&&i.files[0])?' · '+i.files[0].name:''}
i.addEventListener('change',show);
l.addEventListener('dragover',function(e){e.preventDefault();l.classList.add('over')});
l.addEventListener('dragleave',function(){l.classList.remove('over')});
l.addEventListener('drop',function(e){e.preventDefault();l.classList.remove('over');
 if(e.dataTransfer.files.length){i.files=e.dataTransfer.files;show()}});
</script>
<p class=fine>Se procesa y se descarta en el momento: nada se guarda ni se registra. Máx. %(mb)d MB y %(pages)d páginas por archivo.</p>
</div></div>"""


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
    """Returns (pdf_bytes, fmt, ver_resumen) from a multipart body."""
    raw = b"Content-Type: " + headers["Content-Type"].encode() + b"\r\n\r\n" + body
    msg = BytesParser(policy=_policy).parsebytes(raw)
    pdf, fmt, ver = None, "csv", False
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name == "pdf":
            pdf = part.get_payload(decode=True)
        elif name == "fmt":
            fmt = (part.get_payload(decode=True) or b"csv").decode().strip()
        elif name == "ver":
            ver = (part.get_payload(decode=True) or b"").strip() == b"1"
    return pdf, (fmt if fmt in ("xlsx", "csvsplit", "ofx", "qif") else "csv"), ver


def _cliente(handler):
    """IP del cliente para el limite diario. Detras de un proxy todos los pedidos vienen de la misma IP, asi que
    con TRUST_PROXY se usa el primero de X-Forwarded-For (lo agrega el proxy, no el cliente)."""
    if TRUST_PROXY:
        xff = handler.headers.get("X-Forwarded-For") or ""
        if xff.strip():
            return xff.split(",")[0].strip()
    return handler.client_address[0]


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
        """Los errores se ven como el resto del sitio: el mismo encabezado, el motivo en una linea y la vuelta."""
        page = ("<!doctype html><html lang=es><meta charset=utf-8>"
                "<meta name=viewport content=\"width=device-width,initial-scale=1\"><title>No se pudo</title>"
                f"<style>{CSS.replace('%%', '%')}</style><div class=wrap><div class=card>"
                "<p class=brand>Extractos bancarios</p>"
                f"<h1>No se pudo convertir</h1><p class=meta>{msg}</p>"
                "<a class=back href=/>Probar con otro archivo</a></div></div>")
        self._send(code, "text/html; charset=utf-8", page.encode())

    def do_GET(self):
        if self.path.startswith("/healthz"):
            # lo usan el proxy y la plataforma para saber si el proceso esta vivo: no toca el parser ni el disco
            return self._send(200, "text/plain; charset=utf-8", b"ok")
        if self.path.startswith("/d/"):
            return self._download(self.path[3:])
        return self._send(200, "text/html; charset=utf-8",
                          (FORM % {"css": CSS.replace("%%", "%"), "mb": MAX_BYTES // 1048576,
                                   "pages": MAX_PAGES}).encode())

    def _download(self, token):
        item = _results.pop(token, None)          # un solo uso: el archivo no queda guardado
        if not item or time.time() - item[3] > RESULT_TTL:
            return self._err(404, "Ese enlace ya venció o se usó. Convertí el archivo de nuevo.")
        data, ctype, filename = item[0], item[1], item[2]
        self._send(200, ctype, data, {"Content-Disposition": f'attachment; filename="{filename}"'})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BYTES + 65536:
            return self._err(413, f"Archivo demasiado grande (máx. {MAX_BYTES // 1048576} MB).")
        if "multipart/form-data" not in (self.headers.get("Content-Type") or ""):
            return self._err(400, "Pedido inválido.")
        pdf, fmt, ver = extract_upload(self.headers, self.rfile.read(n))
        if not pdf or not pdf.startswith(b"%PDF"):
            return self._err(400, "Subí un archivo PDF.")
        if len(pdf) > MAX_BYTES:
            return self._err(413, f"Archivo demasiado grande (máx. {MAX_BYTES // 1048576} MB).")
        try:
            pages = count_pages(pdf)
        except Exception:
            return self._err(400, "No pude abrir el PDF (¿está protegido con clave?).")
        if pages > MAX_PAGES:
            return self._err(413, f"El archivo tiene {cant(pages, 'página')} y el máximo por archivo es {MAX_PAGES}: "
                                  f"partilo por meses (un PDF por mes) y convertí cada uno.")
        if not _slots.acquire(blocking=False):
            return self._err(503, "Hay muchas conversiones en curso. Probá de nuevo en un minuto.")
        try:
            if not allowed(_cliente(self), pages):
                return self._err(429, "Llegaste al límite de páginas por hoy: partí el PDF por meses o volvé mañana.")
            return self._convert(pdf, fmt, ver)
        finally:
            _slots.release()

    def _convert(self, pdf, fmt, ver=False):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "in.pdf")
            with open(src, "wb") as f:
                f.write(pdf)
            try:
                # Respaldo por vision: si el lector de texto no prueba el extracto y hay clave de modelo
                # configurada, se leen las paginas como imagen y se juzgan con el mismo saldo. El usuario no
                # tiene que saber que clase de PDF tiene.
                ask = None
                if os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY_FILE"):
                    from .llm import gemini_ask_partes
                    ask = gemini_ask_partes
                if ask is None:
                    st, via = parse_pdf(src, ocr_timeout=OCR_TIMEOUT), "texto"
                else:
                    st, via = parse_pdf_auto(src, vision_ask=ask, max_pages=MAX_VISION_PAGES,
                                             ocr_timeout=OCR_TIMEOUT)
            except OcrTimeout:
                return self._err(504, "El PDF es un escaneo o tiene la capa de texto rota y el OCR pasó el límite "
                                      "de tiempo de la web. Probá con menos páginas o usá el programa desde la "
                                      "terminal, que no tiene tope.")
            except Exception as e:
                return self._err(422, f"No pude leer el extracto: {e}")
            ctype, filename, data = self._render(st, fmt, d)
            note = {"X-Verificado": str(st.verified).lower(), "X-Prueba": st.proof_level,
                    "X-Advertencias": str(len(st.warnings)), "X-Leido-Por": via}
            if not ver:
                return self._send(200, ctype, data, {"Content-Disposition": f'attachment; filename="{filename}"',
                                                     **note})
            # el usuario ve primero si el extracto cerró y qué quedó marcado, y recién ahí baja el archivo
            for t in [t for t, v in _results.items() if time.time() - v[3] > RESULT_TTL]:
                _results.pop(t, None)
            token = secrets.token_urlsafe(16)
            _results[token] = (data, ctype, filename, time.time())
            return self._send(200, "text/html; charset=utf-8", _summary_page(st, token, filename, note, via=via).encode())

    def _render(self, st, fmt, d):
        """(ctype, nombre de archivo, bytes) para el formato pedido."""
        if fmt == "xlsx":
            out = os.path.join(d, "out.xlsx")
            to_xlsx(st, out)
            with open(out, "rb") as fh:
                return ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        _nombre_archivo(st, "xlsx"), fh.read())
        if fmt == "csvsplit":
            return ("text/csv; charset=utf-8", _nombre_archivo(st, "csv", "split"), to_csv_split(st).encode())
        if fmt == "ofx":
            return ("application/x-ofx", _nombre_archivo(st, "ofx"), to_ofx(st).encode())
        if fmt == "qif":
            return ("application/qif", _nombre_archivo(st, "qif"), to_qif(st).encode())
        return ("text/csv; charset=utf-8", _nombre_archivo(st, "csv"), to_csv(st).encode())


def _slug(txt: str) -> str:
    """'Banco Credicoop' -> 'banco-credicoop'; sin acentos ni signos, para que el nombre del archivo viaje bien."""
    plano = unicodedata.normalize("NFKD", txt or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plano).strip("-")


def _nombre_archivo(st, ext: str, extra: str = "") -> str:
    """'extracto-banco-credicoop-2024-09.csv'. El período va en el nombre porque es lo único que sobrevive
    cuando la tarjeta ya no está: tres meses convertidos seguidos no pueden llamarse los tres extracto.csv."""
    partes = ["extracto"]
    banco = _slug(st.bank)
    if banco and banco != "desconocido":
        partes.append(banco)
    rango = None
    if st.txns:
        ds = sorted(t.date for t in st.txns)
        rango = (ds[0], ds[-1])
    elif st.periodo_impreso:
        rango = st.periodo_impreso      # sin filas, el periodo que imprime la cabecera
    if rango:
        a, b = rango
        partes.append(f"{a:%Y-%m}" if (a.year, a.month) == (b.year, b.month)
                      else f"{a:%Y-%m}_a_{b:%Y-%m}")
    if extra:
        partes.append(extra)
    # El nombre es lo unico que viaja con el archivo cuando la tarjeta ya no esta: un extracto que no cerro no
    # puede llamarse igual que uno verificado. "revisar" en el nombre mantiene el veredicto pegado al archivo sin
    # romper el CSV con una linea de comentario que ningun programa entiende.
    if st.txns and not st.verified:
        # el nombre tiene que decir con qué se probó: un extracto probado por bloque no puede llamarse igual que
        # uno verificado fila por fila
        partes.append("por-bloque" if st.proof_level == "por_bloque" else "revisar")
    estado = st.proof.get("estado")
    if estado == "tabla_no_leida":
        partes.append("no-leido")
    elif estado == "formato_no_reconocido":
        partes.append("formato-desconocido")
    return "-".join(partes) + "." + ext


PRUEBA_TEXTO = {
    "fila_por_fila": "fila por fila",
    "signo_del_saldo": "signo del saldo",
    "por_total_extracto": "por total del extracto",
    "por_total_seccion": "por total de su tabla",
    "por_bloque": "por bloque (saldo impreso por jornada)",
    "cadena_cortada": "falta contenido en el medio",
    "parcial": "parcial",
    "sin_prueba": "sin prueba",
}


def _importe(v, dec=","):
    """1234.5 -> '1.234,50' (o '1,234.50' si el extracto usa punto decimal)."""
    if v is None:
        return "—"
    miles, coma = (".", ",") if dec != "." else (",", ".")
    entero, _, frac = f"{abs(v):.2f}".partition(".")
    entero = f"{int(entero):,}".replace(",", miles)
    return f"{'-' if v < 0 else ''}{entero}{coma}{frac}"


def _summary_page(st, token, filename, note, via="texto"):
    """Página de resultado: el veredicto grande arriba, el detalle en dos líneas y el botón de descarga
    (un solo uso). `via` es 'texto' o 'vision': cuando el documento salió por imagen hay que decirlo, porque el
    usuario no puede ver de dónde salieron las filas y la prueba no es la misma cosa que la lectura."""
    import html as _html
    ok = st.verified
    nivel = st.proof_level
    c = st.row_counts()
    marcadas = c["sin_prueba"] + c["otras"]        # filas que de verdad hay que mirar, no las que solo traen nota
    probadas = c["verificadas"] + c["por_total_seccion"] + c["signo_del_saldo"] + c["por_bloque"]
    # Tres estados, no dos: el veredicto no puede decir menos de lo que la prueba dice (36 de 40 filas cerradas
    # contra su saldo no es "sin verificar") ni más (una sola fila sin probar no es "verificado").
    if not st.txns:
        # Tres estados distintos: leído sin movimientos, tabla que no se pudo leer, formato no reconocido. Solo el
        # primero es un archivo vacío de verdad; los otros dos son un "no pude" y no pueden leerse como un dato.
        estado = st.proof.get("estado")
        if estado == "tabla_no_leida":
            verdict, clase = "No se pudo leer la tabla", "bad"
        elif estado == "formato_no_reconocido":
            verdict, clase = "Formato no reconocido", "bad"
        else:
            verdict, clase = "Sin movimientos", "vacio"
    elif ok:
        verdict, clase = "Verificado fila por fila", "ok"
    elif nivel == "por_bloque":
        # nivel propio: el extracto se probó jornada por jornada, no fila por fila, y no puede leerse como verde
        verdict, clase = "Verificado por bloque", "por_bloque"
    elif nivel != "sin_prueba" or probadas:
        verdict, clase = "Parcialmente verificado", "parcial"
    else:
        verdict, clase = "Sin verificar", "bad"
    if not st.txns:
        estado = st.proof.get("estado")
        if estado == "tabla_no_leida":
            detalle = ("el archivo tiene renglones con fecha, pero no se pudo leer ninguno: el formato de la tabla "
                       "no se reconoce. No es un extracto sin movimientos")
        elif estado == "formato_no_reconocido":
            detalle = ("no se reconoció el formato: el documento puede ser un resumen, una carátula o un extracto "
                       "de un banco que el conversor todavía no conoce")
        else:
            detalle = "el extracto trae la tabla de movimientos vacía: no hubo movimientos en el período"
    elif ok:
        detalle = "todas las filas cerraron contra el saldo impreso"
    elif nivel == "signo_del_saldo":
        detalle = ("los importes cierran contra el saldo, pero el banco no imprime el signo: "
                   "sale de la dirección en que se movió el saldo")
    elif nivel == "por_total_seccion":
        detalle = "cada fila suma contra el total impreso de su tabla, pero no contra un saldo propio"
    elif nivel == "cadena_cortada":
        detalle = ("cada fila cierra contra su saldo, pero el saldo no encadena de una tabla a la siguiente: "
                   "falta contenido en el medio")
    elif nivel == "por_bloque":
        detalle = ("el banco imprime el saldo por jornada y no por fila: se probó el cierre de cada bloque "
                   "contra la suma de sus movimientos, no cada renglón")
    elif nivel == "por_total_extracto":
        detalle = "cuadra el total del extracto, pero hay filas sin saldo propio"
    elif nivel == "parcial":
        # el nivel nuevo dice lo que paso, con el numero siempre: casi todas las filas cerradas y una o dos afuera
        # el numero va en el renglon 'Nivel' (que se lee con el veredicto): aca va solo el porque, sin repetirlo
        detalle = ("la más vieja queda afuera porque el documento no imprime el saldo anterior contra el que probarse"
                   if st.proof.get("motivo_parcial") == "sin_saldo_anterior"
                   else "las filas que quedan afuera están marcadas")
    elif nivel == "fila_por_fila" and probadas and not marcadas:
        # todas las filas cerraron, pero el extracto dejo una advertencia (por ejemplo, imprime un saldo final que
        # no es el del detalle): decir "no todas las filas cerraron" seria mentir sobre lo que si se probo
        detalle = ("todas las filas cierran contra el saldo impreso, pero el extracto trae una advertencia "
                   "que impide darlo por verificado")
    elif not probadas:
        detalle = "ninguna fila se pudo probar contra un saldo impreso"
    else:
        detalle = "no todas las filas cerraron contra el saldo impreso"
    banco = st.bank
    if not banco or _slug(banco) == "desconocido":
        # "Desconocido" en pantalla se lee como que el producto no sabe lo que hizo: se dice que no se pudo
        # identificar el banco, y la nota de abajo explica por que (nombre ausente, cuenta tapada)
        banco = "Banco no identificado"
    partes = [
        f"<p class=brand>Extractos bancarios</p>",
        f"<h1>{cant(len(st.txns), 'movimiento')}<small>{_html.escape(banco)}"
        + (f" · {_html.escape(st.periodo)}" if st.periodo else "") + "</small></h1>",
        f"<p class='verdict {clase}'><span class=dot></span>{verdict}</p>",
        f"<p class=meta>{detalle}</p>",
    ]
    if via == "vision":
        # debajo del veredicto y su detalle, no al pie: si el documento salio por imagen el usuario tiene que verlo
        # antes de bajar el archivo. Dice las dos cosas juntas: de donde salieron las filas y contra que se probaron.
        # el renglon no puede decir "cada fila se probo" cuando el veredicto es ambar: la frase cambia con lo que
        # de verdad paso, y las dos versiones dicen contra que se probo
        # solo lo que agrega: que las filas salieron de una imagen. El veredicto y su detalle ya dicen si cerraron
        prueba = "" if ok else " Las que cierran contra el saldo impreso quedan probadas y las que no, marcadas."
        partes.insert(4, f"<p class=origen><b>Leído por visión.</b> El texto del PDF no alcanzaba para probar las "
                         f"filas: las páginas se leyeron como imagen.{prueba}</p>")
    if banco == "Banco no identificado":
        partes.append("<p class=nota>el documento no imprime el nombre del banco ni una cuenta que lo identifique "
                      "(puede venir tapada, como ES******0480): el extracto se lee igual, pero no se puede decir "
                      "de qué banco es</p>")
    for n in getattr(st, "notes", []) or []:
        # el banco salio del codigo de cuenta y no de un nombre impreso: se dice, no se presenta como escrito
        if via == "vision" and n.startswith("las filas se leyeron por visión"):
            continue          # ya se dijo arriba, al lado del veredicto: repetirlo al pie lo vuelve letra chica
        partes.append(f"<p class=nota>{_html.escape(n)}</p>")
    # La fila que no cierra va en la tarjeta, no escondida en el desplegable: con 781 filas, "algo no cierra" no
    # le sirve a nadie. Se muestra la fila con su fecha, el importe leido y el que implica el saldo, y cuantas
    # filas cierran, para que el usuario vaya y la mire.
    filas_raras = [w for w in st.warnings if re.match(r"\d+ de \d+ movimientos? no cuadra[n]?", w)]
    for w in filas_raras[:2]:
        partes.append(f"<p class=fila>{_html.escape(w)}</p>")
    partes.append("<dl class=facts>")

    # 'Nivel: sin prueba' debajo de una pildora ambar se contradice: si hay filas probadas, el nivel del extracto
    # no es lo que el usuario tiene que leer, y el renglon 'Filas' ya dice cuantas cerraron y cuantas no
    if st.txns and nivel != "fila_por_fila" and not (nivel == "sin_prueba" and probadas):
        texto_nivel = PRUEBA_TEXTO.get(nivel, nivel)
        if nivel == "parcial":
            texto_nivel = f"parcial, {probadas} de {len(st.txns)} filas probadas"   # 'parcial' solo se lee como fallo
        partes.append(f"<dt>Nivel</dt><dd>{texto_nivel}</dd>")
    if c["signo_del_saldo"] or c["sin_prueba"] or c["otras"] or c["por_total_seccion"] or c["por_bloque"]:
        # numero adelante y el sustantivo solo en el primer tramo: "1 probada · 1 con problemas". Los demas tramos
        # arrancan con preposicion, asi que no hay adjetivo que concordar.
        partes.append(f"<dt>Filas</dt><dd>{c['verificadas']} {verbo(c['verificadas'], 'probada', 'probadas')}"
                      + (f" · {c['por_total_seccion']} por el total de su tabla" if c["por_total_seccion"] else "")
                      + (f" · {c['por_bloque']} por bloque" if c["por_bloque"] else "")
                      + (f" · {c['signo_del_saldo']} con el signo del saldo" if c["signo_del_saldo"] else "")
                      + (f" · {c['sin_prueba']} sin prueba" if c["sin_prueba"] else "")
                      + (f" · {c['otras']} con problemas" if c["otras"] else "") + "</dd>")
    if not st.txns:
        # sin movimientos no hay recorrido de saldo: se muestra el saldo impreso, y si el documento no imprime
        # ninguno, no se muestra nada (un '0.00' seria un numero que el extracto no dijo)
        saldo = st.closing if st.closing is not None else st.opening
        if saldo is not None:
            partes.append(f"<dt>Saldo</dt><dd>{_importe(saldo, st.decimal_sep)}</dd>")
    elif st.opening is not None or st.closing is not None:
        marca = "*" if st.proof.get("opening_derived") else ""
        partes.append(f"<dt>Saldo</dt><dd>{_importe(st.opening, st.decimal_sep)}{marca}"
                      f" → {_importe(st.closing, st.decimal_sep)}</dd>")
    partes.append("</dl>")
    if st.proof.get("opening_derived"):
        partes.append("<p class=hint style='text-align:left;margin:6px 0 0'>* el extracto no imprime el saldo "
                      "inicial: sale de restarle al primer saldo el primer movimiento.</p>")
    partes.append(f"<a class='btn{'' if ok else ' sec'}' href='/d/{token}'>"
                  f"Descargar {_html.escape(filename)}</a>")
    # el pie dice qué hacer, no cuántas filas: el conteo ya está arriba, y repetirlo hace que no se lea ninguno
    if not st.txns:
        estado = st.proof.get("estado")
        pie = ("No hay movimientos para convertir: el archivo sale vacío." if clase == "vacio" else
               "No se pudo leer la tabla: no hay movimientos para convertir." if estado == "tabla_no_leida" else
               "No se reconoció el formato: no hay movimientos para convertir." if clase == "bad" else "")
    elif ok:
        pie = "El enlace se usa una sola vez y vence en 5 minutos."
    elif clase == "por_bloque":
        pie = "Se probó el saldo de cada jornada, no cada fila: revisá el detalle antes de usarlo."
    elif clase == "parcial":
        pie = "Revisá el detalle antes de usarlo."
    elif marcadas:
        pie = "Revisá las filas marcadas antes de usarlo."
    else:
        pie = "Revisá el extracto antes de usarlo."
    if pie:
        partes.append(f"<p class=hint>{pie}</p>")
    if st.warnings:
        n = len(st.warnings)
        partes.append(f"<details><summary>{cant(n, 'advertencia')}</summary><ul>"
                      + "".join(f"<li>{_html.escape(w)}</li>" for w in st.warnings) + "</ul></details>")
    partes.append("<a class=back href=/>Convertir otro archivo</a>")
    return ("<!doctype html><html lang=es><meta charset=utf-8>"
            "<meta name=viewport content=\"width=device-width,initial-scale=1\"><title>Resultado</title>"
            f"<style>{CSS}</style><div class=wrap><div class=card>" + "".join(partes) + "</div></div>")


def main(port=None):
    """Arranca el servidor. HOST y PORT salen del entorno para poder desplegarlo detras de un proxy.

    Por defecto escucha en 127.0.0.1: nadie puede alcanzarlo desde afuera. En un despliegue publico se pone
    HOST=0.0.0.0 y el proxy (Caddy, nginx) termina el TLS y pasa el pedido; con TRUST_PROXY=1 el limite diario
    por cliente usa X-Forwarded-For en vez de la IP del proxy, que si no seria la misma para todos.
    """
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(port if port is not None else os.environ.get("PORT", "8080"))
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    print(f"extractos: escuchando en http://{host}:{port} (MAX_MB={MAX_BYTES // 1048576}, "
          f"MAX_PAGES={MAX_PAGES}, DAILY_PAGES={DAILY_PAGES}, TRUST_PROXY={TRUST_PROXY})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    import sys
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)

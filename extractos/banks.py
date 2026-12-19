"""Bank detection by keywords on the first page.

IMPORTANT: these are detection hints only. The parser itself is layout-driven
(column headers + running-balance proof), so an unknown bank still works. Per-bank
profiles must be refined against real statements before being called supported.
"""
import re
import unicodedata

# name -> (country, keywords)
BANKS = {
    "Galicia": ("AR", ["banco galicia", "galicia"]),
    "Santander (AR)": ("AR", ["santander argentina", "banco santander rio", "santander rio"]),
    "BBVA (AR)": ("AR", ["bbva argentina", "banco frances"]),
    "Macro": ("AR", ["banco macro"]),
    "Nación": ("AR", ["banco de la nacion argentina", r"banco nacion(?!al)"]),
    "Provincia": ("AR", ["banco provincia", "bapro"]),
    "Credicoop": ("AR", ["banco credicoop", "credicoop"]),
    "Mercado Pago": ("AR", ["mercado pago"]),
    "BBVA (ES)": ("ES", ["bbva espana", "bbva.es"]),
    "Santander (ES)": ("ES", ["banco santander, s.a", "santander.es"]),
    "CaixaBank": ("ES", ["caixabank"]),
    "Sabadell": ("ES", ["banco sabadell", "sabadell"]),
    "BBVA (MX)": ("MX", ["bbva mexico", "bbva bancomer", "bancomer"]),
    "Banorte": ("MX", ["banorte"]),
    # 'Banco Santander Mxico' es lo que queda cuando el PDF imprime la e con un glifo de fuente sin mapear
    "Santander (MX)": ("MX", ["santander mexico", "banco santander (mexico)", "banco santander m"]),
    "Banamex": ("MX", ["banamex", "citibanamex", "banco nacional de mexico"]),
    "Banregio": ("MX", ["banregio"]),
    "Banco del Bajío": ("MX", ["banco del bajio", "banbajio"]),
    "Banco Azteca": ("MX", ["banco azteca"]),
    "HSBC (MX)": ("MX", ["hsbc mexico"]),
    "Scotiabank (MX)": ("MX", ["scotiabank inverlat"]),
    "Banco de Chile": ("CL", ["banco de chile"]),
    "Banco Estado": ("CL", ["bancoestado", "banco estado"]),
    "BCI": ("CL", ["banco de credito e inversiones", "bci"]),
    "Bancolombia": ("CO", ["bancolombia"]),
    "Davivienda": ("CO", ["davivienda"]),
}

DECIMAL_HINT = {"AR": ",", "ES": ",", "CL": ",", "CO": ",", "MX": "."}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def _loose(s: str) -> str:
    """Normalizado y con cualquier caracter no ASCII como comodin: algunos PDFs imprimen la vocal acentuada
    con otro glifo ('MØxico', 'Mœltiple') y pegan las palabras ('BancoSantanderMØxico')."""
    return "".join("." if ord(c) > 127 else c for c in norm(s))


def _kw_pattern(kw: str) -> str:
    """'santander mexico' -> 'santander ?m.xico': el espacio puede faltar y el acento puede ser otro glifo."""
    out = []
    for c in norm(kw):
        if c == " ":
            out.append(" ?")
        elif ord(c) > 127:
            out.append(".")
        else:
            out.append(re.escape(c))
    return "".join(out)


def _earliest(text: str, loose: bool):
    t = _loose(text) if loose else norm(text)
    best, best_pos = "Desconocido", None
    for name, (_, kws) in BANKS.items():
        for kw in kws:
            pat = _kw_pattern(kw) if loose else r"\b" + re.escape(kw)
            if loose and kw.isascii() and kw.isalnum():
                # una clave corta como 'bci' aparece dentro de una cadena base64 del QR y el banco entero
                # se detecta mal: en modo laxo se exige que sea una palabra
                pat = r"\b" + pat + r"\b"
            m = re.search(pat, t)
            if m and (best_pos is None or m.start() < best_pos):
                best, best_pos = name, m.start()
    return best


def detect_bank(text: str) -> str:
    """Earliest keyword in the text wins: the bank name sits in the header, merchants come later.
    Primero estricto (palabra completa); si no da nada, laxo (sin espacios y con glifos rotos como comodin)."""
    best = _earliest(text, loose=False)
    return best if best != "Desconocido" else _earliest(text, loose=True)

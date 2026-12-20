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
    "Unicaja": ("ES", ["unicaja"]),
    "Cajamar": ("ES", ["cajamar"]),
    "Ibercaja": ("ES", ["ibercaja"]),
    "BBVA (MX)": ("MX", ["bbva mexico", "bbva bancomer", "bancomer"]),
    "Banorte": ("MX", ["banorte"]),
    # 'Banco Santander Mxico' es lo que queda cuando el PDF imprime la e con un glifo de fuente sin mapear
    "Santander (MX)": ("MX", ["santander mexico", "banco santander (mexico)", "banco santander m"]),
    "Banamex": ("MX", ["banamex", "citibanamex", "banco nacional de mexico"]),
    "Banregio": ("MX", ["banregio"]),
    "Banco del Bajío": ("MX", ["banco del bajio", "banbajio"]),
    "Banco Azteca": ("MX", ["banco azteca"]),
    "Banca Mifel": ("MX", ["banca mifel", "mifel"]),
    "Banco Monex": ("MX", ["banco monex"]),
    "Banco Actinver": ("MX", ["banco actinver", "actinver"]),
    "Bansí": ("MX", ["bansi"]),
    "HSBC (MX)": ("MX", ["hsbc mexico"]),
    "Scotiabank (MX)": ("MX", ["scotiabank inverlat"]),
    "Banco de Chile": ("CL", ["banco de chile"]),
    "Banco Estado": ("CL", ["bancoestado", "banco estado"]),
    "BCI": ("CL", ["banco de credito e inversiones", "bci"]),
    "Bancolombia": ("CO", ["bancolombia"]),
    "Davivienda": ("CO", ["davivienda"]),
}

DECIMAL_HINT = {"AR": ",", "ES": ",", "CL": ",", "CO": ",", "MX": "."}

# Codigos de entidad del IBAN espanol. Muchos ayuntamientos publican el extracto con el titular y la cuenta y
# nada mas: el nombre del banco no esta impreso en ninguna pagina, pero el IBAN lo dice (2100 es CaixaBank).
IBAN_ES = {
    "2100": "CaixaBank", "0182": "BBVA (ES)", "0049": "Santander (ES)", "0081": "Sabadell",
    "0128": "Bankinter", "2080": "Abanca", "2103": "Unicaja", "3058": "Cajamar",
    "2095": "Kutxabank", "2085": "Ibercaja", "1465": "ING", "0019": "Deutsche Bank",
    "0075": "Popular", "2038": "Bankia",
}
# dos formas de imprimirlo: tapado ('ES**2100***********1280') o entero ('ES9121000418450200051332', con los
# dos digitos de control antes del codigo de entidad)
IBAN_ES_RES = (re.compile(r"\bES\*{0,2}\s*(\d{4})\b", re.I), re.compile(r"\bES\d{2}\s*(\d{4})", re.I))


def detect_iban(text: str):
    """'ES**2100***********1280' -> 'CaixaBank'. None si no hay IBAN espanol reconocible."""
    for rx in IBAN_ES_RES:
        for m in rx.finditer(text):
            if m.group(1) in IBAN_ES:
                return IBAN_ES[m.group(1)]
    return None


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
    Primero estricto (palabra completa); si no da nada, laxo (sin espacios y con glifos rotos como comodin).
    Si el PDF no imprime el nombre del banco, el IBAN espanol lo dice."""
    best = _earliest(text, loose=False)
    if best == "Desconocido":
        best = _earliest(text, loose=True)
    return best if best != "Desconocido" else (detect_iban(text) or "Desconocido")

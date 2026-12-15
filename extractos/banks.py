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


def detect_bank(text: str) -> str:
    """Earliest keyword in the text wins: the bank name sits in the header, merchants come later."""
    t = norm(text)
    best, best_pos = "Desconocido", None
    for name, (_, kws) in BANKS.items():
        for kw in kws:
            m = re.search(r"\b" + re.escape(kw), t)
            if m and (best_pos is None or m.start() < best_pos):
                best, best_pos = name, m.start()
    return best

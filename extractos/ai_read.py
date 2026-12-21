"""La IA propone la lectura; el saldo decide si sirve.

No elige importes ni arma filas. Dice cual linea del documento es el encabezado de la tabla de
movimientos y que papel cumple cada columna de esa linea. Con eso el lector de siempre arma las
filas, y la unica prueba sigue siendo que el saldo cierre: si la propuesta no cierra, el extracto
queda igual de marcado que sin ella.
"""
import json
import re

ROLES = ("date", "description", "amount", "debit", "credit", "balance")

PROMPT = """Extracto bancario. Estas son las primeras lineas del documento, numeradas, tal como se leen del PDF:

{lineas}

Decime en que linea esta el encabezado de la tabla de movimientos y que papel cumple cada columna.
Respondé solo JSON: {{"line": <numero de linea>, "roles": {{"<indice de palabra>": "<papel>"}}}}
Los papeles posibles son: date, description, amount, debit, credit, balance.
El indice de palabra es la posicion de la palabra dentro de esa linea, empezando en 0.
Si el documento no tiene encabezado de tabla, respondé {{"line": null}}."""


def lineas_numeradas(lineas, limite=60):
    return "\n".join(f"{i}: {t}" for i, t in enumerate(lineas[:limite]) if t.strip())


def kinds_from(roles, ws):
    """Convierte los indices que propuso el modelo a las columnas que usa el lector. None si no sirve."""
    kinds = {}
    for idx, role in (roles or {}).items():
        if role not in ROLES:
            continue
        try:
            w = ws[int(idx)]
        except (IndexError, ValueError, TypeError):
            return None
        kinds.setdefault(role, w)
    return kinds if ("date" in kinds or "balance" in kinds) else None


def propose(lineas, ask):
    """Devuelve (indice_de_linea, roles) o None. No toca el extracto."""
    reply = ask(PROMPT.format(lineas=lineas_numeradas(lineas)))
    m = re.search(r"\{.*\}", reply, re.S)
    d = json.loads(m.group(0))
    if d.get("line") is None:
        return None
    return int(d["line"]), d.get("roles") or {}

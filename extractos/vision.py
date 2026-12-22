"""Respaldo por vision: cuando el lector no puede probar el documento, las paginas se le pasan como imagen a un
modelo y sus filas se juzgan con el mismo juez de siempre, la cadena de saldos impresa.

El modelo no decide nada solo: propone filas, y una fila entra si el saldo la confirma. La propuesta se convierte
en las mismas filas que arma el lector de texto y se reconcilia con el mismo codigo, asi el nivel de prueba y las
marcas significan exactamente lo mismo venga de donde venga la lectura.

`ask` es cualquier callable(partes)->str, igual que en repair.py: ni el proveedor ni la red estan aca adentro.
"""
import base64
import json
import re

PROMPT = """Sos un lector de extractos bancarios. De este documento devolve SOLO un JSON con esta forma:
{"rows": [{"date": "dd/mm/aaaa", "description": "texto", "amount": "-1234.56", "balance": "1234.56"}]}

Reglas:
- Una fila por movimiento, en el orden en que aparece en el documento.
- amount con signo: credito positivo, debito negativo. Punto decimal, sin separador de miles.
- balance es el saldo que imprime el documento en esa fila. Si la fila no imprime saldo, poné null.
- No inventes filas ni importes: si no podes leer una fila, no la pongas.
- No incluyas totales, saldos iniciales ni renglones de resumen.

EJEMPLO
Documento: "Fecha Concepto Importe Saldo / 03/03/2025 Transferencia 150.000,00 250.000,00 / 05/03/2025 Pago -20.000,00 230.000,00"
Respuesta: {"rows": [{"date": "03/03/2025", "description": "Transferencia", "amount": "150000.00", "balance": "250000.00"}, {"date": "05/03/2025", "description": "Pago", "amount": "-20000.00", "balance": "230000.00"}]}

DOCUMENTO: las paginas son las imagenes que siguen."""


def paginas_png(path, max_pages=8, dpi=150):
    """Cada pagina como PNG en base64. PyMuPDF ya es dependencia opcional del OCR: no hace falta nada nuevo."""
    import fitz
    out = []
    with fitz.open(path) as doc:
        for i, page in enumerate(doc):
            if i >= max_pages:
                break
            pix = page.get_pixmap(dpi=dpi)
            out.append(base64.b64encode(pix.tobytes("png")).decode())
    return out


def _num(s):
    from decimal import Decimal, InvalidOperation
    if s is None:
        return None
    s = str(s).strip().replace(" ", "").replace("$", "")
    if not s or s.lower() in ("null", "none", "-"):
        return None
    neg = (s.startswith("(") and s.endswith(")")) or s.startswith("-")
    s = s.strip("()").lstrip("-+")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        v = Decimal(s)
    except InvalidOperation:
        return None
    return -v if neg else v


def filas(path, ask, max_pages=8):
    """Propone filas leyendo las paginas como imagen. Devuelve los renglones en el formato del lector de texto."""
    partes = [{"text": PROMPT}] + [{"image": png} for png in paginas_png(path, max_pages)]
    reply = ask(partes)
    m = re.search(r"\{.*\}", reply, re.S)
    if not m:
        return []
    datos = json.loads(m.group(0))
    raw = []
    for i, r in enumerate(datos.get("rows") or []):
        d = str(r.get("date") or "").strip()
        amt, bal = _num(r.get("amount")), _num(r.get("balance"))
        if not d or amt is None:
            continue
        cells = {"amount": str(amt)}
        if bal is not None:
            cells["balance"] = str(bal)
        raw.append({"date": _fecha(d), "desc": str(r.get("description") or "").strip(), "cells": cells,
                    "alt": [str(amt)], "page": 1, "raw": "", "noyear": False, "sec_sign": None, "grp": 0, "tgroup": 0})
    return [r for r in raw if r["date"] is not None]


def _fecha(s):
    from datetime import date
    m = re.match(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", s)
    if not m:
        return None
    d, mth, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y < 100:
        y += 2000
    try:
        return date(y, mth, d)
    except ValueError:
        return None

"""Tres estrategias sobre el mismo documento, juzgadas todas por el saldo impreso.

a) determinista: el lector de siempre.
b) texto con ejemplos: el texto del PDF a un modelo de texto, con el esquema y dos ejemplos resueltos.
c) imagen: cada pagina como imagen a un modelo de vision.

Ninguna lectura se cree por venir de un modelo: las tres devuelven filas (fecha, descripcion, importe, saldo) y
las tres pasan por el mismo juez, que es la cadena de saldos que imprime el documento. Una fila esta probada
cuando el saldo anterior mas su importe da el saldo que imprime.

    python -m bench.estrategias --pdf archivo.pdf [--paginas 2] [--estrategias texto,imagen]
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from decimal import Decimal, InvalidOperation

from extractos.parser import parse_pdf

MODELO = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
PRECIO_IN = 0.10 / 1_000_000        # por token, modelo barato
PRECIO_OUT = 0.40 / 1_000_000

PROMPT = """Sos un lector de extractos bancarios. De este documento devolve SOLO un JSON con esta forma:
{"rows": [{"date": "dd/mm/aaaa", "description": "texto", "amount": "-1234.56", "balance": "1234.56"}]}

Reglas:
- Una fila por movimiento, en el orden en que aparece en el documento.
- amount con signo: credito positivo, debito negativo. Punto decimal, sin separador de miles.
- balance es el saldo que imprime el documento en esa fila. Si la fila no imprime saldo, poné null.
- No inventes filas ni importes. Si no podes leer una fila, no la pongas.
- No incluyas totales, saldos iniciales ni renglones de resumen: solo movimientos.

EJEMPLO 1
Documento: "Fecha Concepto Importe Saldo / 03/03/2025 Transferencia 150.000,00 250.000,00 / 05/03/2025 Pago -20.000,00 230.000,00"
Respuesta: {"rows": [{"date": "03/03/2025", "description": "Transferencia", "amount": "150000.00", "balance": "250000.00"}, {"date": "05/03/2025", "description": "Pago", "amount": "-20000.00", "balance": "230000.00"}]}

EJEMPLO 2
Documento: "02/04/2025 Haberes 300.000,00 0,00 300.000,00 / 03/04/2025 Transferencia 0,00 -50.000,00 250.000,00"
Respuesta: {"rows": [{"date": "02/04/2025", "description": "Haberes", "amount": "300000.00", "balance": "300000.00"}, {"date": "03/04/2025", "description": "Transferencia", "amount": "-50000.00", "balance": "250000.00"}]}

DOCUMENTO:
{contenido}
"""


def _num(s):
    if s is None:
        return None
    s = str(s).strip().replace(" ", "").replace("$", "").replace("U$S", "")
    if not s or s.lower() in ("null", "none", "-"):
        return None
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-")
    s = s.strip("()").lstrip("-+")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        v = Decimal(s)
    except InvalidOperation:
        return None
    return -v if neg else v


def juez(rows):
    """Cuenta filas probadas contra la cadena de saldos impresa. No mira quien las propuso."""
    probadas = 0
    prev = None
    for r in rows:
        amt, bal = _num(r.get("amount")), _num(r.get("balance"))
        if bal is None or amt is None:
            prev = bal if bal is not None else prev
            continue
        if prev is not None and prev + amt == bal:
            probadas += 1
        prev = bal
    con_saldo = sum(1 for r in rows if _num(r.get("balance")) is not None)
    return {"filas": len(rows), "con_saldo": con_saldo, "probadas": probadas}


def _gemini(parts):
    import urllib.request
    key = open(os.environ["GEMINI_API_KEY_FILE"]).read().strip()
    body = json.dumps({"contents": [{"parts": parts}],
                       "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}).encode()
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODELO}:generateContent", body,
        {"Content-Type": "application/json", "x-goog-api-key": key})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.load(r)
    seg = time.time() - t0
    u = d.get("usageMetadata") or {}
    txt = d["candidates"][0]["content"]["parts"][0]["text"]
    uso = {"in": u.get("promptTokenCount", 0), "out": u.get("candidatesTokenCount", 0)}
    uso["costo"] = round(uso["in"] * PRECIO_IN + uso["out"] * PRECIO_OUT, 6)
    m = re.search(r"\{.*\}", txt, re.S)
    rows = json.loads(m.group(0)).get("rows", []) if m else []
    return rows, seg, uso


def texto_del_pdf(path, paginas):
    out = subprocess.run(["pdftotext", "-l", str(paginas), path, "-"], capture_output=True, text=True)
    return out.stdout


def imagenes_del_pdf(path, paginas):
    d = tempfile.mkdtemp()
    subprocess.run(["pdftoppm", "-r", "150", "-png", "-f", "1", "-l", str(paginas), path, os.path.join(d, "p")],
                   capture_output=True)
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".png"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--paginas", type=int, default=2)
    ap.add_argument("--estrategias", default="determinista,texto,imagen")
    a = ap.parse_args()
    cual = a.estrategias.split(",")
    res = {"archivo": os.path.basename(a.pdf)}
    if "determinista" in cual:
        t0 = time.time()
        st = parse_pdf(a.pdf, ocr=False)
        res["determinista"] = {"filas": len(st.txns), "nivel": st.proof_level,
                               "probadas": sum(1 for t in st.txns if not any(f.startswith("balance_mismatch") for f in t.flags)),
                               "seg": round(time.time() - t0, 2)}
    if "texto" in cual:
        txt = texto_del_pdf(a.pdf, a.paginas)
        try:
            rows, seg, uso = _gemini([{"text": PROMPT.replace("{contenido}", txt[:20000])}])
            res["texto"] = {**juez(rows), "seg": round(seg, 2), **uso}
        except Exception as e:
            res["texto"] = {"error": f"{type(e).__name__}: {e}"}
    if "imagen" in cual:
        partes = [{"text": PROMPT.replace("{contenido}", "(las paginas del documento son las imagenes que siguen)")}]
        for p in imagenes_del_pdf(a.pdf, a.paginas):
            partes.append({"inline_data": {"mime_type": "image/png",
                                           "data": base64.b64encode(open(p, "rb").read()).decode()}})
        try:
            rows, seg, uso = _gemini(partes)
            res["imagen"] = {**juez(rows), "seg": round(seg, 2), **uso}
        except Exception as e:
            res["imagen"] = {"error": f"{type(e).__name__}: {e}"}
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()

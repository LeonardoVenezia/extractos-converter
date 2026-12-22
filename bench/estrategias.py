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


def _bandas(img, n, solape=0.15):
    """Parte la imagen en n bandas horizontales con solape: cada fila cae entera en al menos una banda."""
    from PIL import Image
    im = Image.open(img)
    w, h = im.size
    alto = int(h / (n - (n - 1) * solape))
    paso = int(alto * (1 - solape))
    out = []
    for i in range(n):
        top = min(i * paso, h - alto)
        trozo = im.crop((0, max(0, top), w, min(h, top + alto)))
        dst = f"{img}.banda{i}.png"
        trozo.save(dst)
        out.append(dst)
    return out


def _subq(pdf, prompt):
    """SubQ Savant: recibe el PDF entero (no las imagenes) y devuelve las filas con el mismo formato JSON."""
    import urllib.request
    key = open(os.environ["SUBQ_API_KEY_FILE"]).read().strip()
    b64 = base64.b64encode(open(pdf, "rb").read()).decode()
    body = json.dumps({"model": "subq-savant-1.4", "messages": [{"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "file", "filename": os.path.basename(pdf), "file_data": b64}]}]}).encode()
    req = urllib.request.Request("https://api.subq.ai/v1/chat/completions", body,
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.load(r)
    seg = time.time() - t0
    txt = d["choices"][0]["message"]["content"]
    u = d.get("usage") or {}
    uso = {"in": u.get("prompt_tokens", 0), "out": u.get("completion_tokens", 0)}
    uso["costo"] = round(uso["in"] * 0.05 / 1_000_000 + uso["out"] * 0.20 / 1_000_000, 6)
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
    ap.add_argument("--bandas", type=int, default=0,
                    help="partir cada pagina en N bandas horizontales superpuestas y preguntar por banda "
                         "(los modelos chicos invierten signos con mas de ~15 filas)")
    ap.add_argument("--ejemplos", help="PDF del mismo banco de otro mes: sus primeras filas van al prompt como "
                                       "ejemplos resueltos (few-shot)")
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
    ejemplos = ""
    if a.ejemplos:
        est = parse_pdf(a.ejemplos, ocr=False)
        ejemplos = ("EJEMPLOS DEL MISMO BANCO (otro mes del mismo formato, ya resueltos):\n"
                    + json.dumps([{"date": t.date.strftime("%d/%m/%Y"), "description": t.description[:40],
                                   "amount": f"{t.amount:.2f}",
                                   "balance": f"{t.balance:.2f}" if getattr(t, "balance", None) is not None else None}
                                  for t in est.txns[:3]], ensure_ascii=False) + "\n\n")
    if "subq" in cual:
        try:
            rows, seg, uso = _subq(a.pdf, ejemplos + PROMPT.replace("{contenido}", "(el documento es el PDF adjunto)"))
            res["subq_pdf"] = {**juez(rows), "seg": round(seg, 2), **uso}
        except Exception as e:
            res["subq_pdf"] = {"error": f"{type(e).__name__}: {e}"}
    if "imagen" in cual:
        imagenes = imagenes_del_pdf(a.pdf, a.paginas)
        base = PROMPT.replace("{contenido}", "(las paginas del documento son las imagenes que siguen)")
        if a.bandas:
            rows, seg, uso, vistos = [], 0.0, {"in": 0, "out": 0, "costo": 0.0}, set()
            for img in imagenes:
                for trozo in _bandas(img, a.bandas):
                    partes = [{"text": ejemplos + base},
                              {"inline_data": {"mime_type": "image/png",
                                               "data": base64.b64encode(open(trozo, "rb").read()).decode()}}]
                    r2, s2, u2 = _gemini(partes)
                    # las bandas se solapan: la fila que cae en el borde vuelve en las dos. Se descarta la que ya
                    # entro, comparando fecha, importe y saldo contra TODAS las anteriores (no solo la ultima): si no,
                    # el conteo de filas queda inflado y el juez camina una cadena con repetidos.
                    for fila in r2:
                        clave = (str(fila.get("date")), str(fila.get("amount")), str(fila.get("balance")))
                        if clave in vistos:
                            continue
                        vistos.add(clave)
                        rows.append(fila)
                    seg += s2
                    for k in ("in", "out", "costo"):
                        uso[k] = round(uso[k] + u2[k], 6)
            res[f"imagen_bandas{a.bandas}"] = {**juez(rows), "seg": round(seg, 2), **uso}
        else:
            partes = [{"text": ejemplos + base}]
            for p in imagenes:
                partes.append({"inline_data": {"mime_type": "image/png",
                                               "data": base64.b64encode(open(p, "rb").read()).decode()}})
            try:
                rows, seg, uso = _gemini(partes)
                res["imagen" + ("_fewshot" if ejemplos else "")] = {**juez(rows), "seg": round(seg, 2), **uso}
            except Exception as e:
                res["imagen"] = {"error": f"{type(e).__name__}: {e}"}
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()

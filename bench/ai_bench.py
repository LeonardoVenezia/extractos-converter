"""Camino determinista contra camino con IA, sobre los mismos archivos.

La IA propone la lectura del encabezado (que linea y que papel cumple cada columna); el lector de
siempre arma las filas; el saldo impreso sigue siendo el unico juez. Por archivo se mide tiempo,
filas probadas contra total, filas marcadas y por que motivo, y los tokens que costo.

Uso: python3 -m bench.ai_bench --dir /tmp/real --limit 15
"""
import argparse
import json
import os
import time
from collections import Counter

import pdfplumber

from extractos import ai_read
from extractos import parser as P
from extractos.llm import gemini_ask_meta


def motivo(flag):
    return flag.split(":")[0]


def resumen(st, seg, uso=None):
    marcadas = Counter(motivo(f) for t in st.txns for f in t.flags)
    probadas = sum(1 for t in st.txns if not any(f.startswith("balance_mismatch") for f in t.flags))
    return {
        "filas": len(st.txns), "probadas": probadas, "verificado": st.verified,
        "prueba": st.proof_level, "marcadas": sum(marcadas.values()), "motivos": dict(marcadas.most_common()),
        "seg": round(seg, 2), "tokens": uso or {},
    }


def lineas_de(path):
    with pdfplumber.open(path) as pdf:
        lines = P._lines(pdf)
    lineas = [" ".join(w["text"] for w in ws) for _, ws in lines]
    first_text, first_lineas = "", []
    for pno in sorted({p for p, _ in lines}):
        ls = [t for (q, _), t in zip(lines, lineas) if q == pno]
        t = " ".join(ls)
        if len(t.strip()) > 40:
            first_text, first_lineas = t, ls
            break
    return lines, lineas, first_text, first_lineas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/tmp/real")
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--desde", type=int, default=0)
    ap.add_argument("--out", default="/tmp/ai_bench.json")
    ap.add_argument("--paso", type=int, default=1, help="tomar uno cada N archivos, para repartir bancos")
    ap.add_argument("--todos", action="store_true", help="ignorar el manifiesto y usar todos los PDF de la carpeta")
    a = ap.parse_args()
    pdfs = sorted(f for f in os.listdir(a.dir) if f.lower().endswith(".pdf"))
    man = os.path.join(os.path.dirname(__file__), "real_manifest.json")
    if os.path.exists(man) and not a.todos:
        # los mismos archivos que mide el bench, no cualquier PDF que este en la carpeta
        nombres = {os.path.basename(x["path"]) for x in json.load(open(man))["archivos"]}
        pdfs = [f for f in pdfs if f in nombres]
    if a.paso > 1:
        pdfs = pdfs[a.desde::a.paso][:a.limit]
    else:
        pdfs = pdfs[a.desde:a.desde + a.limit]
    filas = []
    for n, f in enumerate(pdfs, 1):
        path = os.path.join(a.dir, f)
        try:
            lines, lineas, first_text, first_lineas = lineas_de(path)
        except Exception as e:
            print(f"{f}: no se pudo abrir ({type(e).__name__})", flush=True)
            continue
        t0 = time.time()
        det = P.parse_lines(lines, first_text, first_lineas=first_lineas)
        r_det = resumen(det, time.time() - t0)
        t1 = time.time()
        uso = {"in": 0, "out": 0}

        def ask(p, _u=uso):
            for intento in range(3):
                try:
                    txt, u = gemini_ask_meta(p)
                    break
                except Exception:
                    if intento == 2:
                        raise
                    time.sleep(4)
            _u["in"] += u.get("in", 0)
            _u["out"] += u.get("out", 0)
            return txt
        try:
            prop = ai_read.propose(lineas, ask)
        except Exception as e:
            prop = None
            detalle = getattr(e, "read", lambda: b"")()[:160].decode("utf-8", "replace")
            print(f"{f}: la IA no respondio ({type(e).__name__} {getattr(e, 'code', '')} {detalle})", flush=True)
        seg_ia = time.time() - t1
        ai_kinds = None
        if prop:
            idx, roles = prop
            if 0 <= idx < len(lines):
                k = ai_read.kinds_from(roles, lines[idx][1])
                if k:
                    ai_kinds = {idx: k}
        t2 = time.time()
        if ai_kinds:
            con_ia = P.parse_lines(lines, first_text, first_lineas=first_lineas, ai_kinds=ai_kinds)
        else:
            con_ia = P.parse_lines(lines, first_text, first_lineas=first_lineas)
        r_ia = resumen(con_ia, time.time() - t2 + seg_ia, uso)
        r_ia["propuesta"] = bool(ai_kinds)
        r_ia["banco"] = con_ia.bank
        r_det["banco"] = det.bank
        filas.append({"archivo": f, "det": r_det, "ia": r_ia})
        json.dump(filas, open(a.out, "w"), ensure_ascii=False, indent=1)   # por archivo: un corte no pierde lo medido
        print(f"[{n}/{len(pdfs)}] {f}  det={r_det['prueba']} {r_det['probadas']}/{r_det['filas']} {r_det['seg']}s"
              f"  ia={r_ia['prueba']} {r_ia['probadas']}/{r_ia['filas']} {r_ia['seg']}s prop={r_ia['propuesta']}",
              flush=True)
    json.dump(filas, open(a.out, "w"), ensure_ascii=False, indent=1)
    print("guardado en", a.out)


if __name__ == "__main__":
    main()

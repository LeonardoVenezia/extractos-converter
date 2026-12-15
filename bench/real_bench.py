"""Corre el conversor contra extractos reales que NO estan en el repo y compara con lo esperado.

Los archivos son publicos y de terceros: no se guardan aca. `bench/real_manifest.json` dice que se espera de
cada uno (cuantos movimientos, con que nivel de prueba) y de donde se baja. Si un archivo no esta en disco, se
saltea y se avisa; si esta y no coincide, el bench falla.

    python -m bench.real_bench                       # usa bench/real_manifest.json
    python -m bench.real_bench --dir ~/extractos     # busca cada archivo por nombre en esa carpeta
"""
import argparse
import json
import os
import sys

from extractos.parser import parse_pdf


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bench.real_bench")
    ap.add_argument("--manifest", default=os.path.join(os.path.dirname(__file__), "real_manifest.json"))
    ap.add_argument("--dir", help="carpeta donde buscar cada archivo por nombre (si no, se usa el path del manifest)")
    a = ap.parse_args(argv)
    with open(a.manifest, encoding="utf-8") as fh:
        man = json.load(fh)

    corridos = faltan = fallas = 0
    for e in man["archivos"]:
        path = e["path"]
        if a.dir:
            path = os.path.join(a.dir, os.path.basename(e["path"]))
        if not os.path.exists(path):
            faltan += 1
            print(f"FALTA   {e['archivo']}\n        descargar: {e['fuente']}")
            continue
        st = parse_pdf(path)
        corridos += 1
        problemas = []
        if len(st.txns) != e["movimientos"]:
            problemas.append(f"movimientos {len(st.txns)} != {e['movimientos']}")
        if st.proof_level != e["prueba"]:
            problemas.append(f"prueba {st.proof_level} != {e['prueba']}")
        estado = "OK     " if not problemas else "FALLA  "
        if problemas:
            fallas += 1
        print(f"{estado}{e['archivo']}: {len(st.txns)} movimientos, prueba={st.proof_level}, "
              f"banco={st.bank}" + ("" if not problemas else "  <- " + "; ".join(problemas)))
        for w in st.warnings:
            print(f"        advertencia: {w}")
    print(f"\n{corridos} archivos corridos, {fallas} con diferencias, {faltan} sin descargar")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())

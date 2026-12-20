"""Corre el conversor contra extractos reales que NO estan en el repo y compara con lo esperado.

Los archivos son publicos y de terceros: no se guardan aca. `bench/real_manifest.json` dice que se espera de
cada uno (cuantos movimientos, con que nivel de prueba) y de donde se baja. Si un archivo no esta en disco, se
saltea y se avisa; si esta y no coincide, el bench falla.

Los extractos con texto se comparan contra lo esperado y hacen fallar el bench. Los **escaneados** (`"tipo":
"escaneado"`) se pasan por el OCR local y se informan aparte: su resultado depende de la version de tesseract y
del idioma instalado, asi que se imprimen como informativos y no cambian el codigo de salida.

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
    ap.add_argument("--sin-ocr", action="store_true", help="saltear los escaneados (no correr OCR)")
    # 123 archivos reales no entran en una corrida corta: se puede partir en tandas por posicion en el manifest
    ap.add_argument("--desde", type=int, default=1, help="primer archivo del manifest a correr (1 = el primero)")
    ap.add_argument("--hasta", type=int, default=None, help="ultimo archivo del manifest a correr (inclusive)")
    a = ap.parse_args(argv)
    with open(a.manifest, encoding="utf-8") as fh:
        man = json.load(fh)

    corridos = faltan = fallas = informativos = 0
    tanda = man["archivos"][a.desde - 1:(a.hasta or len(man["archivos"]))]
    if a.desde != 1 or a.hasta:
        print(f"TANDA   archivos {a.desde} a {a.desde + len(tanda) - 1} de {len(man['archivos'])}")
    for e in tanda:
        escaneado = e.get("tipo") == "escaneado"
        if escaneado and a.sin_ocr:
            print(f"SALTEADO {e['archivo']}  (escaneado, --sin-ocr)")
            continue
        path = e["path"]
        if a.dir:
            path = os.path.join(a.dir, os.path.basename(e["path"]))
        if not os.path.exists(path):
            faltan += 1
            print(f"FALTA   {e['archivo']}\n        descargar: {e['fuente']}")
            continue
        try:
            st = parse_pdf(path)
        except RuntimeError as err:            # falta ocrmypdf/tesseract
            print(f"FALTA   {e['archivo']}: {err}")
            faltan += 1
            continue
        corridos += 1
        problemas = []
        if len(st.txns) != e["movimientos"]:
            problemas.append(f"movimientos {len(st.txns)} != {e['movimientos']}")
        if st.proof_level != e["prueba"]:
            problemas.append(f"prueba {st.proof_level} != {e['prueba']}")
        if escaneado:                          # OCR: se informa, no se compara como prueba
            informativos += 1
            print(f"OCR     {e['archivo']}: {len(st.txns)} movimientos, prueba={st.proof_level}, "
                  f"banco={st.bank}" + ("" if not problemas else "  (esperado: " + "; ".join(problemas) + ")"))
        else:
            estado = "OK     " if not problemas else "FALLA  "
            if problemas:
                fallas += 1
            print(f"{estado}{e['archivo']}: {len(st.txns)} movimientos, prueba={st.proof_level}, "
                  f"banco={st.bank}" + ("" if not problemas else "  <- " + "; ".join(problemas)))
        for w in st.warnings:
            print(f"        advertencia: {w}")
    print(f"\n{corridos} archivos corridos ({informativos} por OCR, informativos), {fallas} con diferencias, "
          f"{faltan} sin descargar")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())

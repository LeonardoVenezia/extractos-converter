"""Rompe extractos a proposito y mira si el veredicto se cae solo.

Un extracto real se convierte, y despues se le hace una de estas tres cosas:

    duplicada   una pagina repetida en el medio (el banco imprime dos veces el mismo detalle)
    truncado    el archivo cortado antes del final (falta la ultima pagina, o la mitad de una)
    mezclado    las paginas de otro extracto pegadas al final (dos cuentas en el mismo archivo)

Lo que se mide no es que el parser "ande": es que el veredicto no mienta. Un archivo roto puede dar error,
puede dar menos filas o puede quedar marcado, pero no puede quedar verificado fila por fila como si nada.
Cuando un mutante queda verificado, el extracto esta diciendo que cada fila cerro contra su saldo cuando en
realidad el documento que leyo no es el que el banco emitio.

    python -m bench.robustez --dir /tmp/real            # diez archivos al azar del manifest
    python -m bench.robustez --dir /tmp/real --n 20 --semilla 7
    python -m bench.robustez --dir /tmp/real --paths /tmp/real/Banorte_215207308_2025-09.pdf

Los mutantes se escriben en un directorio temporal y se borran al final: no se guardan ni se publican.
"""
import argparse
import json
import os
import random
import shutil
import sys
import tempfile

import fitz

from extractos.parser import parse_pdf


def _paginas(path):
    with fitz.open(path) as doc:
        return doc.page_count


def _copia_paginas(origen, destino, indices):
    with fitz.open(origen) as src, fitz.open() as out:
        for i in indices:
            out.insert_pdf(src, from_page=i, to_page=i)
        out.save(destino)


def mutante_duplicada(path, destino, azar):
    n = _paginas(path)
    if n < 2:
        return None
    i = azar.randrange(n)
    indices = list(range(n))
    indices.insert(i, i)
    _copia_paginas(path, destino, indices)
    return f"pagina {i + 1} repetida"


def mutante_truncado(path, destino, azar):
    n = _paginas(path)
    if n < 2:
        return None
    # se corta en un punto al azar, siempre que quede al menos una pagina
    corte = azar.randrange(1, n)
    _copia_paginas(path, destino, list(range(corte)))
    return f"cortado en la pagina {corte} de {n}"


def mutante_mezclado(path, otro, destino):
    with fitz.open(path) as a, fitz.open(otro) as b, fitz.open() as out:
        out.insert_pdf(a)
        out.insert_pdf(b, from_page=0, to_page=min(1, b.page_count - 1))
        out.save(destino)
    return f"con la primera pagina de {os.path.basename(otro)} pegada al final"


def _resumen(path):
    try:
        st = parse_pdf(path, ocr=False)
    except Exception as e:                      # un archivo roto puede no abrirse: eso tambien es una respuesta
        return {"error": f"{type(e).__name__}: {e}", "bank": None, "rows": None, "level": None,
                "verified": False, "warnings": []}
    return {"error": None, "bank": st.bank, "rows": len(st.txns), "level": st.proof_level,
            "verified": st.verified, "warnings": st.warnings[:2]}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bench.robustez")
    ap.add_argument("--manifest", default=os.path.join(os.path.dirname(__file__), "real_manifest.json"))
    ap.add_argument("--dir", help="carpeta donde buscar cada archivo por nombre")
    ap.add_argument("--n", type=int, default=10, help="cuantos extractos romper")
    ap.add_argument("--semilla", type=int, default=None, help="semilla del azar, para repetir la misma tanda")
    ap.add_argument("--paths", nargs="*", help="archivos concretos en vez de elegir al azar")
    a = ap.parse_args(argv)

    with open(a.manifest, encoding="utf-8") as fh:
        man = json.load(fh)["archivos"]
    candidatos = []
    for e in man:
        if e.get("tipo") == "escaneado":
            continue                       # un escaneado nunca se da por verificado: no prueba nada roto
        path = e["path"]
        if a.dir:
            path = os.path.join(a.dir, os.path.basename(path))
        if os.path.exists(path):
            candidatos.append(path)
    if a.paths:
        elegidos = a.paths
    else:
        azar = random.Random(a.semilla)
        elegidos = azar.sample(candidatos, min(a.n, len(candidatos)))
        azar.shuffle(candidatos)
    azar = random.Random(a.semilla)

    tmp = tempfile.mkdtemp(prefix="robustez-")
    quedan_verdes = 0
    try:
        for i, path in enumerate(elegidos):
            base = _resumen(path)
            print(f"\n== {os.path.basename(path)}")
            print(f"   original: {base['rows']} movimientos, {base['level']}, "
                  f"{'verificado' if base['verified'] else 'no verificado'}")
            if base["error"]:
                print("   (el original ya falla, no se rompe)")
                continue
            otro = elegidos[(i + 1) % len(elegidos)]
            pruebas = [
                ("duplicada", lambda d: mutante_duplicada(path, d, azar)),
                ("truncado", lambda d: mutante_truncado(path, d, azar)),
                ("mezclado", lambda d: mutante_mezclado(path, otro, d)),
            ]
            for nombre, hacer in pruebas:
                destino = os.path.join(tmp, f"{nombre}-{i}.pdf")
                que = hacer(destino)
                if que is None:
                    print(f"   {nombre:10s}: no aplica (una sola pagina)")
                    continue
                r = _resumen(destino)
                estado = "ERROR" if r["error"] else f"{r['rows']} mov, {r['level']}"
                verde = r["verified"]
                if verde:
                    quedan_verdes += 1
                marca = "QUEDO VERIFICADO" if verde else "el veredicto se cae"
                print(f"   {nombre:10s}: {que} -> {estado} · {marca}")
                for w in r["warnings"]:
                    print(f"              · {w}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{len(elegidos)} extractos rotos de tres maneras. "
          f"Mutantes que quedaron verificados: {quedan_verdes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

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


def mutante_falta_medio(path, destino, azar):
    """Se saca una hoja del medio: el extracto queda con un hueco entre dos movimientos que si estan."""
    n = _paginas(path)
    if n < 3:
        return None
    i = azar.randrange(1, n - 1)
    _copia_paginas(path, destino, [p for p in range(n) if p != i])
    return f"sin la pagina {i + 1} de {n}"


def mutante_pagina_cambiada(path, otro, destino, azar):
    """Una hoja del medio reemplazada por una hoja del medio de otro extracto del mismo banco."""
    n, m = _paginas(path), _paginas(otro)
    if n < 3 or m < 3:
        return None
    i, j = azar.randrange(1, n - 1), azar.randrange(1, m - 1)
    with fitz.open(path) as a, fitz.open(otro) as b, fitz.open() as out:
        for p in range(n):
            if p == i:
                out.insert_pdf(b, from_page=j, to_page=j)
            else:
                out.insert_pdf(a, from_page=p, to_page=p)
        out.save(destino)
    return f"pagina {i + 1} cambiada por la {j + 1} de {os.path.basename(otro)}"


def mutante_repetido(path, destino):
    """El mismo estado de cuenta pegado dos veces: misma cuenta, mismo periodo."""
    with fitz.open(path) as a, fitz.open() as out:
        out.insert_pdf(a)
        out.insert_pdf(a)
        out.save(destino)
    return "el mismo estado de cuenta dos veces"


def mutante_otra_cuenta(path, otro, destino):
    """Las paginas de otro extracto pegadas al final: otra cuenta y otro periodo, que es legitimo."""
    with fitz.open(path) as a, fitz.open(otro) as b, fitz.open() as out:
        out.insert_pdf(a)
        out.insert_pdf(b)
        out.save(destino)
    return f"con {os.path.basename(otro)} entero pegado al final (otra cuenta)"


def mutante_sin_cuenta(path, otro, destino):
    """El otro extracto pegado, pero sin la hoja que dice el numero de cuenta: no se puede saber si es el mismo."""
    from extractos.parser import _documentos
    with fitz.open(otro) as b:
        lineas = [(p, [{"text": ln}]) for p in range(1, b.page_count + 1)
                  for ln in (b[p - 1].get_text() or "").splitlines() if ln.strip()]
    docs = _documentos(lineas)
    if not docs:
        return None
    cuenta = docs[0][2]
    with fitz.open(path) as a, fitz.open(otro) as b, fitz.open() as out:
        out.insert_pdf(a)
        out.insert_pdf(b)
        for pno in range(a.page_count, out.page_count):
            pg = out[pno]
            tocados = False
            for r in pg.search_for(cuenta):
                pg.add_redact_annot(r)
                tocados = True
            if tocados:
                pg.apply_redactions()
        out.save(destino)
    return f"con {os.path.basename(otro)} pegado y su numero de cuenta tapado"


def _banco(path):
    try:
        return parse_pdf(path, ocr=False).bank
    except Exception:
        return None


def _mismo_banco(a, b):
    ba = _banco(a)
    return ba is not None and ba != "Desconocido" and ba == _banco(b)


def _otro_del_mismo_banco(path, candidatos):
    """Para el caso de dos cuentas legitimas hace falta otra cuenta del MISMO banco: dos bancos distintos pegados
    no son un extracto con dos cuentas, son dos archivos distintos."""
    banco = _banco(path)
    for c in candidatos:
        if c != path and _banco(c) == banco:
            return c
    return None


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
    menos_filas_verdes = 0      # lo que de verdad importa: verificado con menos movimientos que el original
    try:
        for i, path in enumerate(elegidos):
            base = _resumen(path)
            print(f"\n== {os.path.basename(path)}")
            print(f"   original: {base['rows']} movimientos, {base['level']}, "
                  f"{'verificado' if base['verified'] else 'no verificado'}")
            if base["error"]:
                print("   (el original ya falla, no se rompe)")
                continue
            otro = _otro_del_mismo_banco(path, elegidos) or elegidos[(i + 1) % len(elegidos)]
            pruebas = [
                ("duplicada", lambda d: mutante_duplicada(path, d, azar)),
                ("truncado", lambda d: mutante_truncado(path, d, azar)),
                ("mezclado", lambda d: mutante_mezclado(path, otro, d)),
                ("repetido", lambda d: mutante_repetido(path, d)),
                ("otra_cuenta", lambda d: mutante_otra_cuenta(path, otro, d) if _mismo_banco(path, otro) else None),
                ("sin_cuenta", lambda d: mutante_sin_cuenta(path, otro, d)),
                ("falta_medio", lambda d: mutante_falta_medio(path, d, azar)),
                ("pagina_cambiada", lambda d: mutante_pagina_cambiada(path, otro, d, azar) if _mismo_banco(path, otro) else None),
            ]
            for nombre, hacer in pruebas:
                destino = os.path.join(tmp, f"{nombre}-{i}.pdf")
                que = hacer(destino)
                if que is None:
                    print(f"   {nombre:10s}: no aplica")
                    continue
                r = _resumen(destino)
                estado = "ERROR" if r["error"] else f"{r['rows']} mov, {r['level']}"
                verde = r["verified"]
                if verde:
                    quedan_verdes += 1
                    if r["rows"] is not None and base["rows"] is not None and r["rows"] < base["rows"]:
                        menos_filas_verdes += 1
                if nombre == "pagina_cambiada":
                    igual_nivel = r["level"] == base["level"] and verde == base["verified"]
                    marca = ("mismo nivel que el original (ojo: la hoja era de otro extracto)" if igual_nivel
                             else "el veredicto se cae")
                elif nombre == "otra_cuenta":
                    # dos cuentas distintas en el mismo archivo son legitimas: tiene que quedar en el mismo nivel
                    # que el original, ni mas ni menos
                    igual_nivel = r["level"] == base["level"] and verde == base["verified"]
                    marca = ("mismo nivel que el original (correcto: otra cuenta)" if igual_nivel
                             else "CAMBIO DE NIVEL Y NO DEBERIA")
                else:
                    marca = "QUEDO VERIFICADO" if verde else "el veredicto se cae"
                print(f"   {nombre:10s}: {que} -> {estado} · {marca}")
                for w in r["warnings"]:
                    print(f"              · {w}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # La metrica que importa es esta: un mutante verificado con las mismas filas que el original no prueba nada
    # roto (la hoja que se saco no traia movimientos); uno verificado con menos movimientos es el veredicto
    # mintiendo. Por eso esta cuenta es la primera y hace fallar el bench.
    print(f"\n{len(elegidos)} extractos rotos de ocho maneras.")
    print(f"VERIFICADOS CON MENOS MOVIMIENTOS QUE EL ORIGINAL: {menos_filas_verdes}"
          + ("  <- el veredicto miente" if menos_filas_verdes else "  (tiene que ser cero)"))
    print(f"Verificados en total: {quedan_verdes} "
          f"({quedan_verdes - menos_filas_verdes} con las mismas filas que el original, "
          f"{menos_filas_verdes} con menos movimientos)")
    return 1 if menos_filas_verdes else 0


if __name__ == "__main__":
    sys.exit(main())

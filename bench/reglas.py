"""Cuantas reglas del lector usa cada banco, y si el respaldo por imagen lee sin reglas lo que el texto no lee.

Dos preguntas de producto, medidas sobre los archivos reales del bench:

a) Reuso de reglas: para cada marca que deja el lector en una fila (sign_por_dbcr, cadena_descendente,
   desc_linea_previa, ...) cuantos documentos y cuantos BANCOS distintos la usan. Si una regla la usa un solo
   banco, cada banco nuevo pide su parche; si la usan cinco, la regla se paga sola.

b) Valvula de escape: de los documentos que el lector de texto no puede probar, en cuantos el respaldo por imagen
   (las paginas leidas como imagen, juzgadas contra el saldo) los prueba sin ninguna regla nueva. Si la mayoria
   se arregla con el respaldo, el producto no necesita cubrir cada layout: necesita el respaldo barato y la regla
   solo para las familias que se repiten.

    python -m bench.reglas [--dir CARPETA] [--vision] [--limite N]

`--vision` necesita GEMINI_API_KEY o GEMINI_API_KEY_FILE y cuesta por documento (unas decimas de centavo por
pagina), asi que solo corre sobre los documentos que no verifican.
"""
import argparse
import collections
import json
import os
import sys

from extractos.parser import parse_pdf, parse_pdf_auto

AQUI = os.path.dirname(__file__)

# Una marca puede ser de layout (como se arma la fila o la tabla) o de convencion (como el documento imprime el
# signo o la fecha). La distincion es la que decide que se arregla una vez y sirve para siempre, y que se paga por
# documento.
CONVENCION = {"sign_por_dbcr", "sign_por_seccion", "sign_inferred", "sign_fixed_by_balance", "signo_del_saldo",
              "cadena_descendente", "signo_convencion_tarjeta", "desc_linea_previa", "movimiento_repetido"}
LAYOUT = {"amount_from_balance", "importe_elegido_por_saldo", "sin_prueba_saldo_inicial",
          "cubierto_por_saldo_posterior", "cubierto_por_total", "cubierto_por_total_seccion",
          "cubierto_por_total_extracto", "probado_por_bloque", "sin_prueba_monto_ilegible",
          "sin_prueba_saldo_ilegible"}


def _marca(f):
    return f.split(":", 1)[0]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=os.path.join(AQUI, "real_manifest.json"))
    ap.add_argument("--dir")
    ap.add_argument("--vision", action="store_true")
    ap.add_argument("--limite", type=int, help="cortar despues de N documentos que no verifican (para el respaldo)")
    ap.add_argument("--desde", type=int, default=1)
    ap.add_argument("--hasta", type=int)
    ap.add_argument("--json-out", help="guardar el resultado por documento y no imprimir la tabla (para correr por tandas)")
    ap.add_argument("--cache", help="leer (o dejar) el resultado del lector de texto en este archivo: la pasada "
                                    "determinista tarda minutos y con --vision conviene no repetirla")
    a = ap.parse_args(argv)

    man = json.load(open(a.manifest, encoding="utf-8"))
    docs, sin_prueba = [], []
    cache = {}
    if a.cache and os.path.exists(a.cache):
        cache = {d["archivo"]: d for d in json.load(open(a.cache, encoding="utf-8"))}
    for e in man["archivos"][a.desde - 1: a.hasta]:
        if e["archivo"] in cache:                      # ya medido: no se vuelve a parsear
            d = cache[e["archivo"]]
            docs.append((d["archivo"], d["banco"], d["prueba"], d["verificado"], collections.Counter(d["marcas"])))
            if d["prueba"] != "fila_por_fila":       # el nivel dice si las filas cerraron; una advertencia sola no
                path = os.path.join(a.dir, os.path.basename(e["path"])) if a.dir else e["path"]
                if os.path.exists(path):
                    sin_prueba.append((e, path, None))
            continue
        if e.get("tipo") == "escaneado":
            continue                                   # el OCR depende de la maquina: no entra en esta cuenta
        path = os.path.join(a.dir, os.path.basename(e["path"])) if a.dir else e["path"]
        if not os.path.exists(path):
            continue
        try:
            st = parse_pdf(path, ocr=False)
        except Exception:
            continue
        marcas = collections.Counter(_marca(f) for t in st.txns for f in t.flags)
        docs.append((e["archivo"], st.bank, st.proof_level, st.verified, marcas))
        if st.proof_level != "fila_por_fila":
            sin_prueba.append((e, path, st))

    if a.cache:
        json.dump([{"archivo": n, "banco": b, "prueba": p_, "verificado": v, "marcas": dict(m)}
                   for n, b, p_, v, m in docs], open(a.cache, "w", encoding="utf-8"), ensure_ascii=False)
    if a.json_out:
        json.dump([{"archivo": n, "banco": b, "prueba": p_, "verificado": v, "marcas": dict(m)}
                   for n, b, p_, v, m in docs], open(a.json_out, "w", encoding="utf-8"), ensure_ascii=False)
        print(f"{len(docs)} documentos guardados en {a.json_out}")
        return 0
    print(f"{len(docs)} documentos leidos\n")
    print("== reuso de reglas (documentos y bancos distintos que usan cada marca)")
    total = collections.Counter()
    bancos = collections.defaultdict(set)
    for _n, banco, _p, _v, marcas in docs:
        for m, c in marcas.items():
            total[m] += c
            bancos[m].add(banco)
    for m, c in total.most_common():
        clase = "convencion" if m in CONVENCION else ("layout" if m in LAYOUT else "otra")
        print(f"  {m:<32} {clase:<10} filas {c:>6}  documentos {sum(1 for d in docs if m in d[4]):>3}  "
              f"bancos {len(bancos[m]):>2}")

    print(f"\n== documentos que el lector de texto no puede probar: {len(sin_prueba)}")
    for e, _p, st in sin_prueba:
        if st is None:
            print(f"  {e['archivo'][:70]:<70} (ya medido en el cache)")
        else:
            print(f"  {e['archivo'][:70]:<70} {len(st.txns):>4} mov  {st.proof_level}")
    if not a.vision:
        return 0

    print("\n== respaldo por imagen sobre esos documentos")
    from extractos.llm import gemini_ask_partes
    arreglados = 0
    for e, path, st in sin_prueba[: a.limite]:
        if st is None:
            st = parse_pdf(path, ocr=False)             # el cache no guarda el extracto: se relee para comparar
        try:
            st2, via = parse_pdf_auto(path, vision_ask=gemini_ask_partes, ocr=False)
        except Exception as err:
            print(f"  {e['archivo'][:60]:<60} respaldo fallo: {type(err).__name__}")
            continue
        mejora = st2.verified and not st.verified
        arreglados += bool(mejora)
        print(f"  {e['archivo'][:60]:<60} texto {len(st.txns):>4}/{st.proof_level:<16} -> "
              f"respaldo {len(st2.txns):>4}/{st2.proof_level:<16} {'SI lo prueba' if mejora else 'no lo prueba'}")
    print(f"\n{arreglados} de {len(sin_prueba[: a.limite])} documentos que el texto no probaba, probados por imagen")
    return 0


if __name__ == "__main__":
    sys.exit(main())

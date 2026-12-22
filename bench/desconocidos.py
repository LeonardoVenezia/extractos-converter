"""El conjunto de documentos desconocidos: extractos reales de bancos que el conversor no tenia en el registro.

No es un bench de precision sobre bancos conocidos (eso es `bench.real_bench`): es la tabla que se mira para
decidir si el conversor sirve con un documento que nunca vio. Cada entrada de `bench/desconocidos.json` dice que
espera hoy el conversor de ese archivo (cuantos movimientos y con que nivel de prueba), asi una mejora o una
rotura se ven de una linea a la otra.

    python -m bench.desconocidos [--dir CARPETA] [--vision]

`--vision` prende el respaldo por imagen (necesita GEMINI_API_KEY o GEMINI_API_KEY_FILE) y agrega la columna que
dice por donde se leyo cada documento y cuanto tardo: es la medicion que importa, porque el respaldo tapa lo que
el lector de texto no puede y hay que ver cuanto se usa.

Los archivos no estan en el repo: se descargan de 'fuente'. El campo 'titular' del manifest dice quien figura como
cliente en el documento, y solo entran entidades publicas o campos vacios, nunca una persona: un archivo con el
nombre, el documento o la cuenta de una persona real no se usa, aunque este publicado.
"""
import argparse
import json
import os
import sys
import time

from extractos.parser import parse_pdf, parse_pdf_auto

AQUI = os.path.dirname(__file__)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=os.path.join(AQUI, "desconocidos.json"))
    ap.add_argument("--dir", help="carpeta donde buscar cada archivo por nombre (si no, se usa el path del manifest)")
    ap.add_argument("--vision", action="store_true", help="prender el respaldo por imagen (necesita clave de modelo)")
    ap.add_argument("--sin-ocr", action="store_true", help="no correr OCR: los escaneados quedan como no leidos")
    a = ap.parse_args(argv)

    man = json.load(open(a.manifest, encoding="utf-8"))
    ask = None
    if a.vision:
        from extractos.llm import gemini_ask_partes
        ask = gemini_ask_partes

    filas, fallas = [], 0
    for e in man["archivos"]:
        path = os.path.join(a.dir, os.path.basename(e["path"])) if a.dir else e["path"]
        if not os.path.exists(path):
            print(f"FALTA   {e['archivo']}\n        descargar: {e['fuente']}")
            continue
        t0 = time.time()
        try:
            if ask is None:
                st, via = parse_pdf(path, ocr=not a.sin_ocr), "texto"
            else:
                st, via = parse_pdf_auto(path, vision_ask=ask, ocr=not a.sin_ocr)
        except Exception as err:                       # un archivo que rompe el lector es un dato, no un aborto
            print(f"ROMPIO  {e['archivo']}: {type(err).__name__}: {err}")
            fallas += 1
            continue
        seg = time.time() - t0
        filas.append((e, st, via, seg))
        esperado = (e.get("movimientos"), e.get("prueba"))
        hoy = (len(st.txns), st.proof_level)
        if esperado != (None, None) and esperado != hoy:
            fallas += 1
            print(f"CAMBIO  {e['archivo']}: esperaba {esperado[0]} movimientos en {esperado[1]}, "
                  f"hoy da {hoy[0]} en {hoy[1]}")

    print()
    ancho = max([len(e["archivo"]) for e, _, _, _ in filas] + [10])
    for e, st, via, seg in filas:
        banco = st.bank if st.bank and st.bank != "Desconocido" else "sin identificar"
        print(f"{e['archivo']:<{ancho}}  {len(st.txns):>4} mov  {st.proof_level:<18} "
              f"{'verificado' if st.verified else 'sin verificar':<13} leido por {via:<6} {seg:5.1f} s  "
              f"banco {banco}")
        if st.warnings:
            print(f"{'':<{ancho}}  advertencia: {st.warnings[0][:110]}")
    print(f"\n{len(filas)} documentos corridos, {fallas} con diferencias de las esperadas")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())

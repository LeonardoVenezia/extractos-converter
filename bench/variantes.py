"""Arma las variantes de un extracto real para medir lectores: rediseñado y escaneado.

- `redisenado`: la misma tabla, dibujada de nuevo con las columnas en otro orden, otros nombres de encabezado y una
  columna nueva en el medio (Sucursal). Es el caso que rompe al lector de texto sin que se caiga.
- `escaneado`: las páginas del original rasterizadas y metidas en un PDF sin capa de texto.

Los importes y las fechas salen del lector determinista sobre el original: no se inventan.

    python -m bench.variantes --pdf original.pdf --salida carpeta
"""
import argparse
import os

import pymupdf

from extractos.parser import parse_pdf


def redisenado(st, destino):
    """Dibuja la tabla con las columnas cambiadas de orden y una columna nueva en el medio."""
    doc = pymupdf.open()
    filas_por_pagina = 22
    columnas = [("F. MOV", 60), ("SUCURSAL", 130), ("CONCEPTO", 230), ("SALDO AL CIERRE", 400), ("DEBITO/CREDITO", 520)]
    for i in range(0, len(st.txns), filas_por_pagina):
        pag = doc.new_page(width=620, height=800)
        pag.insert_text((60, 60), "BANCO DEL BARRIO S.A. - MOVIMIENTOS DE CUENTA", fontsize=11)
        pag.insert_text((60, 78), f"PERIODO {st.periodo or ''}   HOJA {i // filas_por_pagina + 1}", fontsize=8)
        for nombre, x in columnas:
            pag.insert_text((x, 110), nombre, fontsize=7)
        pag.draw_line(pymupdf.Point(50, 115), pymupdf.Point(590, 115))
        y = 132
        for t in st.txns[i:i + filas_por_pagina]:
            vals = [t.date.strftime("%d-%m-%Y"), "0042", t.description[:26],
                    f"{t.balance:,.2f}" if getattr(t, "balance", None) is not None else "",
                    f"{t.amount:,.2f}"]
            for (nombre, x), v in zip(columnas, vals):
                pag.insert_text((x, y), v, fontsize=7)
            y += 16
    doc.save(destino)
    doc.close()
    return destino


def escaneado(origen, destino, dpi=150):
    """Rasteriza cada página y arma un PDF de imágenes: sin capa de texto, como un escaneo."""
    src = pymupdf.open(origen)
    out = pymupdf.open()
    for pag in src:
        pix = pag.get_pixmap(dpi=dpi)
        nueva = out.new_page(width=pag.rect.width, height=pag.rect.height)
        nueva.insert_image(nueva.rect, pixmap=pix)
    out.save(destino)
    out.close()
    src.close()
    return destino


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--salida", required=True)
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    st = parse_pdf(a.pdf, ocr=False)
    print("original:", len(st.txns), "movimientos,", st.proof_level)
    print("redisenado:", redisenado(st, os.path.join(a.salida, "redisenado.pdf")))
    print("escaneado:", escaneado(a.pdf, os.path.join(a.salida, "escaneado.pdf")))


if __name__ == "__main__":
    main()

"""Dato de idioma de tesseract en una carpeta propia, sin instalar nada en el sistema.

Tesseract solo trae los idiomas que se instalaron. Para leer acentos y palabras en espanol hace falta
`spa.traineddata`, que es un archivo oficial de `tesseract-ocr/tessdata_fast`. Esto lo baja a una carpeta
propia (verificando el sha256 del archivo publicado en un commit fijo, para que no pueda cambiar por debajo) y
copia `eng` y `osd` al lado, que es lo que necesita `ocrmypdf`:

    python -m extractos.tessdata                 # ~/.cache/extractos/tessdata
    python -m extractos.tessdata --dir /ruta     # otra carpeta
    export TESSDATA_PREFIX=<la carpeta que imprime>

Nada de esto toca el sistema: si no se exporta TESSDATA_PREFIX, el OCR sigue funcionando como antes.
"""
import argparse
import hashlib
import os
import shutil
import sys
import urllib.request

# commit 87416418657359cb625c412a48b6e1d6d41c29bd de tesseract-ocr/tessdata_fast (2024-08-01)
BASE = ("https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/"
        "87416418657359cb625c412a48b6e1d6d41c29bd/")
FILES = {
    "spa.traineddata": "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464",
}
SYSTEM_TESSDATA = ("/usr/share/tesseract-ocr/4.00/tessdata", "/usr/share/tesseract-ocr/5/tessdata",
                   "/usr/share/tessdata", "/usr/local/share/tessdata")
COPIAR_DEL_SISTEMA = ("eng.traineddata", "osd.traineddata", "pdf.ttf")
# tesseract busca sus configs ('pdf', 'txt') y la fuente de la capa de texto (pdf.ttf) dentro de
# TESSDATA_PREFIX: sin eso el OCR falla o no escribe texto
COPIAR_DIRS = ("configs", "tessconfigs")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(path, expected):
    """True si el archivo ya esta y coincide; False si falta o no coincide (hay que bajarlo de nuevo)."""
    return os.path.exists(path) and sha256(path) == expected


def _download(name, expected, dest):
    tmp = dest + ".part"
    with urllib.request.urlopen(BASE + name, timeout=120) as r, open(tmp, "wb") as fh:
        shutil.copyfileobj(r, fh)
    got = sha256(tmp)
    if got != expected:
        os.unlink(tmp)
        raise RuntimeError(f"{name}: el sha256 no coincide (esperado {expected[:12]}..., llego {got[:12]}...)")
    os.replace(tmp, dest)


def ensure(directory, log=print):
    """Deja `directory` con spa + eng + osd. Devuelve la lista de archivos que quedaron."""
    os.makedirs(directory, exist_ok=True)
    for name, expected in FILES.items():
        dest = os.path.join(directory, name)
        if verify(dest, expected):
            log(f"ya estaba: {name}")
            continue
        log(f"bajando: {name}")
        _download(name, expected, dest)
    for name in COPIAR_DEL_SISTEMA:
        dest = os.path.join(directory, name)
        if os.path.exists(dest):
            continue
        for src_dir in SYSTEM_TESSDATA:
            src = os.path.join(src_dir, name)
            if os.path.exists(src):
                shutil.copy2(src, dest)
                log(f"copiado del sistema: {name}")
                break
    for name in COPIAR_DIRS:
        dest = os.path.join(directory, name)
        if os.path.isdir(dest):
            continue
        for src_dir in SYSTEM_TESSDATA:
            src = os.path.join(src_dir, name)
            if os.path.isdir(src):
                shutil.copytree(src, dest)
                log(f"copiado del sistema: {name}/")
                break
    return sorted(os.listdir(directory))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="extractos.tessdata",
                                 description="Baja el dato de idioma espanol de tesseract a una carpeta propia")
    ap.add_argument("--dir", default=os.path.join(os.path.expanduser("~"), ".cache", "extractos", "tessdata"))
    a = ap.parse_args(argv)
    try:
        files = ensure(a.dir)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(f"\n{len(files)} archivos en {a.dir}: {', '.join(files)}")
    print(f"\nPara usarlo en esta terminal:\n  export TESSDATA_PREFIX={a.dir}\n"
          f"y despues, por ejemplo:\n  python -m bench.real_bench --dir <carpeta con los PDFs>")
    return 0


if __name__ == "__main__":
    sys.exit(main())

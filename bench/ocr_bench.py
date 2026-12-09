"""Mide cuanto sobrevive el OCR a degradaciones sinteticas. Uso: python -m bench.ocr_bench
Rasteriza fixtures sinteticos, los degrada (dpi, rotacion, ruido, blur, contraste), pasa por OCR + parser y reporta:
filas leidas, montos exactos y si el extracto queda verificado. Nada se guarda fuera de un temporal."""
import io
import os
import random
import tempfile

import fitz
from PIL import Image, ImageFilter

from extractos.parser import parse_pdf
from tests import fixtures as F

CASES = {
    # (elegir con BENCH_ONLY=nombre1,nombre2)
    "limpio_200dpi": dict(dpi=200),
    "dpi_120": dict(dpi=120),
    "dpi_90": dict(dpi=90),
    "rot_1deg": dict(dpi=200, rot=1.0),
    "rot_2.5deg": dict(dpi=200, rot=2.5),
    "ruido": dict(dpi=200, noise=25),
    "blur": dict(dpi=200, blur=1.2),
    "bajo_contraste": dict(dpi=200, contrast=0.55),
    "combinado": dict(dpi=130, rot=1.0, noise=15, blur=0.8),
}


def degrade(img, rot=0, noise=0, blur=0, contrast=1.0, seed=1):
    rnd = random.Random(seed)
    img = img.convert("L")
    if rot:
        img = img.rotate(rot, expand=False, fillcolor=255, resample=Image.BICUBIC)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    if contrast != 1.0:
        img = img.point(lambda v: int(255 - (255 - v) * contrast))
    if noise:
        px = img.load()
        for _ in range(img.width * img.height // 40):
            x, y = rnd.randrange(img.width), rnd.randrange(img.height)
            px[x, y] = max(0, min(255, px[x, y] + rnd.randint(-noise * 4, noise * 4)))
    return img


def to_scan(src, dst, dpi, **kw):
    doc, out = fitz.open(src), fitz.open()
    for p in doc:
        img = Image.open(io.BytesIO(p.get_pixmap(dpi=dpi).tobytes("png")))
        img = degrade(img, **kw)
        buf = io.BytesIO(); img.save(buf, "PNG")
        pg = out.new_page(width=p.rect.width, height=p.rect.height)
        pg.insert_image(pg.rect, stream=buf.getvalue())
    out.save(dst)


def run():
    fixtures = [("AR", F.ar_statement), ("ES", F.es_statement), ("MX", F.mx_statement), ("CL", F.cl_statement)]
    print(f"{'caso':16}{'filas ok':>10}{'montos ok':>11}{'verificados':>13}{'FALSOS':>8}")
    only = os.environ.get("BENCH_ONLY")
    for name, kw in CASES.items():
        if only and name not in only.split(","):
            continue
        rows = amt_ok = tot = ver = n = fake = 0
        for _, fn in fixtures:
            with tempfile.TemporaryDirectory() as d:
                src, scan = os.path.join(d, "a.pdf"), os.path.join(d, "s.pdf")
                truth, _ = fn(src)
                to_scan(src, scan, **kw)
                try:
                    st = parse_pdf(scan)
                except Exception as e:
                    st = None
                n += 1
                tot += len(truth)
                if st:
                    rows += min(len(st.txns), len(truth))
                    amt_ok += sum(1 for t, (_, a, _b) in zip(st.txns, truth) if t.amount == a)
                    st.warnings = [w for w in st.warnings if "OCR" not in w]
                    good = len(st.txns) == len(truth) and all(t.amount == a for t, (_, a, _b) in zip(st.txns, truth))
                    fake += int(st.verified and not good)
                    ver += int(st.verified and len(st.txns) == len(truth) and all(t.amount == a for t, (_, a, _b) in zip(st.txns, truth)))
        print(f"{name:16}{rows}/{tot:<7}{amt_ok}/{tot:<8}{ver}/{n:<9}{fake}")


if __name__ == "__main__":
    run()

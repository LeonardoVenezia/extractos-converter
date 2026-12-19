"""OCR fallback for scanned PDFs and for PDFs whose text layer is unreadable (needs tesseract; ocrmypdf if
present)."""
import os
import re
import shutil
import time
import subprocess
import tempfile

# Caracteres que un estado de cuenta en espanol puede imprimir. Un PDF exportado con la codificacion de fuente
# rota devuelve 'ÃäÅÕãÁ@ÉÕãÅÇÙÁÓ' donde dice 'CUENTA INTEGRAL' (HSBC Mexico 2025, exportado por PDFium): ahi
# menos de la mitad de los caracteres son legibles. No se mira el vocabulario para no confundir un extracto
# corto o en otro idioma con una capa rota.
LEGIBLES = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
               " .,;:()[]{}-+/\\*%$#@&\"'!?=<>|_~^\n\r\t"
               "áéíóúüñÁÉÍÓÚÜÑ¿¡ºª°€£")


def has_text(pdf_path: str) -> bool:
    import pdfplumber
    with pdfplumber.open(pdf_path) as pdf:
        return any(len((p.extract_text() or "").strip()) > 40 for p in pdf.pages)


CID_RE = re.compile(r"\(cid:\d+\)")


def readable(text: str) -> bool:
    """True when most of the text is made of characters a statement can print. A broken font encoding turns
    almost everything into accented Latin-1 letters and '@' where the spaces should be, or into '(cid:NNN)'
    when the font does not say which character each glyph is."""
    t = text.strip()
    if len(t) < 40:
        return True
    if CID_RE.search(t):
        limpio = CID_RE.sub("", t)
        if len(limpio.strip()) < 0.4 * len(t):
            return False
    ok = sum(1 for c in t if c in LEGIBLES or c.isspace())
    return ok / len(t) >= 0.75


def _sample_text(pdf_path: str, pages: int = 3) -> str:
    import pdfplumber
    with pdfplumber.open(pdf_path) as pdf:
        return "\n".join((p.extract_text() or "") for p in pdf.pages[:pages])


def _lang() -> str:
    try:
        out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split()
    except FileNotFoundError:
        return "eng"
    return "spa+eng" if "spa" in out else "eng"


class OcrTimeout(RuntimeError):
    """El OCR no terminó a tiempo. Lo usa la web para cortar limpio en vez de dejar el pedido colgado."""


def _restante(deadline):
    if deadline is None:
        return None
    left = deadline - time.monotonic()
    if left <= 0:
        raise OcrTimeout("OCR fuera de tiempo")
    return left


def _ocr_tesseract(pdf_path: str, out_path: str, deadline=None) -> str:
    """Renderiza cada pagina y deja que tesseract escriba el PDF con texto encima. Es el camino que aguanta los
    PDFs que ocrmypdf rechaza por tamano de imagen (paginas con un mapa de bits gigante)."""
    if not shutil.which("tesseract"):
        raise RuntimeError("PDF sin texto legible: instalar tesseract (idealmente con el idioma 'spa')")
    import fitz
    tmp = tempfile.mkdtemp(prefix="extractos-ocr-")
    parts = []
    try:
        src = fitz.open(pdf_path)
        for i, page in enumerate(src, 1):
            png = os.path.join(tmp, f"p{i}.png")
            page.get_pixmap(dpi=300).save(png)
            base = os.path.join(tmp, f"p{i}")
            left = _restante(deadline)
            try:
                r = subprocess.run(["tesseract", png, base, "-l", _lang(), "pdf"], capture_output=True, text=True,
                                   timeout=left)
            except subprocess.TimeoutExpired:
                raise OcrTimeout("OCR fuera de tiempo")
            if r.returncode != 0 or not os.path.exists(base + ".pdf"):
                raise RuntimeError("OCR falló: " + (r.stderr or "")[-300:])
            parts.append(base + ".pdf")
        out = fitz.open()
        for p in parts:
            out.insert_pdf(fitz.open(p))
        out.save(out_path)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out_path


def ocr_pdf(pdf_path: str, out_path: str, timeout: float = None) -> str:
    deadline = None if timeout is None else time.monotonic() + timeout
    if shutil.which("ocrmypdf"):
        try:
            r = subprocess.run(["ocrmypdf", "--force-ocr", "--deskew", "--oversample", "300",
                                "--max-image-mpixels", "0", "-l", _lang(), pdf_path, out_path],
                               capture_output=True, text=True, timeout=_restante(deadline))
        except subprocess.TimeoutExpired:
            raise OcrTimeout("OCR fuera de tiempo")
        if r.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            return out_path
    return _ocr_tesseract(pdf_path, out_path, deadline)


def ensure_text(pdf_path: str, timeout: float = None):
    """Returns (path_with_text, tmpdir_or_None, motivo) where motivo is False or why OCR was needed:
    'escaneado' (no hay capa de texto) o 'texto_ilegible' (la hay, pero con la codificacion rota)."""
    if has_text(pdf_path) and readable(_sample_text(pdf_path)):
        return pdf_path, None, False
    motivo = "texto_ilegible" if has_text(pdf_path) else "escaneado"
    tmp = tempfile.mkdtemp(prefix="extractos-")
    return ocr_pdf(pdf_path, os.path.join(tmp, "ocr.pdf"), timeout), tmp, motivo

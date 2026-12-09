"""OCR fallback for scanned PDFs (needs the optional `ocrmypdf` + tesseract binaries)."""
import shutil
import subprocess
import tempfile
import os


def has_text(pdf_path: str) -> bool:
    import pdfplumber
    with pdfplumber.open(pdf_path) as pdf:
        return any(len((p.extract_text() or "").strip()) > 40 for p in pdf.pages)


def _lang() -> str:
    try:
        out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split()
    except FileNotFoundError:
        return "eng"
    return "spa+eng" if "spa" in out else "eng"


def ocr_pdf(pdf_path: str, out_path: str) -> str:
    if not shutil.which("ocrmypdf"):
        raise RuntimeError("PDF escaneado: instalar ocrmypdf y tesseract (idealmente con el idioma 'spa')")
    r = subprocess.run(["ocrmypdf", "--force-ocr", "--deskew", "--oversample", "300", "-l", _lang(), pdf_path, out_path],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("OCR falló: " + r.stderr[-300:])
    return out_path


def ensure_text(pdf_path: str):
    """Returns (path_with_text, tmpdir_or_None, was_ocr)."""
    if has_text(pdf_path):
        return pdf_path, None, False
    tmp = tempfile.mkdtemp(prefix="extractos-")
    return ocr_pdf(pdf_path, os.path.join(tmp, "ocr.pdf")), tmp, True

# Imagen del conversor para un despliegue publico.
#
#   docker build -f deploy/Dockerfile -t extractos .
#   docker run --rm -p 8080:8080 extractos
#
# Sin OCR (imagen mas chica, solo PDFs con capa de texto): borrar las dos lineas de tesseract y el
# `python -m extractos.tessdata`. Con OCR, la imagen pesa ~250 MB mas.
FROM python:3.12-slim

# tesseract para los escaneos; el idioma español se baja con extractos.tessdata (no se instala en el sistema)
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY extractos ./extractos
RUN python -m extractos.tessdata || true

# usuario sin privilegios: el proceso no necesita escribir en ningun lado (los PDFs van a un temporal)
RUN useradd -r -u 10001 extractos && chown -R extractos /app
USER extractos

ENV HOST=0.0.0.0 \
    PORT=8080 \
    MAX_MB=10 \
    MAX_PAGES=10 \
    DAILY_PAGES=30 \
    MAX_CONCURRENT=2 \
    OCR_TIMEOUT=120 \
    REQUEST_TIMEOUT=90 \
    TRUST_PROXY=1 \
    PYTHONUNBUFFERED=1

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz',timeout=4).read()==b'ok' else 1)"

CMD ["python", "-m", "extractos.web"]

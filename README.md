# extractos

Conversor local de extractos bancarios PDF (bancos de habla hispana) a CSV/XLSX.

Principio: **cada fila se prueba contra el saldo impreso**. Si no cuadra o no se puede probar, se marca; nunca se adivina en silencio.

- Texto del PDF con coordenadas (pdfplumber), columnas por encabezado (Débito/Crédito/Cargos/Abonos/Importe/Saldo).
- Formatos numéricos 1.234,56 (AR/ES/CL/CO) y 1,234.56 (MX), signo con `-`, `-` final, paréntesis, DB/CR.
- Fechas dd/mm/aa, `02 OCT`, `05-sep-2026`; descripciones en varias líneas; varias páginas.
- Si el signo viene ambiguo, se corrige con la variación de saldo (`sign_fixed_by_balance`).
- PDFs escaneados: OCR automático (ocrmypdf + tesseract, idioma spa si está instalado); queda como "no verificado" con advertencia aunque los saldos cuadren.
- Sin red. Sin LLM en el camino por defecto.

Uso: `python -m extractos extracto.pdf -o salida.csv` (o `.xlsx`). Código de salida 2 si no quedó verificado.
Tests: `python -m unittest` (usan PDFs sintéticos con datos inventados).

## Estado
Prototipo del motor. Probado solo con PDFs sintéticos. Falta: extractos reales anonimizados por banco, perfiles por banco,
fallback con LLM local para la "última milla", frontend web, límites por página.

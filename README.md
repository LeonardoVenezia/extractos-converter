# extractos

Conversor local de extractos bancarios PDF (bancos de habla hispana) a CSV/XLSX.

Principio: **cada fila se prueba contra el saldo impreso**. Si no cuadra o no se puede probar, se marca; nunca se adivina en silencio.

Tres niveles de prueba que no se mezclan (el CLI imprime `prueba=` en la línea de resumen y `python -m extractos --compat` los lista banco por banco):

- **fila por fila**: cada fila cierra contra el saldo impreso en su propio renglón o en un checkpoint posterior. Es el único caso que sale `verificado=True` con código 0.
- **por total del extracto**: hay filas sin saldo propio, pero saldo inicial impreso + suma de los montos = saldo final impreso. Prueba el conjunto (cualquier monto mal leído cambia la suma), no cada renglón: **no** se presenta como verificado, esas filas quedan `cubierto_por_total_extracto` y el CSV lo dice.
- **sin prueba**: todo lo demás (sin saldo inicial o final, monto ilegible, varias cuentas que no se pueden separar).

- Texto del PDF con coordenadas (pdfplumber), columnas por encabezado (Débito/Crédito/Cargos/Abonos/Importe/Saldo).
- Formatos numéricos 1.234,56 (AR/ES/CL/CO) y 1,234.56 (MX), signo con `-`, `-` final, paréntesis, DB/CR.
- Fechas dd/mm/aa, `02 OCT`, `05-sep-2026`, `Mar 1`, `1 mei`, `2026/05/01`; meses en español, inglés, francés, alemán, neerlandés, portugués, italiano y japonés. Descripciones en varias líneas; varias páginas.
- Importes con espacio de miles (`1 554,17`), signo separado del número (`- $936.67`) y montos sin decimales (`194,453`, estilo JPY/KRW/CLP): estos últimos solo se activan si el extracto no tiene ningún importe con decimales.
- Encabezados de dos palabras (`Paid out` / `Paid in` / `Payment details`), `D`/`CR` al lado del saldo (saldo deudor = negativo) y líneas de período (`1 June 2026 to 30 June 2026`) que no son movimientos.
- Descripción impresa en la línea de arriba cuando la fila trae solo una referencia (`UTR 610112100001`, `REF 8842`): se toma como descripción de esa fila y queda marcada `desc_linea_previa`. Monto impreso en la línea siguiente cuando la fila trae solo el saldo. Los símbolos de moneda sueltos (`€`) no entran en la descripción.
- Saldo impreso solo en algunas filas (estilo BBVA México, con columnas saldo operación/liquidación): las filas intermedias quedan `cubierto_por_saldo_posterior`; las del final sin saldo quedan `sin_prueba` y el extracto no se da por verificado. Filas partidas entre páginas y encabezados repetidos se manejan; las líneas que se repiten en dos o más páginas (pies tipo "Miembro FDIC", "continúa en la página siguiente", avisos legales) no se pegan a la descripción del último movimiento de la página.
- Si el signo viene ambiguo, se corrige con la variación de saldo (`sign_fixed_by_balance`).
- PDFs escaneados: OCR automático (ocrmypdf + tesseract, idioma spa si está instalado); queda como "no verificado" con advertencia aunque los saldos cuadren.
- Reparación opcional (`extractos.repair.repair(st, ask)`): para filas que no cuadran, `ask` (cualquier función prompt->texto, sin proveedor fijo) propone el monto y solo se acepta si saldo anterior + monto = saldo impreso. Se envía solo el texto de la fila, nunca el extracto entero. Nota: como la prueba es el saldo, el modelo aporta la lectura del renglón, no la verdad.
- LLM (Gemini, `--repair gemini`, modelo `gemini-3.5-flash-lite` por GEMINI_MODEL): solo corre si el extracto no verificó, con tope de 30 llamadas por proceso (LLM_MAX_CALLS). Probado en vivo: dado un renglón con montos leídos mal por OCR ("12O,00", "1.20,00") devolvió -120.00 y el saldo lo confirmó; con un renglón cuyo monto se lee bien pero no cuadra, el modelo lo copia y el saldo lo rechaza (queda marcado). Límite actual: si el monto está tan dañado que no se reconoce como número, la fila no llega a reparación.
- Formatos que solo aparecen en PDFs emitidos por un banco: glifos impresos dos veces (`FFEECCHHAA FFOOLLIIOO`, `0011--AABBRR--22002255`, `77..4433`), glifos de fuente sin mapear (`\ue024` por `$`), porcentaje pegado al saldo en el cuadro resumen (`Saldo Final 121,988.82 99.66 %`), líneas de continuación que empiezan con algo parecido a una fecha (`FEB07 15:41 PRAC 4201 FOLIO:0834`), la fecha pegada a la referencia del movimiento (`07-MAY-2520250507400140BET0000484235120`), el paréntesis de cierre suelto en un saldo (`(Saldo inicial de $101,698.09)`), prosa que contiene la palabra `día` en medio de una tabla (`Saldo no disponible al día`) los importes partidos en dos o tres palabras (`$134, 155.88`, `$17 4,885.25`, `$201 , 132.59`) miles y decimales con el mismo separador porque el PDF perdió la coma (`8.161.000.00`), y el símbolo de moneda detrás del número, con el del importe pegado al saldo (`75,29 €` / `159.028,14 €`: el saldo caía en la columna del importe). Cada uno se reproduce en `tests/test_realworld.py` con listas de palabras, sin PDF ni datos de nadie.
- OCR medido (`BENCH_ONLY=... python -m bench.ocr_bench`, 4 PDFs sintéticos rasterizados y degradados): sobremuestreo a 300 dpi llevó el escaneo a 120 dpi de 15/66 a 66/66 montos correctos. Con 90 dpi, blur fuerte o combinados baja (45/66, 38/66, 36/66 montos), pero en las corridas de esas degradaciones hubo 0 extractos "verificados" con montos mal. Cifras sobre datos sintéticos, no sobre escaneos reales.
- Sin red ni LLM en el camino por defecto.

Web local: `python -m extractos.web 8080` (solo 127.0.0.1; límites por env MAX_MB=10, MAX_PAGES=10, DAILY_PAGES=30 por IP; el PDF se procesa en un temporal que se borra, nada se guarda ni se loguea). Por defecto muestra primero un resumen: cuántos movimientos se leyeron, si el extracto quedó verificado fila por fila o no, el saldo inicial y final y las advertencias; el archivo se baja desde ahí con un enlace de un solo uso que vence en 5 minutos (el archivo vive en memoria, no en disco). Deuda de diseño anotada (19/12): esa pantalla es HTML pelado, sin marca ni jerarquía; cuando se muestre a un contador tiene que parecer un producto: una sola columna, el veredicto grande arriba, dos o tres líneas de detalle y un botón de descarga de verdad. Para exponerlo en internet faltan HTTPS, proxy y control de abuso reales.

Uso: `python -m extractos extracto.pdf -o salida.csv` (o `.xlsx`, `.ofx`, `.qif`; `--split` para débito y crédito en columnas separadas). OFX 1.0.2, una cuenta por sección, moneda `XXX` si el PDF no la dice (se probó que `ofxparse` lo lee). Código de salida 2 si no quedó verificado.
Fail-safe medido (`python -m bench.failsafe_bench`): sobre un extracto sintético se rompe a propósito lo que el conversor *lee* (signo perdido, monto x10, fila borrada, fila duplicada, dos montos intercambiados, saldo corrido un centavo, último saldo faltante, monto ilegible) y se comprueba la propiedad que importa: **si el extracto se da por verificado, los montos son los del original y toda reconstrucción quedó marcada**. Hoy: 10 casos, 0 falsos verificados.
Un monto que no se pudo leer del renglón y se deduce del saldo (`amount_from_balance`) ya no deja el extracto como verificado: esa deducción puede tapar una fila que no se leyó (el salto se come dos movimientos y el saldo cierra igual), así que queda advertencia y la fila marcada para revisar.
Tests: `python -m unittest` (usan PDFs sintéticos con datos inventados).

## Estado
Varias cuentas/monedas en un PDF (cada bloque con su "saldo anterior"): se prueban por separado; el CSV agrega `moneda` (ARS/USD si el encabezado lo dice) y `seccion`. Si el saldo final impreso no coincide con el último saldo, no se da por verificado.
Tarjetas de crédito (sin saldo corriente): se leen los movimientos pero quedan `sin_prueba` y nunca "verificado" (el signo de los pagos queda como `sign_inferred`).
Fechas sin año: toman el año del documento; si los meses retroceden 6+ (dic→ene) el año avanza desde ahí (con un solo año en el documento se asume que es el año final/de emisión). Extractos en orden descendente (más nuevo primero) también ajustan el año al cruzar dic-ene.
Sin columna de saldo, con el signo dado por el encabezado de sección (Depósitos / Retiros): solo se da por verificado si la suma de cada sección coincide con el total impreso. Fechas mes/día (12/31) se detectan solas. Fechas con solo el día usan el mes del período; encabezados pegados ("DIACONCEPTO") y en inglés se reconocen.
Muestras públicas ficticias usadas solo en local (no están en el repo): 9 PDFs mexicanos/españoles sintéticos verifican; 3 de ledgerdrop.tekiba.app con CSV de respuestas: 14/14, 80/80 y 80/80 filas exactas (fecha y monto); y el benchmark público de extractivio.com/benchmark (10 layouts, 273 movimientos, CC0): 273/273 filas con fecha y monto con signo exactos, 165/165 saldos impresos exactos, 273/273 descripciones idénticas. Eso prueba el motor, no el soporte de ningún banco real. Además: un extracto ficticio de 40 páginas y 120 movimientos se leyó completo y verificado en menos de 1 s, y uno con un error de saldo puesto a propósito (github.com/Hatcher001246/ledgerrow-bank-statement-samples) sale con código 2 y la fila marcada `balance_mismatch`, sin darse por verificado. La muestra HSBC de bancoaexcel trae dos subcuentas (0100/0200) y el saldo salta de una a otra: se leen los 9 movimientos desde sus columnas y se marca el que no cuadra, en vez de darlo por bueno.
Prototipo del motor. **Probado además contra extractos reales** (archivos públicos, sin datos del titular): Banco Credicoop cuenta corriente 03/2020 y 02/2025 (23 y 16 movimientos), BBVA Pymes 07/2026 (13), BBVA México 02/2018 (18) y 06/2025 (5, cuadra por total), Santander México 09/2025 (179) y 04/2025 (1), Banorte 05/2025 (3) y 07/2025 (1), Banamex 01/2025 (3) y 11/2025 (5) Scotiabank México 05/2025 (7), Banregio 06/2025 (2) y 02/2025 (1) y Banco del Bajío 12/2025 (2) y 06/2025 (1). Los dieciséis cierran contra el saldo impreso. Eso obligó a arreglos que los PDFs sintéticos no exponían: encabezados impresos letra por letra, menos unicode (U+2212), tablas informativas después del saldo de cierre, glifos duplicados, glifos sin mapear, porcentaje pegado al saldo, líneas de continuación con fecha, fecha pegada a la referencia del movimiento, paréntesis de cierre suelto y la palabra `día` en prosa tomada como columna. La detección de banco ahora reintenta sin espacios y con los glifos rotos como comodín: el extracto de Santander México 09/2025 imprime `BancoSantanderMØxico` y antes quedaba como banco desconocido aunque las filas cerraran. Si la primera página no dice el banco, también se busca en el resto del documento: en el extracto de Scotiabank México el nombre aparece solo en el pie legal de la última página. Banregio y Banco del Bajío salieron de portales municipales de Jalisco (Tlajomulco y Tlaquepaque): los dos imprimen la columna de saldo en cada fila y el parser los lee con la misma regla que los demás. Ojo con los mismos portales: los Banregio de 07/2021 y 01-02/2022 traen la capa de texto de un escaneo roto (`~I TRA-INTERES`) y no se lee ningún movimiento, así que no sirven de evidencia. Falta: extractos reales de Galicia, Nación, Provincia, Macro y Santander (AR) (los portales públicos de transparencia no publican resúmenes de bancos argentinos: se buscaron y no hay); Banco de Chile (cartola real de 06/2023: 37 movimientos leídos y no verifica. Imprime lo más nuevo primero, y la lectura al revés solo "cerraría" deduciendo un monto del saldo, así que el parser la rechaza a propósito y deja 30 filas marcadas. Falta entender qué saldo imprime la cartola en cada fila antes de dar el banco por leído); BBVA España (extracto real del Ayuntamiento de Teruel, 1er semestre 2026: 401 movimientos, los 401 con su saldo. Imprime lo más nuevo primero y la cadena se reconcilia leyendo al revés — saldo[fila] = saldo[fila de abajo] + importe[fila] —, así que el parser ahora prueba esa lectura cuando la normal deja filas sin cuadrar, y solo si cierra perfecto y sin inventar signos ni montos; las filas salen marcadas `cadena_descendente`. No verifica porque la fila más vieja no tiene saldo previo con el que probar su signo: queda leído, no verificado); HSBC México (extracto real de 01/2022, 37 páginas: se leen 230 movimientos, 153 cuadran fila por fila, 72 quedan con monto ilegible porque varias páginas traen el texto con los caracteres separados y los importes truncados, 2 no cuadran y 3 se deducen del saldo; no verifica y no se presenta como soportado); OCR en español: el dato `spa` se baja a una carpeta propia con `python -m extractos.tessdata` (no se instala nada en el sistema); perfiles por banco validados,
fallback con LLM local para la "última milla", frontend web, límites por página.

## Bancos probados con archivo real

Un banco cuenta como probado solo si hay un PDF emitido por ese banco que se haya leído y cerrado contra su saldo impreso. Los PDFs sintéticos prueban el motor, no el banco.

| Banco | Archivo real | Resultado |
|---|---|---|
| Banco Credicoop | cuenta corriente comercial, 03/2020 | verificado fila por fila, 23 movimientos |
| Banco Credicoop | misma cuenta, 02/2025 | verificado fila por fila, 16 movimientos |
| BBVA (AR) | Resumen Pymes y Negocios, cuenta corriente 07/2026 | verificado fila por fila, 13 movimientos |
| BBVA (MX) | CASH MANAGEMENT MORALES MN, cuenta 0155025028, 02/2018 | verificado fila por fila, 18 movimientos |
| BBVA (MX) | CASH MANAGEMENT M.N., cuenta 0115906687, 06/2025 | cuadra por total, 5 movimientos (la última fila no trae saldo propio) |
| Santander (MX) | cuenta de cheques 65504141156, 09/2025 | verificado fila por fila, 179 movimientos |
| Santander (MX) | cuenta de cheques 65-50625604-5, 04/2025 | verificado fila por fila, 1 movimiento |
| Banorte | Enlace Global PM C/Intereses (ZOFEMAT), cuenta 0633443586, 05/2025 | verificado fila por fila, 3 movimientos |
| Banorte | Enlace Global PM C/Intereses (SUBSEMUN), cuenta 0215207308, 07/2025 | verificado fila por fila, 1 movimiento |
| Banamex | cuenta de cheques 4687744, 01/2025 | verificado fila por fila, 3 movimientos |
| Banamex | cuenta de cheques 4687744, 11/2025 | verificado fila por fila, 5 movimientos |
| Scotiabank (MX) | cuenta de cheques 01004595874, 05/2025 | verificado fila por fila, 7 movimientos |
| Banregio | ESTADO DE CUENTA ÚNICO, cuenta 133-02913-001-9, 06/2025 | verificado fila por fila, 2 movimientos |
| Banregio | ESTADO DE CUENTA ÚNICO, cuenta 133-03151-001-5, 02/2025 | verificado fila por fila, 1 movimiento |
| Banco del Bajío | CUENTA CONECTA BANBAJIO #0028634390201, 12/2025 | verificado fila por fila, 2 movimientos |
| Banco del Bajío | CUENTA CONECTA BANBAJIO #0053966500301, 06/2025 | verificado fila por fila, 1 movimiento |

Sin archivo real todavía, sin evidencia de soporte: Galicia, Santander (AR), Banco Nación, Banco Provincia, Macro, Hipotecario, Comafi, Patagonia, Supervielle, Mercado Pago, y todos los demás bancos salvo los layouts sintéticos del banco de pruebas.

Los archivos reales usados son públicos y de terceros, no de ningún titular de este repo: no se guardan acá ni se publican. La lista con la URL de cada uno, la cantidad de movimientos y el nivel de prueba vive en `extractos/compat.py`; `python -m extractos --compat` la imprime y `tests/test_compat.py` falla si alguien declara un banco verificado sin archivo que lo respalde.

Para volver a medir sin guardar los archivos: `python -m bench.real_bench` (espera los PDFs en la ruta del manifest y saltea los que no están) o `python -m bench.real_bench --dir ~/extractos-reales` para buscarlos por nombre en una carpeta propia. `bench/real_manifest.json` dice qué se espera de cada uno; si un archivo presente deja de leerse igual, el bench sale con código 1.

## Escaneos reales (OCR local)

Un escaneo real (Santander México, cuenta de cheques 02/2024, sin capa de texto) se pasó por la ruta OCR local del conversor: `ocrmypdf` 13.4 + `tesseract` 4.1.1, sin servicios externos ni costo. Leyó 43 movimientos, 29 con saldo impreso. **No queda verificado y no puede quedar**: un escaneo nunca se da por verificado, porque lo que se prueba es el texto que produjo el OCR.

Una fila no cierra: el 19/02 el cargo por pago de IMSS figura con 602,96 y el saldo pasa de 2.074.592,11 a 1.950.989,15, o sea que el importe impreso son 123.602,96. Mirado el escaneo, el banco imprime su propia anotación (`N1-ELIMINADO`) encima del importe y el OCR lee solo la cola visible. No falta ningún movimiento: el conversor marca la fila, dice cuál es y qué monto implica el saldo, en vez de inventarlo.

**Español contra inglés, medido.** El dato de idioma `spa` no está instalado en el sistema, pero se puede usar sin instalar nada: se baja el archivo oficial `spa.traineddata` de `tesseract-ocr/tessdata_fast` (2,3 MB, sha256 6f2e04d0…b464) a una carpeta propia y se apunta `TESSDATA_PREFIX` ahí, con `eng` y `osd` copiados al lado. Con `spa+eng` el resultado es el mismo que con `eng`: 43 movimientos, 29 con saldo, la misma fila marcada, el mismo monto implicado y el mismo saldo final; lo único que cambia es que aparecen algunos acentos (`MÉXICO`). La omisión del importe tapado **no** depende del idioma.

**El dato de español, sin instalar nada.** `python -m extractos.tessdata` baja `spa.traineddata` (el archivo oficial de `tesseract-ocr/tessdata_fast`, commit fijo, con el sha256 verificado) a `~/.cache/extractos/tessdata` y le copia al lado `eng`, `osd`, `pdf.ttf` y las carpetas `configs/` y `tessconfigs/`. Después se usa con `export TESSDATA_PREFIX=<esa carpeta>`. Lo de `pdf.ttf` y `configs/` no es adorno: tesseract los busca dentro de `TESSDATA_PREFIX`, y sin ellos el OCR o falla o, peor, escribe un PDF sin capa de texto que se lee como un extracto vacío (medido: 0 movimientos con el dato suelto, 43 con la carpeta completa).

Reproducirlo: `python -m bench.real_bench` corre este archivo marcado informativo (`"tipo": "escaneado"` en `bench/real_manifest.json`); con `TESSDATA_PREFIX=/ruta/a/tessdata` corre en español; `--sin-ocr` lo saltea. El resultado de OCR no se compara como prueba, porque depende de la versión de tesseract y del idioma instalado.

## Perfiles por banco (NO VALIDADOS)

Cuatro bancos tienen un perfil de layout escrito **sin un PDF emitido por el banco**. Sale de la descripción de formato que publica el repo MIT [javiergradiche/extractos-ar-claude-plugin](https://github.com/javiergradiche/extractos-ar-claude-plugin): un JSON por banco con el orden de las columnas, el patrón de saldo inicial y de cierre, dónde termina la tabla y qué filas se saltean. Es una **hipótesis de layout**, no una prueba de soporte.

| Banco | Perfil (`extractos/profiles.py`) | Qué aporta | Estado |
|---|---|---|---|
| Banco Galicia | `galicia` | corta en "Consolidado de retención de impuestos"; ojo: declara Crédito antes que Débito | NO validado |
| Banco Santander Argentina | `santander` | saldo inicial, cierre en "Total", corta en movimientos en dólares / detalle impositivo / legales | NO validado |
| Banco Macro | `macro` | "SALDO FINAL AL DIA" como checkpoint y no como fin del bloque, saldo último extracto, corta en las otras cuentas | NO validado |
| Banco de la Nación Argentina | `nacion` | salta las filas TRANSPORTE de corte de página; saldo anterior / saldo final | NO validado |

Cada perfil se prueba con un PDF **sintético** dibujado desde ese mismo layout declarado (`tests/fixtures.py`, `profile_statement`): el test comprueba que el parser mapea las columnas declaradas, no inventa filas y cierra contra un saldo. Eso prueba el mapeo, no el banco. En los tests de Galicia, Santander y Macro el mismo PDF sintético **no** cierra si se apaga el perfil, así que ahí el perfil es lo que hace la diferencia.

**Contraste con otras implementaciones públicas (2026-12-18).** Dos lectores independientes de extractos argentinos describen los mismos dos layouts, así que los perfiles se contrastaron con ellos: siguen siendo hipótesis (no hay PDF del banco), pero ya no dependen de una sola descripción.

| Perfil | Fuente independiente | Qué confirma |
|---|---|---|
| Macro | [code-swat/converter](https://github.com/code-swat/converter) (`lib/parsers/macro.py`) | las seis columnas (FECHA, DESCRIPCION, REFERENCIA, DEBITOS, CREDITOS, SALDO), `SALDO ULTIMO EXTRACTO AL dd/mm/aaaa` como inicial y `SALDO FINAL AL DIA dd/mm/aaaa` como marcador |
| Santander (AR) | [agussala2003/ContableAI](https://github.com/agussala2003/ContableAI) (`SantanderStatementParser.cs`) y [Leonard0Enrique/Estudio_contable_origgi](https://github.com/Leonard0Enrique/Estudio_contable_origgi) (`Parses/banco_santander.py`) | encabezado `Fecha / Comprobante / Movimiento / Débito / Crédito / Saldo en cuenta`, `Saldo Inicial` en una fila con fecha, `Saldo total` como cierre de la sumatoria, `Detalle impositivo` como corte, el comprobante como entero suelto en su columna y el menos de un saldo en descubierto pegado al símbolo de moneda |

De ahí salieron dos cambios al perfil de Santander (AR): el cierre ahora también reconoce `SALDO TOTAL`, y `Total en pesos` / `Total en dólares` cortan la tabla porque abren cuadros de resumen. El resto quedó igual, y el perfil sigue marcado NO validado: una descripción de layout, aunque la hagan dos equipos distintos, no prueba que el banco imprima así.

Se activan solos cuando el PDF menciona el banco (`--no-profile` los apaga, `--profile <banco>` fuerza uno). El CSV marca cada fila con `perfil_no_validado` y el XLSX lo anota en la hoja Resumen, para que nadie confunda "leí este archivo" con "este banco está soportado".

Un perfil pasa a la tabla de bancos verificados solo cuando aparece un PDF emitido por ese banco y cierra contra su saldo impreso. Los datos de layout se tomaron de ese repo (licencia MIT, archivo `formats/<banco>.json`); el código de este repo es propio.

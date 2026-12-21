"""Perfiles de layout por banco. NO VALIDADOS.

Cada perfil es una HIPÓTESIS de cómo imprime sus movimientos un banco. No se probó contra
un PDF emitido por ese banco: se escribió a partir de la descripción de formato que publica
el repo MIT `javiergradiche/extractos-ar-claude-plugin`, que declara un JSON por banco.

De dónde sale cada campo (nombres de clave del JSON original):
  columns       <- mapping.columns            (orden de columnas y qué es cada una)
  opening       <- mapping.opening_balance_pattern
  closing       <- mapping.closing_balance_pattern
  stop          <- mapping.stop_section_texts
  skip_rows     <- mapping.skip_row_texts
  negative      <- mapping.negative_pattern
  per_row       <- validation_type ("per_row": el saldo se imprime fila por fila)

Lo que un perfil NO prueba: que el banco esté soportado. Solo dice cómo creemos que ordena
las columnas y dónde termina la tabla. La prueba de cada fila sigue siendo el saldo impreso:
si el extracto cierra, las filas son las del PDF; si no cierra, queda marcado y no se da por
verificado. Un perfil no validado nunca se presenta como "banco soportado".

Cuando aparezca un PDF real de uno de estos bancos, se corre, se compara con este perfil y
recién ahí el banco pasa a la tabla de verificados del README.

Contraste con otras implementaciones públicas (2026-12-18). Dos lectores independientes de extractos
argentinos describen los mismos layouts, y sirven para corregir el perfil sin dejar de ser hipótesis:
  Macro:    github.com/code-swat/converter (lib/parsers/macro.py) - mismas seis columnas
            (FECHA, DESCRIPCION, REFERENCIA, DEBITOS, CREDITOS, SALDO), 'SALDO ULTIMO EXTRACTO AL dd/mm/aaaa'
            como saldo inicial y 'SALDO FINAL AL DIA dd/mm/aaaa' como marcador.
  Santander: github.com/agussala2003/ContableAI (SantanderStatementParser.cs) y
            github.com/Leonard0Enrique/Estudio_contable_origgi (Parses/banco_santander.py) - encabezado
            'Fecha | Comprobante | Movimiento | Débito | Crédito | Saldo en cuenta', 'Saldo Inicial' en una fila
            con fecha, 'Saldo total' como cierre de la sumatoria y 'Detalle impositivo' como corte; el numero de
            comprobante es un entero suelto en su columna y el menos de un saldo en descubierto viene pegado al
            simbolo de moneda, no al numero. De ahi salieron el cierre 'SALDO TOTAL' y los cortes
            'Total en pesos/dolares'.
Ninguno de los dos es evidencia de compatibilidad: son descripciones de layout, igual que este archivo.
"""

SOURCE = "https://github.com/javiergradiche/extractos-ar-claude-plugin/blob/HEAD/formats/{slug}.json"
LICENSE = "MIT (repo javiergradiche/extractos-ar-claude-plugin, archivo formats/{slug}.json)"

PROFILES = {
    "galicia": {
        "slug": "galicia",
        "bank": "Banco Galicia",
        "detect": "Galicia",
        "columns": [("date", "Fecha"), ("desc", "Descripción"), ("skip", "Origen"),
                    ("credit", "Crédito"), ("debit", "Débito"), ("balance", "Saldo")],
        "opening": None,
        "closing": None,
        "closing_marker": False,
        "stop": ["Consolidado de retención de impuestos"],
        "skip_rows": [],
        "negative": "minus_suffix",
        "notes": "El JSON original no declara patrón de saldo inicial ni de cierre para este banco; "
                 "se usan los genéricos del parser ('saldo anterior'/'saldo final'). Ojo: declara "
                 "Crédito antes que Débito, al revés que el resto de los perfiles.",
        "validated": False,
    },
    "santander": {
        "slug": "santander",
        "bank": "Banco Santander Argentina",
        "detect": "Santander (AR)",
        "columns": [("date", "Fecha"), ("ref", "Comprobante"), ("desc", "Movimiento"),
                    ("debit", "Débito"), ("credit", "Crédito"), ("balance", "Saldo en cuenta")],
        "opening": r"SALDO\s+INICIAL",
        "closing": r"Total|SALDO\s+TOTAL",
        "closing_marker": False,
        "stop": ["Movimientos en dólares", "Detalle impositivo", "Legales",
                 "Unidad de Información Financiera", "Total en pesos", "Total en dólares"],
        "skip_rows": ["No tenés movimientos en pesos este período.",
                      "No tenés movimientos en dólares este período."],
        "negative": "minus_prefix",
        "notes": "El cierre declarado es 'Total' al principio de la línea (cierra el bloque de cada cuenta) y "
                 "'SALDO TOTAL' al final, que es la suma de los bloques. Si un extracto imprime 'Total' antes del "
                 "final, el saldo no cuadra y el extracto queda marcado, no verificado. 'Total en pesos/dólares' "
                 "abren cuadros de resumen, no movimientos.",
        "validated": False,
    },
    "macro": {
        "slug": "macro",
        "bank": "Banco Macro",
        "detect": "Macro",
        "columns": [("date", "FECHA"), ("desc", "DESCRIPCION"), ("ref", "REFERENCIA"),
                    ("debit", "DEBITOS"), ("credit", "CREDITOS"), ("balance", "SALDO")],
        "opening": r"SALDO\s+ULTIMO\s+EXTRACTO\s+AL\s+\d{2}/\d{2}/\d{4}",
        "closing": r"SALDO\s+FINAL\s+AL\s+DIA\s+\d{2}/\d{2}/\d{4}",
        "closing_marker": True,
        "stop": ["CUENTA CORRIENTE ESPECIAL EN DOLARES NRO.:",
                 "CUENTA CORRIENTE ESPECIAL EN PESOS NRO.:",
                 "CUENTA CORRIENTE BANCARIA NRO.:",
                 "aplican las sig. Comis para cart Comercial."],
        "skip_rows": [],
        "negative": "minus_prefix",
        "notes": "El cierre 'SALDO FINAL AL DIA dd/mm/aaaa' se repite por día: NO cierra el bloque, "
                 "se toma como checkpoint (se salta la fila y se usa su saldo como control). Tratarlo "
                 "como cierre cortaría el mes en el primer día. El JSON declara una tabla "
                 "'DETALLE DE MOVIMIENTO' por cuenta (pesos, dólares, cuenta corriente bancaria) con el "
                 "mismo layout.",
        "validated": False,
    },
    "actinver": {
        "slug": "actinver",
        "bank": "Banco Actinver",
        "detect": "Banco Actinver",
        "columns": [("date", "Día"), ("skip", "Operación"), ("desc", "Descripción"),
                    ("debit", "Cargo"), ("credit", "Abono"), ("balance", "Saldo")],
        "opening": None,
        "closing": None,
        "closing_marker": False,
        "stop": ["INSTRUMENTOS DE DEUDA", "NO EXISTEN CARGOS", "COMISIONES COBRADAS",
                 "DEPÓSITOS EN EFECTIVO"],
        "skip_rows": ["DETALLE DE MOVIMIENTOS"],
        "negative": "minus_prefix",
        "notes": "Probado contra el estado de cuenta real de la cuenta de inversión de Puerto Vallarta (09/2024): "
                 "7 movimientos, cadena 5,71 -> 10,48 contra los saldos impresos. Lo que el perfil declara es donde "
                 "termina el detalle: después de la cuenta eje el banco imprime un anexo de operaciones de "
                 "instrumentos ('Oper/Liq Folio Descripción Plusvalía Títulos Precio IVA Comisiones Cargo Abono') "
                 "con las mismas operaciones de la cuenta, y una tabla de comisiones y depósitos que tampoco son "
                 "movimientos. El extracto NO queda verificado igual: el 'saldo final' del resumen es la cartera "
                 "(fondos 98.036.753,35 + cuenta eje 10,48 = 98.036.763,83), no el cierre de la cuenta eje.",
        "validated": True,
    },
    "nacion": {
        "slug": "nacion",
        "bank": "Banco de la Nación Argentina",
        "detect": "Nación",
        "columns": [("date", "FECHA"), ("desc", "MOVIMIENTOS"), ("skip", "COMPROB."),
                    ("debit", "DEBITOS"), ("credit", "CREDITOS"), ("balance", "SALDO")],
        "opening": r"SALDO\s+ANTERIOR",
        "closing": r"SALDO\s+FINAL",
        "closing_marker": False,
        "stop": ["USTED PUEDE SOLICITAR LA \"CAJA DE AHORROS\" EN PESOS CON LAS PRESTACIONES "
                 "PREVISTAS EN EL PUNTO 1.8 DE"],
        "skip_rows": ["TRANSPORTE"],
        "negative": "minus_prefix",
        "notes": "Las filas 'TRANSPORTE' de corte de página no son movimientos: se saltan.",
        "validated": False,
    },
}


def get(slug):
    """Perfil por slug, o None."""
    return PROFILES.get((slug or "").strip().lower())


def for_bank(bank_name):
    """Perfil que corresponde al nombre de banco que detecta banks.detect_bank()."""
    for p in PROFILES.values():
        if p["detect"] == bank_name:
            return p
    return None


def header(p):
    return [name for _, name in p["columns"]]


def source(p):
    return SOURCE.format(slug=p["slug"])

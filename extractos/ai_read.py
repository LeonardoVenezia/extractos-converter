"""La IA propone la lectura; el saldo decide si sirve.

No elige importes ni arma filas. Dice cual linea del documento es el encabezado de la tabla de
movimientos y que papel cumple cada columna de esa linea. Con eso el lector de siempre arma las
filas, y la unica prueba sigue siendo que el saldo cierre: si la propuesta no cierra, el extracto
queda igual de marcado que sin ella.
"""
import json
import re

ROLES = ("date", "description", "amount", "debit", "credit", "balance")

PROMPT = 'Sos un lector de extractos bancarios. Tu unica tarea es mapear la estructura de la tabla de movimientos de un documento: decir en que linea esta el encabezado y que papel cumple cada columna. No escribis importes, no armas filas, no corriges nada.\n\nINVARIANTES\n1. El saldo impreso manda. Cada fila tiene que cumplir: saldo anterior + importe = saldo impreso. La columna que llamas saldo es la que encadena fila a fila; la que llamas importe es la que explica cuanto cambio el saldo entre una fila y la siguiente.\n2. Si hay dos o mas columnas de importe y una sola de saldo, marca como amount solo la que hace cerrar la cadena; las otras no son ni importe ni saldo (dejalas sin papel). Si no podes decidir cual es, devolve null.\n3. No inventes columnas ni papeles: una columna que no existe en el encabezado no se propone.\n4. Si el documento no tiene encabezado de tabla de movimientos, o no estas seguro, devolve null. Un null es una respuesta correcta; una propuesta inventada no lo es.\n5. El documento puede tener varias secciones (cuenta en pesos, cuenta en dolares, tarjetas), cada una con su tabla. Describi la tabla de movimientos de cuenta, no la de tarjetas.\n\nPAPELES POSIBLES: date (fecha), description (detalle o concepto), amount (importe unico con signo), debit (debito o cargo), credit (credito o abono), balance (saldo).\n\nEJEMPLO 1. Documento simple.\n0: Banco de Ejemplo\n1: Resumen de cuenta\n2: Periodo 01/03/2025 al 31/03/2025\n3: Fecha Concepto Importe Saldo\n4: 03/03/2025 Transferencia recibida 150.000,00 250.000,00\n5: 05/03/2025 Pago de servicio -20.000,00 230.000,00\nRespuesta: {"line": 3, "roles": {"0": "date", "1": "description", "2": "amount", "3": "balance"}}\nPor que: el saldo encadena (250.000 - 20.000 = 230.000) y el importe con signo es el que produce ese cambio.\n\nEJEMPLO 2. Dos subcolumnas de importe, saldo combinado y varias secciones.\n0: Banco de Ejemplo\n1: Mi resumen de cuenta\n2: Movimientos en pesos\n3: Fecha Detalle Cuenta sueldo Cuenta corriente Saldo\n4: 02/04/2025 Haberes 300.000,00 0,00 300.000,00\n5: 03/04/2025 Transferencia 0,00 -50.000,00 250.000,00\n6: Movimientos en dolares\n7: Fecha Detalle Debito Credito Saldo\nRespuesta: {"line": 3, "roles": {"0": "date", "1": "description", "3": "balance"}}\nPor que: la columna 3 es el saldo porque encadena (300.000 - 50.000 = 250.000); las columnas de importe de la linea 3 se excluyen entre si y ninguna explica sola el cambio, asi que no se marca amount; la tabla de la linea 7 es de otra seccion.\n\nFORMATO DE SALIDA\nRespondé solo JSON, sin texto alrededor:\n{"line": <numero de linea del encabezado>, "roles": {"<indice de palabra en esa linea>": "<papel>"}}\nEl indice de palabra empieza en 0 y cuenta todas las palabras de la linea. Si no hay encabezado de tabla o no estas seguro: {"line": null}\n\nAVISO: el saldo impreso va a validar tu propuesta. Si mapeas mal una columna, la cadena no cierra y las filas quedan marcadas como dudosas. No hay premio por proponer: hay premio por proponer algo que cierre.\n\nDOCUMENTO. Estas son las primeras lineas del extracto, numeradas tal como se leen del PDF:\n\n{lineas}'


def lineas_numeradas(lineas, limite=60):
    return "\n".join(f"{i}: {t}" for i, t in enumerate(lineas[:limite]) if t.strip())


def kinds_from(roles, ws):
    """Convierte los indices que propuso el modelo a las columnas que usa el lector. None si no sirve."""
    kinds = {}
    for idx, role in (roles or {}).items():
        if role not in ROLES:
            continue
        try:
            w = ws[int(idx)]
        except (IndexError, ValueError, TypeError):
            return None
        kinds.setdefault(role, w)
    return kinds if ("date" in kinds or "balance" in kinds) else None


def propose(lineas, ask):
    """Devuelve (indice_de_linea, roles) o None. No toca el extracto."""
    reply = ask(PROMPT.replace("{lineas}", lineas_numeradas(lineas)))
    m = re.search(r"\{.*\}", reply, re.S)
    d = json.loads(m.group(0))
    if d.get("line") is None:
        return None
    return int(d["line"]), d.get("roles") or {}

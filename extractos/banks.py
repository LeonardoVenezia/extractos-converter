"""Bank detection by keywords on the first page.

IMPORTANT: these are detection hints only. The parser itself is layout-driven
(column headers + running-balance proof), so an unknown bank still works. Per-bank
profiles must be refined against real statements before being called supported.
"""
import re
import unicodedata

# name -> (country, keywords)
BANKS = {
    # 'galicia' a secas no: una sucursal de Scotiabank en Jalisco se llama 'NUEVA GALICIA' y su direccion
    # aparece en el encabezado, asi que un extracto mexicano salia como Banco Galicia (AR)
    "Galicia": ("AR", ["banco de galicia", "banco galicia", "galicia y buenos aires"]),
    "Santander (AR)": ("AR", ["santander argentina", "banco santander rio", "santander rio"]),
    "BBVA (AR)": ("AR", ["bbva argentina", "banco frances"]),
    "Macro": ("AR", ["banco macro"]),
    "Nación": ("AR", ["banco de la nacion argentina", r"banco nacion(?!al)"]),
    "Provincia": ("AR", ["banco provincia", "bapro"]),
    "Credicoop": ("AR", ["banco credicoop", "credicoop"]),
    "Mercado Pago": ("AR", ["mercado pago"]),
    "BBVA (ES)": ("ES", ["bbva espana", "bbva.es"]),
    "Santander (ES)": ("ES", ["banco santander, s.a", "santander.es"]),
    "CaixaBank": ("ES", ["caixabank"]),
    "Sabadell": ("ES", ["banco sabadell", "sabadell"]),
    "Unicaja": ("ES", ["unicaja"]),
    "Cajamar": ("ES", ["cajamar"]),
    "Ibercaja": ("ES", ["ibercaja"]),
    "BBVA (MX)": ("MX", ["bbva mexico", "bbva bancomer", "bancomer"]),
    "Banorte": ("MX", ["banorte"]),
    # 'Banco Santander Mxico' es lo que queda cuando el PDF imprime la e con un glifo de fuente sin mapear
    "Santander (MX)": ("MX", ["santander mexico", "banco santander (mexico)", "banco santander m"]),
    "Banamex": ("MX", ["banamex", "citibanamex", "banco nacional de mexico"]),
    "Banregio": ("MX", ["banregio"]),
    "Banco del Bajío": ("MX", ["banco del bajio", "banbajio"]),
    "Banco Azteca": ("MX", ["banco azteca"]),
    "Banca Mifel": ("MX", ["banca mifel", "mifel"]),
    "Banco Monex": ("MX", ["banco monex"]),
    "Banco Actinver": ("MX", ["banco actinver", "actinver"]),
    "Bansí": ("MX", ["bansi"]),
    # el nombre solo en su forma legal: 'MULTIVA BANCO' aparece dentro de movimientos de otros bancos
    # ('SEL TRANSF. INTERBANCARIA SPEI ... MULTIVA BANCO'), y ahi el banco no es el que emite el extracto
    "Banco Multiva": ("MX", ["banco multiva"]),
    "Banco Autofin": ("MX", ["banco autofin"]),
    # el nombre legal, no 'kapital' suelto: la cuenta de Autofin que paso a este banco sigue diciendo
    # 'BANCO AUTOFIN' dentro de sus movimientos
    "KPTL México Bank (Kapital)": ("MX", ["kptl mexico bank", "kapital mexico grupo financiero"]),
    "HSBC (MX)": ("MX", ["hsbc mexico"]),
    "Scotiabank (MX)": ("MX", ["scotiabank inverlat"]),
    "Banco de Chile": ("CL", ["banco de chile"]),
    "Banco Estado": ("CL", ["bancoestado", "banco estado"]),
    "BCI": ("CL", ["banco de credito e inversiones", "bci"]),
    "Bancolombia": ("CO", ["bancolombia"]),
    # 'banco popular' a secas tambien fue un banco espanol (absorbido por Santander): la direccion del sitio es
    # lo que distingue al colombiano, y es lo que imprime en su encabezado
    "Banco Popular (CO)": ("CO", ["bancopopular.com.co"]),
    "Davivienda": ("CO", ["davivienda"]),
    # Itau Brasil: el extracto no imprime el nombre en el encabezado, lo imprime una sola vez en el bloque de la
    # leyenda al pie ("Legenda: ... Itau"). Se acepta la marca sola porque es la marca del banco y no una palabra
    # que aparezca en otra parte del documento: si el nombre cae dentro de un movimiento, la deteccion lo descarta
    # igual que con los demas bancos. No se agrega "itau unibanco" suelto porque ese nombre no aparece en el PDF.
    "Itaú (BR)": ("BR", ["itau"]),
}

DECIMAL_HINT = {"AR": ",", "ES": ",", "CL": ",", "CO": ",", "MX": "."}

# Codigos de entidad del IBAN espanol. Muchos ayuntamientos publican el extracto con el titular y la cuenta y
# nada mas: el nombre del banco no esta impreso en ninguna pagina, pero el IBAN lo dice (2100 es CaixaBank).
IBAN_ES = {
    "2100": "CaixaBank", "0182": "BBVA (ES)", "0049": "Santander (ES)", "0081": "Sabadell",
    "0128": "Bankinter", "2080": "Abanca", "2103": "Unicaja", "3058": "Cajamar",
    "2095": "Kutxabank", "2085": "Ibercaja", "1465": "ING", "0019": "Deutsche Bank",
    "0075": "Popular", "2038": "Bankia",
}
# dos formas de imprimirlo: tapado ('ES**2100***********1280') o entero ('ES9121000418450200051332', con los
# dos digitos de control antes del codigo de entidad)
IBAN_ES_RES = (re.compile(r"\bES\*{0,2}\s*(\d{4})\b", re.I), re.compile(r"\bES\d{2}\s*(\d{4})", re.I))


# Numero de cuenta espanol impreso sin IBAN ('Número de cuenta: 20853852 **8879'): los cuatro primeros digitos
# son la entidad, igual que en el IBAN. Se exige que la cuenta venga agrupada o tapada con asteriscos, que es como
# la imprimen los ayuntamientos: una cuenta mexicana de once digitos corridos no tiene esa forma.
CCC_ES_RE = re.compile(r"(?i)n[uú]mero\s+de\s+cuenta\s*:?\s*(\d{4})(?=\s*[\d*])")


def detect_entidad(text: str):
    """(banco, de_donde) leyendo el numero de cuenta del documento, no su nombre.

    'ES**2100***********1280' -> ('CaixaBank', 'iban'); 'Numero de cuenta: 20853852 **8879' -> ('Ibercaja',
    'cuenta'). El segundo valor dice de donde salio, para que el extracto lo pueda decir: un banco inferido del
    codigo de cuenta no puede presentarse como si el documento lo nombrara.
    """
    for rx in IBAN_ES_RES:
        for m in rx.finditer(text):
            if m.group(1) in IBAN_ES:
                return IBAN_ES[m.group(1)], "iban"
    for linea in text.splitlines():
        if "cuenta" not in norm(linea):
            continue
        m = CCC_ES_RE.search(linea)
        if not m or m.group(1) not in IBAN_ES:
            continue
        resto = linea[m.end(1):]
        if "*" in linea or re.match(r"\s*\d{4}\b", resto):
            return IBAN_ES[m.group(1)], "cuenta"
    return None, None


def detect_iban(text: str):
    """'ES**2100***********1280' -> 'CaixaBank'. None si no hay IBAN ni numero de cuenta espanol reconocible."""
    return detect_entidad(text)[0]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def _loose(s: str) -> str:
    """Normalizado y con cualquier caracter no ASCII como comodin: algunos PDFs imprimen la vocal acentuada
    con otro glifo ('MØxico', 'Mœltiple') y pegan las palabras ('BancoSantanderMØxico')."""
    return "".join("." if ord(c) > 127 else c for c in norm(s))


def _kw_pattern(kw: str) -> str:
    """'santander mexico' -> 'santander ?m.xico': el espacio puede faltar y el acento puede ser otro glifo."""
    out = []
    for c in norm(kw):
        if c == " ":
            out.append(" ?")
        elif ord(c) > 127:
            out.append(".")
        else:
            out.append(re.escape(c))
    return "".join(out)


# Un renglon de movimiento habla de la operacion, no del documento: nombra al banco de la contraparte
# ('PAGO RECIBIDO DE BANORTE POR ORDEN DE...'). El nombre del banco que emite el extracto esta en el
# encabezado o en el pie legal ('Banamex Resuelve'), nunca dentro de un movimiento.
MOV_RE = re.compile(r"spei|clabe|rastreo|ordenante|beneficiari|cta\.?\s*orde|pago recibido|recibido de|"
                    r"enviado a|traspaso|transferencia|dep[oó]sito|retiro|comisi[oó]n|\babono\b|\bcargo\b")
FUERTE_RE = re.compile(r"spei|clabe|rastreo|ordenante|beneficiari")


def _es_movimiento(linea: str) -> bool:
    """True si el renglon parece un movimiento y no una linea del documento.

    Se exige contexto de operacion, no solo una palabra suelta: 'TRANSFERENCIA' en el titulo de una seccion
    no convierte al renglon en movimiento, pero '18 SEP PAGO RECIBIDO DE BANORTE' si."""
    n = norm(linea)
    if FUERTE_RE.search(n):
        return True
    if not MOV_RE.search(n):
        return False
    fecha = re.search(r"\d{1,2}[/\-.]\d{1,2}", n) or re.search(
        r"\d{1,2}\s*(?:de\s+)?(?:ene|feb|mar|abr|may|jun|jul|ago|sep|set|oct|nov|dic)", n)
    return bool(fecha or re.search(r"\d[.,]\d{2}\b", n))


def _hits(lineas, loose: bool):
    """Todas las apariciones de un nombre de banco, con el renglon donde estan y si ese renglon es un movimiento."""
    out = []
    for i, linea in enumerate(lineas):
        t = _loose(linea) if loose else norm(linea)
        mov = _es_movimiento(linea)
        for name, (_, kws) in BANKS.items():
            for kw in kws:
                pat = _kw_pattern(kw) if loose else r"\b" + re.escape(kw)
                if loose and kw.isascii() and kw.isalnum():
                    # una clave corta como 'bci' aparece dentro de una cadena base64 del QR y el banco entero
                    # se detecta mal: en modo laxo se exige que sea una palabra
                    pat = r"\b" + pat + r"\b"
                for m in re.finditer(pat, t):
                    out.append((i, m.start(), name, mov, kw))
    return out


def _es_dominio(kw: str) -> bool:
    """La clave es el dominio del banco ('bancopopular.com.co'), no su nombre."""
    return bool(re.search(r"\.(?:com|net|org|es|cl|mx|ar|co|br|pe|uy|gov)(?:\.|$)", kw))


def _zona_encabezado(lineas):
    """Hasta donde llega el encabezado: la primera fila que trae fecha e importe es el comienzo de la tabla."""
    for i, l in enumerate(lineas):
        if re.search(r"\d{1,2}[/\-.]\d{1,2}", l) and re.search(r"\d[.,]\d{2}\b", l):
            return i
    return len(lineas)


def detect_bank_detalle(lineas):
    """(banco, motivo) mirando primero el encabezado y el pie legal, y nunca decidiendo por un movimiento.

    motivo: None si se decidio, 'solo_movimientos' si el unico indicio es un nombre dentro de un movimiento.
    En ese caso el banco queda sin detectar a proposito: elegir el que aparece primero es como se etiquetaba
    un estado de cuenta de Banamex como Banorte, porque el PDF solo dice 'Banamex' en el pie legal y un
    movimiento nombra a Banorte antes.
    """
    if isinstance(lineas, str):
        lineas = lineas.splitlines() or [lineas]
    corte = _zona_encabezado(lineas)
    for loose in (False, True):
        hits = _hits(lineas, loose)
        afuera = [h for h in hits if not h[3]]
        if afuera:
            # El nombre que decide es el del encabezado (antes de la primera fila con fecha e importe): ahi el
            # banco se nombra como emisor. Un nombre mas abajo puede ser el de una tabla anexa o el de la
            # contraparte en un renglon sin palabras de movimiento, asi que solo decide si el encabezado no
            # nombro a nadie. Si en la misma zona aparecen dos bancos distintos no se elige ninguno.
            cabeza = [h for h in afuera if h[0] < corte]
            for zona, en_cabeza in ((cabeza, True), (afuera, False)):
                if not zona:
                    continue
                nombres = {h[2] for h in zona}
                if len(nombres) > 1:
                    return "Desconocido", "nombres_en_contradiccion"
                h = min(zona)
                if _es_dominio(h[4]):
                    return h[2], "dominio"          # lo delata el dominio del banco impreso, no su nombre
                return h[2], (None if en_cabeza else "pie")     # fuera del encabezado: el pie o la leyenda
        if hits:
            # solo aparece dentro de movimientos: no alcanza para decidir el banco. Antes de darlo por perdido,
            # el numero de cuenta del documento dice la entidad (IBAN o cuenta espanola)
            entidad, de_donde = detect_entidad("\n".join(lineas))
            if entidad:
                return entidad, de_donde
            return "Desconocido", "solo_movimientos"
    entidad, de_donde = detect_entidad("\n".join(lineas))
    return (entidad, de_donde) if entidad else ("Desconocido", None)


def _earliest(text: str, loose: bool):
    t = _loose(text) if loose else norm(text)
    best, best_pos = "Desconocido", None
    for name, (_, kws) in BANKS.items():
        for kw in kws:
            pat = _kw_pattern(kw) if loose else r"\b" + re.escape(kw)
            if loose and kw.isascii() and kw.isalnum():
                # una clave corta como 'bci' aparece dentro de una cadena base64 del QR y el banco entero
                # se detecta mal: en modo laxo se exige que sea una palabra
                pat = r"\b" + pat + r"\b"
            m = re.search(pat, t)
            if m and (best_pos is None or m.start() < best_pos):
                best, best_pos = name, m.start()
    return best


def detect_bank(text: str, lineas=None) -> str:
    """El banco del documento. Con `lineas` (los renglones del documento) mira encabezado y pie legal primero y
    descarta los nombres que estan dentro de un movimiento; sin `lineas` se queda con la primera aparicion, que
    es lo unico que se puede hacer con un texto plano.

    Primero estricto (palabra completa); si no da nada, laxo (sin espacios y con glifos rotos como comodin).
    Si el PDF no imprime el nombre del banco, el IBAN espanol lo dice."""
    if lineas is not None:
        return detect_bank_detalle(lineas)[0]
    best = _earliest(text, loose=False)
    if best == "Desconocido":
        best = _earliest(text, loose=True)
    return best if best != "Desconocido" else (detect_iban(text) or "Desconocido")

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import List, Optional


MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")

# Marcas que no le quitan la prueba a la fila: dicen de donde salio el signo, que la descripcion venia de la
# linea de arriba, o que el saldo se probo en un renglon posterior. Cualquier marca que no este aca deja la fila
# fuera del veredicto: una marca nueva no puede pasar como probada por olvido, tiene que sumarse a proposito.
MARCAS_QUE_PRUEBAN = frozenset({
    "desc_linea_previa", "sign_por_dbcr", "sign_por_seccion", "sign_inferred", "signo_convencion_tarjeta",
    "cubierto_por_saldo_posterior", "cubierto_por_total", "cadena_descendente",
    "perfil_validado", "perfil_no_validado",
    # el saldo viene impreso en un bloque aparte y se emparejo por el orden impreso (Unicaja): el importe y el
    # saldo son los dos del documento, y la cadena es la que prueba. Si el emparejamiento estuviera corrido, la
    # cadena no cerraria y la fila quedaria con balance_mismatch, que manda sobre esta marca.
    "saldo_por_bloque",
})

SIN_PRUEBA_FUERTE = ("amount_from_balance", "repaired_by_model", "sin_saldo", "cubierto_por_total_extracto",
                     "importe_elegido_por_saldo")


def cant(n, singular: str, plural: str = None) -> str:
    """'1 movimiento', '3 movimientos'. El plural se arma con la cantidad: no se escribe a mano en cada texto, que
    es como aparecen los '1 movimientos' en una pantalla que el usuario lee antes de bajar el archivo."""
    return f"{n} {singular if n == 1 else (plural or singular + 's')}"


def verbo(n, singular: str, plural: str) -> str:
    """'1 movimiento no cuadra' / '3 movimientos no cuadran': el verbo concuerda con la misma cantidad."""
    return singular if n == 1 else plural


def row_level(flags) -> str:
    """En que quedo una fila: 'verificada', 'signo_del_saldo', 'sin_prueba' u 'otra'.

    Una sola fuente para el veredicto del extracto y para el conteo de filas. El default es 'otra': una marca que
    no figure en MARCAS_QUE_PRUEBAN no cuenta como probada, asi una marca nueva no se cuela en el veredicto."""
    fl = list(flags)
    if any(f.startswith("balance_mismatch") or f in SIN_PRUEBA_FUERTE for f in fl):
        return "otra"
    if "cubierto_por_total_seccion" in fl:
        return "por_total_seccion"      # suma exacta contra el total impreso de su tabla, no contra un saldo propio
    if "probado_por_bloque" in fl:
        return "por_bloque"             # probado contra el saldo impreso al cierre de su bloque, no de su renglon
    if any(f == "sin_prueba" or f.startswith("sin_prueba") for f in fl):
        return "sin_prueba"
    if "signo_del_saldo" in fl:
        return "signo_del_saldo"
    if all(f in MARCAS_QUE_PRUEBAN for f in fl):
        return "verificada"
    return "otra"


@dataclass
class Txn:
    date: date
    description: str
    amount: Decimal                 # credit positive, debit negative
    balance: Optional[Decimal] = None
    page: int = 0
    flags: List[str] = field(default_factory=list)
    section: int = 0
    currency: Optional[str] = None
    group: int = 0                  # heading group (deposits / withdrawals) for sign-by-section statements
    tgroup: int = 0                 # tabla (encabezado aceptado) a la que pertenece la fila, para probar por total
    raw: str = ""                   # visible text of the source line(s), for repair/audit
    section_name: str = ""          # de que seccion del documento viene ('Movimientos en pesos', 'Tarjetas')


@dataclass
class Statement:
    bank: str
    decimal_sep: str
    opening: Optional[Decimal]
    closing: Optional[Decimal]
    txns: List[Txn]
    warnings: List[str] = field(default_factory=list)
    sections: List[dict] = field(default_factory=list)
    profile: Optional[str] = None           # slug del perfil de layout usado, si hubo
    profile_validated: Optional[bool] = None   # False = hipótesis, el banco no está probado con un PDF real
    proof: dict = field(default_factory=dict)  # nivel de prueba del extracto (ver proof_level)
    notes: List[str] = field(default_factory=list)   # como se supo algo que el extracto no dice con todas las
                                                     # letras (el banco por el codigo de cuenta). No es una
                                                     # advertencia: no cambia el veredicto, pero se muestra.
    periodo_impreso: Optional[tuple] = None    # (desde, hasta) que imprime la cabecera, para el extracto sin filas

    @property
    def proof_level(self) -> str:
        """'fila_por_fila' (cada fila contra su saldo impreso), 'por_total_extracto' (el conjunto cuadra contra
        inicial y final impresos, pero hay filas sin saldo propio) o 'sin_prueba'."""
        if self.proof.get("level"):
            return self.proof["level"]
        if self.verified:
            return "fila_por_fila"
        niveles = [row_level(t.flags) for t in self.txns]
        if niveles and all(n in ("verificada", "por_total_seccion") for n in niveles) \
                and "por_total_seccion" in niveles:
            return "por_total_seccion"      # probado por el total de su seccion, nunca fila por fila
        return "sin_prueba"

    @property
    def periodo(self) -> str:
        """Rango que cubren los movimientos, para el título de la página y el nombre del archivo: 'septiembre
        2024' si cae en un mes, 'septiembre - octubre 2024' si cruza meses del mismo año, con los años si cruza
        años. Sale de las fechas leídas de las filas; un extracto sin movimientos no tiene período."""
        if not self.txns:
            # un mes sin movimientos no tiene fechas en las filas: el período esta impreso en la cabecera
            if not self.periodo_impreso:
                return ""
            a, b = self.periodo_impreso
        else:
            ds = sorted(t.date for t in self.txns)
            a, b = ds[0], ds[-1]
        if (a.year, a.month) == (b.year, b.month):
            return f"{MESES[a.month - 1]} {a.year}"
        if a.year == b.year:
            return f"{MESES[a.month - 1]} - {MESES[b.month - 1]} {b.year}"
        return f"{MESES[a.month - 1]} {a.year} - {MESES[b.month - 1]} {b.year}"

    def row_counts(self) -> dict:
        """Cuantas filas de cada nivel: verificadas fila por fila, con el signo tomado del saldo, sin prueba u
        otras (no cuadran, importe o saldo ilegible, marca desconocida)."""
        c = {"verificadas": 0, "por_total_seccion": 0, "signo_del_saldo": 0, "por_bloque": 0, "sin_prueba": 0,
             "otras": 0}
        for t in self.txns:
            nivel = row_level(t.flags)
            c["verificadas" if nivel == "verificada" else nivel.replace("otra", "otras")] += 1
        return c

    @property
    def verified(self) -> bool:
        """True only when every row is proven against a printed balance and nothing was flagged."""
        # El parser nunca deja pasar un importe que no leyo del renglon: si lo dedujo del saldo o lo propuso el
        # modelo de reparacion, la fila queda marcada y el extracto no se da por verificado.
        return bool(self.txns) and not self.warnings and all(
            row_level(t.flags) == "verificada" for t in self.txns)

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import List, Optional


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
    raw: str = ""                   # visible text of the source line(s), for repair/audit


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

    @property
    def proof_level(self) -> str:
        """'fila_por_fila' (cada fila contra su saldo impreso), 'por_total_extracto' (el conjunto cuadra contra
        inicial y final impresos, pero hay filas sin saldo propio) o 'sin_prueba'."""
        if self.proof.get("level"):
            return self.proof["level"]
        return "fila_por_fila" if self.verified else "sin_prueba"

    def row_counts(self) -> dict:
        """Cuantas filas de cada nivel: verificadas fila por fila, con el signo tomado del saldo, sin prueba u
        otras (no cuadran, importe o saldo ilegible)."""
        c = {"verificadas": 0, "signo_del_saldo": 0, "sin_prueba": 0, "otras": 0}
        for t in self.txns:
            fl = t.flags
            if any(f.startswith(("balance_mismatch", "sin_prueba_monto_ilegible", "sin_prueba_saldo_ilegible",
                                 "amount_from_balance", "repaired_by_model"))
                   for f in fl):
                c["otras"] += 1
            elif "sin_prueba" in fl or any(f.startswith("sin_prueba") for f in fl):
                c["sin_prueba"] += 1
            elif "signo_del_saldo" in fl:
                c["signo_del_saldo"] += 1
            else:
                c["verificadas"] += 1
        return c

    @property
    def verified(self) -> bool:
        """True when no row is flagged and every row is proven by its own or a later printed balance."""
        # El parser nunca deja pasar un importe que no leyo del renglon: si lo dedujo del saldo o lo propuso el
        # modelo de reparacion, la fila queda marcada y el extracto no se da por verificado.
        bad = ("balance_mismatch", "sin_prueba", "sin_saldo",   # sin_prueba_monto_ilegible matches too
               "cubierto_por_total_extracto",                    # prueba global, no fila por fila
               "signo_del_saldo",                                # prueba de magnitud, signo del saldo
               "amount_from_balance",                            # el importe se dedujo del saldo, no se leyo
               "repaired_by_model")                              # el importe lo propuso el modelo
        return bool(self.txns) and not self.warnings and not any(
            f.startswith(bad) for t in self.txns for f in t.flags)

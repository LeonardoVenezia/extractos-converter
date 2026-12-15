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

    @property
    def verified(self) -> bool:
        """True when no row is flagged and every row is proven by its own or a later printed balance."""
        bad = ("balance_mismatch", "sin_prueba", "sin_saldo",   # sin_prueba_monto_ilegible matches too
               "cubierto_por_total_extracto")                   # prueba global, no fila por fila
        return bool(self.txns) and not self.warnings and not any(
            f.startswith(bad) for t in self.txns for f in t.flags)

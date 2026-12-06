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
    raw: str = ""                   # visible text of the source line(s), for repair/audit


@dataclass
class Statement:
    bank: str
    decimal_sep: str
    opening: Optional[Decimal]
    closing: Optional[Decimal]
    txns: List[Txn]
    warnings: List[str] = field(default_factory=list)

    @property
    def verified(self) -> bool:
        """True only when every row is proven against a printed balance and nothing was flagged."""
        return (
            bool(self.txns)
            and all(t.balance is not None for t in self.txns)
            and not self.warnings
            and not any(f.startswith("balance_mismatch") for t in self.txns for f in t.flags)
        )

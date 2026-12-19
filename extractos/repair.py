"""Optional last-mile repair for rows that do not reconcile with the printed balance.

The model never gets to decide on its own: its proposed amount is accepted only if
previous_balance + amount == printed balance (exact Decimal check). Otherwise the row
stays flagged. `ask` is any callable(prompt:str)->str, so no vendor or network is baked in
and tests run offline. Only the failing row's text is sent, never the whole statement.
"""
import json
import re
from decimal import Decimal, InvalidOperation

PROMPT = (
    "Fila de un extracto bancario que no cuadra con el saldo.\n"
    "Texto de la fila: {raw}\nSaldo anterior: {prev}\nSaldo impreso: {bal}\n"
    'Respondé solo JSON: {{"amount": "<monto con signo, punto decimal>"}}. '
    "Crédito positivo, débito negativo."
)


def repair(st, ask, max_rows: int = 20):
    """Mutates st: fixes rows the model resolves AND the balance proves. Returns count fixed."""
    fixed = tried = 0
    prev = st.opening
    for t in st.txns:
        bad = any(f.startswith("balance_mismatch") for f in t.flags)
        if bad and prev is not None and t.balance is not None and tried < max_rows:
            tried += 1
            try:
                reply = ask(PROMPT.format(raw=t.raw or t.description, prev=prev, bal=t.balance))
                m = re.search(r"\{.*\}", reply, re.S)
                amt = Decimal(str(json.loads(m.group(0))["amount"]))
            except Exception:        # bad reply, network, cap reached: the row just stays flagged
                amt = None
            if amt is not None and prev + amt == t.balance:
                t.amount = amt
                t.flags = [f for f in t.flags if not f.startswith("balance_mismatch")] + ["repaired_by_model"]
                fixed += 1
        prev = t.balance if t.balance is not None else prev
    if fixed:
        # el monto lo propuso el modelo: el extracto no puede quedar con nivel de prueba aunque el saldo lo confirme
        st.proof["level"] = "sin_prueba"
    left = sum(1 for t in st.txns for f in t.flags if f.startswith("balance_mismatch"))
    st.warnings = [w for w in st.warnings if "no cuadran" not in w]
    if left:
        st.warnings.append(f"{left} movimientos no cuadran con el saldo impreso")
    return fixed

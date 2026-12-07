import argparse
import sys

from .export import to_csv, to_xlsx
from .parser import parse_pdf


def main(argv=None):
    ap = argparse.ArgumentParser(prog="extractos", description="PDF de extracto bancario -> CSV/XLSX (local, sin red)")
    ap.add_argument("pdf")
    ap.add_argument("-o", "--out", help="archivo .csv o .xlsx (por defecto CSV a stdout)")
    ap.add_argument("--password")
    ap.add_argument("--repair", choices=["gemini"], help="reparar filas que no cuadran con Gemini (GEMINI_API_KEY o GEMINI_API_KEY_FILE)")
    a = ap.parse_args(argv)
    st = parse_pdf(a.pdf, a.password)
    if a.repair and not st.verified:
        from .llm import gemini_ask
        from .repair import repair
        n = repair(st, gemini_ask)
        print(f"reparadas por modelo: {n}", file=sys.stderr)
    if a.out and a.out.endswith(".xlsx"):
        to_xlsx(st, a.out)
    elif a.out:
        open(a.out, "w", encoding="utf-8", newline="").write(to_csv(st))
    else:
        sys.stdout.write(to_csv(st))
    print(f"banco={st.bank} movimientos={len(st.txns)} verificado={st.verified} "
          f"inicial={st.opening} final={st.closing}", file=sys.stderr)
    for w in st.warnings:
        print("ADVERTENCIA:", w, file=sys.stderr)
    return 0 if st.verified else 2


if __name__ == "__main__":
    sys.exit(main())

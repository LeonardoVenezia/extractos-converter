import argparse
import sys

from . import profiles
from .export import to_csv, to_csv_split, to_ofx, to_qif, to_xlsx
from .parser import parse_pdf


def main(argv=None):
    ap = argparse.ArgumentParser(prog="extractos", description="PDF de extracto bancario -> CSV/XLSX (local, sin red)")
    ap.add_argument("pdf")
    ap.add_argument("-o", "--out", help="archivo .csv, .xlsx, .ofx o .qif (por defecto CSV a stdout)")
    ap.add_argument("--split", action="store_true", help="CSV con debito y credito en columnas separadas")
    ap.add_argument("--password")
    ap.add_argument("--profile", help="forzar perfil de layout por banco ("
                                     + ", ".join(sorted(profiles.PROFILES))
                                     + "). Por defecto se elige por el banco detectado")
    ap.add_argument("--no-profile", action="store_true", help="no usar perfiles por banco")
    ap.add_argument("--repair", choices=["gemini"], help="reparar filas que no cuadran con Gemini (GEMINI_API_KEY o GEMINI_API_KEY_FILE)")
    a = ap.parse_args(argv)
    try:
        with open(a.pdf, "rb") as fh:
            head = fh.read(5)
    except OSError as e:
        print(f"ERROR: no pude abrir {a.pdf}: {e.strerror}", file=sys.stderr)
        return 1
    if not head.startswith(b"%PDF"):
        print("ERROR: el archivo no es un PDF", file=sys.stderr)
        return 1
    if a.profile and not profiles.get(a.profile):
        print(f"ERROR: no hay perfil para {a.profile!r}. Hay: " + ", ".join(sorted(profiles.PROFILES)), file=sys.stderr)
        return 1
    prof = a.profile or (False if a.no_profile else None)
    try:
        st = parse_pdf(a.pdf, a.password, profile=prof)
    except Exception as e:
        hint = " (¿protegido con clave? usá --password)" if "assword" in type(e).__name__ + str(e) else ""
        print(f"ERROR: no pude leer el PDF: {type(e).__name__}{hint}", file=sys.stderr)
        return 1
    if a.repair and not st.verified:
        from .llm import gemini_ask
        from .repair import repair
        n = repair(st, gemini_ask)
        print(f"reparadas por modelo: {n}", file=sys.stderr)
    if a.out and a.out.endswith(".xlsx"):
        to_xlsx(st, a.out)
    elif a.out and a.out.endswith(".ofx"):
        open(a.out, "w", encoding="ascii", errors="replace", newline="").write(to_ofx(st))
    elif a.out and a.out.endswith(".qif"):
        open(a.out, "w", encoding="utf-8", newline="").write(to_qif(st))
    elif a.out:
        open(a.out, "w", encoding="utf-8", newline="").write((to_csv_split if a.split else to_csv)(st))
    else:
        sys.stdout.write((to_csv_split if a.split else to_csv)(st))
    perfil = ""
    if st.profile:
        perfil = f" perfil={st.profile}({'validado' if st.profile_validated else 'NO validado'})"
    print(f"banco={st.bank} movimientos={len(st.txns)} verificado={st.verified} "
          f"inicial={st.opening} final={st.closing}{perfil}", file=sys.stderr)
    for w in st.warnings:
        print("ADVERTENCIA:", w, file=sys.stderr)
    return 0 if st.verified else 2


if __name__ == "__main__":
    sys.exit(main())

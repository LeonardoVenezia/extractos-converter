"""Que esta probado de cada banco, y con que evidencia. Una sola fuente de verdad.

Tres cosas distintas que se confunden todo el tiempo:

- **prueba del motor**: los tests (`python -m unittest`) usan PDFs sinteticos con datos inventados. Prueban que
  el parser hace lo que dice, no que un banco imprima asi.
- **perfil de layout**: una hipotesis de como ordena las columnas un banco, escrita desde la descripcion de otro
  proyecto (`extractos/profiles.py`) y probada con un PDF sintetico dibujado desde esa misma hipotesis.
- **compatibilidad con el banco**: un PDF emitido por el banco que se leyo y cerro contra el saldo impreso.

Este modulo guarda solo lo tercero, con la URL de cada archivo. El nivel de un banco es el mejor de sus archivos.
"""
from . import profiles

NIVELES = {
    "verificado": "PDF emitido por el banco: cada fila probada contra su saldo impreso",
    "signo_del_saldo": "PDF emitido por el banco: el importe de cada fila se probó contra el saldo impreso, pero "
                       "el banco no imprime el signo y sale de la dirección en que se movió el saldo",
    "cuadra_por_total": "PDF emitido por el banco: cuadra contra inicial y final impresos, con filas sin saldo propio",
    "sin_movimientos": "PDF emitido por el banco sin lista de movimientos (resumen o caratula): el conversor "
                       "devuelve cero filas y lo dice",
    "solo_perfil": "sin archivo del banco: perfil de layout de otro proyecto, probado con un PDF sintetico",
    "sin_evidencia": "sin archivo del banco: solo layouts sinteticos del banco de pruebas",
}
ORDEN = ["verificado", "signo_del_saldo", "cuadra_por_total", "sin_movimientos", "solo_perfil", "sin_evidencia"]

# Banco -> archivos emitidos por el banco que se leyeron y cerraron contra el saldo impreso.
BANCOS = {
    "Banco Credicoop": [
        {"archivo": "cuenta corriente comercial 03/2020", "movimientos": 23, "prueba": "verificado",
         "fuente": "https://archivos.sostenmutuo.com/archivos-resumenes-bancarios/30714678619-Credicoop-1911000305423-20200301-20200331.pdf",
         "fecha": "2026-12-13"},
        {"archivo": "cuenta corriente comercial 02/2025", "movimientos": 16, "prueba": "verificado",
         "fuente": "https://archivos.sostenmutuo.com/archivos-resumenes-bancarios/30714678619-Credicoop-1911000305423-20250201-20250228.pdf",
         "fecha": "2026-12-13"},
    ],
    "BBVA (AR)": [
        {"archivo": "Resumen Pymes y Negocios, cuenta corriente 07/2026", "movimientos": 13, "prueba": "verificado",
         "fuente": "https://archivos.sostenmutuo.com/archivos-resumenes-bancarios/30716684888-BBVA-274298020-20260701-20260717.pdf",
         "fecha": "2026-12-13"},
    ],
    "BBVA (MX)": [
        {"archivo": "CASH MANAGEMENT, cuenta 0115329094, 12/2025", "movimientos": 345, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BBVA/12.DIC/0115329094.pdf",
         "fecha": "2026-12-19"},
        {"archivo": "CASH MANAGEMENT M.N., cuenta 0115906687, 06/2025", "movimientos": 5, "prueba": "cuadra_por_total",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BBVA/06.JUN/0115906687.pdf",
         "fecha": "2026-12-15"},
        {"archivo": "CASH MANAGEMENT MORALES MN, cuenta 0155025028, 02/2018", "movimientos": 18, "prueba": "verificado",
         "fuente": "https://transparencia.info.jalisco.gob.mx/sites/default/files/ESTADO%20DE%20CUENTA%20FEBRERO%202018.pdf",
         "fecha": "2026-12-15"},
    ],
    "Santander (MX)": [
        {"archivo": "cuenta de cheques 65-50625604-5, 11/2025 (escaneado, leído por OCR): el resumen trae dos cuentas y el detalle se controla contra la suya",
         "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/11.NOV/65506256045.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65504141156, 07/2024", "movimientos": 172, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/SANTANDER/07.JUL/65504141156.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65504141156, 08/2024", "movimientos": 47, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/SANTANDER/08.AGO/65504141156.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65504141156, 12/2024", "movimientos": 60, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/SANTANDER/12.DIC/65504141156.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65504141156, 04/2025", "movimientos": 44, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/04.ABR/65504141156.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65504141156, 06/2025", "movimientos": 52, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/06.JUN/65504141156.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65504141156, 08/2025", "movimientos": 38, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/08.AGO/65504141156.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65504141156, 12/2025", "movimientos": 40, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/12.DIC/65504141156.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65506256045, 12/2024", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/SANTANDER/12.DIC/65506256045.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65506256045, 06/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/06.JUN/65506256045.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65506256045, 07/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/07.JUL/65506256045.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65506256045, 08/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/08.AGO/65506256045.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65506256045, 09/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/09.SEP/65506256045.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 65504141156, 07/2025", "movimientos": 187, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/07.JUL/65504141156.pdf",
         "fecha": "2026-12-19"},
        {"archivo": "cuenta de cheques 65504141156, 09/2025", "movimientos": 179, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/09.SEP/65504141156.pdf",
         "fecha": "2026-12-18"},
        {"archivo": "cuenta de cheques 65-50625604-5, 04/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/SANTANDER/04.ABR/65506256045.pdf",
         "fecha": "2026-12-15"},
    ],
    "Banco Monex": [
        {"archivo": "estado de cuenta fiduciario, contrato 2828424, 12/2025", "movimientos": 15, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/12.DIC/2828424.pdf",
         "fecha": "2026-12-19"},
        {"archivo": "mismo contrato, 10/2025", "movimientos": 12, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/10.OCT/2828424.pdf",
         "fecha": "2026-12-19"},
        {"archivo": "mismo contrato, 09/2025", "movimientos": 14, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/09.SEP/2828424.pdf",
         "fecha": "2026-12-19"},
        {"archivo": "mismo contrato, 07/2024", "movimientos": 11, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/MONEX/07.JUL/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 10/2024", "movimientos": 10, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/MONEX/10.OCT/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 11/2024", "movimientos": 7, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/MONEX/11.NOV/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 12/2024", "movimientos": 18, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/MONEX/12.DIC/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 01/2025", "movimientos": 12, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/01.ENE/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 03/2025", "movimientos": 12, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/03.MAR/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 04/2025", "movimientos": 12, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/04.ABR/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 06/2025", "movimientos": 14, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/06.JUN/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 07/2025", "movimientos": 12, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/07.JUL/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 08/2025", "movimientos": 9, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/08.AGO/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 09/2025", "movimientos": 14, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/09.SEP/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 10/2025", "movimientos": 12, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/10.OCT/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, 11/2025", "movimientos": 9, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/11.NOV/2828424.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "casa de bolsa, contrato 2830867, 11/2024", "movimientos": 4, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/MONEX/11.NOV/2830867.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "casa de bolsa, mismo contrato, 10/2024", "movimientos": 6, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/MONEX/10.OCT/2830867.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "casa de bolsa, mismo contrato, 07/2024", "movimientos": 6, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/MONEX/07.JUL/2830867.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "casa de bolsa, mismo contrato, 12/2024", "movimientos": 4, "prueba": "cuadra_por_total",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/MONEX/12.DIC/2830867.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "mismo contrato, casa de bolsa 06/2025: resumen de rendimientos por mes, sin movimientos",
         "movimientos": 0, "prueba": "sin_movimientos",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MONEX/06.JUN/2830867.pdf",
         "fecha": "2026-12-20"},
    ],
    "Banca Mifel": [
        {"archivo": "cuenta a la vista 01600738832, 11/2024: el mes sin movimientos (la tabla sale vacía y el renglón 'Sin cargos' no es un movimiento)",
         "movimientos": 0, "prueba": "sin_movimientos",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/MIFEL/11.NOV/01600738832.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738832, 01/2025", "movimientos": 10, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/01.ENE/01600738832.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738832, 02/2025", "movimientos": 4, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/02.FEB/01600738832.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738832, 03/2025", "movimientos": 9, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/03.MAR/01600738832.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738832, 04/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/04.ABR/01600738832.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738832, 06/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/06.JUN/01600738832.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738832, 07/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/07.JUL/01600738832.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738832, 10/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/10.OCT/01600738832.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738891, 01/2025", "movimientos": 2, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/01.ENE/01600738891.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738891, 02/2025", "movimientos": 33, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/02.FEB/01600738891.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738891, 03/2025", "movimientos": 57, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/03.MAR/01600738891.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738891, 04/2025", "movimientos": 41, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/04.ABR/01600738891.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738891, 06/2025", "movimientos": 76, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/06.JUN/01600738891.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738891, 07/2025", "movimientos": 74, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/07.JUL/01600738891.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738891, 09/2025", "movimientos": 61, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/09.SEP/01600738891.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 01600738891, 10/2025", "movimientos": 108, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/10.OCT/01600738891.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta a la vista 1600738832, 12/2024", "movimientos": 83, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2024/MIFEL/12.DIC/01600738832.pdf",
         "fecha": "2026-12-19"},
        {"archivo": "cuenta a la vista 1600738832, 11/2025", "movimientos": 3, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/11.NOV/01600738832.pdf",
         "fecha": "2026-12-19"},
        {"archivo": "cuenta a la vista 1600738891, 11/2025", "movimientos": 151, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/MIFEL/11.NOV/01600738891.pdf",
         "fecha": "2026-12-19"},
    ],
    "CaixaBank": [
        {"archivo": "Ayuntamiento de Teruel, cuenta ES**2100***********1280, 2o semestre 2025", "movimientos": 79,
         "prueba": "verificado",
         "fuente": "https://www.teruel.es/wp-content/uploads/documentos/Caixabank-Semestre-2-2025.pdf",
         "fecha": "2026-12-19"},
    ],
    "Banco Azteca": [
        {"archivo": "CUENTA EMPRESARIAL AZTECA 01720133526108, 12/2025", "movimientos": 39, "prueba": "verificado",
         "fuente": "https://www.tlajomulco.gob.mx/sites/default/files/transparencia/estados_de_cuenta/01720133526108-31Diciembre2025.pdf",
         "fecha": "2026-12-19"},
        {"archivo": "CUENTA EMPRESARIAL AZTECA 01720133526108, 10/2025", "movimientos": 21, "prueba": "verificado",
         "fuente": "https://www.tlajomulco.gob.mx/sites/default/files/transparencia/estados_de_cuenta/01720133526108%20AL%2031%20DE%20OCTUBRE.pdf",
         "fecha": "2026-12-19"},
    ],
    "Banregio": [
        {"archivo": "ESTADO DE CUENTA UNICO, cuenta 133-02913-001-9, 06/2025", "movimientos": 2, "prueba": "verificado",
         "fuente": "https://www.tlajomulco.gob.mx/sites/default/files/transparencia/estados_de_cuenta/133029130019%20AL%2030%20JUNIO%202025.pdf",
         "fecha": "2026-12-19"},
        {"archivo": "ESTADO DE CUENTA UNICO, cuenta 133-03151-001-5, 02/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://www.tlajomulco.gob.mx/sites/default/files/transparencia/estados_de_cuenta/133-03151-001-5%20AL%2028%20FEBRERO.pdf",
         "fecha": "2026-12-19"},
    ],
    "Banco del Bajío": [
        {"archivo": "CUENTA CONECTA BANBAJIO #0028634390201, 12/2025", "movimientos": 2, "prueba": "verificado",
         "fuente": "https://apitransparencia.tlaquepaque.gob.mx/assets/biblioteca/9fd6952b5ffb0641ac2873cbf94513b9.pdf",
         "fecha": "2026-12-19"},
        {"archivo": "CUENTA CONECTA BANBAJIO #0053966500301, 06/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://www.tlajomulco.gob.mx/sites/default/files/transparencia/estados_de_cuenta/0053966500301%20AL%2030%20DE%20JUNIO%202025.pdf",
         "fecha": "2026-12-19"},
    ],
    "Banamex": [
        {"archivo": "cuenta de cheques 4687744, 02/2025", "movimientos": 4, "prueba": "verificado",
         "fuente": "https://comude.tlajomulco.gob.mx/sites/default/files/transparencia/estadosdecuentas/banamex/2025/Estado_de_cuenta_BANAMEX_febrero_2025.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 4687744, 03/2025", "movimientos": 5, "prueba": "verificado",
         "fuente": "https://comude.tlajomulco.gob.mx/sites/default/files/transparencia/estadosdecuentas/banamex/2025/Estado_de_cuenta_BANAMEX_marzo_2025.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 4687744, 04/2025", "movimientos": 3, "prueba": "verificado",
         "fuente": "https://comude.tlajomulco.gob.mx/sites/default/files/transparencia/estadosdecuentas/banamex/2025/Estado_de_cuenta_BANAMEX_abril_2025.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 4687744, 05/2025", "movimientos": 4, "prueba": "verificado",
         "fuente": "https://comude.tlajomulco.gob.mx/sites/default/files/transparencia/estadosdecuentas/banamex/2025/Estado_de_cuenta_BANAMEX_mayo_2025.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 4687744, 06/2025", "movimientos": 5, "prueba": "verificado",
         "fuente": "https://comude.tlajomulco.gob.mx/sites/default/files/transparencia/estadosdecuentas/banamex/2025/Estado_de_cuenta_BANAMEX_junio_2025.pdf",
         "fecha": "2026-12-20"},
        {"archivo": "cuenta de cheques 4687744, 01/2025", "movimientos": 3, "prueba": "verificado",
         "fuente": "https://comude.tlajomulco.gob.mx/sites/default/files/transparencia/estadosdecuentas/banamex/2025/Estado_de_cuenta_BANAMEX_enero_2025.pdf",
         "fecha": "2026-12-18"},
        {"archivo": "cuenta de cheques 4687744, 11/2025", "movimientos": 5, "prueba": "verificado",
         "fuente": "https://comude.tlajomulco.gob.mx/sites/default/files/transparencia/estadosdecuentas/banamex/2025/Estado_de_cuenta_BANAMEX_noviembre_2025.pdf",
         "fecha": "2026-12-18"},
    ],
    "Scotiabank (MX)": [
        {"archivo": "cuenta de cheques 01004595874, 05/2025", "movimientos": 7, "prueba": "verificado",
         "fuente": "https://www.tlajomulco.gob.mx/sites/default/files/transparencia/estados_de_cuenta/01004595874%20AL%2031%20DE%20MAYO%202025.pdf",
         "fecha": "2026-12-18"},
    ],
    "Banorte": [
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 01/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/01.ENE/215207308_20250131.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 02/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/02.FEB/215207308_20250228.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 03/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/03.MAR/215207308_20250331.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 04/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/04.ABR/215207308_20250430.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 05/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/05.MAY/215207308_20250531.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 06/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/06.JUN/215207308_20250630.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 08/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/08.AGO/215207308_20250831.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 09/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/09.SEP/215207308_20250930.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 10/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/10.OCT/215207308_20251031.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 11/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/11.NOV/215207308_20251130.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 215207308, 12/2025", "movimientos": 1, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/12.DIC/215207308_20251231.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 01/2025", "movimientos": 2, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/01.ENE/633443586_20250131.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 02/2025", "movimientos": 3, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/02.FEB/633443586_20250228.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 03/2025", "movimientos": 3, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/03.MAR/633443586_20250331.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 04/2025", "movimientos": 5, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/04.ABR/633443586_20250430.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 06/2025", "movimientos": 12, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/06.JUN/633443586_20250630.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 07/2025", "movimientos": 5, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/07.JUL/633443586_20250731.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 08/2025", "movimientos": 6, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/08.AGO/633443586_20250831.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 09/2025", "movimientos": 3, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/09.SEP/633443586_20250930.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 10/2025", "movimientos": 3, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/10.OCT/633443586_20251031.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 11/2025", "movimientos": 12, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/11.NOV/633443586_20251130.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses, cuenta 633443586, 12/2025", "movimientos": 9, "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/12.DIC/633443586_20251231.PDF",
         "fecha": "2026-12-20"},
        {"archivo": "Enlace Global PM C/Intereses (ZOFEMAT), cuenta 0633443586, 05/2025", "movimientos": 3,
         "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/05.MAY/633443586_20250531.PDF",
         "fecha": "2026-12-18"},
        {"archivo": "Enlace Global PM C/Intereses (SUBSEMUN), cuenta 0215207308, 07/2025", "movimientos": 1,
         "prueba": "verificado",
         "fuente": "https://transparencia.puertovallarta.gob.mx/transparenciaY/art8/V/estados-cuenta/2025/BANORTE/07.JUL/215207308_20250731.PDF",
         "fecha": "2026-12-18"},
    ],
}

# Bancos sin archivo propio: lo unico que hay es un perfil de layout (hipotesis) del repo
# javiergradiche/extractos-ar-claude-plugin. El slug es la clave en extractos/profiles.py.
PERFILES_SIN_ARCHIVO = {
    "Banco Galicia": "galicia",
    "Banco Santander Argentina": "santander",
    "Banco Macro": "macro",
    "Banco de la Nación Argentina": "nacion",
}


def nivel_banco(banco):
    """Nivel de prueba de un banco: el mejor de sus archivos reales, o 'solo_perfil' / 'sin_evidencia'."""
    evidencias = BANCOS.get(banco) or []
    for nivel in ORDEN:
        if any(e["prueba"] == nivel for e in evidencias):
            return nivel
    if banco in PERFILES_SIN_ARCHIVO:
        return "solo_perfil"
    return "sin_evidencia"


def filas():
    """(nivel, banco, detalle) para imprimir o serializar."""
    out = []
    for banco in sorted(set(BANCOS) | set(PERFILES_SIN_ARCHIVO), key=lambda b: (ORDEN.index(nivel_banco(b)), b)):
        nivel = nivel_banco(banco)
        evidencias = BANCOS.get(banco) or []
        if evidencias:
            detalle = "; ".join(f"{e['archivo']}: {e['movimientos']} movimientos, {e['prueba']} ({e['fecha']})"
                                for e in evidencias)
        else:
            detalle = f"perfil '{PERFILES_SIN_ARCHIVO[banco]}' sin PDF del banco"
        out.append({"nivel": nivel, "banco": banco, "detalle": detalle,
                    "archivos": evidencias, "perfil": PERFILES_SIN_ARCHIVO.get(banco)})
    return out


def texto():
    ancho = max(len(f["banco"]) for f in filas()) + 2
    lineas = [f"{'nivel':18s}{'banco':{ancho}s}evidencia",
              f"{'-' * 18}{'-' * ancho}{'-' * 40}"]
    for f in filas():
        lineas.append(f"{f['nivel']:18s}{f['banco']:{ancho}s}{f['detalle']}")
    lineas += ["", "Niveles:", *[f"  {k:18s}{v}" for k, v in NIVELES.items()]]
    return "\n".join(lineas)


def perfiles_declarados():
    """Slugs de perfil que este modulo declara como hipotesis sin archivo real."""
    return set(PERFILES_SIN_ARCHIVO.values())


def perfiles_del_parser():
    return set(profiles.PROFILES)

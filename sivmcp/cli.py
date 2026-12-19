# -*- coding: utf-8 -*-
"""SIVMCP en modo consola (sin interfaz), útil para tareas programadas.

Ejemplos:
    python -m sivmcp --maestro Assay_KPDI_Integral.xlsm --csv C:/certificados --salida C:/Salidas
    python -m sivmcp --maestro Assay.xlsm --zip ASSAY_CERTIFICADOS.zip --salida C:/Salidas
    python -m sivmcp --maestro Assay.xlsm --compilado csv_acumulados_20261219.zip --salida C:/Salidas
"""
import argparse
import glob
import os
import sys

from . import __version__
from .rutas import carpeta_temporal


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sivmcp", description="SIVMCP · validación QA/QC MA405/MA402 (modo consola)")
    ap.add_argument("--maestro", required=True, help="Assay_KPDI_Integral (.xlsx/.xlsm/.xls)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--csv", nargs="+", help="CSV sueltos o una carpeta con CSV (opción A)")
    g.add_argument("--zip", nargs="+", help="ZIP original de certificados → csv_acumulados (opción B)")
    g.add_argument("--compilado", help="Carpeta csv_acumulados o ZIP csv_acumulados_*.zip (opción C)")
    ap.add_argument("--salida", required=True, help="Carpeta de salida")
    ap.add_argument("--autor", default="Jefatura de Geología de Recursos")
    ap.add_argument("--version", action="version", version=f"SIVMCP {__version__}")
    a = ap.parse_args(argv)

    from .motor import ejecutar_validacion, extraer_csv_de_zip, empaquetar_csv_acumulados, cargar_compilado
    if a.csv:
        rutas = []
        for x in a.csv:
            rutas += sorted(glob.glob(os.path.join(x, "*.csv")) + glob.glob(os.path.join(x, "*.CSV"))) if os.path.isdir(x) else [x]
    elif a.zip:
        res = extraer_csv_de_zip(a.zip, a.salida)
        empaquetar_csv_acumulados(res["carpeta"], a.salida, res["reporte"])
        rutas = res["csv"]
    else:
        rutas = cargar_compilado(a.compilado, str(carpeta_temporal()))["csv"]
    salidas, _, k = ejecutar_validacion(a.maestro, rutas, a.salida, autor=a.autor)
    for p in salidas.values():
        print("  •", p)
    return 1 if (k["criticos"] or k["discrepancias"]) else 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
import os
import zipfile

import pandas as pd

from sivmcp.motor import (ejecutar_validacion, extraer_csv_de_zip, empaquetar_csv_acumulados, cargar_compilado,
                          extraer_pelim, leer_csv_lab)
from conftest import COLS, fila


def test_extraer_pelim():
    assert extraer_pelim("PELIM2601086.csv")[1] == "PELIM2601086"
    assert extraer_pelim("PELIM2601514.a_CSV_Chinalco.csv")[1] == "PELIM2601514.a"
    assert extraer_pelim("PELIM2601049\u00a0.CSV")[1] == "PELIM2601049"
    assert extraer_pelim("CMACSV.csv")[1] is None


def test_lectura_csv(datos):
    c = leer_csv_lab(datos["csv"])
    muestras = [r for r in c["registros"] if r["tipo_fila"] == "MUESTRA"]
    assert len(muestras) == 4
    assert muestras[1]["valores"]["MA405_Cu"]["tipo"] == "SL"
    assert muestras[1]["valores"]["MA402_Cu"]["valor"] == 1.45


def test_validacion_conforme(datos, tmp_path):
    salidas, dfs, k = ejecutar_validacion(datos["maestro"], [datos["csv"]], str(tmp_path / "out"), log=lambda *a: None)
    assert k["muestras"] == 4 and k["pct_pelim"] == 100
    assert k["discrepancias"] == 0
    assert k["sobrelimites"] == 2 and k["sl_ok"] == 2
    assert k["cov"]["pendientes_lab"] == 1
    assert os.path.exists(salidas["excel"]) and os.path.exists(salidas["html"])


def test_detecta_errores(datos, tmp_path):
    filas = list(datos["filas"])
    filas[1] = fila(90000002, 1.0, 12.0, 0.002, 0.020, 0.060)      # MA402 no aplicado
    filas[0] = fila(90000001, 0.512, 9.9, 0.004, 0.010, 0.050)      # discrepancia Ag
    filas.append(fila(90000004, 0.3, 2.0, 0.001, 0.005, 2.34))       # duplicado col. K
    m = tmp_path / "maestro_err.xlsx"
    with pd.ExcelWriter(m) as w:
        pd.DataFrame(filas, columns=COLS).to_excel(w, sheet_name="BATCH LAB", index=False)
    _, dfs, k = ejecutar_validacion(str(m), [datos["csv"]], str(tmp_path / "out"), log=lambda *a: None)
    tipos = set(dfs["hallazgos"]["Tipo"])
    assert "Sobrelímite MA402 no aplicado" in tipos
    assert "Discrepancia de ley" in tipos
    assert k["duplicados"] >= 1


def test_zip_compilado(datos, tmp_path):
    z = tmp_path / "lab.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(datos["csv"], "GQ-01/PELIM9900001.csv")
        zf.write(datos["csv"], "GQ-02/PELIM9900001 .CSV")          # duplicado de nombre idéntico
    res = extraer_csv_de_zip(str(z), str(tmp_path / "salida"), log=lambda *a: None)
    assert res["extraidos"] == 1 and res["nombres_duplicados"] == 1 and res["dup_identicos"] == 1
    paquete = empaquetar_csv_acumulados(res["carpeta"], str(tmp_path / "salida"), res["reporte"], log=lambda *a: None)
    comp = cargar_compilado(paquete, str(tmp_path / "trabajo"), log=lambda *a: None)
    assert len(comp["csv"]) == 1 and comp["duplicados"] == 1


def test_duplicado_por_codigo_de_muestra(datos, tmp_path):
    """El duplicado se define por el código de muestra (col. A), no por el nombre del archivo."""
    from conftest import CSV
    # mismo PELIM en otro formato (nombre distinto) con resultados idénticos
    (tmp_path / "PELIM9900001_CSV_Chinalco.csv").write_text(CSV, encoding="cp1252")
    # sub-trabajo .r con un resultado de Ag distinto para la muestra 90000001
    csv_r = CSV.replace("PELIM9900001", "PELIM9900001.r").replace("90000001,0.25,0.512,3.1", "90000001,0.25,0.512,3.6")
    (tmp_path / "PELIM9900001.r.csv").write_text(csv_r, encoding="cp1252")
    rutas = [datos["csv"], str(tmp_path / "PELIM9900001_CSV_Chinalco.csv"), str(tmp_path / "PELIM9900001.r.csv")]
    _, dfs, k = ejecutar_validacion(datos["maestro"], rutas, str(tmp_path / "out"), log=lambda *a: None)
    rm = dfs["rep_muestras"].set_index("Muestra")
    assert k["rep_codigos"] == 4                      # las 4 muestras aparecen en los 3 CSV
    assert rm.loc["90000001", "Resultados idénticos"] == "NO"
    assert rm.loc["90000001", "Elementos con diferencia"] == "Ag"
    assert "PELIM9900001 " in rm.loc["90000001", "Versión en maestro"] + " "   # el maestro tiene 3.1 (versión original)
    assert rm.loc["90000002", "Resultados idénticos"] == "SÍ"
    assert k["rep_distintos"] == 1

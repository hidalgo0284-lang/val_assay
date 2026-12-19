# -*- coding: utf-8 -*-
"""Datos sintéticos (sin información real de la empresa) para las pruebas."""
import pandas as pd
import pytest

COLS = ["Batch", "Hole_Number", "Depth_From", "Depth_To", "Intervalo", "Rock_Type", "Alt", "Cu_Est", "Codigo_Mina", "Qc",
        "Codigo_Lab", "Posición", "Cu %", "Ag g/tn", "Mo %", "As %", "Zn %", "WGHT", "LabjobNo", "DispatchNo",
        "DATE RECEIVED :", "DATE FINALIZED :", "PROJECT"]

CSV = """LabjobNo :,PELIM9900001
DespatchNo :,GQ99-01-0001
CLIENT :,CLIENTE DE PRUEBA
# of SAMPLES:,4
DATE RECEIVED :,01/06/2026
DATE FINALIZED :,10/06/2026
PROJECT :,PRUEBA
CERTIFICATE COMMENTS :,

,WGHT,MA405,MA405,MA405,MA405,MA405,MA402,MA402,
SAMPLE,WGT,Cu,Ag,Mo,As,Zn,Cu,Zn,
DESCRIPTION,kg,%,g/ton,%,%,%,%,%,
MIN DETECTION,0.01,0.001,0.2,0.0005,0.001,0.001,0.001,0.001,
MAX DETECTION,,1,100,0.5,1,1,30,30,
90000001,0.25,0.512,3.1,0.0040,0.010,0.050, , ,
90000002,0.24,>1.000,12.0,0.0020,0.020,0.060,1.450, ,
90000003,0.22,<0.001,<0.2,<0.0005,<0.001,0.002, , ,
90000004,0.23,0.300,2.0,0.0010,0.005,>1.000, ,2.340,
REP 90000001, ,0.515,3.0,0.0040,0.010,0.051, , ,
STD STD OREAS999, ,0.950,47.0,0.0008,0.280,0.280, , ,
BLK BLANK, ,<0.001,<0.2,<0.0005,<0.001,<0.001, , ,
"""


def fila(cod, cu, ag, mo, as_, zn, pelim="PELIM9900001", qc="ASSAY", peso=0.25):
    return ["001", "DDH-01", 0, 1, 1, 10, None, None, None, qc, cod, 1, cu, ag, mo, as_, zn, peso, pelim,
            "GQ99-01-0001" if pelim else None, pd.Timestamp("2026-06-01") if pelim else None,
            pd.Timestamp("2026-06-10") if pelim else None, "PRUEBA" if pelim else None]


@pytest.fixture
def datos(tmp_path):
    filas = [fila(90000001, 0.512, 3.1, 0.004, 0.010, 0.050, peso=0.25),
             fila(90000002, 1.450, 12.0, 0.002, 0.020, 0.060, peso=0.24),
             fila(90000003, 0.0005, 0.1, 0.00025, 0.0005, 0.002, peso=0.22),
             fila(90000004, 0.300, 2.0, 0.001, 0.005, 2.340, peso=0.23),
             fila(90000005, None, None, None, None, None, pelim=None)]   # pendiente de laboratorio
    maestro = tmp_path / "Assay_KPDI_Integral.xlsx"
    with pd.ExcelWriter(maestro) as w:
        pd.DataFrame(filas, columns=COLS).to_excel(w, sheet_name="BATCH LAB", index=False)
    csv = tmp_path / "PELIM9900001.csv"
    csv.write_text(CSV, encoding="cp1252")
    return {"maestro": str(maestro), "csv": str(csv), "dir": tmp_path, "filas": filas}

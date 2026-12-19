# ============================================================================
#  GENERACIÓN DE ENTREGABLES · Excel de auditoría + Reporte gerencial HTML
# ============================================================================
# -*- coding: utf-8 -*-
import os, json, math, datetime as dt
from .validacion import *  # noqa: F401,F403
from ..rutas import recurso
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

AZUL = "0B2A4A"
FILL_HDR = PatternFill("solid", fgColor=AZUL)
FONT_HDR = Font(bold=True, color="FFFFFF", name="Calibri", size=10)
FONT_BODY = Font(name="Calibri", size=10)
THIN = Side(style="thin", color="D5DCE4")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
FILLS = {
    "ok": PatternFill("solid", fgColor="E3F4E6"), "err": PatternFill("solid", fgColor="FBE1E1"),
    "warn": PatternFill("solid", fgColor="FFF2D6"), "info": PatternFill("solid", fgColor="E6EEF8"),
}


def _clase(v):
    s = str(v).upper()
    if s == "VALIDADA":
        return "ok"
    if "SIN CERTIFICADO" in s or "LEYES SIN PELIM" in s:
        return "err"
    if s in ("PENDIENTE DE RESULTADOS",) or "VALIDADA CON OTRO" in s or "AUSENTE EN SU" in s or "PELIM SIN LEYES" in s:
        return "warn"
    if s in ("OK", "SÍ", "MA402 APLICADO CORRECTAMENTE") or s == "OK":
        return "ok"
    if any(k in s for k in ("CRÍTICA", "DISCREPANCIA", "NO APLICADO", "NO ENCONTRADA", "DIFERENTE", "ERROR", "DIFIERE", "VACÍO", "INEXISTENTE")) or s == "NO":
        return "err"
    if any(k in s for k in ("ALTA", "ALERTA", "SIN ", "OBSERVADO", "MEDIA", "EXCLUIDO", "AUSENTE")):
        return "warn"
    if s in ("BAJA", "INFO") or "REEMPLAZADO" in s or "COPIA IDÉNTICA" in s or "RE-ENTREGA" in s:
        return "info"
    return None


def _hoja(wb, nombre, df, estado_cols=(), anchos=None, titulo=None):
    ws = wb.create_sheet(nombre[:31])
    r0 = 1
    if titulo:
        ws.cell(1, 1, titulo).font = Font(bold=True, size=13, color=AZUL)
        r0 = 3
    if df is None or df.empty:
        ws.cell(r0, 1, "Sin registros").font = Font(italic=True, color="666666")
        return ws
    cols = list(df.columns)
    for j, c in enumerate(cols, 1):
        cell = ws.cell(r0, j, c)
        cell.fill, cell.font, cell.border = FILL_HDR, FONT_HDR, BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[r0].height = 30
    est_idx = [cols.index(c) + 1 for c in cols if c in estado_cols or c.endswith(" Estado")]
    for i, row in enumerate(df.itertuples(index=False), r0 + 1):
        for j, v in enumerate(row, 1):
            if isinstance(v, float) and math.isnan(v):
                v = None
            elif hasattr(v, "item") and not isinstance(v, str):
                v = v.item()
            cell = ws.cell(i, j, v)
            cell.font, cell.border = FONT_BODY, BORDER
            if j in est_idx:
                k = _clase(v)
                if k:
                    cell.fill = FILLS[k]
    ws.freeze_panes = ws.cell(r0 + 1, 1)
    ws.auto_filter.ref = f"A{r0}:{get_column_letter(len(cols))}{r0 + len(df)}"
    for j, c in enumerate(cols, 1):
        if anchos and c in anchos:
            w = anchos[c]
        else:
            sample = [len(str(x)) for x in df[c].head(300).tolist()]
            w = min(max([len(str(c)) * 0.9] + sample) + 2, 60)
        ws.column_dimensions[get_column_letter(j)].width = max(w, 9)
    return ws


def escribir_excel(dfs, k, ruta, meta):
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws["A1"] = "VALIDACIÓN DE BASE DE DATOS DE ENSAYES · MA405 / MA402"
    ws["A1"].font = Font(bold=True, size=14, color=AZUL)
    ws["A2"] = f"Maestro: {meta['maestro']}  ·  Generado: {meta['fecha']}"
    ws["A2"].font = Font(italic=True, color="666666")
    filas = [
        ("Certificados CSV cargados", k["archivos"]), ("Certificados excluidos por duplicado", k["excluidos"]),
        ("PELIM existentes en maestro (col. S)", k["pelim_validos"]), ("Códigos de muestra únicos validados", k.get("muestras_unicas", k["muestras"])),
        ("Registros validados (muestra × certificado)", k["muestras"]),
        ("Muestras encontradas en maestro (col. K)", k["encontradas"]), ("Muestras no encontradas", k["no_encontradas"]),
        ("% coincidencia PELIM", k["pct_pelim"] / 100), ("Muestras 100 % conformes", k["muestras_ok"]),
        ("% muestras conformes", k["pct_muestras_ok"] / 100), ("Leyes comparadas (muestra × elemento)", k["valores"]),
        ("Leyes conformes", k["valores_ok"]), ("Discrepancias de ley", k["discrepancias"]),
        ("Sobrelímites MA405 → MA402 evaluados", k["sobrelimites"]), ("Sobrelímites correctamente aplicados", k["sl_ok"]),
        ("Sobrelímites con error", k["sl_error"]), ("Muestras del PELIM ausentes en CSV", k["ausentes"]),
        ("Códigos de muestra (col. A) repetidos en 2+ CSV", k.get("rep_codigos", 0)),
        ("  · con resultados idénticos", k.get("rep_identicos", 0)),
        ("  · con resultados DISTINTOS", k.get("rep_distintos", 0)),
        ("Otros duplicados (archivo / PELIM / maestro col. K)", k["duplicados"]), ("Hallazgos totales", k["hallazgos"]),
        ("Hallazgos críticos", k["criticos"]),
    ]
    kc = k.get("cov")
    if kc:
        filas += [
            ("PASO FINAL · Filas en BATCH LAB", kc["filas_maestro"]),
            ("PASO FINAL · Filas con leyes en el maestro", kc["filas_con_leyes"]),
            ("PASO FINAL · Filas validadas contra certificado", kc["filas_validadas"]),
            ("PASO FINAL · % de filas con leyes validadas", kc["pct_leyes_validadas"] / 100),
            ("PASO FINAL · PELIM del maestro sin certificado cargado", kc["pelim_sin_cert"]),
            ("PASO FINAL · Muestras con leyes sin validar (sin certificado)", kc["muestras_sin_cert"]),
            ("PASO FINAL · Filas pendientes de resultados de laboratorio", kc["pendientes_lab"]),
            ("PASO FINAL · Filas con leyes sin PELIM", kc["leyes_sin_pelim"]),
            ("PASO FINAL · Muestras con metadatos observados", kc["metadatos_obs"]),
        ]
    ws["A4"], ws["B4"] = "Indicador", "Valor"
    for c in (ws["A4"], ws["B4"]):
        c.fill, c.font, c.border = FILL_HDR, FONT_HDR, BORDER
    for i, (a, b) in enumerate(filas, 5):
        ws.cell(i, 1, a).border = BORDER
        c = ws.cell(i, 2, b)
        c.border = BORDER
        if "%" in a:
            c.number_format = "0.00%"
        if a in ("Discrepancias de ley", "Sobrelímites con error", "Muestras no encontradas", "Hallazgos críticos", "  · con resultados DISTINTOS",
                 "PASO FINAL · PELIM del maestro sin certificado cargado", "PASO FINAL · Filas con leyes sin PELIM", "PASO FINAL · Muestras con metadatos observados"):
            c.fill = FILLS["err"] if b else FILLS["ok"]
    r = len(filas) + 7
    ws.cell(r, 1, "Reglas de validación").font = Font(bold=True, color=AZUL)
    reglas = [
        "1. PELIM = nombre base del CSV (sin .csv); se extrae el patrón PELIM###### y se busca en la columna S de BATCH LAB.",
        "2. Llave de cruce: código de muestra (columna A del CSV) contra columna K (Codigo_Lab) de BATCH LAB.",
        "3. Valor MA405 numérico: |maestro − CSV| ≤ ½ unidad del último decimal informado por el laboratorio.",
        f"4. Valor <LD: el maestro debe registrar LD × {meta['factor_bajo_ld']}.",
        "5. Valor >LS en MA405: el maestro debe registrar el re-ensaye MA402; si conserva el límite (p.ej. 1.000) se marca 'MA402 NO APLICADO'.",
        "6. Sobrelímite sin re-ensaye MA402 en el certificado → alerta 'SL SIN MA402'.",
        "7. Duplicados: el criterio principal es el CÓDIGO DE MUESTRA (col. A) repetido en 2+ CSV, sin importar el nombre del archivo; se comparan sus leyes MA405/MA402 (idénticas / distintas) y qué versión está en el maestro.",
        "8. PASO FINAL · Cobertura: cada fila de BATCH LAB se clasifica (validada, PELIM sin certificado, pendiente de laboratorio, leyes sin PELIM, etc.).",
        "9. PASO FINAL · Metadatos: DispatchNo, fecha de recepción, fecha de finalización y proyecto del maestro vs. encabezado del certificado.",
    ]
    for i, t in enumerate(reglas, r + 1):
        ws.cell(i, 1, t)
    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 16

    _hoja(wb, "Control_PELIM", dfs["pelim"], estado_cols=("Estado", "Existe en maestro (col. S)"))
    _hoja(wb, "Validacion_Muestras", dfs["muestras"], estado_cols=("Estado PELIM", "Estado muestra", "Estado peso"))
    _hoja(wb, "Detalle_Leyes", dfs["detalle"], estado_cols=("Estado",))
    _hoja(wb, "Sobrelimites_MA402", dfs["sobrelim"], estado_cols=("Estado", "Conforme"))
    _hoja(wb, "Hallazgos", dfs["hallazgos"], estado_cols=("Severidad",), anchos={"Detalle": 70})
    _hoja(wb, "Ausentes_en_CSV", dfs["faltantes"])
    _hoja(wb, "Duplicados", dfs["duplicados"], anchos={"Ubicación": 60, "Detalle": 50})
    _hoja(wb, "QC_Interno_Lab", dfs["lab_qc"])
    _hoja(wb, "Repetidas_Resumen", dfs.get("rep_resumen"), estado_cols=("Severidad",), anchos={"Clasificación": 62},
          titulo="DUPLICADOS POR CÓDIGO DE MUESTRA (columna A de los CSV)")
    _hoja(wb, "Muestras_Repetidas", dfs.get("rep_muestras"), estado_cols=("Severidad", "Resultados idénticos"),
          anchos={"Clasificación": 50, "Valores por CSV": 70, "Archivos": 80, "Versión en maestro": 50})
    _hoja(wb, "Repetidas_Detalle", dfs.get("rep_detalle"), estado_cols=("Coincide con maestro",), anchos={"Archivo": 50, "Clasificación": 45})
    if "cov_resumen" in dfs:
        _hoja(wb, "PF_Cobertura_Maestro", dfs["cov_resumen"], estado_cols=("Estado cobertura",), anchos={"Descripción": 70},
              titulo="PASO FINAL · ¿Qué información del maestro falta validar?")
        _hoja(wb, "PF_Cobertura_por_Qc", dfs["cov_qc"])
        _hoja(wb, "PF_PELIM_sin_certificado", dfs["cov_pelim"], anchos={"Sondajes": 50, "Acción": 50})
        _hoja(wb, "PF_Pendientes_Laboratorio", dfs["cov_pend"])
        _hoja(wb, "PF_Metadatos_Control", dfs["meta_ctrl"], estado_cols=("DispatchNo", "Fecha recepción", "Fecha finalización", "Proyecto"))
        _hoja(wb, "PF_Metadatos_Observados", dfs["meta_obs"], estado_cols=("Estado",))
        _hoja(wb, "PF_Detalle_Cobertura", dfs["cov_detalle"], estado_cols=("Estado cobertura",))
    wb.save(ruta)
    return ruta


def escribir_reporte_duplicados(dfs, ruta, meta):
    wb = Workbook()
    wb.remove(wb.active)
    _hoja(wb, "Resumen_por_Muestra", dfs.get("rep_resumen"), estado_cols=("Severidad",), anchos={"Clasificación": 62},
          titulo=f"REPORTE DE ERRORES · DUPLICADOS POR CÓDIGO DE MUESTRA (col. A)  ({meta['fecha']})")
    rm = dfs.get("rep_muestras")
    _hoja(wb, "Repetidas_con_diferencias", rm[rm["Resultados idénticos"] == "NO"] if rm is not None and len(rm) else rm,
          estado_cols=("Severidad", "Resultados idénticos"), anchos={"Clasificación": 50, "Valores por CSV": 70, "Archivos": 80})
    _hoja(wb, "Muestras_Repetidas", rm, estado_cols=("Severidad", "Resultados idénticos"),
          anchos={"Clasificación": 50, "Valores por CSV": 70, "Archivos": 80})
    _hoja(wb, "Repetidas_Detalle", dfs.get("rep_detalle"), estado_cols=("Coincide con maestro",), anchos={"Archivo": 50})
    _hoja(wb, "Otros_Duplicados", dfs["duplicados"], anchos={"Ubicación": 60, "Detalle": 50})
    h = dfs["hallazgos"]
    _hoja(wb, "Hallazgos_duplicado", h[h["Tipo"].isin(["Duplicado", "Muestra repetida con resultados distintos"])] if len(h) else h, estado_cols=("Severidad",), anchos={"Detalle": 60})
    excl = dfs["pelim"][dfs["pelim"]["Estado"].astype(str).str.startswith("EXCLUIDO")] if len(dfs["pelim"]) else dfs["pelim"]
    _hoja(wb, "Archivos_excluidos", excl, estado_cols=("Estado",))
    wb.save(ruta)
    return ruta


# ----------------------------------------------------------------------------
# HTML
# ----------------------------------------------------------------------------
def _records(df, cols=None):
    if df is None or df.empty:
        return {"cols": cols or [], "rows": []}
    d = df[cols] if cols else df
    out = []
    for row in d.itertuples(index=False):
        r = []
        for v in row:
            if v is None or (isinstance(v, float) and math.isnan(v)):
                r.append("")
            elif isinstance(v, float):
                r.append(float(f"{v:.6g}"))
            elif hasattr(v, "item") and not isinstance(v, str):
                r.append(v.item())
            else:
                r.append(str(v) if not isinstance(v, (int, float)) else v)
        out.append(r)
    return {"cols": list(d.columns), "rows": out}


def payload_html(dfs, k, meta, elementos):
    mu, de, sl, pe = dfs["muestras"], dfs["detalle"], dfs["sobrelim"], dfs["pelim"]
    estados = ["OK", "ALERTA", "DISCREPANCIA", "PELIM DIFERENTE", "NO ENCONTRADA"]
    est_cnt = {e: int((mu["Estado muestra"] == e).sum()) if len(mu) else 0 for e in estados}
    pel_rows = pe[~pe["Estado"].astype(str).str.startswith("EXCLUIDO")] if len(pe) else pe
    por_pelim = []
    for r in pel_rows.to_dict("records"):
        p = r["PELIM (nombre)"]
        sub = mu[mu["PELIM archivo"] == p] if len(mu) else mu
        pct = r.get("% coincidencia PELIM")
        por_pelim.append({"pelim": p, "ok": int((sub["Estado muestra"] == "OK").sum()) if len(sub) else 0,
                          "obs": int((sub["Estado muestra"] != "OK").sum()) if len(sub) else 0,
                          "proyecto": str(r.get("Proyecto") or ""),
                          "pct": float(pct) if pct is not None and not (isinstance(pct, float) and math.isnan(pct)) else 0})
    por_el = []
    disc = ["DISCREPANCIA", "MA402 NO APLICADO", "VACÍO EN MAESTRO"]
    for el in elementos:
        s = de[de["Elemento"] == el] if len(de) else de
        s_sl = sl[sl["Elemento"] == el] if len(sl) else sl
        por_el.append({"el": el, "n": len(s), "ok": int((s["Estado"] == "OK").sum()) if len(s) else 0,
                       "disc": int(s["Estado"].isin(disc).sum()) if len(s) else 0,
                       "alert": int((~s["Estado"].isin(disc + ["OK"])).sum()) if len(s) else 0,
                       "sl_ok": int((s_sl["Conforme"] == "SÍ").sum()) if len(s_sl) else 0,
                       "sl_err": int((s_sl["Conforme"] == "NO").sum()) if len(s_sl) else 0})
    scatter = {}
    for el in elementos:
        s = de[(de["Elemento"] == el) & de["Valor esperado"].notna() & de["Valor maestro"].notna()] if len(de) else de
        scatter[el] = [[float(f"{a:.6g}"), float(f"{b:.6g}"), m, st] for a, b, m, st in
                       zip(s["Valor esperado"], s["Valor maestro"], s["Muestra"], s["Estado"])] if len(s) else []
    mu_cols = ["Archivo", "PELIM archivo", "Muestra", "PELIM maestro", "Qc maestro", "Sondaje", "Fila Excel"] + \
              [c for el in elementos for c in (f"{el} CSV", f"{el} Maestro")] + ["Estado PELIM", "Estado muestra"]
    mu_cols = [c for c in mu_cols if c in mu.columns]
    return {
        "meta": meta, "kpi": k,
        "cov_qc": _records(dfs.get("cov_qc")), "estados": est_cnt, "por_pelim": por_pelim, "por_el": por_el, "scatter": scatter,
        "unidades": {"Cu": "%", "Ag": "g/t", "Mo": "%", "As": "%", "Zn": "%"},
        "tablas": {
            "hallazgos": _records(dfs["hallazgos"]),
            "muestras": _records(mu, mu_cols),
            "sobrelim": _records(sl),
            "pelim": _records(pe, [c for c in ["Archivo", "PELIM (nombre)", "PELIM (encabezado CSV)", "Existe en maestro (col. S)", "Proyecto",
                                                "Despacho", "Formato", "Elementos MA405", "F. finalización", "Muestras en CSV", "Encontradas en maestro",
                                                "Con PELIM coincidente", "% coincidencia PELIM", "Ausentes en CSV", "Estado", "Observaciones"] if c in pe.columns]),
            "duplicados": _records(dfs["duplicados"]),
            "faltantes": _records(dfs["faltantes"]),
            "rep_muestras": _records(dfs.get("rep_muestras"), [c for c in ["Muestra", "N° CSV", "N° PELIM", "PELIM", "Resultados idénticos",
                                     "Elementos con diferencia", "Clasificación", "Severidad", "Versión en maestro", "Valores por CSV"]
                                     if dfs.get("rep_muestras") is not None and c in dfs["rep_muestras"].columns] or None),
            "rep_resumen": _records(dfs.get("rep_resumen")),
            "cov_pelim": _records(dfs.get("cov_pelim")),
            "cov_pend": _records(dfs.get("cov_pend")),
            "meta_obs": _records(dfs.get("meta_obs")),
            "cov_resumen": _records(dfs.get("cov_resumen")),
        },
    }


def escribir_html(payload, ruta, chartjs_code=None):
    return _render(PLANTILLA_HTML, payload, ruta, chartjs_code)


def _render(tpl, payload, ruta, chartjs_code=None):
    if chartjs_code:
        tag = "<script>" + chartjs_code.replace("</script", "<\\/script") + "</script>"
    else:
        tag = '<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>'
    data = json.dumps(payload, ensure_ascii=False, default=str).replace("</", "<\\/")
    html = tpl.replace("<!--__CHARTJS__-->", tag).replace("/*__DATA__*/null", data)
    html = html.replace("__TITULO__", payload["meta"]["titulo"])
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(html)
    return ruta


PLANTILLA_HTML = recurso("sivmcp/motor/recursos/plantilla_reporte.html").read_text(encoding="utf-8")

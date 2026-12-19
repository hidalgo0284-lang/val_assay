# -*- coding: utf-8 -*-
# ============================================================================
#  SIVMCP · ORQUESTADOR DE LA VALIDACIÓN
#  1 Maestro → 2 Certificados → 3 Validación MA405/MA402 → 4 Paso final → 5 Entregables
# ============================================================================
import shutil
import zipfile

from .validacion import *  # noqa: F401,F403
from .reportes import *  # noqa: F401,F403
from ..rutas import recurso

ETAPAS = ["Maestro", "Certificados", "Validación", "Paso final", "Entregables"]


def obtener_chartjs():
    """Chart.js 4.4.1 (MIT) va incluido en el paquete: el reporte HTML funciona sin internet."""
    try:
        return recurso("sivmcp/motor/recursos/chart.umd.min.js").read_text(encoding="utf-8")
    except Exception:
        return None


def hora_lima():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=-5)))


def ejecutar_validacion(ruta_maestro, rutas_csv, carpeta_salida, autor="Geología de Recursos", cfg=CONFIG,
                        chartjs_code=None, nombres_csv=None, log=print, etapa=None):
    """Ejecuta la validación completa. `etapa(n, nombre)` informa el avance (0-4) a la interfaz."""
    avance = etapa or (lambda n, s: None)
    os.makedirs(carpeta_salida, exist_ok=True)
    ahora = hora_lima()
    sello = ahora.strftime("%Y%m%d_%H%M")
    if chartjs_code is None:
        chartjs_code = obtener_chartjs()

    avance(0, ETAPAS[0])
    log(f"▸ Leyendo maestro: {os.path.basename(ruta_maestro)} [{cfg['hoja_maestro']}]")
    maestro, info = leer_maestro(ruta_maestro, cfg)
    log(f"  {info['filas']:,} filas · muestra en {info['columna_muestra']} · PELIM en {info['columna_pelim']}")

    avance(1, ETAPAS[1])
    certs = []
    for i, ruta in enumerate(rutas_csv):
        nombre = (nombres_csv[i] if nombres_csv else None) or os.path.basename(ruta)
        try:
            c = leer_csv_lab(ruta, nombre)
            n = sum(1 for r in c["registros"] if r["tipo_fila"] == "MUESTRA")
            log(f"▸ {nombre}: {n} muestras · {len(c['registros']) - n} controles internos lab")
            certs.append(c)
        except Exception as e:
            log(f"✕ {nombre}: no se pudo leer ({e})")
    if not certs:
        raise ValueError("No se pudo leer ningún CSV de laboratorio.")

    avance(2, ETAPAS[2])
    log(f"▸ Validando {len(certs)} certificados · MA405 (Cu, Ag, Mo, As, Zn) y sobrelímites MA402 …")
    dfs = validar(maestro, certs, cfg)

    avance(3, ETAPAS[3])
    log("▸ Paso final: cobertura del maestro y metadatos del certificado …")
    cov = cobertura_maestro(maestro, dfs, cfg)
    kcov = cov.pop("kcov")
    hall_cov = cov.pop("cov_hallazgos")
    dfs.update(cov)
    if len(hall_cov):
        h = pd.concat([dfs["hallazgos"], hall_cov], ignore_index=True)
        h["_o"] = h["Severidad"].map(SEV_ORDEN)
        dfs["hallazgos"] = h.sort_values(["_o", "PELIM", "Muestra"]).drop(columns="_o").reset_index(drop=True)
    k = kpis(dfs, cfg)
    k["cov"] = kcov

    avance(4, ETAPAS[4])
    log("▸ Generando entregables (Excel de auditoría y reporte gerencial HTML) …")
    meta = {"titulo": "Validación de Ensayes MA405 / MA402", "fecha": ahora.strftime("%d/%m/%Y %H:%M"),
            "maestro": os.path.basename(ruta_maestro), "hoja": cfg["hoja_maestro"], "autor": autor,
            "sello": sello, "factor_bajo_ld": cfg["factor_bajo_ld"]}
    salidas = {}
    salidas["excel"] = escribir_excel(dfs, k, os.path.join(carpeta_salida, f"Validacion_Ensayes_MA405_MA402_{sello}.xlsx"), meta)
    payload = payload_html(dfs, k, meta, cfg["elementos"])
    salidas["html"] = escribir_html(payload, os.path.join(carpeta_salida, f"Reporte_Gerencial_Validacion_{sello}.html"), chartjs_code)
    if len(dfs["duplicados"]) or len(dfs.get("rep_muestras", [])):
        salidas["duplicados"] = escribir_reporte_duplicados(dfs, os.path.join(carpeta_salida, f"Reporte_Errores_Duplicados_{sello}.xlsx"), meta)
    log("")
    log(f"◆ Paso final · Cobertura del maestro: {kcov['pct_leyes_validadas']} % de las filas con leyes validadas · "
        f"PELIM sin certificado: {kcov['pelim_sin_cert']} ({kcov['muestras_sin_cert']:,} muestras) · "
        f"pendientes de laboratorio: {kcov['pendientes_lab']:,} · metadatos observados: {kcov['metadatos_obs']}")
    log(f"✔ Muestras: {k['muestras']:,} · Coincidencia PELIM: {k['pct_pelim']} % · Discrepancias: {k['discrepancias']} · "
        f"Sobrelímites MA402: {k['sl_ok']}/{k['sobrelimites']} · Hallazgos: {k['hallazgos']}")
    log(f"◆ Muestras repetidas (col. A) en 2+ CSV: {k['rep_codigos']:,} · idénticas: {k['rep_identicos']:,} · "
        f"con resultados distintos: {k['rep_distintos']:,} · conflictos: {k['rep_conflictos']:,}")
    return salidas, dfs, k


# ----------------------------------------------------------------------------
# OPCIÓN C · Carpeta o ZIP ya compilado (csv_acumulados)
# ----------------------------------------------------------------------------
CARPETAS_DUP = {"02_csv_duplicados", "_duplicados_nombre"}


def _es_dup(ruta_rel):
    partes = [p.lower() for p in ruta_rel.replace("\\", "/").split("/")]
    return any(p in CARPETAS_DUP for p in partes[:-1]) or "__dup" in partes[-1]


def cargar_compilado(ruta, carpeta_trabajo, log=print):
    """Devuelve solo los CSV correctos de una carpeta csv_acumulados o de un ZIP csv_acumulados_*.zip.
    Prioriza 01_CSV_CORRECTOS; excluye 02_CSV_DUPLICADOS, _duplicados_nombre y archivos __dupN."""
    if os.path.isfile(ruta) and ruta.lower().endswith(".zip"):
        base = os.path.join(carpeta_trabajo, "compilado", os.path.splitext(os.path.basename(ruta))[0])
        if os.path.isdir(base):
            shutil.rmtree(base)
        os.makedirs(base)
        with zipfile.ZipFile(ruta) as zf:
            zf.extractall(base)
        log(f"▸ ZIP compilado descomprimido: {os.path.basename(ruta)}")
    elif os.path.isdir(ruta):
        base = ruta
    else:
        raise ValueError("Selecciona una carpeta compilada o un ZIP csv_acumulados_*.zip")
    todos = [os.path.relpath(os.path.join(d, f), base) for d, _, ff in os.walk(base) for f in ff if f.lower().endswith(".csv")]
    norm = lambda r: r.replace("\\", "/").lower()
    if any(norm(r).startswith("01_csv_correctos/") for r in todos):
        correctos = [r for r in todos if norm(r).startswith("01_csv_correctos/")]
    else:
        correctos = [r for r in todos if os.path.dirname(r) == "" and not _es_dup(r)]
    duplicados = [r for r in todos if _es_dup(r)]
    rutas = sorted(os.path.join(base, r) for r in correctos)
    if not rutas:
        raise ValueError("No se encontraron CSV correctos en el compilado.")
    sin_pelim = [os.path.basename(r) for r in rutas if not extraer_pelim(r)[1]]
    log(f"✔ CSV correctos cargados: {len(rutas)} · duplicados excluidos: {len(duplicados)}")
    if sin_pelim:
        log(f"  ⚠ Sin PELIM en el nombre (se usará el encabezado): {', '.join(sin_pelim)}")
    return {"csv": rutas, "duplicados": len(duplicados), "base": base}

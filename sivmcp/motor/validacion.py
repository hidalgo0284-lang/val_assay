# -*- coding: utf-8 -*-
# ============================================================================
#  SIVMCP · MOTOR DE VALIDACIÓN QA/QC  ·  MA405 (Cu, Ag, Mo, As, Zn) + Sobrelímites MA402
#  Cruce certificados CSV de laboratorio  vs  Assay_KPDI_Integral (BATCH LAB)
# ============================================================================
import os, re, csv, io, json, math, datetime as dt
from collections import defaultdict, Counter
import pandas as pd
import numpy as np

# ----------------------------------------------------------------------------
# PARÁMETROS (editables)
# ----------------------------------------------------------------------------
CONFIG = {
    "hoja_maestro": "BATCH LAB",
    "col_muestra_maestro": "K",          # Codigo_Lab
    "col_pelim_maestro": "S",            # LabjobNo
    # Columnas de leyes en el maestro (encabezado esperado, letra de respaldo)
    "cols_leyes_maestro": {
        "Cu": ("Cu %", "M"), "Ag": ("Ag g/tn", "N"), "Mo": ("Mo %", "O"),
        "As": ("As %", "P"), "Zn": ("Zn %", "Q"),
    },
    "col_peso_maestro": ("WGHT", "R"),
    "col_qc_maestro": ("Qc", "J"),
    "col_batch_maestro": ("Batch", "A"),
    "col_hole_maestro": ("Hole_Number", "B"),
    "col_desde_maestro": ("Depth_From", "C"),
    "col_hasta_maestro": ("Depth_To", "D"),
    # Metadatos del certificado registrados en el maestro (paso final)
    "col_despacho_maestro": ("DispatchNo", "T"),
    "col_frecep_maestro": ("DATE RECEIVED :", "U"),
    "col_ffinal_maestro": ("DATE FINALIZED :", "V"),
    "col_proyecto_maestro": ("PROJECT", "W"),
    "elementos": ["Cu", "Ag", "Mo", "As", "Zn"],
    "metodo_base": "MA405",
    "metodo_sobrelimite": "MA402",
    # Convención de carga de valores bajo el límite de detección (<LD) en el maestro
    "factor_bajo_ld": 0.5,               # 0.5 → se registra LD/2
    # Tolerancia: media unidad del último decimal informado por el laboratorio
    "tolerancia_extra": 1e-9,
    "validar_peso": True,
    "excluir_subjob": True,              # los *_Subjob.CSV consolidan trabajo + sub-trabajos
    "tolerancia_peso_kg": 0.005,
}

UNIDADES = {"Cu": "%", "Ag": "g/t", "Mo": "%", "As": "%", "Zn": "%"}
SEV_ORDEN = {"CRÍTICA": 0, "ALTA": 1, "MEDIA": 2, "BAJA": 3, "INFO": 4}


def col_idx(letra):
    """'A'→0, 'K'→10, 'AA'→26"""
    n = 0
    for ch in letra.strip().upper():
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def norm_code(v):
    """Normaliza un código de muestra a texto sin '.0' ni espacios."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v).strip()
    if s == "" or s.lower() == "nan":
        return None
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]
    return s


def extraer_pelim(nombre_archivo):
    """Nombre base sin extensión y código PELIM contenido en él."""
    base = os.path.basename(str(nombre_archivo))
    base = re.sub(r"[\s\u00a0]+", " ", base).strip()
    base = re.sub(r"\.(csv|txt|xlsx?|xlsm)$", "", base, flags=re.I).strip()   # solo extensiones reales
    return base, norm_pelim(base)


def norm_pelim(texto):
    """Extrae y normaliza un código PELIM con sufijo opcional de sub-trabajo (.a .b .c .r)."""
    m = re.search(r"PELIM\s*(\d+)(?:\.([A-Za-z])(?![A-Za-z0-9]))?", str(texto or ""), flags=re.I)
    if not m:
        return None
    return "PELIM" + m.group(1) + ("." + m.group(2).lower() if m.group(2) else "")


def split_pelims(v):
    """Celda de la columna S → conjunto de PELIM ('PELIM2602250.a, PELIM2602250' → 2 códigos)."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return frozenset()
    out = set()
    for t in re.split(r"[,;/|\s]+", str(v)):
        t = t.strip()
        if t:
            out.add(norm_pelim(t) or t.upper())
    return frozenset(out)


def tipo_archivo(nombre):
    """Prioridad de formato cuando un mismo PELIM viene en varios archivos."""
    n = nombre.upper()
    if "SUBJOB" in n:
        return 9, "Subjob consolidado"
    if "_CSV_CHINALCO" in n:
        return 0, "CSV_Chinalco"
    return 1, "CSV estándar"


# ----------------------------------------------------------------------------
# LECTURA DE VALORES DE LABORATORIO
# ----------------------------------------------------------------------------
def parse_valor(raw):
    """Devuelve dict(tipo, valor, dec, raw). tipo ∈ VAL | BLD (<LD) | SL (>LS) | VACIO"""
    s = "" if raw is None else str(raw).strip()
    if s == "":
        return {"tipo": "VACIO", "valor": None, "dec": None, "raw": ""}
    tipo = "VAL"
    if s.startswith("<"):
        tipo, s2 = "BLD", s[1:]
    elif s.startswith(">"):
        tipo, s2 = "SL", s[1:]
    else:
        s2 = s
    s2 = s2.replace(",", ".").strip()
    try:
        v = float(s2)
    except ValueError:
        return {"tipo": "TEXTO", "valor": None, "dec": None, "raw": raw}
    dec = len(s2.split(".")[1]) if "." in s2 else 0
    return {"tipo": tipo, "valor": v, "dec": dec, "raw": str(raw).strip()}


def clasificar_fila(codigo):
    c = codigo.strip()
    cu = c.upper()
    if re.fullmatch(r"\d+", c):
        return "MUESTRA"
    if cu.startswith("REP"):
        return "RÉPLICA LAB"
    if cu.endswith("SPT"):
        return "SPLIT LAB"
    if cu.startswith("STD"):
        return "ESTÁNDAR LAB"
    if cu.startswith("BLK"):
        return "BLANCO LAB"
    return "CONTROL LAB"


def leer_texto(ruta_o_bytes):
    data = ruta_o_bytes
    if isinstance(ruta_o_bytes, (str, os.PathLike)):
        with open(ruta_o_bytes, "rb") as f:
            data = f.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


def leer_csv_lab(ruta, nombre=None):
    """Interpreta un certificado CSV ALS/SGS-like con bloque de metadatos y
    encabezado de 5 filas (método, elemento, unidad, LD mín, LD máx)."""
    nombre = nombre or os.path.basename(ruta)
    texto = leer_texto(ruta)
    filas = list(csv.reader(io.StringIO(texto)))
    meta, i = {}, 0
    # --- metadatos
    while i < len(filas):
        f = filas[i]
        if not f or all(not x.strip() for x in f):
            i += 1
            break
        if len(f) >= 2 and ":" in f[0]:
            meta[f[0].replace(":", "").strip().upper()] = f[1].strip()
        i += 1
    # --- localizar fila de elementos ("SAMPLE")
    idx_el = next(k for k in range(len(filas)) if filas[k] and filas[k][0].strip().upper() == "SAMPLE")
    f_met, f_el = filas[idx_el - 1], filas[idx_el]
    get = lambda f, j: f[j].strip() if j < len(f) else ""
    lookup = {}
    for k in range(idx_el + 1, min(idx_el + 6, len(filas))):
        lab = filas[k][0].strip().upper() if filas[k] else ""
        if lab in ("DESCRIPTION", "MIN DETECTION", "MAX DETECTION"):
            lookup[lab] = k
    columnas = []
    for j in range(1, len(f_el)):
        el = get(f_el, j)
        if not el:
            continue
        met = get(f_met, j) or "WGHT"
        columnas.append({
            "j": j, "metodo": met, "elemento": el,
            "unidad": get(filas[lookup["DESCRIPTION"]], j) if "DESCRIPTION" in lookup else "",
            "ld_min": get(filas[lookup["MIN DETECTION"]], j) if "MIN DETECTION" in lookup else "",
            "ld_max": get(filas[lookup["MAX DETECTION"]], j) if "MAX DETECTION" in lookup else "",
        })
    inicio = max(lookup.values()) + 1 if lookup else idx_el + 1
    registros = []
    for k in range(inicio, len(filas)):
        f = filas[k]
        if not f or not f[0].strip():
            continue
        cod = f[0].strip()
        reg = {"codigo": cod, "tipo_fila": clasificar_fila(cod), "linea": k + 1, "valores": {}}
        for c in columnas:
            key = "WGT" if c["metodo"].upper() == "WGHT" else f"{c['metodo']}_{c['elemento']}"
            reg["valores"][key] = parse_valor(get(f, c["j"]))
        registros.append(reg)
    return {"nombre": nombre, "meta": meta, "columnas": columnas, "registros": registros}


# ----------------------------------------------------------------------------
# LECTURA DEL MAESTRO
# ----------------------------------------------------------------------------
def leer_maestro(ruta, cfg=CONFIG):
    ext = os.path.splitext(ruta)[1].lower()
    engine = "xlrd" if ext == ".xls" else "openpyxl"
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        df = pd.read_excel(ruta, sheet_name=cfg["hoja_maestro"], engine=engine, header=0)
    cols = list(df.columns)

    def resolver(nombre_letra):
        nombre, letra = nombre_letra
        if nombre in cols:
            return nombre
        return cols[col_idx(letra)]

    c_mu = cols[col_idx(cfg["col_muestra_maestro"])]
    c_pe = cols[col_idx(cfg["col_pelim_maestro"])]
    m = pd.DataFrame({
        "fila_excel": df.index + 2,
        "codigo": df[c_mu].map(norm_code),
        "pelim": df[c_pe].map(lambda x: None if pd.isna(x) else re.sub(r"\s+", " ", str(x)).strip()),
        "pelims": df[c_pe].map(split_pelims),
        "qc": df[resolver(cfg["col_qc_maestro"])],
        "batch": df[resolver(cfg["col_batch_maestro"])],
        "hole": df[resolver(cfg["col_hole_maestro"])],
        "peso": pd.to_numeric(df[resolver(cfg["col_peso_maestro"])], errors="coerce"),
        "desde": pd.to_numeric(df[resolver(cfg["col_desde_maestro"])], errors="coerce"),
        "hasta": pd.to_numeric(df[resolver(cfg["col_hasta_maestro"])], errors="coerce"),
        "despacho": df[resolver(cfg["col_despacho_maestro"])],
        "f_recepcion": df[resolver(cfg["col_frecep_maestro"])],
        "f_final": df[resolver(cfg["col_ffinal_maestro"])],
        "proyecto": df[resolver(cfg["col_proyecto_maestro"])],
    })
    for el, nl in cfg["cols_leyes_maestro"].items():
        m[el] = pd.to_numeric(df[resolver(nl)], errors="coerce")
    info = {"columna_muestra": f"{cfg['col_muestra_maestro']} ({c_mu})",
            "columna_pelim": f"{cfg['col_pelim_maestro']} ({c_pe})",
            "filas": len(m)}
    return m, info


# ----------------------------------------------------------------------------
# VALIDACIÓN
# ----------------------------------------------------------------------------
def _tol(dec, cfg):
    return (0.5 * 10 ** (-dec) if dec is not None else 1e-6) + cfg["tolerancia_extra"]


def _fmt(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return f"{v:.6g}"


def validar(maestro, certificados, cfg=CONFIG):
    """certificados: lista de dict devueltos por leer_csv_lab"""
    EL = cfg["elementos"]
    MB, MS = cfg["metodo_base"], cfg["metodo_sobrelimite"]
    pelims_maestro = set().union(*maestro["pelims"]) if len(maestro) else set()
    # índice PELIM → filas del maestro
    filas_por_pelim = defaultdict(list)
    for i, ps in zip(maestro.index, maestro["pelims"]):
        for p in ps:
            filas_por_pelim[p].append(i)
    m_idx = defaultdict(list)
    for r in maestro.itertuples(index=False):
        if r.codigo:
            m_idx[r.codigo].append(r)

    hallazgos, muestras, detalle, sobrelim, ctrl_pelim, faltantes, duplicados = [], [], [], [], [], [], []
    resumen_lab_qc = []
    vistos_global = defaultdict(list)   # codigo -> [(archivo, pelim)]
    archivos_por_pelim = defaultdict(list)

    def H(sev, tipo, archivo, pelim, muestra, elemento, csv_v, mae_v, detalle_txt):
        hallazgos.append({"Severidad": sev, "Tipo": tipo, "Archivo": archivo, "PELIM": pelim,
                          "Muestra": muestra, "Elemento": elemento, "Valor CSV": csv_v,
                          "Valor Maestro": mae_v, "Detalle": detalle_txt})

    def pelim_de(c):
        b, p = extraer_pelim(c["nombre"])
        if p:
            return b, p, "nombre"
        ph = norm_pelim(c["meta"].get("LABJOBNO"))
        return b, ph, ("encabezado" if ph else "ninguno")

    procesados = {}
    codigos_por_pelim = defaultdict(set)
    certificados = sorted(certificados, key=lambda c: (pelim_de(c)[1] or "~", tipo_archivo(c["nombre"])[0], c["nombre"]))
    for cert in certificados:
        archivo = cert["nombre"]
        base, pelim, origen_pelim = pelim_de(cert)
        clave = pelim or base.upper()
        if cfg.get("excluir_subjob", True) and tipo_archivo(archivo)[0] == 9:
            ctrl_pelim.append({"Archivo": archivo, "Nombre base": base, "PELIM (nombre)": pelim or "",
                               "PELIM (encabezado CSV)": (cert["meta"].get("LABJOBNO") or "").strip(),
                               "Existe en maestro (col. S)": "SÍ" if pelim in pelims_maestro else "NO",
                               "Muestras en CSV": sum(1 for r in cert["registros"] if r["tipo_fila"] == "MUESTRA"),
                               "Estado": "EXCLUIDO (SUBJOB)",
                               "Observaciones": "Consolidado Subjob (trabajo principal + sub-trabajos); se validan los certificados individuales"})
            continue
        if clave in procesados:
            archivos_por_pelim[clave].append(archivo)
            ctrl_pelim.append({"Archivo": archivo, "Nombre base": base, "PELIM (nombre)": pelim or "",
                               "PELIM (encabezado CSV)": (cert["meta"].get("LABJOBNO") or "").upper(),
                               "Existe en maestro (col. S)": "SÍ" if pelim in pelims_maestro else "NO",
                               "Muestras en CSV": sum(1 for r in cert["registros"] if r["tipo_fila"] == "MUESTRA"),
                               "Estado": "EXCLUIDO (DUPLICADO)",
                               "Observaciones": f"PELIM ya procesado desde '{procesados[clave]}' ({tipo_archivo(procesados[clave])[1]}); archivo excluido del cruce"})
            continue
        procesados[clave] = archivo
        pelim_hdr = norm_pelim(cert["meta"].get("LABJOBNO")) or (cert["meta"].get("LABJOBNO") or "").strip().upper()
        archivos_por_pelim[pelim or base].append(archivo)
        regs = cert["registros"]
        cli = [r for r in regs if r["tipo_fila"] == "MUESTRA"]
        n_decl = cert["meta"].get("# OF SAMPLES")
        n_mae_pelim = len(filas_por_pelim.get(pelim, [])) if pelim else 0
        elementos_csv = [el for el in EL if f"{MB}_{el}" in {k for r in regs for k in r["valores"]}]
        en_maestro = pelim in pelims_maestro if pelim else False

        obs = []
        if origen_pelim == "encabezado":
            obs.append(f"Nombre sin PELIM; se usó el LabjobNo del encabezado ({pelim})")
            H("ALTA", "PELIM tomado del encabezado", archivo, pelim, "", "", base, pelim,
              "El nombre del archivo no contiene PELIM; renombrar el archivo con su código PELIM")
        if not pelim:
            obs.append("El nombre del archivo no contiene un código PELIM")
            H("CRÍTICA", "PELIM no identificable", archivo, base, "", "", base, "", "No se encontró el patrón PELIM###### en el nombre del archivo")
        elif not en_maestro:
            obs.append("PELIM no existe en columna S del maestro")
            H("CRÍTICA", "PELIM inexistente en maestro", archivo, pelim, "", "", pelim, "", "El código PELIM del archivo no está registrado en BATCH LAB (columna S)")
        nota_nombre = f"Nombre de archivo con texto adicional ('{base}')" if (pelim and base.upper() != pelim) else ""
        if pelim_hdr and pelim and pelim_hdr != pelim:
            obs.append(f"Encabezado interno indica {pelim_hdr}")
            H("ALTA", "PELIM nombre ≠ encabezado", archivo, pelim, "", "", pelim_hdr, pelim, "El LabjobNo del encabezado del CSV no coincide con el nombre del archivo")
        try:
            if n_decl and int(n_decl) != len(cli):
                obs.append(f"# OF SAMPLES declara {n_decl}, se leyeron {len(cli)}")
                H("MEDIA", "Conteo de muestras", archivo, pelim, "", "", len(cli), n_decl, "Número de muestras declarado en el certificado difiere de las filas leídas")
        except ValueError:
            pass

        # ---- conteo QC interno del laboratorio (informativo)
        qc_cnt = Counter(r["tipo_fila"] for r in regs if r["tipo_fila"] != "MUESTRA")
        resumen_lab_qc.append({"Archivo": archivo, "PELIM": pelim, **{k: qc_cnt.get(k, 0) for k in ["RÉPLICA LAB", "SPLIT LAB", "ESTÁNDAR LAB", "BLANCO LAB", "CONTROL LAB"]}})

        # ---- duplicados dentro del archivo
        cnt = Counter(r["codigo"] for r in cli)
        for cod, n in cnt.items():
            if n > 1:
                lineas = [str(r["linea"]) for r in cli if r["codigo"] == cod]
                duplicados.append({"Tipo de duplicado": "Muestra repetida en el mismo CSV", "Código / PELIM": cod,
                                   "Ocurrencias": n, "Ubicación": f"{archivo} · líneas {', '.join(lineas)}",
                                   "Detalle": "El mismo código de muestra aparece más de una vez en el certificado"})
                H("ALTA", "Duplicado", archivo, pelim, cod, "", n, "", "Muestra repetida dentro del mismo certificado")

        codigos_csv = set()
        n_ok_pelim = n_encontradas = 0
        for r in cli:
            cod = r["codigo"]
            codigos_csv.add(cod)
            vistos_global[cod].append((archivo, pelim))
            vals = r["valores"]
            fila = {"Archivo": archivo, "PELIM archivo": pelim, "Muestra": cod}
            m_rows = m_idx.get(cod, [])
            estado_flags = []
            if not m_rows:
                fila.update({"PELIM maestro": "", "Qc maestro": "", "Batch": "", "Sondaje": "", "Fila Excel": ""})
                for el in EL:
                    v = vals.get(f"{MB}_{el}")
                    fila[f"{el} CSV"] = v["raw"] if v else ""
                    fila[f"{el} Maestro"] = ""
                    fila[f"{el} Estado"] = "—"
                fila["Estado PELIM"] = "NO ENCONTRADA"
                fila["Estado muestra"] = "NO ENCONTRADA"
                fila["N° discrepancias"] = 0
                H("CRÍTICA", "Muestra no encontrada", archivo, pelim, cod, "", "", "", "El código de muestra no existe en la columna K de BATCH LAB")
                muestras.append(fila)
                continue
            n_encontradas += 1
            mr = m_rows[0]
            if len(m_rows) > 1:
                estado_flags.append("DUPLICADA EN MAESTRO")
            fila.update({"PELIM maestro": mr.pelim or "", "Qc maestro": mr.qc, "Batch": mr.batch,
                         "Sondaje": mr.hole, "Fila Excel": mr.fila_excel})
            if pelim in mr.pelims:
                n_ok_pelim += 1
                fila["Estado PELIM"] = "OK"
            elif not mr.pelim:
                fila["Estado PELIM"] = "SIN PELIM EN MAESTRO"
                H("ALTA", "PELIM vacío en maestro", archivo, pelim, cod, "", pelim, "", f"La muestra existe en la fila {mr.fila_excel} pero la columna S está vacía")
            else:
                fila["Estado PELIM"] = "PELIM DIFERENTE"
                H("CRÍTICA", "PELIM no coincide", archivo, pelim, cod, "", pelim, mr.pelim, f"La muestra está asignada a otro PELIM en el maestro (fila {mr.fila_excel})")

            n_disc = n_alert = 0
            for el in EL:
                if el not in elementos_csv:
                    fila[f"{el} CSV"], fila[f"{el} Maestro"], fila[f"{el} Estado"] = "", getattr(mr, el), "NO ANALIZADO"
                    continue
                v5 = vals.get(f"{MB}_{el}") or parse_valor("")
                v2 = vals.get(f"{MS}_{el}") or parse_valor("")
                mv = getattr(mr, el)
                mv = None if (mv is None or (isinstance(mv, float) and math.isnan(mv))) else float(mv)
                esperado, tol, regla, estado, sev, obs_el = None, None, "", "OK", None, ""

                if v5["tipo"] == "SL":
                    if v2["tipo"] == "VAL":
                        esperado, tol, regla = v2["valor"], _tol(v2["dec"], cfg), f"Sobrelímite → {MS}"
                    elif v2["tipo"] in ("SL", "BLD"):
                        esperado, tol, regla = v2["valor"], _tol(v2["dec"], cfg), f"Sobrelímite → {MS} ({v2['raw']})"
                    else:
                        regla = f"Sobrelímite sin {MS}"
                elif v5["tipo"] == "BLD":
                    esperado = v5["valor"] * cfg["factor_bajo_ld"]
                    tol, regla = 1e-9 + 1e-6 * esperado, f"<LD → LD×{cfg['factor_bajo_ld']}"
                elif v5["tipo"] == "VAL":
                    esperado, tol, regla = v5["valor"], _tol(v5["dec"], cfg), MB
                    if v2["tipo"] != "VACIO":
                        obs_el = f"Existe {MS} ({v2['raw']}) sin sobrelímite {MB}"
                else:
                    regla = "Sin resultado"

                # ---- evaluación
                if v5["tipo"] in ("VACIO", "TEXTO"):
                    if mv is not None:
                        estado, sev = "SIN DATO CSV", "MEDIA"
                    else:
                        estado = "SIN DATO"
                elif esperado is None:  # sobrelímite sin re-ensaye
                    estado, sev = "SL SIN MA402", "ALTA"
                    obs_el = f"{MB} {v5['raw']} sin re-ensaye {MS} en el certificado"
                elif mv is None:
                    estado, sev = "VACÍO EN MAESTRO", "ALTA"
                    obs_el = f"Ley sin registrar en el maestro (esperado {_fmt(esperado)})"
                elif abs(mv - esperado) <= tol:
                    estado = "OK"
                else:
                    estado = "DISCREPANCIA"
                    sev = "ALTA"
                    if v5["tipo"] == "SL" and abs(mv - v5["valor"]) <= 1e-9:
                        estado, sev = "MA402 NO APLICADO", "CRÍTICA"
                        obs_el = f"El maestro conserva el límite {MB} ({_fmt(mv)}) en lugar del {MS} ({v2['raw']})"
                    elif v5["tipo"] == "BLD":
                        obs_el = f"<LD mal codificado: esperado {_fmt(esperado)} (LD×{cfg['factor_bajo_ld']})"
                    else:
                        obs_el = f"Diferencia {_fmt(mv - esperado)} {UNIDADES[el]}"

                if obs_el and estado == "OK" and v5["tipo"] == "VAL" and v2["tipo"] != "VACIO":
                    estado, sev = "MA402 SIN SL", "MEDIA"

                fila[f"{el} CSV"] = v5["raw"] + (f" | {MS}: {v2['raw']}" if v2["tipo"] != "VACIO" else "")
                fila[f"{el} Maestro"] = mv
                fila[f"{el} Estado"] = estado
                detalle.append({"Archivo": archivo, "PELIM": pelim, "Muestra": cod, "Elemento": el,
                                "Unidad": UNIDADES[el], f"{MB} (CSV)": v5["raw"], f"{MS} (CSV)": v2["raw"],
                                "Regla aplicada": regla, "Valor esperado": esperado, "Valor maestro": mv,
                                "Diferencia": (mv - esperado) if (mv is not None and esperado is not None) else None,
                                "Tolerancia": tol, "Estado": estado, "Observación": obs_el})
                if v5["tipo"] == "SL" or v2["tipo"] != "VACIO":
                    if estado == "OK":
                        e_sl = f"{MS} aplicado correctamente"
                    elif estado == "MA402 NO APLICADO":
                        e_sl = f"{MS} no aplicado (maestro con límite {MB})"
                    elif estado == "SL SIN MA402":
                        e_sl = f"Sobrelímite sin re-ensaye {MS}"
                    elif estado == "MA402 SIN SL":
                        e_sl = f"{MS} reportado sin sobrelímite {MB}"
                    else:
                        e_sl = f"Valor maestro difiere del {MS}"
                    sobrelim.append({"Archivo": archivo, "PELIM": pelim, "Muestra": cod, "Elemento": el,
                                     f"{MB} (CSV)": v5["raw"], f"Límite sup. {MB}": v5["valor"] if v5["tipo"] == "SL" else None,
                                     f"{MS} (CSV)": v2["raw"], "Valor maestro": mv, "Estado": e_sl,
                                     "Conforme": "SÍ" if estado == "OK" else "NO"})
                if sev:
                    if estado in ("DISCREPANCIA", "MA402 NO APLICADO", "VACÍO EN MAESTRO"):
                        n_disc += 1
                    else:
                        n_alert += 1
                    H(sev, {"DISCREPANCIA": "Discrepancia de ley", "MA402 NO APLICADO": "Sobrelímite MA402 no aplicado",
                            "SL SIN MA402": "Sobrelímite sin MA402", "VACÍO EN MAESTRO": "Ley vacía en maestro",
                            "SIN DATO CSV": "Ley sin dato en CSV", "MA402 SIN SL": "MA402 sin sobrelímite"}.get(estado, estado),
                      archivo, pelim, cod, el, fila[f"{el} CSV"], _fmt(mv) if mv is not None else "", obs_el or regla)

            # ---- peso
            if cfg["validar_peso"] and "WGT" in vals and vals["WGT"]["tipo"] == "VAL":
                fila["Peso CSV (kg)"] = vals["WGT"]["valor"]
                fila["Peso maestro (kg)"] = mr.peso
                if mr.peso is None or (isinstance(mr.peso, float) and math.isnan(mr.peso)) or abs(mr.peso - vals["WGT"]["valor"]) > cfg["tolerancia_peso_kg"]:
                    fila["Estado peso"] = "DIFERENTE"
                    n_alert += 1
                    H("BAJA", "Peso de muestra", archivo, pelim, cod, "WGT", vals["WGT"]["raw"], _fmt(mr.peso), "Peso del certificado difiere del registrado en el maestro")
                else:
                    fila["Estado peso"] = "OK"

            fila["N° discrepancias"] = n_disc
            if fila["Estado PELIM"] == "PELIM DIFERENTE":
                st = "PELIM DIFERENTE"
            elif n_disc:
                st = "DISCREPANCIA"
            elif n_alert or fila["Estado PELIM"] != "OK" or estado_flags:
                st = "ALERTA"
            else:
                st = "OK"
            fila["Estado muestra"] = st
            muestras.append(fila)

        if pelim:
            codigos_por_pelim[pelim] |= codigos_csv

        ctrl_pelim.append({"Archivo": archivo, "Nombre base": base, "PELIM (nombre)": pelim or "",
                           "PELIM (encabezado CSV)": pelim_hdr, "Existe en maestro (col. S)": "SÍ" if en_maestro else "NO",
                           "Proyecto": cert["meta"].get("PROJECT", ""), "Despacho": cert["meta"].get("DESPATCHNO") or cert["meta"].get("DISPATCHNO", ""),
                           "F. recepción": cert["meta"].get("DATE RECEIVED", ""), "F. finalización": cert["meta"].get("DATE FINALIZED", ""),
                           "Formato": tipo_archivo(archivo)[1], "Elementos MA405": ", ".join(elementos_csv),
                           "Muestras declaradas": n_decl, "Muestras en CSV": len(cli), "Muestras PELIM en maestro": n_mae_pelim,
                           "Encontradas en maestro": n_encontradas, "Con PELIM coincidente": n_ok_pelim,
                           "% coincidencia PELIM": round(100 * n_ok_pelim / len(cli), 2) if cli else 0,
                           "Ausentes en CSV": int(len(faltantes and [f for f in faltantes if f['PELIM'] == pelim])),
                           "Estado": ("ERROR" if (not en_maestro or n_ok_pelim < len(cli) or n_encontradas < len(cli)) else
                                      ("OBSERVADO" if (obs or any(f["PELIM"] == pelim for f in faltantes)) else "OK")),
                           "Observaciones": "; ".join(obs + ([nota_nombre] if nota_nombre else []))})

    # ---- muestras registradas en el maestro con un PELIM cargado, pero ausentes en sus certificados
    archivo_de = {p: a for p, a in procesados.items()}
    for p in codigos_por_pelim:
        for i in filas_por_pelim.get(p, []):
            r = maestro.loc[i]
            if any(r["codigo"] in codigos_por_pelim.get(q, ()) for q in r["pelims"]):
                continue
            faltantes.append({"PELIM": p, "Archivo": archivo_de.get(p, ""), "Muestra": r["codigo"], "Qc maestro": r["qc"],
                              "Sondaje": r["hole"], "Fila Excel": r["fila_excel"],
                              "Detalle": "Registrada en el maestro con este PELIM pero ausente en el certificado"})
            H("MEDIA", "Muestra ausente en CSV", archivo_de.get(p, ""), p, r["codigo"], "", "", r["pelim"], f"Fila {r['fila_excel']} del maestro")
    n_aus = Counter(f["PELIM"] for f in faltantes)
    for c in ctrl_pelim:
        if str(c.get("Estado", "")).startswith("EXCLUIDO"):
            continue
        c["Ausentes en CSV"] = n_aus.get(c["PELIM (nombre)"], 0)
        if c["Estado"] == "OK" and c["Ausentes en CSV"]:
            c["Estado"] = "OBSERVADO"

    # ---- re-ensayes en sub-trabajos (.a/.b/.r): si el maestro registra el valor del sub-trabajo,
    #      la diferencia con el certificado original no es un error de carga
    raiz = lambda p: (p or "").split(".")[0]
    ok_sub = defaultdict(set)
    for d in detalle:
        if d["Estado"] == "OK":
            ok_sub[(d["Muestra"], d["Elemento"], raiz(d["PELIM"]))].add(d["PELIM"])
    reemplazos = set()
    for d in detalle:
        if d["Estado"] in ("DISCREPANCIA", "MA402 NO APLICADO"):
            otros = ok_sub.get((d["Muestra"], d["Elemento"], raiz(d["PELIM"])), set()) - {d["PELIM"]}
            if otros:
                d["Estado"] = "REEMPLAZADO (SUB-JOB)"
                d["Observación"] = f"El maestro registra el re-ensaye {', '.join(sorted(otros))} · {d['Observación']}"
                reemplazos.add((d["PELIM"], d["Muestra"], d["Elemento"]))
    if reemplazos:
        for h in hallazgos:
            if (h["PELIM"], h["Muestra"], h["Elemento"]) in reemplazos:
                h["Severidad"], h["Tipo"] = "INFO", "Reemplazado por re-ensaye"
        for f in muestras:
            afect = [el for el in EL if (f["PELIM archivo"], f["Muestra"], el) in reemplazos]
            for el in afect:
                f[f"{el} Estado"] = "REEMPLAZADO (SUB-JOB)"
            if afect:
                f["N° discrepancias"] = max(0, f["N° discrepancias"] - len(afect))
                if f["Estado muestra"] == "DISCREPANCIA" and f["N° discrepancias"] == 0:
                    f["Estado muestra"] = "ALERTA"

    # ---- duplicados entre archivos
    for pel, arcs in archivos_por_pelim.items():
        if len(arcs) > 1:
            formatos = sorted({tipo_archivo(x)[1] for x in arcs})
            otro_formato = len(formatos) > 1
            duplicados.append({"Tipo de duplicado": "Mismo PELIM en otro formato de archivo" if otro_formato else "PELIM cargado en más de un archivo",
                               "Código / PELIM": pel, "Ocurrencias": len(arcs), "Ubicación": " | ".join(arcs),
                               "Detalle": (f"Formatos: {', '.join(formatos)}; se validó {arcs[0]}" if otro_formato
                                           else "El mismo certificado (PELIM) fue cargado más de una vez")})
            H("MEDIA" if otro_formato else "ALTA", "Duplicado", " | ".join(arcs), pel, "", "", len(arcs), "",
              "Mismo PELIM en otro formato (p.ej. .csv y _CSV_Chinalco.csv)" if otro_formato else "PELIM cargado en más de un archivo")
    # ---- CRITERIO PRINCIPAL: código de muestra (columna A) repetido en varios CSV
    #      Se analiza sobre TODOS los certificados cargados (incluye formatos alternativos y Subjob
    #      excluidos del cruce), sin importar el nombre del archivo.
    rep = analizar_muestras_repetidas(certificados, maestro, cfg)
    for r in rep["por_muestra"].to_dict("records") if len(rep["por_muestra"]) else []:
        if r["Severidad"] in ("INFO", "BAJA"):
            continue
        duplicados.append({"Tipo de duplicado": f"Muestra repetida · {r['Clasificación']}", "Código / PELIM": r["Muestra"],
                           "Ocurrencias": r["N° CSV"], "Ubicación": r["Archivos"],
                           "Detalle": f"PELIM: {r['PELIM']} · difiere en: {r['Elementos con diferencia'] or '—'}"
                                      + (f" · maestro coincide con: {r['Versión en maestro']}" if r.get("Versión en maestro") else "")})
        H(r["Severidad"], "Muestra repetida con resultados distintos", r["Archivos"], r["PELIM"], r["Muestra"],
          r["Elementos con diferencia"], r["Valores por CSV"][:250], r.get("Versión en maestro", ""), r["Clasificación"])
    # ---- duplicados en el maestro (columna K)
    dm = maestro[maestro["codigo"].notna() & maestro["codigo"].duplicated(keep=False)]
    for cod, g in dm.groupby("codigo"):
        pels = sorted(set(p for p in g["pelim"] if p))
        rel = cod in vistos_global or (len(rep["por_muestra"]) and cod in set(rep["por_muestra"]["Muestra"]))
        duplicados.append({"Tipo de duplicado": "Código de muestra duplicado en maestro (col. K)", "Código / PELIM": cod,
                           "Ocurrencias": len(g), "Ubicación": "Filas " + ", ".join(map(str, g["fila_excel"])),
                           "Detalle": f"PELIM: {', '.join(pels) or '—'}" + (" · incluida en CSV cargados" if rel else "")})
        H("CRÍTICA" if rel else "ALTA", "Duplicado", "Maestro", ", ".join(pels), cod, "", len(g), "", "Código duplicado en columna K de BATCH LAB")
    # ---- filas completamente duplicadas en el maestro
    cols_cmp = ["codigo", "pelim"] + EL
    fd = maestro[maestro["codigo"].notna() & maestro.duplicated(subset=cols_cmp, keep=False)]
    if len(fd):
        for cod, g in fd.groupby("codigo"):
            duplicados.append({"Tipo de duplicado": "Registro idéntico repetido en maestro", "Código / PELIM": cod,
                               "Ocurrencias": len(g), "Ubicación": "Filas " + ", ".join(map(str, g["fila_excel"])),
                               "Detalle": "Mismo código, PELIM y leyes"})

    dfs = {
        "muestras": pd.DataFrame(muestras), "detalle": pd.DataFrame(detalle), "hallazgos": pd.DataFrame(hallazgos,
            columns=["Severidad", "Tipo", "Archivo", "PELIM", "Muestra", "Elemento", "Valor CSV", "Valor Maestro", "Detalle"]),
        "sobrelim": pd.DataFrame(sobrelim), "pelim": pd.DataFrame(ctrl_pelim), "faltantes": pd.DataFrame(faltantes),
        "duplicados": pd.DataFrame(duplicados, columns=["Tipo de duplicado", "Código / PELIM", "Ocurrencias", "Ubicación", "Detalle"]),
        "lab_qc": pd.DataFrame(resumen_lab_qc),
        "rep_resumen": rep["resumen"], "rep_muestras": rep["por_muestra"], "rep_detalle": rep["detalle"],
    }
    if len(dfs["hallazgos"]):
        dfs["hallazgos"]["_o"] = dfs["hallazgos"]["Severidad"].map(SEV_ORDEN)
        dfs["hallazgos"] = dfs["hallazgos"].sort_values(["_o", "PELIM", "Muestra"]).drop(columns="_o").reset_index(drop=True)
    # recálculo de ausentes por PELIM
    if len(dfs["pelim"]):
        fa = dfs["faltantes"].groupby("PELIM").size() if len(dfs["faltantes"]) else pd.Series(dtype=int)
        dfs["pelim"]["Ausentes en CSV"] = dfs["pelim"]["PELIM (nombre)"].map(lambda p: int(fa.get(p, 0)))
    return dfs


def kpis(dfs, cfg=CONFIG):
    mu, de, sl, pe = dfs["muestras"], dfs["detalle"], dfs["sobrelim"], dfs["pelim"]
    n = len(mu)
    ok_pelim = int((mu["Estado PELIM"] == "OK").sum()) if n else 0
    disc_states = ["DISCREPANCIA", "MA402 NO APLICADO", "VACÍO EN MAESTRO"]
    return {
        "archivos": len(pe),
        "excluidos": int(pe["Estado"].astype(str).str.startswith("EXCLUIDO").sum()) if len(pe) else 0,
        "pelim_validos": int(((pe["Existe en maestro (col. S)"] == "SÍ") & (~pe["Estado"].astype(str).str.startswith("EXCLUIDO"))).sum()) if len(pe) else 0,
        "muestras": n,
        "muestras_unicas": int(mu["Muestra"].nunique()) if n else 0,
        "rep_codigos": len(dfs.get("rep_muestras", [])),
        "rep_identicos": int(dfs["rep_muestras"]["Resultados idénticos"].eq("SÍ").sum()) if len(dfs.get("rep_muestras", [])) else 0,
        "rep_distintos": int(dfs["rep_muestras"]["Resultados idénticos"].eq("NO").sum()) if len(dfs.get("rep_muestras", [])) else 0,
        "rep_conflictos": int(dfs["rep_muestras"]["Clasificación"].str.startswith("CONFLICTO").sum()) if len(dfs.get("rep_muestras", [])) else 0,
        "encontradas": int((mu["Estado muestra"] != "NO ENCONTRADA").sum()) if n else 0,
        "no_encontradas": int((mu["Estado muestra"] == "NO ENCONTRADA").sum()) if n else 0,
        "pct_pelim": round(100 * ok_pelim / n, 2) if n else 0,
        "muestras_ok": int((mu["Estado muestra"] == "OK").sum()) if n else 0,
        "pct_muestras_ok": round(100 * float((mu["Estado muestra"] == "OK").sum()) / n, 2) if n else 0,
        "valores": len(de),
        "valores_ok": int((de["Estado"] == "OK").sum()) if len(de) else 0,
        "discrepancias": int(de["Estado"].isin(disc_states).sum()) if len(de) else 0,
        "muestras_con_disc": int((mu["N° discrepancias"] > 0).sum()) if n else 0,
        "sobrelimites": len(sl),
        "sl_ok": int((sl["Conforme"] == "SÍ").sum()) if len(sl) else 0,
        "sl_error": int((sl["Conforme"] == "NO").sum()) if len(sl) else 0,
        "duplicados": len(dfs["duplicados"]),
        "ausentes": len(dfs["faltantes"]),
        "hallazgos": len(dfs["hallazgos"]),
        "criticos": int((dfs["hallazgos"]["Severidad"] == "CRÍTICA").sum()) if len(dfs["hallazgos"]) else 0,
    }



# ============================================================================
#  PASO FINAL · COBERTURA DEL MAESTRO Y METADATOS DEL CERTIFICADO
#  ¿Qué información de BATCH LAB quedó sin validar contra un certificado?
# ============================================================================
def _txt(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return re.sub(r"\s+", " ", str(v)).strip()


def _fecha(v):
    if v is None or (isinstance(v, float) and math.isnan(v)) or _txt(v) == "":
        return None
    if isinstance(v, (dt.datetime, dt.date, pd.Timestamp)):
        return pd.Timestamp(v).date()
    try:
        return pd.to_datetime(str(v).strip(), dayfirst=True, errors="coerce").date()
    except Exception:
        return None


def cobertura_maestro(maestro, dfs, cfg=CONFIG):
    EL = cfg["elementos"]
    mu, pe = dfs["muestras"], dfs["pelim"]
    validos = pe[~pe["Estado"].astype(str).str.startswith("EXCLUIDO")] if len(pe) else pe
    pelims_cargados = set(validos["PELIM (nombre)"].dropna()) - {""} if len(validos) else set()
    meta_cert = {r["PELIM (nombre)"]: r for r in validos.to_dict("records")} if len(validos) else {}
    validadas = set(zip(mu["Muestra"], mu["PELIM archivo"])) if len(mu) else set()
    cod_validados = set(mu["Muestra"]) if len(mu) else set()
    faltantes = set(dfs["faltantes"]["Muestra"]) if len(dfs["faltantes"]) else set()

    tiene_leyes = maestro[EL].notna().any(axis=1)
    filas, meta_rows = [], []
    for i, r in maestro.iterrows():
        ps, cod = r["pelims"], r["codigo"]
        con_leyes = bool(tiene_leyes.loc[i])
        if not cod:
            est = "SIN CÓDIGO DE MUESTRA"
        elif any((cod, p) in validadas for p in ps):
            est = "VALIDADA"
        elif cod in cod_validados:
            est = "VALIDADA CON OTRO PELIM"
        elif not ps and not con_leyes:
            est = "PENDIENTE DE RESULTADOS"
        elif not ps and con_leyes:
            est = "LEYES SIN PELIM"
        elif ps and not con_leyes:
            est = "PELIM SIN LEYES"
        elif ps & pelims_cargados:
            est = "AUSENTE EN SU CERTIFICADO"
        else:
            est = "PELIM SIN CERTIFICADO CARGADO"
        filas.append(est)
        # ---- metadatos del certificado vs. maestro
        for p in ps & pelims_cargados:
            c = meta_cert[p]
            comp = [("DispatchNo", _txt(r["despacho"]).upper(), _txt(c.get("Despacho")).upper()),
                    ("Fecha recepción", _fecha(r["f_recepcion"]), _fecha(c.get("F. recepción"))),
                    ("Fecha finalización", _fecha(r["f_final"]), _fecha(c.get("F. finalización"))),
                    ("Proyecto", _txt(r["proyecto"]).upper(), _txt(c.get("Proyecto")).upper())]
            for campo, vm, vc in comp:
                if not vc:
                    continue
                if not vm:
                    st = "VACÍO EN MAESTRO"
                elif vm != vc:
                    st = "DIFERENTE"
                else:
                    continue
                meta_rows.append({"PELIM": p, "Campo": campo, "Valor certificado": str(vc), "Valor maestro": str(vm or ""),
                                  "Estado": st, "Muestra": cod, "Fila Excel": r["fila_excel"]})
    cov = maestro[["fila_excel", "batch", "hole", "desde", "hasta", "qc", "codigo", "pelim", "despacho"]].copy()
    cov.columns = ["Fila Excel", "Batch", "Sondaje", "Desde", "Hasta", "Qc", "Codigo_Lab", "PELIM (col. S)", "DispatchNo"]
    cov["Estado cobertura"] = filas
    cov["Tiene leyes"] = np.where(tiene_leyes, "SÍ", "NO")

    orden = ["VALIDADA", "VALIDADA CON OTRO PELIM", "AUSENTE EN SU CERTIFICADO", "PELIM SIN CERTIFICADO CARGADO",
             "PELIM SIN LEYES", "LEYES SIN PELIM", "PENDIENTE DE RESULTADOS", "SIN CÓDIGO DE MUESTRA"]
    desc = {
        "VALIDADA": "Leyes contrastadas contra su certificado CSV (las diferencias se listan en Hallazgos)",
        "VALIDADA CON OTRO PELIM": "Contrastada, pero registrada con un PELIM distinto al del certificado",
        "AUSENTE EN SU CERTIFICADO": "Su PELIM fue cargado pero la muestra no figura en el CSV",
        "PELIM SIN CERTIFICADO CARGADO": "Tiene PELIM y leyes, pero falta cargar su CSV → no validada",
        "PELIM SIN LEYES": "Tiene PELIM pero no tiene leyes en el maestro",
        "LEYES SIN PELIM": "Tiene leyes pero no tiene PELIM (columna S vacía) → origen no trazable",
        "PENDIENTE DE RESULTADOS": "Sin PELIM ni leyes: muestra despachada/pendiente de laboratorio",
        "SIN CÓDIGO DE MUESTRA": "Fila sin Codigo_Lab (columna K)",
    }
    resumen = []
    for e in orden:
        sub = cov[cov["Estado cobertura"] == e]
        if e in ("VALIDADA",) or len(sub):
            resumen.append({"Estado cobertura": e, "Filas": len(sub), "% del maestro": round(100 * len(sub) / max(len(cov), 1), 2),
                            "ASSAY": int((sub["Qc"] == "ASSAY").sum()), "Controles QC": int((sub["Qc"] != "ASSAY").sum()),
                            "Descripción": desc[e]})
    res_df = pd.DataFrame(resumen)
    por_qc = cov.pivot_table(index="Qc", columns="Estado cobertura", values="Fila Excel", aggfunc="count", fill_value=0)
    por_qc = por_qc[[c for c in orden if c in por_qc.columns]].reset_index()

    # PELIM sin certificado cargado
    sc = cov[cov["Estado cobertura"] == "PELIM SIN CERTIFICADO CARGADO"]
    pel_rows = []
    for p in sorted({q for ps in maestro.loc[sc.index, "pelims"] for q in ps} - pelims_cargados):
        idx = [i for i in sc.index if p in maestro.at[i, "pelims"]]
        g = maestro.loc[idx]
        pel_rows.append({"PELIM faltante": p, "Muestras en maestro": len(g),
                         "ASSAY": int((g["qc"] == "ASSAY").sum()), "Controles QC": int((g["qc"] != "ASSAY").sum()),
                         "DispatchNo": ", ".join(sorted({_txt(x) for x in g["despacho"] if _txt(x)})),
                         "Proyecto": ", ".join(sorted({_txt(x) for x in g["proyecto"] if _txt(x)})),
                         "F. finalización": ", ".join(sorted({str(_fecha(x)) for x in g["f_final"] if _fecha(x)})),
                         "Sondajes": ", ".join(sorted({_txt(x) for x in g["hole"] if _txt(x)}))[:200],
                         "Filas Excel": f"{g['fila_excel'].min()}–{g['fila_excel'].max()}",
                         "Acción": "Cargar el CSV del certificado para validar sus leyes"})
    pel_df = pd.DataFrame(pel_rows)

    # Pendientes de resultados agrupados por Batch y sondaje
    pend = cov[cov["Estado cobertura"] == "PENDIENTE DE RESULTADOS"]
    pend_rows = []
    for (b, h), g in pend.groupby([pend["Batch"].map(_txt), pend["Sondaje"].map(_txt)], sort=True):
        pend_rows.append({"Batch": b, "Sondaje": h, "Muestras pendientes": len(g),
                          "ASSAY": int((g["Qc"] == "ASSAY").sum()), "Controles QC": int((g["Qc"] != "ASSAY").sum()),
                          "Desde (m)": g["Desde"].min(), "Hasta (m)": g["Hasta"].max(),
                          "Codigo_Lab inicial": g["Codigo_Lab"].iloc[0], "Codigo_Lab final": g["Codigo_Lab"].iloc[-1],
                          "DispatchNo": ", ".join(sorted({_txt(x) for x in g["DispatchNo"] if _txt(x)})) or "—",
                          "Filas Excel": f"{g['Fila Excel'].min()}–{g['Fila Excel'].max()}"})
    pend_df = pd.DataFrame(pend_rows)

    # Metadatos: resumen por PELIM y campo
    md = pd.DataFrame(meta_rows)
    if len(md):
        md_res = (md.groupby(["PELIM", "Campo", "Valor certificado", "Valor maestro", "Estado"])
                    .agg(Muestras=("Muestra", "count"), Filas=("Fila Excel", lambda x: f"{min(x)}–{max(x)}")).reset_index())
    else:
        md_res = pd.DataFrame(columns=["PELIM", "Campo", "Valor certificado", "Valor maestro", "Estado", "Muestras", "Filas"])
    campos_ok = []
    for p in sorted(pelims_cargados):
        for campo in ["DispatchNo", "Fecha recepción", "Fecha finalización", "Proyecto"]:
            bad = md_res[(md_res["PELIM"] == p) & (md_res["Campo"] == campo)] if len(md_res) else md_res
            campos_ok.append({"PELIM": p, "Campo": campo, "Estado": "OK" if bad.empty else bad["Estado"].iloc[0]})
    md_ctrl = pd.DataFrame(campos_ok)
    md_piv = md_ctrl.pivot(index="PELIM", columns="Campo", values="Estado").reset_index() if len(md_ctrl) else md_ctrl
    if len(md_piv):
        md_piv = md_piv[["PELIM", "DispatchNo", "Fecha recepción", "Fecha finalización", "Proyecto"]]

    # Hallazgos del paso final (agregados)
    hall = []
    for r in pel_rows:
        hall.append({"Severidad": "ALTA", "Tipo": "PELIM sin certificado cargado", "Archivo": "Maestro", "PELIM": r["PELIM faltante"],
                     "Muestra": "", "Elemento": "", "Valor CSV": "", "Valor Maestro": r["Muestras en maestro"],
                     "Detalle": f"{r['Muestras en maestro']} muestras con leyes sin validar · filas {r['Filas Excel']}"})
    for r in md_res.to_dict("records") if len(md_res) else []:
        hall.append({"Severidad": "MEDIA", "Tipo": f"Metadato {r['Campo']}", "Archivo": "Maestro", "PELIM": r["PELIM"],
                     "Muestra": "", "Elemento": "", "Valor CSV": r["Valor certificado"], "Valor Maestro": r["Valor maestro"],
                     "Detalle": f"{r['Estado']} en {r['Muestras']} muestras (filas {r['Filas']})"})
    for e, sev in (("LEYES SIN PELIM", "ALTA"), ("PELIM SIN LEYES", "MEDIA"), ("SIN CÓDIGO DE MUESTRA", "MEDIA")):
        n = int((cov["Estado cobertura"] == e).sum())
        if n:
            hall.append({"Severidad": sev, "Tipo": e.capitalize(), "Archivo": "Maestro", "PELIM": "", "Muestra": "", "Elemento": "",
                         "Valor CSV": "", "Valor Maestro": n, "Detalle": desc[e]})

    n_val = int(cov["Estado cobertura"].isin(["VALIDADA", "VALIDADA CON OTRO PELIM"]).sum())
    con_res = int((cov["Tiene leyes"] == "SÍ").sum())
    k = {"filas_maestro": len(cov), "filas_validadas": n_val,
         "pct_maestro_validado": round(100 * n_val / max(len(cov), 1), 2),
         "filas_con_leyes": con_res, "pct_leyes_validadas": round(100 * n_val / max(con_res, 1), 2),
         "pelim_maestro": len(set().union(*maestro["pelims"])) if len(maestro) else 0,
         "pelim_sin_cert": len(pel_df), "muestras_sin_cert": int(pel_df["Muestras en maestro"].sum()) if len(pel_df) else 0,
         "pendientes_lab": int((cov["Estado cobertura"] == "PENDIENTE DE RESULTADOS").sum()),
         "leyes_sin_pelim": int((cov["Estado cobertura"] == "LEYES SIN PELIM").sum()),
         "metadatos_obs": int(md_res["Muestras"].sum()) if len(md_res) else 0,
         "pelim_metadatos_obs": int(md_res["PELIM"].nunique()) if len(md_res) else 0}
    return {"cov_resumen": res_df, "cov_qc": por_qc, "cov_pelim": pel_df, "cov_pend": pend_df,
            "cov_detalle": cov, "meta_ctrl": md_piv, "meta_obs": md_res, "cov_hallazgos": pd.DataFrame(hall), "kcov": k}



# ============================================================================
#  DUPLICADOS POR CÓDIGO DE MUESTRA (columna A del CSV)
#  El laboratorio entrega un mismo PELIM / resultado en varios CSV (formatos .csv y
#  _CSV_Chinalco, Subjob, sub-trabajos .a/.r, re-envíos). El nombre del archivo NO define
#  el duplicado: lo define el código de muestra repetido y la comparación de sus leyes.
# ============================================================================
def _firma(reg, cfg=CONFIG):
    """Leyes MA405/MA402 de un registro: {clave: (tipo, valor, decimales, texto)}"""
    out = {}
    for k, v in reg["valores"].items():
        if k == "WGT" or v["tipo"] in ("VACIO", "TEXTO"):
            continue
        out[k] = (v["tipo"], v["valor"], v["dec"], v["raw"])
    return out


def _iguales(a, b):
    if a[0] != b[0]:
        return False
    if a[1] is None or b[1] is None:
        return a[1] == b[1]
    dec = min(x for x in (a[2], b[2]) if x is not None) if (a[2] is not None or b[2] is not None) else 6
    return abs(a[1] - b[1]) <= 0.5 * 10 ** (-dec) + 1e-9


def _final_esperado(f, el, cfg=CONFIG):
    """Valor que debería estar en el maestro según las reglas MA405/MA402/<LD."""
    v5 = f.get(f"{cfg['metodo_base']}_{el}")
    v2 = f.get(f"{cfg['metodo_sobrelimite']}_{el}")
    if not v5:
        return None, None
    if v5[0] == "SL":
        return (v2[1], v2[2]) if v2 else (None, None)
    if v5[0] == "BLD":
        return v5[1] * cfg["factor_bajo_ld"], 6
    return v5[1], v5[2]


def analizar_muestras_repetidas(certificados, maestro=None, cfg=CONFIG):
    EL = cfg["elementos"]
    occ = defaultdict(list)
    for c in certificados:
        pel = extraer_pelim(c["nombre"])[1] or norm_pelim(c["meta"].get("LABJOBNO")) or ""
        ubic = (c.get("carpeta") + "/" if c.get("carpeta") else "") + c["nombre"]
        for r in c["registros"]:
            if r["tipo_fila"] == "MUESTRA":
                occ[r["codigo"]].append({"archivo": ubic, "pelim": pel, "linea": r["linea"], "f": _firma(r, cfg)})
    m_idx = {}
    if maestro is not None:
        for r in maestro.itertuples(index=False):
            if r.codigo and r.codigo not in m_idx:
                m_idx[r.codigo] = r

    filas, det = [], []
    for cod, lst in occ.items():
        if len(lst) < 2:
            continue
        pels = sorted({o["pelim"] for o in lst})
        raices = {p.split(".")[0] for p in pels}
        ref = lst[0]["f"]
        dif = set()
        for o in lst[1:]:
            for k in set(ref) & set(o["f"]):
                if not _iguales(ref[k], o["f"][k]):
                    dif.add(k)
        # elementos con diferencia (en términos de ley final)
        els_dif = sorted({k.split("_", 1)[1] for k in dif}, key=lambda e: EL.index(e) if e in EL else 99)
        iguales = not dif
        # ¿qué versión está cargada en el maestro?
        mr = m_idx.get(cod)
        coinciden = []
        for o in lst:
            o["maestro"] = ""
            if mr is None:
                continue
            ok, n = True, 0
            for el in EL:
                esp, dec = _final_esperado(o["f"], el, cfg)
                mv = getattr(mr, el)
                if esp is None:
                    continue
                n += 1
                if mv is None or (isinstance(mv, float) and math.isnan(mv)) or abs(mv - esp) > _tol(dec, cfg):
                    ok = False
            o["maestro"] = "SÍ" if (ok and n) else "NO"
            if ok and n:
                coinciden.append(f"{o['pelim']} ({os.path.basename(o['archivo'])})")
        if iguales and len(pels) == 1:
            cl, sev = "Copia idéntica · mismo PELIM en varios CSV", "INFO"
        elif iguales and len(raices) == 1:
            cl, sev = "Re-entrega idéntica · sub-trabajo (.a/.b/.c/.r)", "INFO"
        elif iguales:
            cl, sev = "Mismo resultado reportado en PELIM distintos", "BAJA"
        elif len(raices) == 1 and len(pels) > 1 and len({o["pelim"] for o in lst if any(k in dif for k in o["f"])}) > 1:
            cl, sev = "Re-ensaye con resultado distinto · sub-trabajo", "MEDIA"
        else:
            cl, sev = "CONFLICTO · mismo código con resultados distintos", "ALTA"
        if not iguales and mr is not None and not coinciden:
            sev = "CRÍTICA"
            cl += " · el maestro no coincide con ninguna versión"
        mb = cfg["metodo_base"]
        valores = " | ".join(
            f"{o['pelim']}: " + ", ".join(f"{e} " + o["f"][f"{mb}_{e}"][3]
                                        for e in (els_dif or EL[:1]) if f"{cfg['metodo_base']}_{e}" in o["f"])
            for o in lst) if not iguales else ""
        filas.append({"Muestra": cod, "N° CSV": len(lst), "N° PELIM": len(pels), "PELIM": ", ".join(pels),
                      "Resultados idénticos": "SÍ" if iguales else "NO", "Elementos con diferencia": ", ".join(els_dif),
                      "Clasificación": cl, "Severidad": sev,
                      "Versión en maestro": "; ".join(coinciden) if mr is not None else "",
                      "Valores por CSV": valores, "Archivos": " | ".join(o["archivo"] for o in lst)})
        for o in lst:
            d = {"Muestra": cod, "Archivo": o["archivo"], "PELIM": o["pelim"], "Línea CSV": o["linea"]}
            for el in EL:
                v5 = o["f"].get(f"{cfg['metodo_base']}_{el}")
                v2 = o["f"].get(f"{cfg['metodo_sobrelimite']}_{el}")
                d[f"{el} MA405"] = v5[3] if v5 else ""
                if v2:
                    d[f"{el} MA402"] = v2[3]
            d["Coincide con maestro"] = o["maestro"]
            d["Clasificación"] = cl
            det.append(d)
    por = pd.DataFrame(filas, columns=["Muestra", "N° CSV", "N° PELIM", "PELIM", "Resultados idénticos", "Elementos con diferencia",
                                       "Clasificación", "Severidad", "Versión en maestro", "Valores por CSV", "Archivos"])
    if len(por):
        por["_o"] = por["Severidad"].map(SEV_ORDEN)
        por = por.sort_values(["_o", "PELIM", "Muestra"]).drop(columns="_o").reset_index(drop=True)
    detd = pd.DataFrame(det)
    if len(detd):
        cols = ["Muestra", "Archivo", "PELIM", "Línea CSV"] + [c for el in EL for c in (f"{el} MA405", f"{el} MA402") if c in detd.columns] + ["Coincide con maestro", "Clasificación"]
        detd = detd[cols].sort_values(["Muestra", "PELIM", "Archivo"]).reset_index(drop=True)
    total = len(occ)
    res = []
    if len(por):
        for (cl, sev), g in por.groupby(["Clasificación", "Severidad"]):
            res.append({"Clasificación": cl, "Severidad": sev, "Códigos de muestra": len(g),
                        "% de códigos únicos": round(100 * len(g) / max(total, 1), 2),
                        "Registros (filas CSV)": int(g["N° CSV"].sum())})
    resumen = pd.DataFrame(res, columns=["Clasificación", "Severidad", "Códigos de muestra", "% de códigos únicos", "Registros (filas CSV)"])
    if len(resumen):
        resumen["_o"] = resumen["Severidad"].map(SEV_ORDEN)
        resumen = resumen.sort_values(["_o", "Códigos de muestra"], ascending=[True, False]).drop(columns="_o").reset_index(drop=True)
    cab = pd.DataFrame([{"Clasificación": "TOTAL códigos únicos en los CSV", "Severidad": "", "Códigos de muestra": total,
                         "% de códigos únicos": 100.0, "Registros (filas CSV)": sum(len(v) for v in occ.values())},
                        {"Clasificación": "Códigos en un solo CSV", "Severidad": "", "Códigos de muestra": total - len(por),
                         "% de códigos únicos": round(100 * (total - len(por)) / max(total, 1), 2), "Registros (filas CSV)": total - len(por)},
                        {"Clasificación": "Códigos repetidos en 2 o más CSV", "Severidad": "", "Códigos de muestra": len(por),
                         "% de códigos únicos": round(100 * len(por) / max(total, 1), 2), "Registros (filas CSV)": int(por["N° CSV"].sum()) if len(por) else 0}])
    resumen = pd.concat([cab, resumen], ignore_index=True)
    return {"por_muestra": por, "detalle": detd, "resumen": resumen}

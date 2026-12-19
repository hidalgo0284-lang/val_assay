# -*- coding: utf-8 -*-
from .validacion import *  # noqa: F401,F403
from .reportes import *  # noqa: F401,F403
from .reportes import _hoja
# ============================================================================
#  EXTRACCIÓN MASIVA DE CSV DESDE ZIP  →  carpeta csv_acumulados
#  · recorre todas las subcarpetas y ZIP anidados
#  · limpia nombres (espacios / NBSP invisibles, extensión .CSV → .csv)
#  · detecta duplicados de nombre (dentro del ZIP y contra lo ya acumulado)
#  · compara contenido por MD5: idéntico vs. DIFERENTE
# ============================================================================
import zipfile, hashlib, unicodedata, shutil


def _decodificar_nombre(info):
    """Corrige nombres de ZIP creados en Windows sin bandera UTF-8."""
    n = info.filename
    if info.flag_bits & 0x800:
        return n
    try:
        raw = n.encode("cp437")
    except UnicodeEncodeError:
        return n
    for enc in ("utf-8", "cp1252", "cp850"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return n


def limpiar_nombre_csv(nombre):
    """'PELIM2601049\\u00a0.CSV' → 'PELIM2601049.csv'"""
    base = os.path.basename(nombre.replace("\\", "/"))
    base = unicodedata.normalize("NFC", base)
    for ch in ("\u00a0", "\u200b", "\u2007", "\u202f", "\ufeff"):
        base = base.replace(ch, " ")
    stem, ext = os.path.splitext(base)
    stem = re.sub(r"\s+", " ", stem).strip().strip(".")
    stem = re.sub(r'[<>:"/\\|?*]', "_", stem)
    return f"{stem}{ext.lower().strip()}"


def _md5(b):
    return hashlib.md5(b).hexdigest()


def _iterar_csv_zip(zf, prefijo=""):
    """Genera (ruta_en_zip, nombre_original, bytes, fecha) de todos los CSV, incluso en ZIP anidados."""
    for info in zf.infolist():
        if info.is_dir():
            continue
        nombre = _decodificar_nombre(info)
        partes = nombre.replace("\\", "/").split("/")
        if any(p.startswith("__MACOSX") for p in partes) or partes[-1].startswith("._"):
            continue
        low = nombre.lower().strip()
        fecha = dt.datetime(*info.date_time) if info.date_time[0] >= 1980 else None
        if low.endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(zf.read(info))) as zz:
                    yield from _iterar_csv_zip(zz, prefijo + nombre + " » ")
            except zipfile.BadZipFile:
                continue
        elif low.rstrip("\u00a0 ").endswith(".csv"):
            yield prefijo + nombre, partes[-1], zf.read(info), fecha


def extraer_csv_de_zip(rutas_zip, carpeta_base, nombre_carpeta="csv_acumulados", log=print):
    """Extrae todos los CSV de uno o varios ZIP a <carpeta_base>/csv_acumulados.
    El primer archivo de cada nombre queda en la carpeta principal; las demás
    ocurrencias van a csv_acumulados/_duplicados_nombre/ y se reportan."""
    if isinstance(rutas_zip, (str, os.PathLike)):
        rutas_zip = [rutas_zip]
    destino = os.path.join(carpeta_base, nombre_carpeta)
    dir_dup = os.path.join(destino, "_duplicados_nombre")
    os.makedirs(destino, exist_ok=True)
    ahora = dt.datetime.now(dt.timezone(dt.timedelta(hours=-5)))
    sello = ahora.strftime("%Y%m%d_%H%M%S")

    # Inventario previo de la carpeta acumulada (corridas anteriores)
    previos = {}
    for f in os.listdir(destino):
        p = os.path.join(destino, f)
        if os.path.isfile(p) and f.lower().endswith(".csv"):
            with open(p, "rb") as fh:
                previos[f.lower()] = {"archivo": f, "md5": _md5(fh.read()), "origen": "csv_acumulados (corrida anterior)"}

    inventario, ocurrencias = [], defaultdict(list)
    conservados = {}  # clave → dict(archivo, md5, origen)
    conservados.update(previos)
    n_nuevos = n_omitidos = 0
    certs_todos = []
    for rz in rutas_zip:
        nombre_zip = os.path.basename(rz)
        log(f"▸ Leyendo {nombre_zip} …")
        with zipfile.ZipFile(rz) as zf:
            for ruta_int, original, datos, fecha in _iterar_csv_zip(zf):
                limpio = limpiar_nombre_csv(original)
                clave = limpio.lower()
                h = _md5(datos)
                carpeta_zip = os.path.dirname(ruta_int.replace("\\", "/"))
                try:   # análisis por código de muestra: TODOS los CSV del ZIP, también los de nombre repetido
                    c = leer_csv_lab(datos, limpio)
                    c["carpeta"] = carpeta_zip
                    certs_todos.append(c)
                except Exception:
                    pass
                reg = {"ZIP": nombre_zip, "Carpeta en ZIP": carpeta_zip, "Nombre original": original,
                       "Nombre normalizado": limpio, "Nombre corregido": "SÍ" if limpio != original else "NO",
                       "Tamaño (bytes)": len(datos), "Fecha en ZIP": fecha, "MD5": h}
                ocurrencias[clave].append(reg)
                if clave not in conservados:
                    with open(os.path.join(destino, limpio), "wb") as f:
                        f.write(datos)
                    conservados[clave] = {"archivo": limpio, "md5": h, "origen": f"{nombre_zip} › {carpeta_zip}"}
                    reg["Acción"] = "Extraído a csv_acumulados"
                    reg["Archivo resultante"] = limpio
                    n_nuevos += 1
                elif clave in previos and previos[clave]["md5"] == h and not any(
                        o.get("Acción", "").startswith("Extraído") for o in ocurrencias[clave][:-1]):
                    reg["Acción"] = "Ya existía idéntico en csv_acumulados (omitido)"
                    reg["Archivo resultante"] = previos[clave]["archivo"]
                    n_omitidos += 1
                else:
                    ref = conservados[clave]
                    igual = ref["md5"] == h
                    os.makedirs(dir_dup, exist_ok=True)
                    stem, ext = os.path.splitext(limpio)
                    nuevo = None
                    for ex in sorted(os.listdir(dir_dup)):          # ¿esta versión ya fue guardada antes?
                        if ex.lower().startswith(stem.lower() + "__dup"):
                            with open(os.path.join(dir_dup, ex), "rb") as fh:
                                if _md5(fh.read()) == h:
                                    nuevo = ex
                                    break
                    if nuevo is None:
                        k = 2
                        while os.path.exists(os.path.join(dir_dup, f"{stem}__dup{k}{ext}")):
                            k += 1
                        nuevo = f"{stem}__dup{k}{ext}"
                        with open(os.path.join(dir_dup, nuevo), "wb") as f:
                            f.write(datos)
                    reg["Acción"] = ("Duplicado idéntico → _duplicados_nombre" if igual
                                     else "Duplicado con CONTENIDO DIFERENTE → _duplicados_nombre")
                    reg["Archivo resultante"] = f"_duplicados_nombre/{nuevo}"
                    reg["Comparado contra"] = f"{ref['archivo']} ({ref['origen']})"
                inventario.append(reg)

    # Resumen de duplicados de nombre
    dup_rows, det_rows = [], []
    for clave, regs_all in ocurrencias.items():
        regs = [r for r in regs_all if not r["Acción"].startswith("Ya existía")]
        prev = clave in previos
        total = len(regs) + (1 if prev else 0)
        if total < 2:
            continue
        md5s = {r["MD5"] for r in regs} | ({previos[clave]["md5"]} if prev else set())
        ubic = ([f"csv_acumulados (corrida anterior)"] if prev else []) + \
               [f"{r['ZIP']} › {r['Carpeta en ZIP']}" for r in regs]
        dup_rows.append({
            "Nombre de archivo": conservados[clave]["archivo"],
            "PELIM": extraer_pelim(conservados[clave]["archivo"])[1] or "",
            "Ocurrencias": total,
            "Versiones de contenido distintas": len(md5s),
            "Diagnóstico": "Contenido IDÉNTICO (copia redundante)" if len(md5s) == 1 else "CONTENIDO DIFERENTE – revisar versión válida",
            "Severidad": "MEDIA" if len(md5s) == 1 else "CRÍTICA",
            "Archivo conservado en csv_acumulados": conservados[clave]["archivo"],
            "Origen del conservado": conservados[clave]["origen"],
            "Ubicaciones": " | ".join(ubic),
        })
        for r in regs:
            det_rows.append({"Nombre de archivo": conservados[clave]["archivo"], **{k: r.get(k, "") for k in
                             ["ZIP", "Carpeta en ZIP", "Nombre original", "Tamaño (bytes)", "Fecha en ZIP", "MD5", "Acción", "Archivo resultante"]}})
    rep = analizar_muestras_repetidas(certs_todos) if certs_todos else {"por_muestra": pd.DataFrame(), "detalle": pd.DataFrame(), "resumen": pd.DataFrame()}
    df_dup = pd.DataFrame(dup_rows)
    if len(df_dup):
        df_dup = df_dup.sort_values(["Versiones de contenido distintas", "Nombre de archivo"], ascending=[False, True]).reset_index(drop=True)
    df_det = pd.DataFrame(det_rows)
    df_inv = pd.DataFrame(inventario)
    df_ren = df_inv[df_inv["Nombre corregido"] == "SÍ"][["ZIP", "Carpeta en ZIP", "Nombre original", "Nombre normalizado", "Acción"]].copy() if len(df_inv) else pd.DataFrame()
    if len(df_ren):
        df_ren["Nombre original"] = df_ren["Nombre original"].map(lambda s: s.replace("\u00a0", "⍽").replace(" .", "␠."))
        df_ren.insert(3, "Observación", "Espacio / NBSP invisible o extensión en mayúsculas")

    res = {"carpeta": destino, "total_csv_zip": len(inventario), "extraidos": n_nuevos,
           "previos": len(previos), "omitidos": n_omitidos, "nombres_duplicados": len(df_dup),
           "dup_identicos": int((df_dup["Versiones de contenido distintas"] == 1).sum()) if len(df_dup) else 0,
           "dup_diferentes": int((df_dup["Versiones de contenido distintas"] > 1).sum()) if len(df_dup) else 0,
           "renombrados": len(df_ren), "reporte": None,
           "rep_codigos": len(rep["por_muestra"]),
           "rep_identicos": int((rep["por_muestra"]["Resultados idénticos"] == "SÍ").sum()) if len(rep["por_muestra"]) else 0,
           "rep_distintos": int((rep["por_muestra"]["Resultados idénticos"] == "NO").sum()) if len(rep["por_muestra"]) else 0,
           "csv": sorted(os.path.join(destino, f) for f in os.listdir(destino) if f.lower().endswith(".csv"))}

    log(f"  CSV encontrados en ZIP: {res['total_csv_zip']} · extraídos nuevos: {res['extraidos']} · "
        f"idénticos ya acumulados (omitidos): {res['omitidos']} · total en csv_acumulados: {len(res['csv'])}")
    if res["renombrados"]:
        log(f"  Nombres corregidos (espacios/NBSP/extensión): {res['renombrados']}")
    log(f"◆ Muestras (col. A) repetidas en 2+ CSV: {res['rep_codigos']:,} · idénticas: {res['rep_identicos']:,} · "
        f"con resultados distintos: {res['rep_distintos']:,}")
    if len(df_dup) or res["rep_codigos"]:
        ruta = os.path.join(carpeta_base, f"Reporte_Duplicados_CSV_{sello}.xlsx")
        meta = {"fecha": ahora.strftime("%d/%m/%Y %H:%M")}
        wb = Workbook(); wb.remove(wb.active)
        ws = wb.create_sheet("Resumen")
        ws["A1"] = "REPORTE DE DUPLICADOS · EXTRACCIÓN DE CERTIFICADOS CSV"
        ws["A1"].font = Font(bold=True, size=14, color=AZUL)
        ws["A2"] = f"ZIP: {', '.join(os.path.basename(z) for z in rutas_zip)}  ·  Generado: {meta['fecha']}"
        ws["A2"].font = Font(italic=True, color="666666")
        filas = [("CSV encontrados en el/los ZIP", res["total_csv_zip"]),
                 ("CÓDIGOS DE MUESTRA (col. A) repetidos en 2+ CSV", res["rep_codigos"]),
                 ("  · con resultados idénticos", res["rep_identicos"]),
                 ("  · con resultados DISTINTOS", res["rep_distintos"]), ("CSV extraídos a csv_acumulados", res["extraidos"]),
                 ("CSV ya existentes (corridas anteriores)", res["previos"]),
                 ("CSV idénticos a los ya acumulados (omitidos)", res["omitidos"]), ("Total CSV únicos en csv_acumulados", len(res["csv"])),
                 ("Nombres duplicados", res["nombres_duplicados"]), ("  · con contenido idéntico", res["dup_identicos"]),
                 ("  · con contenido DIFERENTE", res["dup_diferentes"]), ("Nombres corregidos (NBSP / espacios / extensión)", res["renombrados"])]
        ws["A4"], ws["B4"] = "Indicador", "Valor"
        for c in (ws["A4"], ws["B4"]):
            c.fill, c.font, c.border = FILL_HDR, FONT_HDR, BORDER
        for i, (a, b) in enumerate(filas, 5):
            ws.cell(i, 1, a).border = BORDER
            c = ws.cell(i, 2, b); c.border = BORDER
            if "DIFERENTE" in a or "DISTINTOS" in a:
                c.fill = FILLS["err"] if b else FILLS["ok"]
        r = len(filas) + 7
        for i, t in enumerate([
            "CRITERIO PRINCIPAL: un duplicado es un CÓDIGO DE MUESTRA (columna A) que aparece en 2 o más CSV, sin importar el nombre del archivo.",
            "Se comparan sus leyes MA405/MA402: idénticas (copia / re-entrega) o DISTINTAS (re-ensaye o conflicto). Ver hojas Muestras_Repetidas y Repetidas_Detalle.",
            "Criterio secundario (archivos): mismo nombre tras normalizar (sin espacios/NBSP, sin distinguir mayúsculas).",
            "El contenido se compara por huella MD5: IDÉNTICO = copia redundante; DIFERENTE = existen versiones distintas del mismo certificado.",
            "La primera ocurrencia se conserva en csv_acumulados; las demás se guardan en csv_acumulados/_duplicados_nombre/ con sufijo __dupN.",
            "Solo los archivos de la carpeta principal se usan en la validación contra Assay_KPDI_Integral."], r):
            ws.cell(i, 1, t)
        ws.column_dimensions["A"].width = 58; ws.column_dimensions["B"].width = 14
        _hoja(wb, "Repetidas_Resumen", rep["resumen"], estado_cols=("Severidad",), anchos={"Clasificación": 62})
        pm = rep["por_muestra"]
        _hoja(wb, "Repetidas_con_diferencias", pm[pm["Resultados idénticos"] == "NO"] if len(pm) else pm,
              estado_cols=("Severidad", "Resultados idénticos"), anchos={"Clasificación": 50, "Valores por CSV": 70, "Archivos": 90})
        _hoja(wb, "Muestras_Repetidas", pm.drop(columns=["Versión en maestro"], errors="ignore"),
              estado_cols=("Severidad", "Resultados idénticos"), anchos={"Clasificación": 50, "Valores por CSV": 70, "Archivos": 90})
        _hoja(wb, "Repetidas_Detalle", rep["detalle"].drop(columns=["Coincide con maestro"], errors="ignore"), anchos={"Archivo": 60})
        _hoja(wb, "Duplicados_Nombre", df_dup, estado_cols=("Diagnóstico", "Severidad"), anchos={"Ubicaciones": 80, "Origen del conservado": 50})
        _hoja(wb, "Detalle_Ocurrencias", df_det, estado_cols=("Acción",), anchos={"Carpeta en ZIP": 50})
        _hoja(wb, "Nombres_Corregidos", df_ren)
        _hoja(wb, "Inventario_Extraccion", df_inv, estado_cols=("Acción",), anchos={"Carpeta en ZIP": 50})
        wb.save(ruta)
        res["reporte"] = ruta
        log(f"  Duplicados de nombre de archivo: {res['nombres_duplicados']} (idénticos: {res['dup_identicos']} · contenido diferente: {res['dup_diferentes']})")
        log(f"  Reporte: {os.path.basename(ruta)}")
    else:
        log("✔ Sin códigos de muestra repetidos ni duplicados de nombre")
    res["df_duplicados"], res["df_inventario"] = df_dup, df_inv
    return res


def empaquetar_csv_acumulados(carpeta_acumulada, carpeta_salida=None, reporte=None, log=print):
    """Comprime csv_acumulados en un ZIP descargable separando:
         01_CSV_CORRECTOS/    → un archivo único por nombre (los que se validan)
         02_CSV_DUPLICADOS/   → copias con nombre repetido (__dupN), para auditoría
       e incluye el reporte de duplicados de nombre y un LEEME.txt."""
    carpeta_salida = carpeta_salida or os.path.dirname(os.path.abspath(carpeta_acumulada))
    ahora = dt.datetime.now(dt.timezone(dt.timedelta(hours=-5)))
    ruta_zip = os.path.join(carpeta_salida, f"csv_acumulados_{ahora.strftime('%Y%m%d_%H%M%S')}.zip")
    dir_dup = os.path.join(carpeta_acumulada, "_duplicados_nombre")
    correctos = sorted(f for f in os.listdir(carpeta_acumulada)
                       if os.path.isfile(os.path.join(carpeta_acumulada, f)) and f.lower().endswith(".csv"))
    duplicados = sorted(f for f in os.listdir(dir_dup) if f.lower().endswith(".csv")) if os.path.isdir(dir_dup) else []
    leeme = "\r\n".join([
        "CSV ACUMULADOS - CERTIFICADOS DE LABORATORIO",
        f"Generado: {ahora.strftime('%d/%m/%Y %H:%M')} (hora Lima)",
        "",
        f"01_CSV_CORRECTOS  : {len(correctos)} archivos, uno por nombre. Son los que se validan contra Assay_KPDI_Integral.",
        f"02_CSV_DUPLICADOS : {len(duplicados)} copias cuyo nombre ya existía (sufijo __dupN).",
        "                    Revisar en el reporte si el contenido es IDÉNTICO (copia redundante) o DIFERENTE.",
        "",
        "Nombres con espacios/NBSP invisibles o extensión .CSV fueron normalizados; ver hoja Nombres_Corregidos.",
    ])
    with zipfile.ZipFile(ruta_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for f in correctos:
            z.write(os.path.join(carpeta_acumulada, f), f"01_CSV_CORRECTOS/{f}")
        for f in duplicados:
            z.write(os.path.join(dir_dup, f), f"02_CSV_DUPLICADOS/{f}")
        if reporte and os.path.exists(reporte):
            z.write(reporte, os.path.basename(reporte))
        z.writestr("LEEME.txt", leeme.encode("utf-8-sig"))
    log(f"📦 {os.path.basename(ruta_zip)}: {len(correctos)} correctos · {len(duplicados)} duplicados")
    return ruta_zip

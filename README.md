<p align="center">
  <img src="sivmcp/ui/assets/sivmcp.png" width="96" alt="SIVMCP">
</p>

<h1 align="center">SIVMCP</h1>
<p align="center"><b>Sistema Integrado de Validación · Minera Chinalco Perú S.A.</b><br>
QA/QC de ensayes de laboratorio MA405 / MA402 contra <code>Assay_KPDI_Integral</code> · Área de Geología</p>

<p align="center"><img src="docs/captura_sivmcp.png" alt="Centro de control de SIVMCP" width="100%"></p>

---

## ¿Qué hace?

SIVMCP es una aplicación de escritorio para Windows. Valida de forma masiva los certificados de laboratorio (CSV) contra la hoja **BATCH LAB** del archivo maestro y entrega un reporte gerencial y un Excel de auditoría técnica.

| Paso | Validación |
|---|---|
| **PELIM** | El código PELIM del nombre del CSV (incluye sub-trabajos `.a/.b/.c/.r`) se busca en la **columna S** y se contrasta con el encabezado del certificado. Reconoce celdas con varios PELIM. |
| **Cruce** | Código de muestra (columna A del CSV) contra la **columna K** (`Codigo_Lab`). |
| **MA405** | Cu, Ag, Mo, As, Zn. La tolerancia es ½ unidad del último decimal reportado y los valores `<LD` deben estar cargados como LD × 0.5. |
| **MA402** | Todo `>LS` de MA405 debe estar reemplazado por el re-ensaye MA402. Si el maestro conserva el límite (1.000) el hallazgo es **crítico**. |
| **Duplicados** | Criterio principal: **código de muestra (columna A) repetido en 2+ CSV**, sin importar el nombre del archivo. Se comparan sus leyes (idénticas o distintas) y se indica qué versión está en el maestro. También: PELIM en otro formato y códigos repetidos en la columna K. |
| **Paso final** | Cobertura del maestro: PELIM sin certificado, muestras pendientes de laboratorio, leyes sin PELIM y metadatos (`DispatchNo`, fechas, proyecto). |

### Tres formas de cargar los certificados

- **A · CSV sueltos:** archivos o una carpeta completa.
- **B · ZIP original:** descomprime todas las subcarpetas y los ZIP anidados en `csv_acumulados`. Corrige nombres con espacios invisibles, separa los duplicados de nombre (comparando el contenido por MD5), emite su reporte y genera `csv_acumulados_*.zip` con `01_CSV_CORRECTOS/` y `02_CSV_DUPLICADOS/`.
- **C · Compilado:** carpeta `csv_acumulados` o ZIP `csv_acumulados_*.zip`. Carga solo los correctos.

### Entregables

| Archivo | Contenido |
|---|---|
| `Reporte_Gerencial_Validacion_*.html` | Reporte ejecutivo interactivo: KPIs, gráficos, tablas filtrables, exportación CSV y modo oscuro. Funciona **sin internet** porque lleva Chart.js incluido. |
| `Validacion_Ensayes_MA405_MA402_*.xlsx` | Detalle completo para auditoría, con hojas de control, detalle por ley, sobrelímites, hallazgos y el paso final `PF_*`. |
| `Reporte_Errores_Duplicados_*.xlsx` | Se genera solo si hay duplicados de información. |
| `Reporte_Duplicados_CSV_*.xlsx` | Opción B: códigos de muestra (col. A) repetidos entre los CSV del ZIP y duplicados de nombre de archivo. |

---

## Instalación para usuarios (ejecutable)

1. Descarga `SIVMCP-windows.zip` desde **Releases** (o desde **Actions → artefactos**).
2. Descomprímelo en una carpeta local, por ejemplo `C:\SIVMCP\`.
3. Ejecuta `SIVMCP.exe`.

> Requiere Windows 10/11 con **Microsoft Edge WebView2 Runtime**, que ya viene instalado en Windows 11 y en la mayoría de equipos con Windows 10.

## Desarrollo

```bash
git clone https://github.com/<organizacion>/SIVMCP.git
cd SIVMCP
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements-dev.txt
python run_sivmcp.py            # abre la interfaz
python -m pytest                # pruebas del motor (datos sintéticos)
```

`iniciar_sivmcp.bat` abre la app desde el código fuente. `build_windows.bat` crea el entorno, ejecuta las pruebas y compila `dist\SIVMCP\SIVMCP.exe`.

### Modo consola (tareas programadas)

```bash
python run_sivmcp.py --maestro Assay_KPDI_Integral.xlsm --csv C:\certificados --salida C:\Salidas
python run_sivmcp.py --maestro Assay_KPDI_Integral.xlsm --zip ASSAY_CERTIFICADOS.zip --salida C:\Salidas
python run_sivmcp.py --maestro Assay_KPDI_Integral.xlsm --compilado csv_acumulados_20261219.zip --salida C:\Salidas
```

El código de salida es `1` cuando hay hallazgos críticos o discrepancias, útil para automatizar alertas.

---

## Publicar en GitHub

```bash
git init
git add .
git commit -m "SIVMCP v1.0.0"
git branch -M main
git remote add origin https://github.com/<organizacion>/SIVMCP.git
git push -u origin main
```

- **Cada push a `main`** ejecuta las pruebas y compila el `.exe` en Windows (ver `.github/workflows/build.yml`). El ZIP queda en *Actions → SIVMCP-windows*.
- **Para publicar una versión**, crea una etiqueta. GitHub crea el *Release* con el ejecutable adjunto:
  ```bash
  git tag v1.0.0
  git push origin v1.0.0
  ```

> 🔒 El `.gitignore` excluye `*.xlsx`, `*.xlsm`, `*.csv`, `*.zip` y las carpetas de salida para que **ningún dato de la empresa** termine en el repositorio. Se recomienda que el repositorio sea **privado**.

## Logo corporativo

Copia el logo oficial como `sivmcp/ui/assets/logo.png` (o `.svg`). La app lo muestra en la cabecera. Este archivo no se versiona: ver `sivmcp/ui/assets/LEEME_LOGO.txt`.

## Configuración

Los parámetros de validación están en `CONFIG`, en `sivmcp/motor/validacion.py`:

| Clave | Por defecto | Descripción |
|---|---|---|
| `hoja_maestro` | `BATCH LAB` | Hoja del maestro |
| `col_muestra_maestro` / `col_pelim_maestro` | `K` / `S` | Columnas de cruce |
| `factor_bajo_ld` | `0.5` | Convención `<LD` → LD × factor |
| `excluir_subjob` | `True` | Excluye los `*_Subjob.CSV` consolidados |
| `validar_peso` / `tolerancia_peso_kg` | `True` / `0.005` | Control de peso WGT vs. WGHT |

## Estructura

```
SIVMCP/
├─ run_sivmcp.py              ← punto de entrada (GUI / consola)
├─ SIVMCP.spec                ← empaquetado PyInstaller
├─ build_windows.bat          ← compilación local
├─ sivmcp/
│  ├─ app.py                  ← backend de la interfaz (pywebview)
│  ├─ cli.py                  ← modo consola
│  ├─ rutas.py                ← rutas de recursos (dev / .exe)
│  ├─ ui/                     ← interfaz: index.html · app.css · app.js · assets/
│  └─ motor/
│     ├─ validacion.py        ← lectura, cruce PELIM/muestra, MA405/MA402, duplicados, paso final
│     ├─ reportes.py          ← Excel de auditoría y HTML gerencial
│     ├─ zip_csv.py           ← ZIP → csv_acumulados y reporte de duplicados (código de muestra / nombre)
│     ├─ pipeline.py          ← orquestador y carga de compilados
│     └─ recursos/            ← plantilla del reporte + Chart.js 4.4.1 (MIT)
├─ tests/                     ← pruebas con datos sintéticos
└─ .github/workflows/build.yml
```

---

<sub>SIVMCP v1.0.0 · Geología de Recursos · Uso interno. Chart.js © sus autores, licencia MIT.</sub>

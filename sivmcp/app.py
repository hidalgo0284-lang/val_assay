# -*- coding: utf-8 -*-
"""SIVMCP · aplicación de escritorio (pywebview + Edge WebView2 en Windows)."""
import base64
import glob
import json
import os
import platform
import subprocess
import threading
import traceback
from pathlib import Path

import webview

from . import __version__, __empresa__, __app__
from .rutas import recurso, carpeta_usuario, carpeta_temporal

try:  # pywebview >= 5
    DLG_OPEN, DLG_FOLDER = webview.FileDialog.OPEN, webview.FileDialog.FOLDER
except AttributeError:  # pywebview 4.x
    DLG_OPEN, DLG_FOLDER = webview.OPEN_DIALOG, webview.FOLDER_DIALOG

TIPOS_EXCEL = ("Libro Excel (*.xlsx;*.xlsm;*.xls)", "Todos los archivos (*.*)")
TIPOS_CSV = ("Certificados CSV (*.csv)", "Todos los archivos (*.*)")
TIPOS_ZIP = ("Archivo ZIP (*.zip)", "Todos los archivos (*.*)")
CONFIG_USUARIO = carpeta_temporal().parent / "preferencias.json"


def _tam(ruta):
    b = os.path.getsize(ruta)
    for u in ("B", "KB", "MB", "GB"):
        if b < 1024:
            return f"{b:.0f} {u}" if u == "B" else f"{b:.1f} {u}"
        b /= 1024
    return f"{b:.1f} TB"


class Api:
    """Métodos expuestos a JavaScript como window.pywebview.api.<método>."""

    def __init__(self):
        self._window = None
        self._lock = threading.Lock()
        self._prefs = self._leer_prefs()

    # ------------------------------------------------------------- internos
    def _set_window(self, w):
        self._window = w

    def _js(self, fn, *args):
        if self._window:
            try:
                self._window.evaluate_js(f"window.SIV && SIV.{fn}({', '.join(json.dumps(a) for a in args)})")
            except Exception:
                pass

    def _log(self, msg=""):
        self._js("log", str(msg))

    def _dialogo(self, tipo, multiple=False, tipos=(), carpeta=None):
        r = self._window.create_file_dialog(tipo, directory=carpeta or self._prefs.get("ultima_carpeta", ""),
                                            allow_multiple=multiple, file_types=tipos)
        if not r:
            return None
        r = [r] if isinstance(r, str) else list(r)
        self._prefs["ultima_carpeta"] = os.path.dirname(r[0]) if tipo != DLG_FOLDER else r[0]
        self._guardar_prefs()
        return r

    def _leer_prefs(self):
        try:
            return json.loads(CONFIG_USUARIO.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _guardar_prefs(self):
        try:
            CONFIG_USUARIO.write_text(json.dumps(self._prefs, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    # ------------------------------------------------------------- estado
    def estado_inicial(self):
        logo = None
        for nombre in ("logo.png", "logo.svg", "logo.jpg"):
            p = recurso(f"sivmcp/ui/assets/{nombre}")
            if p.exists():
                mime = {"png": "image/png", "svg": "image/svg+xml", "jpg": "image/jpeg"}[nombre.split(".")[-1]]
                logo = f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()
                break
        salida = self._prefs.get("salida") or str(carpeta_usuario() / "Salidas")
        return {"version": __version__, "empresa": __empresa__, "app": __app__, "logo": logo,
                "salida": salida, "autor": self._prefs.get("autor", "Jefatura de Geología de Recursos")}

    # ------------------------------------------------------------- selectores
    def seleccionar_maestro(self):
        r = self._dialogo(DLG_OPEN, tipos=TIPOS_EXCEL)
        if not r:
            return None
        return {"ruta": r[0], "nombre": os.path.basename(r[0]), "tam": _tam(r[0])}

    def seleccionar_csv(self):
        return self._dialogo(DLG_OPEN, multiple=True, tipos=TIPOS_CSV) or []

    def seleccionar_carpeta_csv(self):
        r = self._dialogo(DLG_FOLDER)
        if not r:
            return None
        d = r[0]
        csv = sorted(set(glob.glob(os.path.join(d, "*.csv")) + glob.glob(os.path.join(d, "*.CSV"))))
        return {"carpeta": d, "csv": csv}

    def seleccionar_zip(self):
        return self._dialogo(DLG_OPEN, multiple=True, tipos=TIPOS_ZIP) or []

    def seleccionar_salida(self):
        r = self._dialogo(DLG_FOLDER)
        if not r:
            return None
        self._prefs["salida"] = r[0]
        self._guardar_prefs()
        return r[0]

    def seleccionar_compilado(self, tipo):
        from .motor import cargar_compilado
        r = self._dialogo(DLG_FOLDER) if tipo == "carpeta" else self._dialogo(DLG_OPEN, tipos=TIPOS_ZIP)
        if not r:
            return None
        try:
            res = cargar_compilado(r[0], str(carpeta_temporal()), log=self._log)
            return {"ok": True, "csv": res["csv"], "duplicados": res["duplicados"]}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ------------------------------------------------------------- procesos
    def compilar_zip(self, zips, salida):
        from .motor import extraer_csv_de_zip, empaquetar_csv_acumulados
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "error": "Hay un proceso en curso."}
        try:
            res = extraer_csv_de_zip(zips, salida, log=self._log)
            zip_csv = empaquetar_csv_acumulados(res["carpeta"], salida, res["reporte"], log=self._log)
            out = {"zip_csv": zip_csv}
            if res["reporte"]:
                out["reporte_zip"] = res["reporte"]
            resumen = {k: res[k] for k in ("total_csv_zip", "extraidos", "omitidos", "nombres_duplicados",
                                           "dup_identicos", "dup_diferentes", "renombrados",
                                           "rep_codigos", "rep_identicos", "rep_distintos")}
            return {"ok": True, "csv": res["csv"], "salidas": out, "resumen": resumen}
        except Exception as e:
            self._log("✕ " + traceback.format_exc(limit=2))
            return {"ok": False, "error": str(e)}
        finally:
            self._lock.release()

    def ejecutar(self, p):
        from .motor import ejecutar_validacion
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "error": "Hay un proceso en curso."}
        try:
            if not p.get("maestro") or not os.path.exists(p["maestro"]):
                raise ValueError("No se encontró el archivo maestro.")
            csv = [c for c in p.get("csv", []) if os.path.exists(c)]
            if not csv:
                raise ValueError("No hay certificados CSV válidos para validar.")
            self._prefs["autor"] = p.get("autor") or ""
            self._guardar_prefs()
            salidas, _dfs, k = ejecutar_validacion(p["maestro"], csv, p["salida"], autor=p.get("autor") or "Geología de Recursos",
                                                   log=self._log, etapa=lambda n, s: self._js("etapa", n))
            if p.get("abrir_html") and salidas.get("html"):
                self.abrir(salidas["html"])
            if p.get("abrir_carpeta"):
                self.abrir(p["salida"])
            return {"ok": True, "kpis": json.loads(json.dumps(k, default=float)), "salidas": salidas}
        except Exception as e:
            self._log("✕ " + traceback.format_exc(limit=3))
            return {"ok": False, "error": str(e)}
        finally:
            self._lock.release()

    # ------------------------------------------------------------- sistema
    def abrir(self, ruta):
        try:
            if platform.system() == "Windows":
                os.startfile(ruta)  # noqa: S606
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", ruta])
            else:
                subprocess.Popen(["xdg-open", ruta])
            return True
        except Exception as e:
            self._log(f"✕ No se pudo abrir {ruta}: {e}")
            return False


def main():
    api = Api()
    ventana = webview.create_window(
        f"{__app__} · Sistema Integrado de Validación", url=str(recurso("sivmcp/ui/index.html")), js_api=api,
        width=1440, height=900, min_size=(1180, 740), background_color="#040A14", text_select=True)
    api._set_window(ventana)
    webview.start(debug=bool(os.environ.get("SIVMCP_DEBUG")), private_mode=False,
                  storage_path=str(carpeta_temporal().parent / "webview"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

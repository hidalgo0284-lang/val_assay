# -*- mode: python ; coding: utf-8 -*-
# PyInstaller · genera dist/SIVMCP/SIVMCP.exe (carpeta portable)
#   pyinstaller SIVMCP.spec --noconfirm
import os
from PyInstaller.utils.hooks import collect_submodules

CONSOLA = os.environ.get("SIVMCP_CONSOLA", "0") == "1"

a = Analysis(
    ["run_sivmcp.py"],
    pathex=["."],
    datas=[
        ("sivmcp/ui", "sivmcp/ui"),
        ("sivmcp/motor/recursos", "sivmcp/motor/recursos"),
    ],
    hiddenimports=collect_submodules("sivmcp") + ["openpyxl", "xlrd"],
    excludes=["tkinter", "matplotlib", "PyQt5", "PyQt6", "PySide2", "PySide6", "IPython", "notebook", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="SIVMCP",
    icon="sivmcp/ui/assets/sivmcp.ico",
    console=CONSOLA,
    version="version_info.txt" if os.path.exists("version_info.txt") else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="SIVMCP")

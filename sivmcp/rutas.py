# -*- coding: utf-8 -*-
"""Resolución de rutas que funciona igual en desarrollo y en el ejecutable de PyInstaller."""
import os
import sys
from pathlib import Path


def raiz() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def recurso(relativa: str) -> Path:
    return raiz() / relativa


def carpeta_usuario() -> Path:
    """Carpeta de trabajo por defecto: Documentos/SIVMCP."""
    docs = Path.home() / "Documents"
    if not docs.exists():
        docs = Path.home()
    p = docs / "SIVMCP"
    p.mkdir(parents=True, exist_ok=True)
    return p


def carpeta_temporal() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "SIVMCP" / "trabajo"
    base.mkdir(parents=True, exist_ok=True)
    return base

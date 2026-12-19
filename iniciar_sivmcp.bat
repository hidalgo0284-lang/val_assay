@echo off
REM Ejecuta SIVMCP desde el codigo fuente (modo desarrollo)
cd /d "%~dp0"
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
python run_sivmcp.py

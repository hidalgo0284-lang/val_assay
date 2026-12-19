@echo off
REM ==================================================================
REM  SIVMCP - compilacion local del ejecutable para Windows
REM  Requisitos: Python 3.11 (64 bits) instalado y en el PATH
REM ==================================================================
setlocal
cd /d "%~dp0"
if not exist .venv (
    echo [1/4] Creando entorno virtual...
    python -m venv .venv || goto :error
)
call .venv\Scripts\activate.bat
echo [2/4] Instalando dependencias...
python -m pip install --upgrade pip >nul
pip install -r requirements-dev.txt || goto :error
echo [3/4] Ejecutando pruebas...
python -m pytest -q || goto :error
echo [4/4] Generando ejecutable...
pyinstaller SIVMCP.spec --noconfirm --clean || goto :error
echo.
echo  Listo: dist\SIVMCP\SIVMCP.exe
echo  Para distribuir, comprime la carpeta dist\SIVMCP completa.
goto :eof
:error
echo.
echo  *** Ocurrio un error. Revisa los mensajes anteriores. ***
exit /b 1

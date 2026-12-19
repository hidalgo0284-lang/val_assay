# -*- coding: utf-8 -*-
"""Lanzador de SIVMCP (punto de entrada del ejecutable).

Sin argumentos abre la interfaz; con argumentos ejecuta el modo consola (ver sivmcp/cli.py).
"""
import sys

if __name__ == "__main__":
    if len(sys.argv) > 1:
        from sivmcp.cli import main
    else:
        from sivmcp.app import main
    sys.exit(main())

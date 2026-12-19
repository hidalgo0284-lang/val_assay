# -*- coding: utf-8 -*-
import sys

if __name__ == "__main__":
    if len(sys.argv) > 1:
        from .cli import main
    else:
        from .app import main
    sys.exit(main())

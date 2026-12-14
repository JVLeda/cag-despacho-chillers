# -*- coding: utf-8 -*-
"""Lançador do programa (usado também pelo PyInstaller para gerar CAG.exe).

    python CAG.py [planilha.xlsx]
"""

from app.main import main

if __name__ == "__main__":
    main()

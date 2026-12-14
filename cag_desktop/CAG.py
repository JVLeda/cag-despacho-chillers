# -*- coding: utf-8 -*-
"""Abre o programa CAG.  No VS Code: abra a pasta do projeto e aperte F5.

Na primeira execução, se as bibliotecas não estiverem instaladas, este arquivo
cria sozinho o ambiente virtual `.venv` (ao lado dele), instala o que está em
requirements.txt e reabre o programa com esse ambiente. Das próximas vezes,
abre direto. (Também é o ponto de entrada do CAG.exe gerado pelo PyInstaller.)

    python CAG.py [planilha.xlsx]
"""

import os
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
VENV = AQUI / ".venv"
PY_VENV = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
BIBLIOTECAS = ("numpy", "numba", "pandas", "scipy", "statsmodels", "openpyxl", "matplotlib",
               "PySide6", "pyqtgraph")


def _faltando():
    """Bibliotecas que o Python atual não consegue importar."""
    import importlib.util
    return [b for b in BIBLIOTECAS if importlib.util.find_spec(b) is None]


def _prepara_ambiente():
    """Cria .venv e instala as dependências (só na primeira vez)."""
    if sys.version_info < (3, 11):
        sys.exit(f"Python {sys.version.split()[0]} é antigo demais: instale o Python 3.13 "
                 "(python.org) e selecione-o no VS Code.")
    if not PY_VENV.exists():
        print("Criando o ambiente virtual .venv (só na primeira vez)…", flush=True)
        subprocess.check_call([sys.executable, "-m", "venv", str(VENV)])
    print("Instalando as bibliotecas (só na primeira vez, leva alguns minutos)…", flush=True)
    subprocess.check_call([str(PY_VENV), "-m", "pip", "install", "--disable-pip-version-check",
                           "-r", str(AQUI / "requirements.txt")])


if __name__ == "__main__":
    if not getattr(sys, "frozen", False) and _faltando():
        _prepara_ambiente()
        # reabre o programa com o Python do .venv
        sys.exit(subprocess.call([str(PY_VENV), str(Path(__file__).resolve()), *sys.argv[1:]]))
    sys.path.insert(0, str(AQUI))
    from app.main import main
    main()

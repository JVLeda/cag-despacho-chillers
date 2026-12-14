# -*- mode: python ; coding: utf-8 -*-
# Gera dist/CAG/CAG.exe (modo pasta):   .venv\Scripts\pyinstaller.exe cag_desktop.spec --noconfirm
from PyInstaller.utils.hooks import collect_submodules

ocultos = (collect_submodules("numba") + collect_submodules("llvmlite")
           + collect_submodules("statsmodels.regression") + collect_submodules("scipy.optimize")
           + ["openpyxl.cell._writer"])

a = Analysis(
    ["CAG.py"],
    pathex=["."],
    datas=[("app/tema.qss", "app"), ("app/icone.ico", "app")],
    hiddenimports=ocultos,
    excludes=["tkinter", "PyQt5", "PyQt6", "IPython", "pytest", "tests", "notebook"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="CAG", icon="app/icone.ico",
          console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="CAG", upx=False)

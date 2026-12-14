# -*- coding: utf-8 -*-
"""Ponto de entrada do programa: python -m app.main  (ou o executável CAG.exe)."""

import os
import sys
from pathlib import Path


def _pasta_base():
    """Pasta do executável (congelado) ou do projeto (código-fonte)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def _configura_numba():
    # No executável, o cache de compilação do Numba vai para uma pasta gravável do usuário
    if getattr(sys, "frozen", False):
        cache = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CAG_Despacho" / "numba_cache"
        cache.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("NUMBA_CACHE_DIR", str(cache))


def _planilha_padrao(base):
    """Procura a planilha do docente perto do programa."""
    nome = "Dados_CAG_8760h_Completo.xlsx"
    for p in (base / nome, base.parent / nome, base.parent.parent / nome, Path.cwd() / nome):
        if p.exists():
            return p
    return None


def main():
    _configura_numba()
    base = _pasta_base()
    if not getattr(sys, "frozen", False):
        sys.path.insert(0, str(base))
    from PySide6.QtGui import QFont, QIcon
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setApplicationName("CAG – Despacho Ótimo")
    app.setFont(QFont("Segoe UI", 10))
    qss = Path(__file__).with_name("tema.qss")
    if qss.exists():
        app.setStyleSheet(qss.read_text(encoding="utf-8"))
    icone = Path(__file__).with_name("icone.ico")
    if icone.exists():
        app.setWindowIcon(QIcon(str(icone)))
    from app.janela import Janela
    planilha = sys.argv[1] if len(sys.argv) > 1 else _planilha_padrao(base)
    j = Janela(planilha)
    j.show()
    if os.environ.get("CAG_AUTOTESTE"):
        _autoteste(app, j, Path(os.environ["CAG_AUTOTESTE"]))
    sys.exit(app.exec())


def _autoteste(app, j, pasta):
    """Verificação sem interação (usada para testar o executável): simula na
    velocidade máxima, exporta JSON, Excel e uma figura em 'pasta' e fecha."""
    import traceback
    from PySide6.QtCore import QTimer
    from cag import exportar
    pasta.mkdir(parents=True, exist_ok=True)
    estado = {"iniciou": False}

    def passo():
        try:
            if not estado["iniciou"]:
                if j.pronto_numba and j.dados is not None:
                    j.s_vel.setValue(j.s_vel.maximum())
                    j.iniciar()
                    estado["iniciou"] = True
            elif j.R is not None and not j._rodando():
                exportar.exporta_json(j.R, pasta / "resumo.json")
                exportar.exporta_excel(j.R, pasta / "resultados.xlsx")
                exportar.exporta_figuras(j.R, pasta / "figuras", "png")
                (pasta / "ok.txt").write_text(f"{j.R.tempo_s:.1f}", encoding="utf-8")
                app.quit()
                return
        except Exception:
            (pasta / "erro.txt").write_text(traceback.format_exc(), encoding="utf-8")
            app.quit()
            return
        QTimer.singleShot(500, passo)

    QTimer.singleShot(500, passo)


if __name__ == "__main__":
    main()

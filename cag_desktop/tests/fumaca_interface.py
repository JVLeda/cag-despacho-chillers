# -*- coding: utf-8 -*-
"""Teste de fumaça da interface (não roda no pytest): abre a janela, simula,
pausa/retoma, captura as 4 páginas em PNG e exporta tudo.

    python tests/fumaca_interface.py [pasta_saida] [velocidade_idx]
"""

import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

saida = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "capturas"
vel = int(sys.argv[2]) if len(sys.argv) > 2 else 5
saida.mkdir(parents=True, exist_ok=True)

app = QApplication(sys.argv)
app.setStyleSheet((RAIZ / "app" / "tema.qss").read_text(encoding="utf-8"))
from app.janela import Janela  # noqa: E402
from cag import exportar  # noqa: E402

j = Janela(RAIZ.parent / "Dados_CAG_8760h_Completo.xlsx")
j.resize(1600, 960)
j.show()
t0 = time.time()
estado = {"fase": "espera", "capturou_vivo": False, "pausou": False}


def grava(nome):
    j.grab().save(str(saida / f"{nome}.png"))
    print(f"[{time.time() - t0:5.1f} s] captura {nome}", flush=True)


def passo():
    if estado["fase"] == "espera":
        grava("0_parametros")
        if j.pronto_numba:
            j.s_vel.setValue(vel)
            j.iniciar()
            estado["fase"] = "rodando"
    elif estado["fase"] == "rodando":
        h1 = getattr(j.t_vivo, "h1", 0)
        if not estado["pausou"] and h1 > 24 * 120:
            j.pausar()
            time.sleep(0.3)
            app.processEvents()
            n = j.t_vivo.h1
            QTimer.singleShot(600, lambda: (print("pausa ok:", j.t_vivo.h1 == n, flush=True), j.pausar()))
            estado["pausou"] = True
        if not estado["capturou_vivo"] and h1 > 24 * 200:
            grava("1_ao_vivo_fase1")
            estado["capturou_vivo"] = True
        if getattr(j.t_vivo, "h2", 0) > 24 * 250 and not estado.get("cap2"):
            grava("1_ao_vivo_fase2")
            estado["cap2"] = True
        if j.R is not None:
            estado["fase"] = "fim"
            print(f"[{time.time() - t0:5.1f} s] simulação concluída em {j.R.tempo_s:.1f} s", flush=True)
            grava("1_ao_vivo_final")
            j.vai_para(1)
            QTimer.singleShot(400, lambda: grava("2_resultados"))
            QTimer.singleShot(600, lambda: (j.t_res.abas.setCurrentIndex(2), None))
            QTimer.singleShot(900, lambda: grava("2_resultados_restricoes"))
            QTimer.singleShot(1100, lambda: j.vai_para(2))
            QTimer.singleShot(1500, lambda: grava("3_parametros"))
            QTimer.singleShot(1700, exporta)
            return
    QTimer.singleShot(200, passo)


def exporta():
    R = j.R
    exportar.exporta_excel(R, saida / "Resultados_CAG.xlsx")
    exportar.exporta_csv(R, saida / "csv")
    exportar.exporta_json(R, saida / "resumo.json")
    for f in ("png", "svg", "pdf"):
        exportar.exporta_figuras(R, saida / f"figuras_{f}", f)
    print(f"[{time.time() - t0:5.1f} s] exportações ok", flush=True)
    app.quit()


QTimer.singleShot(500, passo)
app.exec()

# -*- coding: utf-8 -*-
"""Gera os prints da apresentação (janela inteira, 2× a resolução, 16:9).

Para cada tema (claro e escuro) roda uma simulação completa e salva:
  01 simulação em andamento (fase 1)   02 em andamento (fase 2, D com DP)
  03 simulação concluída – todas       04–07 acompanhando A, B, C e D
  08–10 resultados (tabela anual, mensal, restrições)   11 parâmetros

    python ferramentas/gera_prints.py [pasta_saida]
"""

import os
import sys
from pathlib import Path

# desenha fora da tela: nenhum clique/tecla do usuário interfere nos prints
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

saida = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ.parent / "capturas_apresentacao"
app = QApplication(sys.argv)
app.setFont(QFont("Segoe UI", 10))
from app import tema  # noqa: E402
from app.janela import Janela  # noqa: E402

TEMAS = ["claro", "escuro"]
estado = {"i": 0, "fase": "espera", "fotos": set()}
j = None


def foto(nome):
    pasta = saida / TEMAS[estado["i"]]
    pasta.mkdir(parents=True, exist_ok=True)
    j.captura(pasta / f"{nome}.png")
    print(f"  {TEMAS[estado['i']]}/{nome}.png", flush=True)


def nova_janela():
    global j
    tema.aplica(app, TEMAS[estado["i"]])
    j = Janela(RAIZ.parent / "Dados_CAG_8760h_Completo.xlsx")
    j.resize(1600, 900)
    j.show()
    j._rotulo_tema()
    estado["fase"] = "espera"
    estado["fotos"] = set()


def finais():
    """Sequência de prints depois que a simulação termina."""
    passos = [(0, lambda: j.vai_para(0)), (300, lambda: foto("03_simulacao_concluida"))]
    t = 300
    for n, op in enumerate("ABCD", start=4):
        passos += [(t + 200, lambda op=op: j.t_vivo.acompanha(op)),
                   (t + 500, lambda n=n, op=op: foto(f"{n:02d}_acompanhando_{op}"))]
        t += 500
    passos += [(t + 200, lambda: j.t_vivo.acompanha("Todas")), (t + 300, lambda: j.vai_para(1))]
    t += 300
    for n, (aba, nome) in enumerate([(0, "tabela_anual"), (1, "consumo_mensal"), (2, "restricoes")], start=8):
        passos += [(t + 200, lambda aba=aba: j.t_res.abas.setCurrentIndex(aba)),
                   (t + 500, lambda n=n, nome=nome: foto(f"{n:02d}_resultados_{nome}"))]
        t += 500
    passos += [(t + 200, lambda: j.vai_para(2)), (t + 600, lambda: foto("11_parametros")),
               (t + 800, proximo_tema)]
    for atraso, f in passos:
        QTimer.singleShot(atraso, f)


def proximo_tema():
    j.close()
    estado["i"] += 1
    if estado["i"] >= len(TEMAS):
        tema.aplica(app, "claro")
        print("prints prontos em", saida, flush=True)
        app.quit()
        return
    nova_janela()
    QTimer.singleShot(500, passo)


def passo():
    if estado["fase"] == "espera":
        if j.pronto_numba:
            j.s_vel.setValue(3)              # 30 dias/s: dá tempo de pegar o meio da simulação
            j.iniciar()
            estado["fase"] = "rodando"
    elif estado["fase"] == "rodando":
        v = j.t_vivo
        if getattr(v, "h1", 0) > 24 * 210 and "f1" not in estado["fotos"]:
            estado["fotos"].add("f1")
            foto("01_simulacao_fase1")
        if getattr(v, "h2", 0) > 24 * 230 and "f2" not in estado["fotos"]:
            estado["fotos"].add("f2")
            foto("02_simulacao_fase2")
        if j.R is not None and not j._rodando():
            estado["fase"] = "fim"
            finais()
            return
    QTimer.singleShot(100, passo)


nova_janela()
QTimer.singleShot(500, passo)
app.exec()

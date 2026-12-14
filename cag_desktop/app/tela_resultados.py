# -*- coding: utf-8 -*-
"""Tela "Resultados": tabela comparativa anual, consumo mensal e verificação das
restrições. (As demais análises – sensibilidade, normalização, linha de base,
validação do otimizador, variantes – vão completas na exportação Excel/CSV.)"""

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QTabWidget, QVBoxLayout, QWidget

from cag import ESTRATEGIAS, NOMES
from cag.figuras import MESES
from .widgets import KPI, Card, TabelaDF, br, chip, reais


def _rolavel(*widgets):
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    w = QWidget()
    w.setObjectName("conteudo")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(4, 12, 4, 12)
    lay.setSpacing(14)
    for x in widgets:
        lay.addWidget(x)
    lay.addStretch(1)
    sc.setWidget(w)
    return sc


def _card_tabela(titulo, sub, df, destaque=None):
    c = Card(titulo, sub)
    t = TabelaDF()
    t.define(df, destaque)
    t.ajusta_altura()
    c.add(t)
    return c


class TelaResultados(QWidget):
    def __init__(self):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(20, 12, 20, 16)
        self.vazio = QLabel("Rode a simulação para ver os resultados.")
        self.vazio.setAlignment(Qt.AlignCenter)
        self.vazio.setObjectName("cardSub")
        self.lay.addWidget(self.vazio)
        self.abas = None

    def mostra(self, R):
        aba = 0
        if self.abas is not None:
            aba = self.abas.currentIndex()
            self.abas.deleteLater()
        self.vazio.hide()
        ctx = R.ctx
        self.abas = QTabWidget()
        self.lay.addWidget(self.abas)

        # ---- 1. Tabela anual ----------------------------------------------
        tab = R.tab
        rA, rD = tab.iloc[0], tab.iloc[3]
        ks = QHBoxLayout()
        ks.setSpacing(14)
        for rot, val, sub, cor in [
            ("Consumo anual – D (Otimizada)", f"{br(rD['Consumo (MWh/ano)'], 2)} MWh",
             f"A (Sequencial): {br(rA['Consumo (MWh/ano)'], 2)} MWh", "#f2a600"),
            ("Economia de energia D vs A", f"{br(rD['Economia energia (MWh/ano)'], 1)} MWh",
             f"{br(rD['Economia energia (%)'], 2)} % do consumo da Sequencial", "#00b894"),
            ("Economia financeira D vs A", reais(rD["Economia financeira (R$/ano)"]),
             f"{br(rD['Economia financeira (%)'], 2)} % · custo D {reais(rD['Custo (R$/ano)'])}", "#1f6feb"),
            ("COP médio do sistema – D", br(rD["COP médio do sistema"], 3),
             f"A (Sequencial): {br(rA['COP médio do sistema'], 3)}", "#8a93a6")]:
            k = KPI(rot, cor)
            k.define(val, sub)
            ks.addWidget(k, 1)
        topo = QWidget()
        topo.setLayout(ks)
        cols = ["Estratégia", "Consumo (MWh/ano)", "Custo (R$/ano)", "Economia energia (MWh/ano)",
                "Economia energia (%)", "Economia financeira (R$/ano)", "Economia financeira (%)",
                "COP médio do sistema", "Partidas no ano (C1/C2/C3)"]
        self.abas.addTab(_rolavel(topo, _card_tabela("Tabela comparativa anual",
                                                     "8.760 h – economias frente à Estratégia A (Sequencial)",
                                                     tab[cols], {3: "#fff4d6"})), "Tabela anual")

        # ---- 2. Mensal ----------------------------------------------------
        men = R.men.copy()
        men.index = [MESES[i - 1] for i in men.index]
        men.loc["Total"] = men.sum()
        men = men.reset_index(names="Mês")
        men.columns = ["Mês"] + [f"{c} (MWh)" for c in men.columns[1:]]
        self.abas.addTab(_rolavel(_card_tabela("Consumo mensal", "MWh por mês e estratégia", men,
                                               {12: "#f1f4f9"})), "Consumo mensal")

        # ---- 3. Restrições ------------------------------------------------
        linhas = []
        for e in ESTRATEGIAS:
            for l in R.verif[e]["por_chiller"]:
                l = dict(l)
                l["Estratégia"] = NOMES[e]
                linhas.append(l)
        tudo_ok = all(R.verif[e]["ok"] for e in ESTRATEGIAS)
        c = _card_tabela("Validação das restrições",
                         f"PLR entre {br(100 * ctx.PLR_MIN, 0)} % e 100 % em toda hora ligada · no máximo "
                         f"{ctx.MAX_PARTIDAS} partidas/dia por chiller", pd.DataFrame(linhas))
        c.cab.addWidget(chip("✓ todas as restrições atendidas" if tudo_ok else "✗ há violações",
                             "ok" if tudo_ok else "erro"), 0, Qt.AlignTop)
        self.abas.addTab(_rolavel(c), "Restrições")

        rodape = QLabel(f"Simulação completa em {br(R.tempo_s, 1)} s   ")
        rodape.setObjectName("cardSub")
        self.abas.setCornerWidget(rodape)
        self.abas.setCurrentIndex(aba)

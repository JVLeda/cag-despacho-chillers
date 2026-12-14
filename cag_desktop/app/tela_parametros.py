# -*- coding: utf-8 -*-
"""
Tela "Parâmetros": planilha carregada, tarifas, restrições operacionais, curvas
dos chillers (com prévia COP × PLR), programação dinâmica e cenários de análise.
Os valores-padrão são os da planilha; "Restaurar" volta a eles.
"""

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QDoubleSpinBox, QFormLayout, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from cag.figuras import COR_CH
from cag.parametros import Parametros
from .tela_ao_vivo import novo_plot
from .widgets import Card, br, chip, define_chip


def _spin(minimo, maximo, casas, passo, prefixo="", sufixo=""):
    s = QDoubleSpinBox()
    s.setRange(minimo, maximo)
    s.setDecimals(casas)
    s.setSingleStep(passo)
    s.setPrefix(prefixo)
    s.setSuffix(sufixo)
    s.setMinimumWidth(130)
    s.setButtonSymbols(QDoubleSpinBox.NoButtons)
    return s


class TelaParametros(QWidget):
    carregar = Signal()          # pedido para abrir outra planilha
    alterado = Signal()

    COLS = ["Chiller", "Capacidade (TR)", "a", "b", "c", "Fator de COP"]

    def __init__(self):
        super().__init__()
        self.dados = None
        externo = QVBoxLayout(self)
        externo.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        externo.addWidget(sc)
        corpo = QWidget()
        corpo.setObjectName("conteudo")
        sc.setWidget(corpo)
        lay = QGridLayout(corpo)
        lay.setContentsMargins(20, 16, 20, 20)
        lay.setSpacing(14)

        # ---- Planilha ------------------------------------------------------
        self.c_plan = Card("Planilha de dados", "abas Curvas_COP e Perfil_Horario_8760h")
        self.chip_plan = chip("nenhuma planilha", "neutro")
        self.c_plan.cab.addWidget(self.chip_plan, 0, Qt.AlignTop)
        self.lbl_arq = QLabel("—")
        self.lbl_arq.setWordWrap(True)
        self.lbl_arq.setObjectName("textoProgresso")
        self.c_plan.add(self.lbl_arq)
        self.lbl_stats = QLabel("")
        self.lbl_stats.setObjectName("textoProgresso")
        self.lbl_stats.setTextFormat(Qt.RichText)
        self.c_plan.add(self.lbl_stats)
        b = QPushButton("Carregar outra planilha…")
        b.clicked.connect(self.carregar.emit)
        linha = QHBoxLayout()
        linha.addWidget(b)
        linha.addStretch(1)
        self.c_plan.add(linha)
        lay.addWidget(self.c_plan, 0, 0)

        # ---- Tarifas e restrições -----------------------------------------
        c = Card("Tarifas e restrições operacionais", "tarifa aplicada conforme o posto tarifário de cada hora")
        f = QFormLayout()
        f.setLabelAlignment(Qt.AlignLeft)
        f.setHorizontalSpacing(18)
        f.setVerticalSpacing(10)
        self.s_ponta = _spin(0, 100, 4, 0.01, "R$ ", " /kWh")
        self.s_fp = _spin(0, 100, 4, 0.01, "R$ ", " /kWh")
        self.s_plr = _spin(5, 90, 1, 1, "", " %")
        self.s_part = QSpinBox()
        self.s_part.setRange(1, 5)
        self.s_part.setSuffix(" partidas/dia")
        f.addRow("Tarifa no horário de ponta", self.s_ponta)
        f.addRow("Tarifa fora de ponta", self.s_fp)
        f.addRow("PLR mínimo de cada chiller", self.s_plr)
        f.addRow("Máximo de partidas por chiller", self.s_part)
        c.add(f)
        lay.addWidget(c, 0, 1)

        # ---- Chillers -------------------------------------------------------
        c = Card("Chillers", "COP(PLR) = a·PLR² + b·PLR + c  ·  fator de COP < 1 simula degradação")
        self.tab = QTableWidget(3, len(self.COLS))
        self.tab.setHorizontalHeaderLabels(self.COLS)
        self.tab.verticalHeader().setVisible(False)
        self.tab.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tab.setFixedHeight(3 * 32 + 40)
        self.tab.verticalHeader().setDefaultSectionSize(32)
        self.tab.setEditTriggers(QAbstractItemView.AllEditTriggers)
        self.tab.itemChanged.connect(self._curvas)
        self.b_rest = QPushButton("Restaurar valores da planilha")
        self.b_rest.clicked.connect(self.restaura)
        c.cab.addWidget(self.b_rest, 0, Qt.AlignTop)
        self.p_cop = novo_plot("PLR (%)", "COP", legenda=True)
        self.p_cop.setMinimumHeight(260)
        linha = QHBoxLayout()
        linha.setSpacing(14)
        linha.addWidget(self.tab, 1, Qt.AlignTop)
        linha.addWidget(self.p_cop, 1)
        c.add(linha, 1)
        lay.addWidget(c, 1, 0, 1, 2)
        lay.setColumnStretch(0, 1)
        lay.setColumnStretch(1, 1)
        lay.setRowStretch(1, 1)
        # Os demais parâmetros (penalidades da DP, cenários de sensibilidade e
        # normalização, nº de amostras da validação) ficam nos valores do script.

        for s in (self.s_plr,):
            s.valueChanged.connect(self._curvas)

    # ------------------------------------------------------------------
    def define_dados(self, dados):
        self.dados = dados
        p = dados.perfil
        carga = p["Carga_Termica_kWt"]
        define_chip(self.chip_plan, "✓ planilha válida", "ok")
        self.lbl_arq.setText(str(dados.arquivo))
        self.lbl_stats.setText(
            f"<b>{len(p):,}</b> horas · {p['Data_Hora'].dt.year.iloc[0]}<br>".replace(",", ".") +
            f"Carga térmica: média <b>{br(carga.mean(), 0)}</b> kWt · mín. {br(carga.min(), 0)} · "
            f"máx. {br(carga.max(), 0)} kWt<br>"
            f"Temperatura externa: {br(p['Temp_Externa_C'].min(), 1)} a {br(p['Temp_Externa_C'].max(), 1)} °C · "
            f"Produção média {br(p['Producao_ton_h'].mean(), 1)} t/h<br>"
            f"Horas no posto de ponta: <b>{int(dados.ponta.sum())}</b>")
        self.restaura()

    def restaura(self):
        if self.dados is not None:
            self.mostra(Parametros.da_planilha(self.dados))

    def mostra(self, p):
        self.s_ponta.setValue(p.tarifa_ponta)
        self.s_fp.setValue(p.tarifa_fp)
        self.s_plr.setValue(100 * p.plr_min)
        self.s_part.setValue(p.max_partidas)
        self.tab.blockSignals(True)
        for r, ch in enumerate(p.chillers):
            vals = [ch.nome, ch.cap_TR, ch.a, ch.b, ch.c, ch.fator_cop]
            for col, v in enumerate(vals):
                it = QTableWidgetItem(v if isinstance(v, str) else f"{v:g}".replace(".", ","))
                it.setTextAlignment(Qt.AlignCenter)
                if col == 0:
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                self.tab.setItem(r, col, it)
        self.tab.blockSignals(False)
        self._curvas()

    @staticmethod
    def _num(txt):
        return float(str(txt).strip().replace(" ", "").replace(",", "."))

    def le(self):
        """Lê a interface e devolve (Parametros, lista de erros)."""
        if self.dados is None:
            return None, ["Carregue uma planilha primeiro."]
        p = Parametros.da_planilha(self.dados)
        erros = []
        # valores dos campos (os que não mudaram mantêm a precisão total da planilha)
        p.tarifa_ponta = self._preserva(p.tarifa_ponta, self.s_ponta.value(), 4)
        p.tarifa_fp = self._preserva(p.tarifa_fp, self.s_fp.value(), 4)
        p.plr_min = self._preserva(p.plr_min, self.s_plr.value() / 100, 3)
        p.max_partidas = int(self.s_part.value())
        for r, ch in enumerate(p.chillers):
            novos = []
            try:
                for c, orig in zip(range(1, 6), (ch.cap_TR, ch.a, ch.b, ch.c, ch.fator_cop)):
                    txt = self.tab.item(r, c).text().strip()
                    # texto inalterado -> mantém o valor exato da planilha
                    novos.append(orig if txt == f"{orig:g}".replace(".", ",") else self._num(txt))
                ch.cap_TR, ch.a, ch.b, ch.c, ch.fator_cop = novos
            except (ValueError, AttributeError):
                erros.append(f"{ch.nome}: valor numérico inválido na tabela de chillers.")
        return p, erros + p.valida()

    @staticmethod
    def _preserva(original, novo, casas):
        """Se o valor da tela é o original arredondado, usa o original exato
        (evita 0,9 virar 0,8999999 e mudar os resultados de referência)."""
        return original if round(original, casas) == round(novo, casas) else novo

    def _curvas(self, *_):
        """Prévia das curvas COP × PLR com os valores digitados."""
        pi = self.p_cop.getPlotItem()
        pi.clear()
        if pi.legend is not None:
            pi.legend.clear()
        plr_min = self.s_plr.value() / 100
        p = np.linspace(0.05, 1.0, 120)
        for r in range(self.tab.rowCount()):
            try:
                cap, a, b, c, f = (self._num(self.tab.item(r, k).text()) for k in range(1, 6))
            except (ValueError, AttributeError):
                continue
            self.p_cop.plot(100 * p, f * (a * p * p + b * p + c), pen=pg.mkPen(COR_CH[r], width=2.2),
                            name=f"{self.tab.item(r, 0).text()} ({cap:g} TR)")
        reg = pg.LinearRegionItem([0, 100 * plr_min], movable=False, brush=pg.mkBrush(120, 130, 150, 28),
                                  pen=pg.mkPen(None))
        pi.addItem(reg)
        pi.addItem(pg.InfiniteLine(100 * plr_min, angle=90, pen=pg.mkPen("#8a93a6", width=1, style=Qt.DashLine)))
        self.p_cop.setXRange(0, 100, padding=0.02)
        self.p_cop.setYRange(3.0, 7.0, padding=0)
        self.alterado.emit()

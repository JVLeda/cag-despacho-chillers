# -*- coding: utf-8 -*-
"""
Tela "Simulação": indicadores e 4 gráficos que crescem enquanto a simulação anda.

Os eventos da simulação só COPIAM dados para buffers (rápido); um QTimer redesenha
os gráficos ~25 vezes por segundo, apenas se algo mudou. Assim a interface não
trava mesmo com centenas de eventos por segundo.

  (a) consumo elétrico acumulado por estratégia   (fase 1: A, B, C e D tempo real; fase 2: D com DP)
  (b) consumo mensal (barras crescendo)
  (c) COP do sistema – média diária
  (d) CUSUM da energia evitada pela D (fase 2)

O seletor "Acompanhar" mostra todas as estratégias juntas ou uma de cada vez;
os indicadores do topo passam a falar da estratégia escolhida.
"""

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from cag import NOMES
from cag.figuras import COR, MESES
from . import tema
from .widgets import KPI, Card, br, reais

pg.setConfigOptions(antialias=True)
CHAVES = ("A", "B", "C", "Dtr", "D")
OPCOES = ("Todas", "A", "B", "C", "D")


def _pen(cor, w=2.0, tracejado=False):
    p = pg.mkPen(cor, width=w)
    if tracejado:
        p.setStyle(Qt.DashLine)
    return p


def novo_plot(rot_x="", rot_y="", legenda=False):
    pw = pg.PlotWidget()
    pw.setMenuEnabled(False)
    pw.setMouseEnabled(x=False, y=False)
    pi = pw.getPlotItem()
    pi.hideButtons()
    pi.showGrid(x=True, y=True, alpha=0.12)
    fonte = QFont("Segoe UI", 8)
    for nome in ("left", "bottom"):
        pi.getAxis(nome).setTickFont(fonte)
        pi.getAxis(nome).enableAutoSIPrefix(False)
    if rot_x:
        pi.setLabel("bottom", rot_x, size="8pt")
    if rot_y:
        pi.setLabel("left", rot_y, size="8pt")
    if legenda:
        pi.addLegend(offset=(8, 4), labelTextSize="8pt")
    pw.setMinimumHeight(220)
    tema.registra_plot(pw)          # cores do tema claro/escuro
    return pw


class TelaAoVivo(QWidget):
    def __init__(self):
        super().__init__()
        self.ativo = False
        self.sel = "Todas"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(14)

        # ---- indicadores -------------------------------------------------
        kl = QHBoxLayout()
        kl.setSpacing(14)
        self.k_energia = KPI("Consumo elétrico acumulado – Estratégia D", COR["D"])
        self.k_econ = KPI("Economia de energia vs. A (Sequencial)", "#00b894")
        self.k_reais = KPI("Economia financeira vs. A", "#1f6feb")
        self.k_data = KPI("Instante simulado", "#8a93a6")
        for k in (self.k_energia, self.k_econ, self.k_reais, self.k_data):
            kl.addWidget(k, 1)
        lay.addLayout(kl)

        # ---- seletor "Acompanhar" + legenda de cores -----------------------
        sl = QHBoxLayout()
        sl.setSpacing(8)
        r = QLabel("Acompanhar:")
        r.setObjectName("filtroRotulo")
        sl.addWidget(r)
        self.grupo = QButtonGroup(self)
        self.grupo.setExclusive(True)
        self.botoes = {}
        for op in OPCOES:
            b = QPushButton(("●  " if op != "Todas" else "") + (NOMES[op] if op != "Todas" else "Todas"))
            b.setObjectName("filtro")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            if op != "Todas":
                b.setStyleSheet(f"QPushButton#filtro {{ color: {COR[op]}; }}")
            b.clicked.connect(lambda _=False, op=op: self.acompanha(op))
            self.grupo.addButton(b)
            self.botoes[op] = b
            sl.addWidget(b)
            if op == "Todas":
                b.setChecked(True)
        sl.addSpacing(16)
        self.l_dtr = QLabel(f"<span style='color:{COR['D']}; font-size:11pt;'>╌╌</span>&nbsp;D tempo real "
                            f"(prévia da fase 1)")
        self.l_dtr.setObjectName("filtroRotulo")
        sl.addWidget(self.l_dtr)
        sl.addStretch(1)
        lay.addLayout(sl)

        # ---- gráficos 2 × 2 ----------------------------------------------
        g = QGridLayout()
        g.setSpacing(14)
        self.p_acum = novo_plot("Dia do ano", "MWh acumulados")
        self.p_mes = novo_plot("", "MWh/mês")
        self.p_cop = novo_plot("Dia do ano", "COP do sistema")
        self.p_cusum = novo_plot("Dia do ano", "MWh evitados")
        cards = [("Consumo elétrico acumulado", "por estratégia, desde 1º de janeiro", self.p_acum),
                 ("Consumo mensal", "MWh por mês e estratégia", self.p_mes),
                 ("COP do sistema", "média diária = carga térmica / energia elétrica", self.p_cop),
                 ("CUSUM da Estratégia D", "energia evitada acumulada frente à linha de base (OLS)", self.p_cusum)]
        for n, (t, s, pw) in enumerate(cards):
            c = Card(t, s, margem=12)
            c.add(pw, 1)
            g.addWidget(c, n // 2, n % 2)
        for r in range(2):
            g.setRowStretch(r, 1)
            g.setColumnStretch(r, 1)
        lay.addLayout(g, 1)
        self._monta_itens()
        tema.ao_trocar(self._cor_texto)

        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._redesenha)
        self.sujo = False

    # ------------------------------------------------------------------
    def _monta_itens(self):
        """Cria as curvas/barras vazias (cores fixas por estratégia)."""
        for pw in (self.p_acum, self.p_cop, self.p_mes, self.p_cusum):
            pw.getPlotItem().clear()
        self.c_acum, self.c_cop = {}, {}
        for k in CHAVES:
            cor = COR["D"] if k in ("Dtr", "D") else COR[k]
            tr = k == "Dtr"
            self.c_acum[k] = self.p_acum.plot([], [], pen=_pen(cor, 2.4, tr))
            self.c_cop[k] = self.p_cop.plot([], [], pen=_pen(cor, 1.3, tr))
        for pw in (self.p_acum, self.p_cop):
            pw.getPlotItem().setClipToView(True)
            pw.setXRange(0, 366, padding=0)
        self.p_cop.setYRange(4.5, 7.0)
        self.b_mes = {}
        for k in "ABCD":
            b = pg.BarGraphItem(x=np.arange(1, 13), height=np.zeros(12), width=0.18,
                                brush=pg.mkBrush(COR[k]), pen=pg.mkPen(None))
            self.p_mes.addItem(b)
            self.b_mes[k] = b
        self.p_mes.getPlotItem().getAxis("bottom").setTicks([[(i + 1, m) for i, m in enumerate(MESES)]])
        self.p_mes.setXRange(0.4, 12.6, padding=0)
        self.c_cusum = self.p_cusum.plot([], [], pen=_pen(COR["D"], 2.6))
        self.c_zero = self.p_cusum.plot([], [], pen=pg.mkPen(None))
        cor = QColor(COR["D"])
        cor.setAlpha(45)
        self.p_cusum.addItem(pg.FillBetweenItem(self.c_cusum, self.c_zero, brush=pg.mkBrush(cor)))
        self.p_cusum.setXRange(0, 366, padding=0)
        self.p_cusum.setYRange(0, 1, padding=0)
        self.t_cusum = pg.TextItem("", anchor=(1, 1))
        self.t_cusum.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.p_cusum.addItem(self.t_cusum)
        self._cor_texto()
        self._aplica_selecao()

    def _cor_texto(self):
        self.t_cusum.setColor(tema.cor("#12305c"))

    # ------------------------------------------------------------------
    def acompanha(self, op):
        """Mostra todas as estratégias ou só uma (gráficos e indicadores)."""
        self.sel = op
        self.botoes[op].setChecked(True)
        self._aplica_selecao()
        self.sujo = True
        self._redesenha()

    def _visivel(self, k):
        if self.sel == "Todas":
            return True
        return k == self.sel or (k == "Dtr" and self.sel == "D")

    def _aplica_selecao(self):
        for k in CHAVES:
            self.c_acum[k].setVisible(self._visivel(k))
            self.c_cop[k].setVisible(self._visivel(k))
        for j, k in enumerate("ABCD"):
            vis = self._visivel(k)
            self.b_mes[k].setVisible(vis)
            if self.sel == "Todas":
                self.b_mes[k].setOpts(x=np.arange(1, 13) + (j - 1.5) * 0.2, width=0.18)
            else:
                self.b_mes[k].setOpts(x=np.arange(1, 13), width=0.6)
        self.l_dtr.setVisible(self.sel in ("Todas", "D"))
        e = "D" if self.sel == "Todas" else self.sel
        self.k_energia.rot.setText(f"Consumo elétrico acumulado – Estratégia {e}")
        self.k_energia.define_cor(COR[e])
        rot = "da Estratégia " + e if self.sel != "Todas" else "de D"
        self.k_econ.rot.setText(f"Economia de energia {rot} vs. A")
        self.k_reais.rot.setText(f"Economia financeira {rot} vs. A")
        if self.ativo:
            self._kpis()

    # ------------------------------------------------------------------
    def prepara(self, ctx, ev):
        """Evento 'inicio': zera os buffers e os gráficos."""
        self.ctx = ctx
        H = ev["H"]
        self.H, self.nd = H, ev["n_dias"]
        self.carga, self.tarifa, self.mes = ev["carga"], ev["tarifa"], ev["mes"]
        self.datas = list(ev["datas"].dt.strftime("%d/%m/%Y · %Hh"))
        self.Wt = {k: np.zeros(H) for k in CHAVES}
        self.h1 = 0          # horas simuladas na fase 1
        self.h2 = 0          # horas reproduzidas da D na fase 2
        self.cusum = np.full(self.nd, np.nan)
        self.fase_txt = ""
        self._monta_itens()
        self.carga_dia = self.carga.reshape(self.nd, 24).sum(1)
        for k in (self.k_energia, self.k_econ, self.k_reais, self.k_data):
            k.define("—", " ")
        self.ativo = True
        self.sujo = True
        self.timer.start()

    def recebe(self, ev):
        t = ev["tipo"]
        if t == "lote":
            h0, h1 = ev["h0"], ev["h1"]
            for k, v in ev["Wt"].items():
                if k in self.Wt:
                    self.Wt[k][h0:h1] = v
            if ev["fase"] == 1:
                self.h1 = h1
            else:
                self.h2 = h1
                self.cusum[ev["dia"]] = ev["cusum"]
            self.sujo = True
        elif t == "fase":
            self.fase_txt = f"Fase {ev['fase']}/6 – {ev['nome']}"
            self.sujo = True

    def finaliza(self, R):
        """Resultado final: garante que todos os gráficos mostram o ano inteiro."""
        for k in "ABCD":
            self.Wt[k][:] = R.res[k]["Wt"]
        self.Wt["Dtr"][:] = R.extra["D tempo real (sem previsão)"]["Wt"]
        self.h1 = self.h2 = self.H
        self.cusum[:] = R.ide["cusum"]
        self.fase_txt = "Simulação concluída – todas as análises prontas"
        self.sujo = True
        self._redesenha()
        self.timer.stop()

    def para(self):
        self.timer.stop()

    # ------------------------------------------------------------------
    def _redesenha(self):
        if not self.ativo or not self.sujo:
            return
        self.sujo = False
        h1, h2 = self.h1, self.h2
        for k in CHAVES:
            h = h2 if k == "D" else h1
            if h <= 0:
                continue
            # (a) acumulado
            self.c_acum[k].setData(np.arange(1, h + 1) / 24.0, np.cumsum(self.Wt[k][:h]) / 1000)
            # (c) COP diário
            nd = h // 24
            if nd > 0:
                w = self.Wt[k][:nd * 24].reshape(nd, 24).sum(1)
                self.c_cop[k].setData(np.arange(1, nd + 1), self.carga_dia[:nd] / w)
        # (b) mensal – a barra da D mostra a prévia "tempo real" até a DP ficar pronta
        for k in "ABCD":
            src, h = ("D", h2) if (k == "D" and h2 > 0) else (("Dtr", h1) if k == "D" else (k, h1))
            if h > 0:
                m = np.bincount(self.mes[:h] - 1, weights=self.Wt[src][:h], minlength=12)[:12] / 1000
                self.b_mes[k].setOpts(height=m)
        # (d) CUSUM
        nd2 = h2 // 24
        if nd2 > 0:
            dias = np.arange(1, nd2 + 1)
            y = self.cusum[:nd2] / 1000
            self.c_cusum.setData(dias, y)
            self.c_zero.setData(dias, np.zeros(nd2))
            self.t_cusum.setText(f"{br(y[-1], 0)} MWh")
            self.t_cusum.setPos(dias[-1], y[-1])
            lo, hi = min(0.0, float(np.nanmin(y))), max(1.0, float(np.nanmax(y)))
            self.p_cusum.setYRange(lo, hi * 1.15, padding=0)   # o preenchimento atrapalha o auto-ajuste
        self._kpis()

    def _kpis(self):
        """Indicadores da estratégia acompanhada (D quando 'Todas')."""
        h1, h2 = self.h1, self.h2
        e = "D" if self.sel == "Todas" else self.sel
        if e == "D":
            if h2 > 0:
                h, k, rot = h2, "D", "D – programação dinâmica"
            elif h1 > 0:
                h, k, rot = h1, "Dtr", "prévia: D tempo real"
            else:
                return
        else:
            if h1 <= 0:
                return
            h, k, rot = h1, e, NOMES[e]
        eA = self.Wt["A"][:h].sum() / 1000
        eX = self.Wt[k][:h].sum() / 1000
        cA = (self.Wt["A"][:h] * self.tarifa[:h]).sum()
        cX = (self.Wt[k][:h] * self.tarifa[:h]).sum()
        self.k_energia.define(f"{br(eX, 1)} MWh", f"{rot} · A: {br(eA, 1)} MWh")
        if e == "A":
            self.k_econ.define("referência", "A Sequencial é a base de comparação")
            self.k_reais.define(reais(cA), "custo acumulado da Sequencial")
        else:
            pct = 100 * (eA - eX) / eA if eA else 0
            self.k_econ.define(f"{br(pct, 2)} %", f"{br(eA - eX, 1)} MWh evitados no período")
            pc = 100 * (cA - cX) / cA if cA else 0
            self.k_reais.define(reais(cA - cX), f"{br(pc, 2)} % do custo da Sequencial")
        self.k_data.define(self.datas[h - 1], self.fase_txt)

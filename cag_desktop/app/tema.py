# -*- coding: utf-8 -*-
"""Temas claro e escuro.

A folha de estilo tema.qss é escrita com as cores do tema claro; o tema escuro é
obtido trocando cada cor pela equivalente da tabela ESCURO. Os gráficos pyqtgraph
são registrados em `registra_plot` e recoloridos quando o tema muda.
"""

import re
import weakref
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import QSettings

# cor do tema claro -> cor do tema escuro
ESCURO = {
    "#f3f5f9": "#0f141c", "#ffffff": "#171d27", "#e3e7ee": "#273041", "#1d2433": "#e6eaf2",
    "#12305c": "#f0f4fb", "#6b7487": "#8d97aa", "#4a5366": "#b3bccb", "#f1f4f9": "#1f2734",
    "#e8f0fe": "#1b2b47", "#1659c7": "#79a8ff", "#8a93a6": "#7a8497", "#d5dbe5": "#323c4e",
    "#24324a": "#dfe5ee", "#f4f7fb": "#1f2734", "#b9c3d3": "#46526a", "#e9eef6": "#263042",
    "#a9b1c0": "#5d677a", "#f7f8fa": "#161b24", "#e6e9ef": "#252d3b", "#9dbdf3": "#2a4a7f",
    "#eef4ff": "#9fb6dc", "#c0392b": "#ff7b72", "#e7ebf2": "#232b39", "#e3f6ee": "#12352a",
    "#12805c": "#4ad6a0", "#fdeaea": "#3d1d1f", "#b42318": "#ff8a80", "#eef1f6": "#232b39",
    "#eef1f5": "#222a37", "#fafbfd": "#1a212c", "#f6f8fb": "#1c2330", "#5b6478": "#9aa4b6",
    "#3a4459": "#c5cdda", "#dfe4ec": "#2b3445", "#cfd6e2": "#3a4558",
    # usadas só no código Python (gráficos e tabelas)
    "#c9d0dc": "#3a4558", "#fff4d6": "#3a3016", "#f0f2f6": "#202836",
}

_atual = "claro"
_plots = weakref.WeakSet()
_ouvintes = []          # funções chamadas depois de cada troca de tema


def atual():
    return _atual


def cor(c):
    """Cor `c` (escrita no tema claro) convertida para o tema em uso."""
    return ESCURO.get(c.lower(), c) if _atual == "escuro" else c


def folha_de_estilo():
    txt = (Path(__file__).with_name("tema.qss")).read_text(encoding="utf-8")
    if _atual == "escuro":
        txt = re.sub(r"#[0-9a-fA-F]{6}", lambda m: ESCURO.get(m.group(0).lower(), m.group(0)), txt)
    return txt


def estiliza_plot(pw):
    """Aplica fundo, eixos e legenda do tema a um PlotWidget."""
    pw.setBackground(cor("#ffffff"))
    pi = pw.getPlotItem()
    for nome in ("left", "bottom"):
        ax = pi.getAxis(nome)
        ax.setPen(pg.mkPen(cor("#c9d0dc")))
        ax.setTextPen(pg.mkPen(cor("#5b6478")))
        if ax.label is not None:
            ax.label.setDefaultTextColor(pg.mkColor(cor("#5b6478")))
    leg = pi.legend
    if leg is not None:
        leg.setBrush(pg.mkBrush(cor("#ffffff")))
        leg.setPen(pg.mkPen(cor("#e3e7ee")))
        leg.setLabelTextColor(cor("#3a4459"))
        for _, rot in leg.items:
            rot.setText(rot.text, color=cor("#3a4459"))


def registra_plot(pw):
    _plots.add(pw)
    estiliza_plot(pw)


def ao_trocar(funcao):
    _ouvintes.append(funcao)


def aplica(app, nome):
    """Troca o tema da aplicação inteira e guarda a escolha."""
    global _atual
    _atual = nome
    QSettings("UNIFESSPA", "CAG").setValue("tema", nome)
    app.setStyleSheet(folha_de_estilo())
    for pw in list(_plots):
        estiliza_plot(pw)
    for f in _ouvintes:
        f()


def salvo():
    v = QSettings("UNIFESSPA", "CAG").value("tema", "claro")
    return v if v in ("claro", "escuro") else "claro"

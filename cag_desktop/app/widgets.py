# -*- coding: utf-8 -*-
"""Componentes visuais reutilizáveis: cartões, indicadores (KPI), tabelas de
DataFrame com formatação brasileira e "selos" de OK/FALHA."""

import math

import numpy as np
import pandas as pd
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor, QFont
from .tema import cor
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QHeaderView, QLabel,
                               QTableView, QVBoxLayout, QWidget)


# ---------------------------------------------------------------------------
# Formatação numérica no padrão brasileiro
# ---------------------------------------------------------------------------
def br(v, casas=1):
    """1234.5 -> '1.234,5'."""
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "—"
    s = f"{v:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".").replace("-", "−")


def reais(v, casas=0):
    return "R$ " + br(v, casas)


def formata_celula(coluna, v):
    """Escolhe o formato pelo nome da coluna (R$, %, PLR, COP, MWh ...)."""
    if isinstance(v, (bool, np.bool_)):
        return "sim" if v else "NÃO"
    if isinstance(v, (int, np.integer)):
        return br(int(v), 0)
    if not isinstance(v, (float, np.floating)):
        return "" if v is None else str(v)
    v = float(v)
    if not math.isfinite(v):
        return "—"
    c = coluna.lower()
    if c.startswith("plr"):
        return br(100 * v, 1) + " %"
    if "economia vs a (%)" in c:
        return br(100 * v, 2) + " %"
    if "p-valor" in c or c in ("p(f)",):
        return f"{v:.2e}".replace(".", ",")
    if "(%)" in c or "r$ %" in c or c.endswith("%"):
        return br(v, 2) + " %"
    if "r$" in c or "custo" in c:
        return reais(v, 0)
    if "kw)" in c and ("−" in c or "nm" in c.lower()):
        return br(v, 6)
    if "ide" in c or "cop" in c or c.startswith("ide") or "r2" in c or "r²" in c:
        return br(v, 3)
    if abs(v) >= 100:
        return br(v, 1)
    if abs(v) >= 1:
        return br(v, 3)
    return br(v, 4)


class ModeloDF(QAbstractTableModel):
    """Mostra um DataFrame numa QTableView (somente leitura)."""

    def __init__(self, df=None, destaque=None):
        super().__init__()
        self.df = pd.DataFrame() if df is None else df
        self.destaque = destaque or {}          # linha -> cor de fundo

    def define(self, df, destaque=None):
        self.beginResetModel()
        self.df = df
        self.destaque = destaque or {}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return len(self.df)

    def columnCount(self, parent=QModelIndex()):
        return len(self.df.columns)

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        v = self.df.iat[idx.row(), idx.column()]
        col = str(self.df.columns[idx.column()])
        if role == Qt.DisplayRole:
            return formata_celula(col, v)
        if role == Qt.TextAlignmentRole:
            if isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, (bool, np.bool_)):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        if role == Qt.ForegroundRole:
            if isinstance(v, (bool, np.bool_)) or v in ("sim", "NÃO"):
                ok = bool(v) if isinstance(v, (bool, np.bool_)) else v == "sim"
                return QColor(cor("#12805c" if ok else "#b42318"))
        if role == Qt.FontRole:
            if isinstance(v, (bool, np.bool_)) or v in ("sim", "NÃO") or idx.row() in self.destaque:
                f = QFont()
                f.setBold(True)
                return f
        if role == Qt.BackgroundRole and idx.row() in self.destaque:
            return QColor(cor(self.destaque[idx.row()]))
        return None

    def headerData(self, s, orient, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        if orient == Qt.Horizontal:
            return str(self.df.columns[s])
        return None


class TabelaDF(QTableView):
    def __init__(self, df=None, altura_min=120):
        super().__init__()
        self.modelo = ModeloDF(df)
        self.setModel(self.modelo)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(28)
        h = self.horizontalHeader()
        h.setDefaultAlignment(Qt.AlignCenter | Qt.Alignment(Qt.TextWordWrap))
        h.setMinimumHeight(44)
        h.setSectionResizeMode(QHeaderView.Interactive)
        self.setMinimumHeight(altura_min)
        self.setSelectionBehavior(QTableView.SelectRows)
        self.setWordWrap(False)

    def define(self, df, destaque=None, ajustar=True):
        self.modelo.define(df, destaque)
        if ajustar:
            self.resizeColumnsToContents()
            for c in range(self.modelo.columnCount()):
                w = min(max(self.columnWidth(c), 90), 260)
                self.setColumnWidth(c, w)

    def ajusta_altura(self):
        """Altura exata para mostrar todas as linhas (sem barra de rolagem)."""
        n = self.modelo.rowCount()
        self.setFixedHeight(self.horizontalHeader().height() + 28 * n + 6)


# ---------------------------------------------------------------------------
class Card(QFrame):
    """Cartão branco com título opcional."""

    def __init__(self, titulo=None, sub=None, margem=16):
        super().__init__()
        self.setObjectName("card")
        sombra = QGraphicsDropShadowEffect(self)
        sombra.setBlurRadius(18)
        sombra.setOffset(0, 2)
        sombra.setColor(QColor(18, 48, 92, 18))
        self.setGraphicsEffect(sombra)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(margem, margem - 2, margem, margem)
        self.lay.setSpacing(8)
        if titulo:
            cab = QHBoxLayout()
            col = QVBoxLayout()
            col.setSpacing(0)
            self.lbl_titulo = QLabel(titulo)
            self.lbl_titulo.setObjectName("cardTitulo")
            col.addWidget(self.lbl_titulo)
            if sub:
                self.lbl_sub = QLabel(sub)
                self.lbl_sub.setObjectName("cardSub")
                self.lbl_sub.setWordWrap(True)
                col.addWidget(self.lbl_sub)
            cab.addLayout(col, 1)
            self.cab = cab
            self.lay.addLayout(cab)

    def add(self, w, stretch=0):
        if isinstance(w, QWidget):
            self.lay.addWidget(w, stretch)
        else:
            self.lay.addLayout(w, stretch)
        return w


class KPI(Card):
    """Indicador grande: rótulo, valor e linha de apoio, com barra colorida."""

    def __init__(self, rotulo, cor="#1f6feb"):
        super().__init__(margem=14)
        self.setMinimumHeight(96)
        linha = QHBoxLayout()
        self.barra = QFrame()
        self.barra.setFixedWidth(4)
        self.define_cor(cor)
        linha.addWidget(self.barra)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.rot = QLabel(rotulo)
        self.rot.setObjectName("kpiRotulo")
        self.val = QLabel("—")
        self.val.setObjectName("kpiValor")
        self.sub = QLabel(" ")
        self.sub.setObjectName("kpiSub")
        for w in (self.rot, self.val, self.sub):
            col.addWidget(w)
        linha.addLayout(col, 1)
        self.lay.addLayout(linha)

    def define_cor(self, c):
        self.barra.setStyleSheet(f"background:{c}; border-radius:2px;")

    def define(self, valor, sub=" "):
        self.val.setText(valor)
        self.sub.setText(sub)


def chip(texto, tipo="ok"):
    l = QLabel(texto)
    l.setObjectName({"ok": "chipOk", "erro": "chipErro"}.get(tipo, "chipNeutro"))
    return l


def define_chip(l, texto, tipo):
    l.setText(texto)
    l.setObjectName({"ok": "chipOk", "erro": "chipErro"}.get(tipo, "chipNeutro"))
    l.style().unpolish(l)
    l.style().polish(l)

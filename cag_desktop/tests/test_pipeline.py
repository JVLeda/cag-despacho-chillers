# -*- coding: utf-8 -*-
"""Controle de execução: eventos em ordem, pausa e cancelamento."""

import threading
import time

import pytest

from cag.pipeline import Cancelado, Controle, executa


def test_eventos_em_ordem_e_animacao_nao_muda_resultado(ctx, resultado):
    """Os lotes chegam dia a dia e somam o mesmo consumo do resultado final."""
    lotes = {1: [], 2: []}
    fases = []

    def emit(ev):
        if ev["tipo"] == "lote":
            lotes[ev["fase"]].append(ev)
        elif ev["tipo"] == "fase":
            fases.append(ev["fase"])

    R = executa(ctx, emit=emit, controle=Controle(atraso=1e-4), gerar_figuras=False)
    assert fases == [1, 2, 3, 4, 5, 6]
    assert [ev["dia"] for ev in lotes[1]] == list(range(365))
    assert [ev["dia"] for ev in lotes[2]] == list(range(365))
    soma_A = sum(ev["Wt"]["A"].sum() for ev in lotes[1])
    soma_D = sum(ev["Wt"]["D"].sum() for ev in lotes[2])
    assert soma_A == pytest.approx(resultado.res["A"]["Wt"].sum(), rel=1e-12)
    assert soma_D == pytest.approx(resultado.res["D"]["Wt"].sum(), rel=1e-12)
    assert R.resumo["tabela_anual"] == resultado.resumo["tabela_anual"]


def test_pausa_e_cancelamento(ctx):
    controle = Controle(atraso=0.0)
    dias = []
    erro = {}

    def emit(ev):
        if ev["tipo"] == "lote":
            dias.append(ev["dia"])

    def roda():
        try:
            executa(ctx, emit=emit, controle=controle, gerar_figuras=False)
        except Cancelado:
            erro["cancelado"] = True

    t = threading.Thread(target=roda)
    t.start()
    while len(dias) < 5:
        time.sleep(0.01)
    controle.pausar()
    time.sleep(0.2)
    n = len(dias)
    time.sleep(0.4)
    assert len(dias) == n                     # pausado: nenhum dia novo
    controle.retomar()
    while len(dias) < n + 3:
        time.sleep(0.01)
    controle.cancelar()
    t.join(timeout=10)
    assert not t.is_alive() and erro.get("cancelado")

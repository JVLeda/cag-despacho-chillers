# -*- coding: utf-8 -*-
"""Com parâmetros alterados pela interface: PLR ∈ [PLR mín.; 1] sempre; a D
respeita sempre o máximo de partidas; nas regras A/B/C, qualquer violação do
limite (só com limites muito apertados) fica registrada nos eventos."""

import pytest

from cag import ESTRATEGIAS
from cag.contexto import Contexto
from cag.parametros import Parametros
from cag.pipeline import simula_todas


def _cenario(dados, **mud):
    p = Parametros.da_planilha(dados)
    for k, v in mud.items():
        setattr(p, k, v)
    return p


@pytest.mark.parametrize("mudancas", [
    {"plr_min": 0.30, "max_partidas": 1},
    {"plr_min": 0.25, "max_partidas": 3},
])
def test_restricoes_com_parametros_alterados(dados, mudancas):
    p = _cenario(dados, **mudancas)
    # curvas trocadas entre C1 e C3 e Chiller 2 com COP 15 % pior
    p.chillers[0].a, p.chillers[2].a = p.chillers[2].a, p.chillers[0].a
    p.chillers[1].fator_cop = 0.85
    assert p.valida() == []
    ctx = Contexto(dados, p)
    res, extra, verif = simula_todas(ctx, completo=True)
    for e in ESTRATEGIAS:
        v = verif[e]
        assert v["ok_plr"], (e, v)
        assert v["plr_min"] >= p.plr_min - 1e-6 and v["plr_max"] <= 1 + 1e-6
        if e == "D":
            # a programação dinâmica garante o limite por construção
            assert v["ok"] and max(v["part_dia_max"]) <= p.max_partidas
        elif not v["ok_partidas"]:
            # Com limites muito apertados (ex.: 1 partida/dia) o intertravamento
            # do script às vezes precisa soltar a trava; isso é o comportamento da
            # lógica de referência e fica REGISTRADO (a interface mostra FALHA).
            ev = res[e]["eventos"]
            assert ev["liberacoes_forcadas"] + ev["violacoes"] > 0, (e, ev)
    # a D (com DP) nunca gasta mais energia que as regras
    assert res["D"]["Wt"].sum() <= min(res[e]["Wt"].sum() for e in "ABC") + 1e-6


def test_parametros_invalidos_sao_apontados(dados):
    p = _cenario(dados, plr_min=1.2, max_partidas=0)
    p.chillers[0].c = -10.0
    erros = p.valida()
    assert len(erros) >= 3

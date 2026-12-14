# -*- coding: utf-8 -*-
"""
O programa tem de reproduzir o script de referência: compara o resumo gerado
pelo pipeline com resultados/resumo.json (tolerância relativa de 0,01 %;
contagens e textos exatos).
"""

import math

import pytest

TOL_REL = 1e-4          # 0,01 %
TOL_ABS = 1e-6
IGNORAR = {"tempo_execucao_s", "validacao"}


def _compara(a, b, caminho, erros):
    if isinstance(b, dict):
        if not isinstance(a, dict):
            erros.append(f"{caminho}: tipo {type(a).__name__} ≠ dict")
            return
        for k in b:
            if k in IGNORAR and caminho == "":
                continue
            if k not in a:
                erros.append(f"{caminho}/{k}: ausente")
                continue
            _compara(a[k], b[k], f"{caminho}/{k}", erros)
    elif isinstance(b, list):
        if len(a) != len(b):
            erros.append(f"{caminho}: tamanho {len(a)} ≠ {len(b)}")
            return
        for i, (x, y) in enumerate(zip(a, b)):
            _compara(x, y, f"{caminho}[{i}]", erros)
    elif isinstance(b, bool) or b is None or isinstance(b, str):
        if a != b:
            erros.append(f"{caminho}: {a!r} ≠ {b!r}")
    elif isinstance(b, int) and not isinstance(a, float):
        if int(a) != b:
            erros.append(f"{caminho}: {a} ≠ {b}")
    else:
        a, b = float(a), float(b)
        if math.isnan(b):
            if not math.isnan(a):
                erros.append(f"{caminho}: {a} ≠ NaN")
        elif abs(a - b) > max(TOL_REL * abs(b), TOL_ABS):
            erros.append(f"{caminho}: {a!r} ≠ {b!r} (dif. rel. {abs(a - b) / max(abs(b), 1e-300):.2e})")


def test_resumo_igual_ao_oraculo(resultado, oraculo):
    erros = []
    _compara(resultado.resumo, oraculo, "", erros)
    assert not erros, f"{len(erros)} divergências:\n" + "\n".join(erros[:40])


def test_validacao_do_otimizador(resultado, oraculo):
    v, o = resultado.resumo["validacao"], oraculo["validacao"]
    assert v["n"] == o["n"]
    assert v["n_NM_melhor_SLSQP_01kW"] == o["n_NM_melhor_SLSQP_01kW"]
    for k in ("max_abs_NM_exaustiva", "min_NM_SLSQP", "max_NM_SLSQP"):
        assert v[k] == pytest.approx(o[k], abs=1e-3), k


def test_valores_chave_do_enunciado(resultado):
    """Valores citados no enunciado do trabalho (arredondados como lá)."""
    tab = {r["Estratégia"][0]: r for r in resultado.resumo["tabela_anual"]}
    assert round(tab["A"]["Consumo (MWh/ano)"], 2) == 3892.48
    assert round(tab["B"]["Consumo (MWh/ano)"], 2) == 3507.79
    assert round(tab["C"]["Consumo (MWh/ano)"], 2) == 3422.49
    assert round(tab["D"]["Consumo (MWh/ano)"], 2) == 3412.54
    assert round(tab["A"]["Custo (R$/ano)"]) == 2784630
    assert round(tab["D"]["Custo (R$/ano)"]) == 2448074
    assert round(tab["D"]["Economia financeira (R$/ano)"]) == 336556
    assert round(tab["D"]["Economia financeira (%)"], 2) == 12.09
    c = resultado.reg["fit_h"].params.values
    assert (round(c[0], 2), round(c[1], 3), round(c[2], 4)) == (-139.54, 14.296, 3.1561)
    est = resultado.reg["est_h"]
    assert round(est["R2"], 4) == 0.9828
    assert round(est["CV(RMSE) %"], 2) == 4.08
    s = resultado.sens.set_index("Cenário").loc["(b) COP Chiller 1 −10 %"]
    assert round(s["Economia D vs A (MWh/ano)"], 2) == 673.27
    assert round(s["Economia D vs A (R$/ano)"]) == 471064
    n = resultado.norm
    assert round(n["economia_ingenua_MWh"], 1) == 154.3
    assert round(n["economia_ipmvp_MWh"], 1) == 500.9
    assert round(n["economia_real_MWh"], 1) == 499.6


def test_restricoes_em_todas_as_estrategias(resultado):
    """PLR ∈ [0,2; 1] e no máximo 2 partidas/dia por chiller (base, sensibilidade, normalização)."""
    for verif in (resultado.verif, resultado.verif_sens, resultado.verif_norm):
        for e, v in verif.items():
            assert v["ok"], (e, v)
            assert v["plr_min"] >= 0.2 - 1e-6 and v["plr_max"] <= 1 + 1e-6
            assert max(v["part_dia_max"]) <= 2

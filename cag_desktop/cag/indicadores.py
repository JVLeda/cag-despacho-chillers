# -*- coding: utf-8 -*-
"""
Indicadores (seções 4 e 6 do script de referência): avaliação hora a hora,
verificação das restrições, tabela comparativa anual, consumo mensal e
faixas de PLR.
"""

import numpy as np
import pandas as pd

from . import ESTRATEGIAS, NOMES
from .modelo import cop, potencia


def avalia(ctx, X, fator_cop=None, tarifa=None):
    """A partir das cargas por máquina (H×3) calcula PLR, COP, potência por
    máquina, potência total, custo horário e partidas."""
    tarifa = ctx.TARIFA if tarifa is None else tarifa
    N_CH = ctx.N_CH
    plr = X / ctx.Q
    lig = X > 1e-9
    W = np.zeros_like(X)
    copm = np.full_like(X, np.nan)
    for i in range(N_CH):
        W[lig[:, i], i] = potencia(ctx, i, plr[lig[:, i], i], fator_cop)
        copm[lig[:, i], i] = cop(ctx, i, plr[lig[:, i], i], fator_cop)
    Wt = W.sum(1)                                    # kWe = kWh em 1 hora
    ant = np.vstack([np.zeros((1, N_CH), bool), lig[:-1]])
    partidas = lig & ~ant
    part_dia = np.zeros((ctx.N_DIAS, N_CH), int)
    np.add.at(part_dia, ctx.DIA, partidas.astype(int))
    return {"X": X, "PLR": plr, "LIG": lig, "W": W, "COP": copm, "Wt": Wt,
            "custo": Wt * tarifa, "partidas": partidas, "part_dia": part_dia}


def potencia_horas(ctx, X, fator_cop=None):
    """Potência total (kWe) de algumas horas – usada nos gráficos ao vivo."""
    plr = X / ctx.Q
    Wt = np.zeros(len(X))
    for i in range(ctx.N_CH):
        on = X[:, i] > 1e-9
        Wt[on] += potencia(ctx, i, plr[on, i], fator_cop)
    return Wt


def verifica_restricoes(ctx, r, nome, carga_h):
    """Confere as restrições obrigatórias em TODAS as horas. Em vez do 'assert'
    do script, devolve um relatório (a interface mostra OK/FALHA)."""
    plr_on = r["PLR"][r["LIG"]]
    erro_balanco = float(np.max(np.abs(r["X"].sum(1) - carga_h)))
    ok_plr = plr_on.min() >= ctx.PLR_MIN - 1e-6 and plr_on.max() <= 1 + 1e-6
    ok_part = r["part_dia"].max() <= ctx.MAX_PARTIDAS
    ok = bool(ok_plr and ok_part and erro_balanco < 1e-3)
    por_chiller = []
    for i in range(ctx.N_CH):
        on = r["LIG"][:, i]
        p = r["PLR"][on, i]
        por_chiller.append({"Estratégia": nome, "Chiller": ctx.CHILLERS[i]["nome"],
                            "Horas ligado": int(on.sum()),
                            "PLR mín.": float(p.min()) if on.any() else np.nan,
                            "PLR máx.": float(p.max()) if on.any() else np.nan,
                            "Máx. partidas/dia": int(r["part_dia"][:, i].max()),
                            "Partidas no ano": int(r["partidas"][:, i].sum()),
                            "OK": bool((not on.any() or (p.min() >= ctx.PLR_MIN - 1e-6 and p.max() <= 1 + 1e-6))
                                       and r["part_dia"][:, i].max() <= ctx.MAX_PARTIDAS)})
    return {"nome": nome, "ok": ok, "ok_plr": bool(ok_plr), "ok_partidas": bool(ok_part),
            "plr_min": float(plr_on.min()), "plr_max": float(plr_on.max()),
            "part_dia_max": r["part_dia"].max(0).tolist(), "erro_balanco": erro_balanco,
            "por_chiller": por_chiller}


def tabela_anual(ctx, res, fator_tarifa=1.0):
    """Tabela comparativa anual (consumo, custo e economias vs. Sequencial)."""
    linhas = []
    EA = res["A"]["Wt"].sum() / 1000
    CA = res["A"]["custo"].sum() * fator_tarifa
    ponta = ctx.PONTA
    for e in ESTRATEGIAS:
        E = res[e]["Wt"].sum() / 1000                    # MWh/ano
        C = res[e]["custo"].sum() * fator_tarifa          # R$/ano
        linhas.append({
            "Estratégia": NOMES[e],
            "Consumo (MWh/ano)": E,
            "Custo (R$/ano)": C,
            "Economia energia (MWh/ano)": EA - E,
            "Economia energia (%)": 100 * (EA - E) / EA,
            "Economia financeira (R$/ano)": CA - C,
            "Economia financeira (%)": 100 * (CA - C) / CA,
            "COP médio do sistema": ctx.CARGA.sum() / res[e]["Wt"].sum(),
            "Consumo na ponta (MWh)": res[e]["Wt"][ponta].sum() / 1000,
            "Custo na ponta (R$)": res[e]["custo"][ponta].sum() * fator_tarifa,
            "Partidas no ano (C1/C2/C3)": "/".join(str(v) for v in res[e]["partidas"].sum(0)),
            "Horas ligado (C1/C2/C3)": "/".join(str(v) for v in res[e]["LIG"].sum(0)),
        })
    return pd.DataFrame(linhas)


def consumo_mensal(ctx, res, chave="Wt", escala=1 / 1000):
    """Tabela 12 × estratégias (MWh/mês ou R$/mês)."""
    return pd.DataFrame({NOMES[e]: pd.Series(res[e][chave] * escala).groupby(ctx.MES).sum()
                         for e in ESTRATEGIAS}).rename_axis("Mês")


def faixas_plr(ctx, res):
    """Percentis do PLR de cada máquina quando ligada, por estratégia, e o
    COP médio ponderado pela energia (Σ carga / Σ potência)."""
    linhas = []
    for e in ESTRATEGIAS:
        for i in range(ctx.N_CH):
            on = res[e]["LIG"][:, i]
            p = res[e]["PLR"][on, i]
            linhas.append({"Estratégia": NOMES[e], "Chiller": ctx.CHILLERS[i]["nome"],
                           "Horas ligado": int(on.sum()),
                           "PLR P5": np.percentile(p, 5) if on.any() else np.nan,
                           "PLR P25": np.percentile(p, 25) if on.any() else np.nan,
                           "PLR mediana": np.median(p) if on.any() else np.nan,
                           "PLR P75": np.percentile(p, 75) if on.any() else np.nan,
                           "PLR P95": np.percentile(p, 95) if on.any() else np.nan,
                           "COP médio ponderado": (res[e]["X"][on, i].sum() / res[e]["W"][on, i].sum())
                           if on.any() else np.nan,
                           "Energia elétrica (MWh)": res[e]["W"][:, i].sum() / 1000})
    return pd.DataFrame(linhas)

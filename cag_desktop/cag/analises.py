# -*- coding: utf-8 -*-
"""
Análises complementares (seções 5 e 9 do script de referência): validação do
otimizador, sensibilidade, custo das partidas e tabela de variantes.
"""

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from . import NOMES
from .dp import programacao_dinamica
from .indicadores import tabela_anual
from .modelo import potencia, viavel


def valida_otimizador(ctx, despacho_otimo, n_amostras=200, semente=42, progresso=None):
    """Sorteia horas e combinações, resolve com (i) o Nelder–Mead do Anexo I,
    (ii) scipy SLSQP com restrições explícitas e (iii) busca exaustiva em
    grade fina (passo 0,001 de PLR). Mostra que o NM acha o ótimo global.
    'progresso(i, n)' é chamado a cada amostra (para a barra da interface)."""
    Q, PLR_MIN, CARGA, H = ctx.Q, ctx.PLR_MIN, ctx.CARGA, ctx.H
    fc = ctx.fator()
    rng = np.random.default_rng(semente)
    linhas = []
    multi = [k for k in ctx.COMBOS if len(ctx.membros(k)) >= 2]
    while len(linhas) < n_amostras:
        h = int(rng.integers(H))
        mask = int(rng.choice(multi))
        carga = CARGA[h]
        if not viavel(ctx, mask, carga):
            continue
        m = ctx.membros(mask)
        w_nm, _ = despacho_otimo(ctx, mask, carga, fc)
        # (ii) SLSQP
        fobj = lambda p: sum(potencia(ctx, i, pi, fc) for i, pi in zip(m, p))
        cons = [{"type": "eq", "fun": lambda p: np.dot(Q[m], p) - carga}]
        p0 = np.full(len(m), carga / Q[m].sum())
        sl = minimize(fobj, p0, method="SLSQP", bounds=[(PLR_MIN, 1)] * len(m),
                      constraints=cons, options={"ftol": 1e-12, "maxiter": 500})
        # (iii) busca exaustiva: varre a(s) máquina(s) livre(s) em passos de 0,001
        g = np.arange(PLR_MIN, 1.0 + 1e-12, 0.001)
        livres, ult = m[:-1], m[-1]
        grades = np.meshgrid(*[g] * len(livres), indexing="ij")
        pl = [gg.ravel() for gg in grades]
        p_ult = (carga - sum(Q[i] * p for i, p in zip(livres, pl))) / Q[ult]
        okg = (p_ult >= PLR_MIN) & (p_ult <= 1)
        wg = (sum(potencia(ctx, i, p[okg], fc) for i, p in zip(livres, pl))
              + potencia(ctx, ult, p_ult[okg], fc))
        w_ex = wg.min() if wg.size else np.nan
        linhas.append({"hora": h, "combinação": ctx.nome_combo(mask), "carga_kWt": carga,
                       "W_NelderMead_kW": w_nm, "W_SLSQP_kW": sl.fun,
                       "W_busca_exaustiva_kW": w_ex,
                       "NM − SLSQP (kW)": w_nm - sl.fun,
                       "NM − exaustiva (kW)": w_nm - w_ex})
        if progresso:
            progresso(len(linhas), n_amostras)
    return pd.DataFrame(linhas)


def sensibilidade(ctx, res_base, res_cop, fator_tarifa):
    """(a) tarifa +10 %: o despacho não muda (D minimiza energia), os custos
    escalam por 1,10; (b) COP do Chiller 1 −10 %: TODAS as estratégias são
    simuladas de novo (a D re-otimiza e passa a evitar o Chiller 1).
    res_cop = resultado de simula_todas com o fator de COP do cenário (b)."""
    pt = f"{(fator_tarifa - 1) * 100:+.0f} %".replace("-", "−")
    pc = f"{(ctx.parametros.sens_fator_cop_c1 - 1) * 100:+.0f} %".replace("-", "−")
    cen = [("Base", res_base, 1.0), (f"(a) Tarifa {pt}", res_base, fator_tarifa),
           (f"(b) COP Chiller 1 {pc}", res_cop, 1.0), ("(a) + (b) combinados", res_cop, fator_tarifa)]
    linhas, detalhes = [], {}
    for nome, r, ft in cen:
        tab = tabela_anual(ctx, r, ft)
        detalhes[nome] = tab
        a, dd = tab.iloc[0], tab.iloc[3]
        linhas.append({"Cenário": nome,
                       "Consumo A (MWh/ano)": a["Consumo (MWh/ano)"],
                       "Consumo D (MWh/ano)": dd["Consumo (MWh/ano)"],
                       "Custo A (R$/ano)": a["Custo (R$/ano)"],
                       "Custo D (R$/ano)": dd["Custo (R$/ano)"],
                       "Economia D vs A (MWh/ano)": dd["Economia energia (MWh/ano)"],
                       "Economia D vs A (%)": dd["Economia energia (%)"],
                       "Economia D vs A (R$/ano)": dd["Economia financeira (R$/ano)"],
                       "Economia D vs A (R$ %)": dd["Economia financeira (%)"],
                       "Horas C1 ligado em D": int(r["D"]["LIG"][:, 0].sum()),
                       "Horas C1 ligado em A": int(r["A"]["LIG"][:, 0].sum())})
    return pd.DataFrame(linhas), detalhes


def custo_das_partidas(ctx, W, penalidades):
    """Compromisso energia × número de partidas: refaz a programação dinâmica
    atribuindo um 'custo equivalente' (kWh) a cada partida (desgaste)."""
    linhas = []
    H, N_CH = ctx.H, ctx.N_CH
    for eps in penalidades:
        combo = programacao_dinamica(ctx, W, eps)
        e = W[np.arange(H), combo].sum() / 1000
        lig = np.array([[(c >> i) & 1 for i in range(N_CH)] for c in combo], bool)
        part = lig & ~np.vstack([np.zeros((1, N_CH), bool), lig[:-1]])
        linhas.append({"Penalidade por partida (kWh)": eps, "Consumo D (MWh/ano)": e,
                       "Partidas/ano C1": int(part[:, 0].sum()), "Partidas/ano C2": int(part[:, 1].sum()),
                       "Partidas/ano C3": int(part[:, 2].sum()), "Partidas/ano total": int(part.sum())})
    return pd.DataFrame(linhas)


def tabela_variantes(ctx, res, extra):
    """Tabela de variantes da análise crítica (mesma do programa principal do script)."""
    EA = res["A"]["Wt"].sum()
    var_lista = [(NOMES["A"], res["A"]), ("A sem intertravamento*", extra["A sem intertravamento"]),
                 ("A com divisão ótima (mesmas máquinas)", extra["A com divisão ótima"]),
                 (NOMES["B"], res["B"]), ("B sem intertravamento*", extra["B sem intertravamento"]),
                 (NOMES["C"], res["C"]), ("C sem intertravamento*", extra["C sem intertravamento"]),
                 ("D tempo real (sem previsão)", extra["D tempo real (sem previsão)"]),
                 (NOMES["D"] + " (programação dinâmica)", res["D"]),
                 ("D sem limite de partidas*", extra["D sem limite de partidas"])]
    return pd.DataFrame([{
        "Variante": n, "Consumo (MWh/ano)": r["Wt"].sum() / 1000, "Custo (R$/ano)": r["custo"].sum(),
        "Economia vs A (%)": (EA - r["Wt"].sum()) / EA,
        "Máx. partidas/dia C1/C2/C3": "/".join(str(v) for v in r["part_dia"].max(0)),
        "Partidas/ano C1/C2/C3": "/".join(str(v) for v in r["partidas"].sum(0)),
        "Respeita ≤ 2 partidas/dia": "sim" if r["part_dia"].max() <= ctx.MAX_PARTIDAS else "NÃO"}
        for n, r in var_lista])

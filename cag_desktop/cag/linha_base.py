# -*- coding: utf-8 -*-
"""
Linha de base energética (ISO 50001 / IPMVP) – seção 8 do script de referência.

  E_base = β0 + β1·T_ext + β2·P_prod   (regressão OLS, statsmodels)
  IDE normalizado = E_real / E_base(T, P)   (mensal e anual, ISO 50006)
  CUSUM = Σ [E_base(T, P) − E_real] da Estratégia D
  Incerteza da economia (ASHRAE Guideline 14, com correção de autocorrelação)
  Normalização: ano de verificação hipotético mais quente e com mais produção.
"""

import numpy as np
import pandas as pd
import statsmodels.api as sm

from . import ESTRATEGIAS, NOMES


def estatisticas_ols(fit, y):
    """Indicadores pedidos pelo IPMVP (Apêndice B-2.2) e ASHRAE Guideline 14."""
    n, p = len(y), int(fit.df_model)
    ep = np.sqrt(np.sum(fit.resid ** 2) / (n - p - 1))     # erro padrão da estimativa (Eq. B-11)
    return {"n": n, "R2": fit.rsquared, "R2_ajustado": fit.rsquared_adj,
            "Erro padrão da estimativa": ep,
            "CV(RMSE) %": 100 * ep / y.mean(),                 # Eq. B-12
            "NMBE %": 100 * np.sum(y - fit.fittedvalues) / ((n - p - 1) * y.mean()),
            "F": fit.fvalue, "p(F)": fit.f_pvalue,
            "Durbin-Watson": sm.stats.durbin_watson(fit.resid),
            "Autocorrelação lag-1 dos resíduos": np.corrcoef(fit.resid[:-1], fit.resid[1:])[0, 1]}


def coeficientes(fit, nomes):
    return pd.DataFrame({"Termo": nomes, "Coeficiente": fit.params.values,
                         "Erro padrão": fit.bse.values, "t": fit.tvalues.values,
                         "p-valor": fit.pvalues.values,
                         "IC95% inf": fit.conf_int()[0].values,
                         "IC95% sup": fit.conf_int()[1].values})


def linha_de_base(ctx, res):
    """E_base = β0 + β1·T_ext + β2·P_prod  ajustado sobre a Estratégia A
    (período de referência). Modelo horário (pedido no guia) e modelo diário
    (consolidação recomendada pelo IPMVP, seção 4.8.4)."""
    d = ctx.dados[["Dia_Ano", "Mes", "Temp_Externa_C", "Producao_ton_h"]].copy()
    d["E"] = res["A"]["Wt"]                               # kWh em cada hora
    Xh = sm.add_constant(d[["Temp_Externa_C", "Producao_ton_h"]])
    fit_h = sm.OLS(d["E"], Xh).fit()                      # <- método fit do statsmodels
    g = d.groupby("Dia_Ano").agg(E=("E", "sum"), T=("Temp_Externa_C", "mean"),
                                 P=("Producao_ton_h", "sum"))
    fit_d = sm.OLS(g["E"], sm.add_constant(g[["T", "P"]])).fit()
    reg = {"fit_h": fit_h, "fit_d": fit_d,
           "coef_h": coeficientes(fit_h, ["β0 (intercepto)", "β1 · T_ext (kWh/°C)", "β2 · P_prod (kWh/t)"]),
           "coef_d": coeficientes(fit_d, ["β0 (kWh/dia)", "β1 · T_média (kWh/dia/°C)", "β2 · P_dia (kWh/t)"]),
           "est_h": estatisticas_ols(fit_h, d["E"]), "est_d": estatisticas_ols(fit_d, g["E"]),
           "y_h": d["E"].values, "yhat_h": fit_h.fittedvalues.values,
           "R2_h": fit_h.rsquared, "R2_d": fit_d.rsquared,
           "diario": pd.DataFrame({"E_med": g["E"], "E_prev": fit_d.fittedvalues})}
    return reg


def ide_e_economia(ctx, res, reg):
    """IDE normalizado = E_real / E_base(T, P) – mensal e anual (ISO 50006).
    Economia (energia evitada, IPMVP Eq. 1a) = Σ [E_base(T, P) − E_real]."""
    dados, MES, DIA, CARGA = ctx.dados, ctx.MES, ctx.DIA, ctx.CARGA
    Xh = sm.add_constant(dados[["Temp_Externa_C", "Producao_ton_h"]])
    e_base = reg["fit_h"].predict(Xh).values               # linha de base ajustada (kWh/h)
    ide = pd.DataFrame({NOMES[e]: pd.Series(res[e]["Wt"]).groupby(MES).sum() /
                        pd.Series(e_base).groupby(MES).sum() for e in ESTRATEGIAS})
    ide.loc["Ano"] = [res[e]["Wt"].sum() / e_base.sum() for e in ESTRATEGIAS]
    evit = e_base - res["D"]["Wt"]
    cusum = pd.Series(evit).groupby(DIA).sum().cumsum().values
    # Incerteza da economia (ASHRAE Guideline 14, com correção de autocorrelação)
    est = reg["est_h"]
    n = est["n"]
    rho = est["Autocorrelação lag-1 dos resíduos"]
    n_ef = n * (1 - rho) / (1 + rho)
    F = evit.sum() / e_base.sum()                          # fração economizada
    m = len(evit)
    U = 1.96 * 1.26 * (est["CV(RMSE) %"] / 100) / F * np.sqrt(n / n_ef * (1 + 2 / n) / m)
    intens = pd.DataFrame({
        "Estratégia": [NOMES[e] for e in ESTRATEGIAS],
        "kWh_e por TR·h (= 3,517/COP)": [res[e]["Wt"].sum() / (CARGA.sum() / ctx.PAR["KWT_POR_TR"])
                                         for e in ESTRATEGIAS],
        "kWh_e por t produzida": [res[e]["Wt"].sum() / dados["Producao_ton_h"].sum() for e in ESTRATEGIAS],
        "IDE normalizado (anual)": [res[e]["Wt"].sum() / e_base.sum() for e in ESTRATEGIAS]})
    return {"e_base": e_base, "ide_mensal": ide, "cusum": cusum, "intensidade": intens,
            "economia_MWh": evit.sum() / 1000, "fracao": F, "incerteza_relativa_95": U}


def carga_normalizacao(ctx, dT, dP):
    """Carga térmica do 'ano de verificação' hipotético (+dT °C, +dP de produção),
    a partir de um modelo da carga ajustado nos dados: Carga = γ0 + γ1·T + γ2·P."""
    dados, CARGA = ctx.dados, ctx.CARGA
    Xc = sm.add_constant(dados[["Temp_Externa_C", "Producao_ton_h"]])
    fit_c = sm.OLS(CARGA, Xc).fit()
    T2 = dados["Temp_Externa_C"].values + dT
    P2 = dados["Producao_ton_h"].values * (1 + dP)
    carga2 = CARGA + fit_c.params.iloc[1] * dT + fit_c.params.iloc[2] * (P2 - dados["Producao_ton_h"].values)
    carga2 = np.clip(carga2, ctx.QMIN.min(), ctx.Q.sum())
    return carga2, T2, P2, fit_c


def resultado_normalizacao(ctx, res, reg, res2, T2, P2, fit_c, dT, dP):
    """Compara as três formas de medir a economia no ano de verificação:
      • economia ingênua  = E_A(ano base) − E_D(ano novo)      (sem ajustes)
      • economia IPMVP    = E_base(T_novo, P_novo) − E_D(ano novo)
      • economia 'real'   = E_A(ano novo) − E_D(ano novo)      (contrafactual simulado)"""
    Xn = sm.add_constant(pd.DataFrame({"Temp_Externa_C": T2, "Producao_ton_h": P2}))
    e_base2 = reg["fit_h"].predict(Xn).values
    ED2 = res2["D"]["Wt"].sum()
    return {"dT": dT, "dP": dP, "modelo_carga": fit_c.params.values.tolist(),
            "R2_modelo_carga": fit_c.rsquared,
            "E_A_ano_base_MWh": res["A"]["Wt"].sum() / 1000,
            "E_D_ano_novo_MWh": ED2 / 1000,
            "E_base_ajustada_MWh": e_base2.sum() / 1000,
            "E_A_ano_novo_MWh": res2["A"]["Wt"].sum() / 1000,
            "economia_ingenua_MWh": (res["A"]["Wt"].sum() - ED2) / 1000,
            "economia_ipmvp_MWh": (e_base2.sum() - ED2) / 1000,
            "economia_real_MWh": (res2["A"]["Wt"].sum() - ED2) / 1000}

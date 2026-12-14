# -*- coding: utf-8 -*-
"""
Exportação dos resultados (seção 10 do script de referência).

  exporta_excel  – planilha Resultados_CAG.xlsx idêntica à do script: os totais
                   anuais/mensais e os custos horários são FÓRMULAS do Excel sobre a
                   aba 'Horario' (auditáveis); os demais blocos são valores calculados.
  exporta_csv    – tabelas principais em CSV (separador ';' e vírgula decimal, para o
                   Excel em português abrir direto).
  exporta_json   – resumo.json com as mesmas chaves do script.
  exporta_figuras – as 10 figuras em PNG, SVG ou PDF.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import ESTRATEGIAS, NOMES
from .figuras import salva_figura


def exporta_json(R, arquivo):
    with open(arquivo, "w", encoding="utf-8") as f:
        json.dump(R.resumo, f, ensure_ascii=False, indent=1, default=float)


def tabela_horaria(R):
    """Despacho das 8.760 h (uma linha por hora) – usada no CSV."""
    ctx, res = R.ctx, R.res
    d = ctx.dados
    df = pd.DataFrame({"Data_Hora": d["Data_Hora"].dt.strftime("%Y-%m-%d %H:%M"),
                       "Mes": ctx.MES, "Dia_Ano": ctx.DIA + 1, "Hora": d["Hora"].values,
                       "Posto_Tarifario": d["Posto_Tarifario"].values, "Tarifa (R$/kWh)": ctx.TARIFA,
                       "T_ext (°C)": d["Temp_Externa_C"].values, "Producao (t/h)": d["Producao_ton_h"].values,
                       "Carga (kWt)": ctx.CARGA})
    for e in ESTRATEGIAS:
        df[f"{e} | Combinação"] = [ctx.nome_combo(int(m)) for m in res[e]["combo"]]
        for i in range(ctx.N_CH):
            df[f"{e} | PLR C{i + 1}"] = res[e]["PLR"][:, i]
        df[f"{e} | Potência (kWe)"] = res[e]["Wt"]
        df[f"{e} | Custo (R$)"] = res[e]["custo"]
    return df


def exporta_csv(R, pasta):
    """Grava os CSVs na pasta indicada e devolve a lista de arquivos."""
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    opc = {"sep": ";", "decimal": ",", "encoding": "utf-8-sig", "index": False}
    tabelas = {
        "horario.csv": tabela_horaria(R),
        "tabela_anual.csv": R.tab,
        "consumo_mensal_MWh.csv": R.men.reset_index(),
        "custo_mensal_RS.csv": R.men_c.reset_index(),
        "faixas_plr.csv": R.faixas,
        "variantes.csv": R.variantes,
        "sensibilidade.csv": R.sens,
        "custo_partidas.csv": R.part,
        "validacao_nelder_mead.csv": R.val,
        "regressao_coeficientes_horario.csv": R.reg["coef_h"],
        "regressao_coeficientes_diario.csv": R.reg["coef_d"],
        "ide_mensal.csv": R.ide["ide_mensal"].reset_index(names="Mês"),
        "restricoes.csv": pd.DataFrame([l for e in ESTRATEGIAS for l in R.verif[e]["por_chiller"]]),
        "partidas_diarias.csv": partidas_diarias(R),
    }
    arquivos = []
    for nome, df in tabelas.items():
        df.to_csv(pasta / nome, **opc)
        arquivos.append(pasta / nome)
    return arquivos


def partidas_diarias(R):
    ctx = R.ctx
    datas = ctx.dados.groupby("Dia_Ano")["Data_Hora"].first().dt.strftime("%Y-%m-%d").tolist()
    df = pd.DataFrame({"Dia_Ano": np.arange(1, ctx.N_DIAS + 1), "Data": datas})
    for e in ESTRATEGIAS:
        for i in range(ctx.N_CH):
            df[f"{e} | C{i + 1}"] = R.res[e]["part_dia"][:, i]
    return df


def exporta_figuras(R, pasta, formato="png"):
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    if not getattr(R, "figuras", None):          # geradas sob demanda
        from .figuras import gera_todas
        R.figuras = gera_todas(R)
    arquivos = []
    for nome, fig in R.figuras.items():
        arq = pasta / f"{nome}.{formato}"
        salva_figura(fig, arq)
        arquivos.append(arq)
    return arquivos


def exporta_excel(R, arquivo, progresso=None):
    """Planilha de resultados (cópia de exporta_excel do script de referência).
    Os totais anuais/mensais e os custos horários são FÓRMULAS do Excel sobre a
    aba 'Horario' (auditáveis). Os demais blocos (regressão, sensibilidade...)
    são valores calculados. O Excel recalcula as fórmulas ao abrir o arquivo."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as col

    ctx, res = R.ctx, R.res
    dados, MES, DIA, TARIFA, CARGA, H, N_CH = ctx.dados, ctx.MES, ctx.DIA, ctx.TARIFA, ctx.CARGA, ctx.H, ctx.N_CH
    PAR, CHILLERS, PLR_MIN, MAX_PARTIDAS = ctx.PAR, ctx.CHILLERS, ctx.PLR_MIN, ctx.MAX_PARTIDAS
    faixas, val, reg, ide, norm, sens, part, variantes = (R.faixas, R.val, R.reg, R.ide, R.norm,
                                                          R.sens, R.part, R.variantes)

    wb = Workbook()
    F = Font(name="Arial", size=10)
    FB = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    FT = Font(name="Arial", size=12, bold=True)
    FN = Font(name="Arial", size=9, italic=True, color="666666")
    FILL = PatternFill("solid", fgColor="1F4E79")
    FILL_IN = PatternFill("solid", fgColor="FFF2CC")
    NUM1, NUM2, NUM3 = "#,##0.0", "#,##0.00", "0.000"
    BRL, PCT = '"R$" #,##0', "0.0%"

    def cab(ws, linha, nomes, larg=None):
        for j, n in enumerate(nomes, 1):
            c = ws.cell(linha, j, n)
            c.font, c.fill = FB, FILL
            c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.row_dimensions[linha].height = 32
        if larg:
            for j, w in enumerate(larg, 1):
                ws.column_dimensions[col(j)].width = w

    def escreve_df(ws, df, linha0=1, formatos=None, larg=None):
        cab(ws, linha0, list(df.columns), larg)
        for i, row in enumerate(df.itertuples(index=False), linha0 + 1):
            for j, v in enumerate(row, 1):
                v = None if (isinstance(v, float) and not np.isfinite(v)) else v
                if isinstance(v, (np.integer,)):
                    v = int(v)
                if isinstance(v, (np.floating,)):
                    v = float(v) if np.isfinite(v) else None
                if isinstance(v, (np.bool_,)):
                    v = bool(v)
                c = ws.cell(i, j, v)
                c.font = F
                if formatos and df.columns[j - 1] in formatos:
                    c.number_format = formatos[df.columns[j - 1]]
        return linha0 + len(df) + 1

    # ---------------- Aba Horario (8.760 linhas) -----------------------------
    wh = wb.active
    wh.title = "Horario"
    base_cols = ["Data_Hora", "Mes", "Dia_Ano", "Hora", "Posto_Tarifario", "Tarifa (R$/kWh)",
                 "T_ext (°C)", "Producao (t/h)", "Carga (kWt)"]
    est_cols = ["Combinação", "PLR C1", "PLR C2", "PLR C3", "Potência (kWe)", "Custo (R$)"]
    nomes = base_cols + [f"{e} | {c}" for e in ESTRATEGIAS for c in est_cols]
    cab(wh, 1, nomes, [16, 5, 7, 5, 12, 9, 8, 9, 10] + [9, 7, 7, 7, 10, 10] * 4)
    nb = len(base_cols)
    pos = {}                                   # letra da coluna de potência/custo por estratégia
    for k, e in enumerate(ESTRATEGIAS):
        c0 = nb + 1 + k * len(est_cols)
        pos[e] = {"W": col(c0 + 4), "C": col(c0 + 5), "P1": c0 + 1}
    tar_col = col(6)
    dh = dados["Data_Hora"].dt.strftime("%Y-%m-%d %H:%M").tolist()
    combos_txt = {e: [ctx.nome_combo(int(m)) for m in res[e]["combo"]] for e in ESTRATEGIAS}
    hora, posto = dados["Hora"].tolist(), dados["Posto_Tarifario"].tolist()
    temp, prod = dados["Temp_Externa_C"].tolist(), dados["Producao_ton_h"].tolist()
    for h in range(H):
        r = h + 2
        linha = [dh[h], int(MES[h]), int(DIA[h] + 1), int(hora[h]), posto[h], float(TARIFA[h]),
                 float(temp[h]), float(prod[h]), float(CARGA[h])]
        for j, v in enumerate(linha, 1):
            wh.cell(r, j, v)
        for e in ESTRATEGIAS:
            c0 = pos[e]["P1"] - 1
            wh.cell(r, c0, combos_txt[e][h])
            for i in range(N_CH):
                c = wh.cell(r, c0 + 1 + i, round(float(res[e]["PLR"][h, i]), 6))
                c.number_format = NUM3
            c = wh.cell(r, c0 + 4, round(float(res[e]["Wt"][h]), 4))
            c.number_format = NUM1
            c = wh.cell(r, c0 + 5, f"={pos[e]['W']}{r}*{tar_col}{r}")
            c.number_format = NUM2
        if progresso and h % 876 == 0:
            progresso(0.7 * h / H)
    wh.freeze_panes = "J2"
    ult = H + 1
    rng = lambda letra: f"Horario!${letra}$2:${letra}${ult}"

    # ---------------- Aba Resumo_Anual (fórmulas) ----------------------------
    wr = wb.create_sheet("Resumo_Anual", 0)
    wr["A1"] = "Tabela comparativa anual – CAG com 3 chillers (8.760 h)"
    wr["A1"].font = FT
    cols = ["Estratégia", "Consumo (MWh/ano)", "Custo (R$/ano)", "Economia energia vs A (MWh/ano)",
            "Economia energia vs A (%)", "Economia financeira vs A (R$/ano)", "Economia financeira vs A (%)",
            "COP médio do sistema", "Consumo na ponta (MWh)", "Custo na ponta (R$)",
            "Partidas no ano C1/C2/C3", "Horas ligado C1/C2/C3", "Máx. partidas/dia (qualquer chiller)"]
    cab(wr, 3, cols, [20, 13, 14, 15, 12, 16, 12, 11, 12, 13, 14, 18, 14])
    for k, e in enumerate(ESTRATEGIAS):
        r = 4 + k
        W, C = pos[e]["W"], pos[e]["C"]
        vals = [NOMES[e], f"=SUM({rng(W)})/1000", f"=SUM({rng(C)})",
                f"=$B$4-B{r}", f"=D{r}/$B$4", f"=$C$4-C{r}", f"=F{r}/$C$4",
                f"=SUM({rng('I')})/SUM({rng(W)})",
                f'=SUMIFS({rng(W)},{rng("E")},"Ponta")/1000',
                f'=SUMIFS({rng(C)},{rng("E")},"Ponta")',
                "/".join(str(v) for v in res[e]["partidas"].sum(0)),
                "/".join(str(v) for v in res[e]["LIG"].sum(0)),
                f"=MAX(Partidas_Diarias!{col(3 + k * 3)}2:{col(5 + k * 3)}{ctx.N_DIAS + 1})"]
        fm = [None, NUM1, BRL, NUM1, PCT, BRL, PCT, NUM2, NUM1, BRL, None, None, "0"]
        for j, (v, f) in enumerate(zip(vals, fm), 1):
            c = wr.cell(r, j, v)
            c.font = F
            if f:
                c.number_format = f
    wr["A9"] = ("Totais calculados por fórmulas sobre a aba 'Horario'. Tarifas: ponta R$ "
                f"{PAR['TARIFA_PONTA']:.2f}/kWh, fora de ponta R$ {PAR['TARIFA_FP']:.2f}/kWh.")
    wr["A10"] = (f"Restrições verificadas em todas as horas: PLR ≥ {PLR_MIN:.0%} em toda máquina ligada e "
                 f"≤ {MAX_PARTIDAS} partidas/dia por chiller (coluna M ≤ {MAX_PARTIDAS}).")
    for c in ("A9", "A10"):
        wr[c].font = FN
    wr["A12"] = "Variantes usadas na análise crítica (valores calculados)"
    wr["A12"].font = FT
    escreve_df(wr, variantes, 13, {"Consumo (MWh/ano)": NUM1, "Custo (R$/ano)": BRL,
                                   "Economia vs A (%)": PCT})

    # ---------------- Aba Mensal (fórmulas SUMIFS) ---------------------------
    wm = wb.create_sheet("Mensal", 1)
    wm["A1"] = "Consumo mensal (MWh/mês) e custo mensal (R$/mês) por estratégia"
    wm["A1"].font = FT
    cab(wm, 3, ["Mês"] + [f"{NOMES[e]} (MWh)" for e in ESTRATEGIAS] + [f"{NOMES[e]} (R$)" for e in ESTRATEGIAS],
        [8] + [14] * 8)
    for mth in range(1, 13):
        r = 3 + mth
        wm.cell(r, 1, mth).font = F
        for k, e in enumerate(ESTRATEGIAS):
            c = wm.cell(r, 2 + k, f"=SUMIFS({rng(pos[e]['W'])},{rng('B')},$A{r})/1000")
            c.number_format, c.font = NUM1, F
            c = wm.cell(r, 6 + k, f"=SUMIFS({rng(pos[e]['C'])},{rng('B')},$A{r})")
            c.number_format, c.font = BRL, F
    wm.cell(16, 1, "Total").font = Font(name="Arial", size=10, bold=True)
    for j in range(2, 10):
        c = wm.cell(16, j, f"=SUM({col(j)}4:{col(j)}15)")
        c.number_format = NUM1 if j < 6 else BRL
        c.font = Font(name="Arial", size=10, bold=True)
    if progresso:
        progresso(0.8)

    # ---------------- Aba Partidas_Diarias -----------------------------------
    wp = wb.create_sheet("Partidas_Diarias")
    cab(wp, 1, ["Dia_Ano", "Data"] + [f"{e} | C{i + 1}" for e in ESTRATEGIAS for i in range(N_CH)],
        [8, 11] + [8] * 12)
    datas = dados.groupby("Dia_Ano")["Data_Hora"].first().dt.strftime("%Y-%m-%d").tolist()
    for d in range(ctx.N_DIAS):
        wp.cell(d + 2, 1, d + 1)
        wp.cell(d + 2, 2, datas[d])
        for k, e in enumerate(ESTRATEGIAS):
            for i in range(N_CH):
                wp.cell(d + 2, 3 + 3 * k + i, int(res[e]["part_dia"][d, i]))
    lmax = ctx.N_DIAS + 3
    wp.cell(lmax, 2, "Máximo").font = Font(name="Arial", size=10, bold=True)
    for j in range(3, 15):
        wp.cell(lmax, j, f"=MAX({col(j)}2:{col(j)}{ctx.N_DIAS + 1})").font = Font(name="Arial", size=10, bold=True)
    wp.freeze_panes = "C2"

    # ---------------- Aba Faixas_PLR -----------------------------------------
    wf = wb.create_sheet("Faixas_PLR")
    escreve_df(wf, faixas, 1, {c: "0.0%" for c in faixas.columns if c.startswith("PLR")} |
               {"COP médio ponderado": NUM2, "Energia elétrica (MWh)": NUM1},
               [20, 11, 10, 9, 9, 10, 9, 9, 12, 13])

    # ---------------- Aba Regressao ------------------------------------------
    wg = wb.create_sheet("Regressao")
    wg["A1"] = "Linha de base energética – OLS (statsmodels):  E_base = β0 + β1·T_ext + β2·P_prod"
    wg["A1"].font = FT
    wg["A2"] = "Variável dependente: consumo elétrico da Estratégia A (Sequencial = cenário de referência)."
    wg["A2"].font = FN
    wg["A4"] = "Modelo HORÁRIO (n = 8.760; E em kWh/h, T em °C, P em t/h)"
    wg["A4"].font = Font(name="Arial", size=10, bold=True)
    fmt = {"Coeficiente": "0.0000", "Erro padrão": "0.0000", "t": "0.00", "p-valor": "0.0E+00",
           "IC95% inf": "0.0000", "IC95% sup": "0.0000"}
    lin = escreve_df(wg, reg["coef_h"], 5, fmt, [30, 14, 12, 10, 11, 12, 12])
    est = pd.DataFrame({"Indicador": list(reg["est_h"].keys()), "Valor": [float(v) for v in reg["est_h"].values()]})
    lin = escreve_df(wg, est, lin + 1, {"Valor": "0.0000"})
    wg.cell(lin + 1, 1, "Modelo DIÁRIO (n = 365; E em kWh/dia, T média do dia, P em t/dia)").font = \
        Font(name="Arial", size=10, bold=True)
    lin = escreve_df(wg, reg["coef_d"], lin + 2, fmt)
    est = pd.DataFrame({"Indicador": list(reg["est_d"].keys()), "Valor": [float(v) for v in reg["est_d"].values()]})
    lin = escreve_df(wg, est, lin + 1, {"Valor": "0.0000"})
    wg.cell(lin + 1, 1, "Critérios: R² ≥ 0,75 (IPMVP B-2.2.1); |t| ≥ 2 (IPMVP B-2.2.3); "
                        "CV(RMSE) ≤ 30 % horário e NMBE ≤ ±10 % (ASHRAE Guideline 14).").font = FN

    # ---------------- Aba IDE_Mensal (fórmulas) ------------------------------
    wi = wb.create_sheet("IDE_Mensal")
    wi["A1"] = "Indicador de Desempenho Energético normalizado: IDE = E_real / E_base(T_ext, P_prod)"
    wi["A1"].font = FT
    cab(wi, 3, ["Mês", "E_base modelo (MWh)"] + [f"E real {e} (MWh)" for e in ESTRATEGIAS]
        + [f"IDE {e}" for e in ESTRATEGIAS] + ["Energia evitada D (MWh)"], [8, 13] + [12] * 9)
    eb_m = pd.Series(ide["e_base"]).groupby(MES).sum() / 1000
    for mth in range(1, 13):
        r = 3 + mth
        wi.cell(r, 1, mth)
        c = wi.cell(r, 2, float(eb_m.loc[mth]))
        c.number_format, c.fill = NUM1, FILL_IN
        for k, e in enumerate(ESTRATEGIAS):
            c = wi.cell(r, 3 + k, f"=Mensal!{col(2 + k)}{r}")
            c.number_format = NUM1
            c = wi.cell(r, 7 + k, f"={col(3 + k)}{r}/$B{r}")
            c.number_format = NUM3
        c = wi.cell(r, 11, f"=B{r}-F{r}")
        c.number_format = NUM1
    wi.cell(16, 1, "Ano").font = Font(name="Arial", size=10, bold=True)
    for j in range(2, 7):
        wi.cell(16, j, f"=SUM({col(j)}4:{col(j)}15)").number_format = NUM1
    for k in range(4):
        wi.cell(16, 7 + k, f"={col(3 + k)}16/$B16").number_format = NUM3
    wi.cell(16, 11, "=SUM(K4:K15)").number_format = NUM1
    wi["A18"] = ("Coluna B (amarela) = previsão do modelo horário de linha de base somada no mês (valor calculado). "
                 "IDE < 1 indica desempenho melhor que a linha de base.")
    wi["A18"].font = FN
    escreve_df(wi, ide["intensidade"], 20, {c: NUM3 for c in ide["intensidade"].columns[1:]})

    # ---------------- Sensibilidade / normalização / partidas ----------------
    ws = wb.create_sheet("Sensibilidade")
    ws["A1"] = "Análise de sensibilidade – Estratégia D (Otimizada) frente à A (Sequencial)"
    ws["A1"].font = FT
    fs = {c: (BRL if "R$" in c and "%" not in c else NUM1) for c in sens.columns[1:]}
    fs.update({"Economia D vs A (%)": NUM2, "Economia D vs A (R$ %)": NUM2,
               "Horas C1 ligado em D": "0", "Horas C1 ligado em A": "0"})
    lin = escreve_df(ws, sens, 3, fs, [24] + [14] * 10)
    ws.cell(lin + 1, 1, "Compromisso energia × partidas (programação dinâmica com custo por partida)").font = FT
    lin = escreve_df(ws, part, lin + 2, {"Consumo D (MWh/ano)": NUM1})
    ws.cell(lin + 1, 1, "Demonstração de normalização (IPMVP): ano de verificação hipotético").font = FT
    nd = pd.DataFrame({"Grandeza": list(norm.keys()), "Valor": [str(v) if isinstance(v, list) else float(v)
                                                               for v in norm.values()]})
    escreve_df(ws, nd, lin + 2, {"Valor": NUM2})

    wv = wb.create_sheet("Validacao_NM")
    wv["A1"] = "Validação do Nelder–Mead adaptativo (Anexo I) contra SLSQP e busca exaustiva (passo 0,001 de PLR)"
    wv["A1"].font = FT
    escreve_df(wv, val, 3, {c: "0.000000" for c in val.columns[3:]} | {"carga_kWt": NUM1},
               [7, 13, 11, 15, 13, 17, 15, 17])

    # ---------------- Leia-me ------------------------------------------------
    wl = wb.create_sheet("Leia-me", 0)
    texto = [
        ("Resultados – Otimização Energética e Despacho de uma CAG (Física Geral II – UNIFESSPA)", FT),
        (f"Gerado pelo programa CAG – Despacho Ótimo a partir de {ctx.dados_planilha.arquivo.name}.", F),
        ("", F),
        ("Abas", Font(name="Arial", size=10, bold=True)),
        ("Resumo_Anual – tabela comparativa anual (fórmulas sobre a aba Horario) e variantes da análise crítica.", F),
        ("Mensal – consumo (MWh/mês) e custo (R$/mês) por estratégia (fórmulas SUMIFS).", F),
        ("Horario – despacho das 8.760 h: combinação ligada, PLR de cada chiller, potência e custo.", F),
        ("Partidas_Diarias – partidas por dia e por chiller (a linha 'Máximo' deve ser ≤ o limite).", F),
        ("Faixas_PLR – percentis de PLR, horas ligado e COP médio de cada máquina por estratégia.", F),
        ("Regressao – linha de base OLS (horária e diária) com R², erro padrão, t, p-valor, CV(RMSE).", F),
        ("IDE_Mensal – IDE normalizado mensal e intensidades energéticas.", F),
        ("Sensibilidade – tarifa, COP do Chiller 1, custo das partidas e normalização.", F),
        ("Validacao_NM – comparação do otimizador com SLSQP e busca exaustiva.", F),
        ("", F),
        ("Premissas", Font(name="Arial", size=10, bold=True)),
    ]
    for i, ch in enumerate(CHILLERS):
        fcop = ctx.FATOR_COP[i]
        extra_f = "" if fcop == 1 else f"; fator de COP = {fcop:g}"
        texto.append((f"{ch['nome']}: {ch['cap_TR']:.0f} TR = {ch['cap_kWt']:.1f} kWt; "
                      f"COP = {ch['a']}·PLR² + {ch['b']}·PLR + {ch['c']}{extra_f}", F))
    texto += [
        (f"PLR mínimo = {PLR_MIN:.0%}; máximo de {MAX_PARTIDAS} partidas/dia por chiller; "
         f"1 TR = {PAR['KWT_POR_TR']} kWt.", F),
        (f"Tarifa ponta = R$ {PAR['TARIFA_PONTA']}/kWh (horas do posto 'Ponta'); "
         f"fora de ponta = R$ {PAR['TARIFA_FP']}/kWh.", F),
        ("Partida = transição desligado→ligado; contadores zeram às 00h; antes da 1ª hora do ano tudo desligado.", F),
        ("A/B/C: intertravamento anti-ciclagem (após a última partida permitida no dia a máquina fica ligada até 00h).", F),
        ("D: Nelder–Mead adaptativo (Gao & Han, 2012) por combinação + programação dinâmica nas 8.760 h.", F),
        ("Potência de bombas e torres não está incluída (fora da fronteira de medição dos chillers).", F),
    ]
    for i, (t, fnt) in enumerate(texto, 1):
        wl.cell(i, 1, t).font = fnt
    wl.column_dimensions["A"].width = 120

    for wsx in wb.worksheets:
        for row in wsx.iter_rows():
            for c in row:
                if c.font is None or c.font.name != "Arial":
                    c.font = Font(name="Arial", size=c.font.size if c.font else 10,
                                  bold=c.font.bold if c.font else False)
    if progresso:
        progresso(0.95)
    wb.save(arquivo)
    if progresso:
        progresso(1.0)

# -*- coding: utf-8 -*-
"""
As 10 figuras do relatório (seção 7 do script de referência).

Mesmo código de desenho do script, com duas mudanças técnicas:
  • usa `matplotlib.figure.Figure` (sem pyplot), o que permite criar as figuras
    fora da thread da interface e mostrá-las depois dentro da janela;
  • as funções devolvem a figura em vez de salvar; `salva_figura` grava em
    PNG, SVG ou PDF (formato pela extensão).
"""

import matplotlib
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, ScalarFormatter
import numpy as np

from . import ESTRATEGIAS, NOMES
from .modelo import cop

# Paleta categórica fixa (validada para daltonismo: ΔE adjacente ≥ 11,8) e
# tintas de texto/grade discretas. Cada estratégia tem sempre a mesma cor.
COR = {"A": "#257de0", "B": "#f47230", "C": "#00b894", "D": "#f2a600"}
COR_CH = ["#257de0", "#f47230", "#00b894"]
TINTA, TINTA2, GRADE, EIXO, NEUTRO = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#b5b5b5"
MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]

TITULOS = {
    "fig01_caracterizacao": "Caracterização da carga térmica",
    "fig02_curvas_cop": "Curvas COP × PLR dos chillers",
    "fig03_consumo_mensal": "Consumo mensal por estratégia",
    "fig04_cop_faixas_operacao": "COP × PLR e faixas de operação",
    "fig05_cop_sistema_carga": "COP do sistema × carga da planta",
    "fig06_variantes": "Variantes da análise crítica",
    "fig07_regressao_linha_base": "Regressão da linha de base",
    "fig08_ide_cusum": "IDE mensal e CUSUM da Estratégia D",
    "fig09_sensibilidade": "Análise de sensibilidade",
    "fig10_normalizacao": "Normalização (IPMVP)",
}


def estilo():
    matplotlib.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
        "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
        "axes.edgecolor": EIXO, "axes.labelcolor": TINTA2, "axes.titlecolor": TINTA,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRADE, "grid.linewidth": 0.8, "axes.axisbelow": True,
        "xtick.color": TINTA2, "ytick.color": TINTA2, "text.color": TINTA,
        "legend.frameon": False, "figure.dpi": 110, "savefig.dpi": 220,
        "lines.linewidth": 2, "lines.solid_capstyle": "round",
    })


def milhar(v, casas=0):
    """Formata número no padrão brasileiro (1.234,5)."""
    s = f"{v:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


FMT_BR = FuncFormatter(lambda v, _: milhar(v))


def _num_br(v, _pos=None):
    """Rótulo de eixo no padrão brasileiro: vírgula decimal e ponto de milhar."""
    if abs(v) >= 1000:
        return milhar(v)
    return f"{v:g}".replace(".", ",").replace("-", "−")


def _formato_br(fig):
    # troca o formatador numérico padrão (ponto decimal) pelo brasileiro
    for a in fig.axes:
        for eixo in (a.xaxis, a.yaxis):
            if isinstance(eixo.get_major_formatter(), ScalarFormatter):
                eixo.set_major_formatter(FuncFormatter(_num_br))
    return fig


def salva_figura(fig, caminho):
    """Salva em PNG/SVG/PDF conforme a extensão do arquivo."""
    fig.savefig(caminho, bbox_inches="tight", facecolor="white")


def fig_caracterizacao(ctx):
    dados, CARGA = ctx.dados, ctx.CARGA
    fig = Figure(figsize=(7.2, 3.0))
    ax = fig.subplots(1, 2, gridspec_kw={"width_ratios": [1.25, 1]})
    mapa = CARGA.reshape(ctx.N_DIAS, 24).T / 1000
    im = ax[0].imshow(mapa, aspect="auto", cmap="Blues", origin="lower",
                      extent=[0.5, ctx.N_DIAS + 0.5, -0.5, 23.5])
    ax[0].set_xlabel("Dia do ano")
    ax[0].set_ylabel("Hora do dia")
    ax[0].set_yticks([0, 6, 12, 18, 23])
    ax[0].grid(False)
    ax[0].set_title("(a) Carga térmica horária (MWt)", loc="left")
    cb = fig.colorbar(im, ax=ax[0], pad=0.02)
    cb.outline.set_visible(False)
    cb.ax.tick_params(colors=TINTA2)
    sc = ax[1].scatter(dados["Producao_ton_h"], CARGA, c=dados["Temp_Externa_C"],
                       cmap="Oranges", s=3, alpha=0.6, linewidths=0)
    ax[1].set_xlabel("Produção (t/h)")
    ax[1].set_ylabel("Carga térmica (kWt)")
    ax[1].yaxis.set_major_formatter(FMT_BR)
    ax[1].set_title("(b) Carga × produção × temperatura", loc="left")
    cb2 = fig.colorbar(sc, ax=ax[1], pad=0.02)
    cb2.set_label("T externa (°C)", color=TINTA2)
    cb2.outline.set_visible(False)
    cb2.ax.tick_params(colors=TINTA2)
    fig.tight_layout()
    return _formato_br(fig)


def fig_curvas_cop(ctx):
    PLR_MIN = ctx.PLR_MIN
    fig = Figure(figsize=(6.4, 3.2))
    ax = fig.subplots()
    p = np.linspace(0.05, 1.0, 200)
    for i, ch in enumerate(ctx.CHILLERS):
        ax.plot(p * 100, cop(ctx, i, p), color=COR_CH[i], label=f"{ch['nome']} ({ch['cap_TR']:.0f} TR)")
        pot = -ch["b"] / (2 * ch["a"])
        if 0 < pot <= 1:
            ax.plot(pot * 100, cop(ctx, i, pot), "o", ms=6, color=COR_CH[i], mec="white", mew=1.5)
            ax.annotate(f"máx. {cop(ctx, i, pot):.2f} em {pot * 100:.0f} %".replace(".", ","),
                        (pot * 100, cop(ctx, i, pot)),
                        textcoords="offset points", xytext=(6, 4), fontsize=8, color=TINTA2)
    ax.axvspan(0, PLR_MIN * 100, color="#f2f2f2", zorder=0)
    ax.axvline(PLR_MIN * 100, color=TINTA2, lw=1.2, ls=(0, (6, 4)))
    ax.text(PLR_MIN * 100 - 1, 3.15, f"PLR mín.\n{PLR_MIN * 100:.0f} %", ha="right", va="bottom",
            fontsize=8, color=TINTA2)
    ax.set_xlim(0, 100)
    ax.set_ylim(3.0, 6.8)
    ax.set_xlabel("Fator de carga parcial – PLR (%)")
    ax.set_ylabel("COP (kWt/kWe)")
    ax.legend(loc="lower right")
    fig.tight_layout()
    return _formato_br(fig)


def fig_consumo_mensal(men):
    fig = Figure(figsize=(7.2, 3.3))
    ax = fig.subplots()
    larg = 0.2
    x = np.arange(12)
    for j, e in enumerate(ESTRATEGIAS):
        ax.bar(x + (j - 1.5) * larg, men[NOMES[e]].values, width=larg * 0.9, color=COR[e],
               label=NOMES[e], zorder=3)
    ax.set_xticks(x, MESES)
    ax.set_ylabel("Consumo elétrico (MWh/mês)")
    ax.set_ylim(0, men.values.max() * 1.12)
    ax.grid(axis="x", visible=False)
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.13), fontsize=8.5)
    fig.tight_layout()
    return _formato_br(fig)


def fig_cop_faixas(ctx, res):
    PLR_MIN = ctx.PLR_MIN
    fig = Figure(figsize=(7.4, 4.6))
    gs = fig.add_gridspec(2, 3, height_ratios=[1.35, 1], hspace=0.08, wspace=0.12)
    p = np.linspace(PLR_MIN, 1, 200)
    for i, ch in enumerate(ctx.CHILLERS):
        a1 = fig.add_subplot(gs[0, i])
        a2 = fig.add_subplot(gs[1, i], sharex=a1)
        a1.plot(p, cop(ctx, i, p), color=TINTA, lw=2)
        pot = -ch["b"] / (2 * ch["a"])
        for a in (a1, a2):
            a.axvline(pot, color=TINTA2, lw=1.2, ls=(0, (6, 4)))
        a1.text(pot, cop(ctx, i, p).min() + 0.02, f" ótimo\n {pot * 100:.0f} %", fontsize=7.5,
                color=TINTA2, va="bottom")
        a1.set_title(f"{ch['nome']} – {ch['cap_TR']:.0f} TR", loc="left")
        a1.set_ylim(4.2, 6.6)
        a1.tick_params(labelbottom=False)
        if i == 0:
            a1.set_ylabel("COP")
        else:
            a1.tick_params(labelleft=False)
        for j, e in enumerate(ESTRATEGIAS):
            y = 3 - j
            on = res[e]["LIG"][:, i]
            if on.sum() == 0:
                a2.text(0.6, y, "não opera", va="center", ha="center", fontsize=7.5, color=TINTA2)
                continue
            q = np.percentile(res[e]["PLR"][on, i], [5, 25, 50, 75, 95])
            a2.plot([q[0], q[4]], [y, y], color=COR[e], lw=2, solid_capstyle="round")
            a2.plot([q[1], q[3]], [y, y], color=COR[e], lw=7, solid_capstyle="butt")
            a2.plot(q[2], y, "o", ms=6, color="white", mec=COR[e], mew=2)
            a2.text(1.0, y + 0.42, f"{on.sum():,} h".replace(",", "."), va="center", ha="right",
                    fontsize=7, color=TINTA2)
        a2.set_ylim(-0.6, 3.6)
        a2.set_yticks([3, 2, 1, 0], ["A", "B", "C", "D"] if i == 0 else [])
        a2.grid(axis="y", visible=False)
        a2.set_xlim(0.16, 1.04)
        a2.set_xticks([0.2, 0.4, 0.6, 0.8, 1.0], ["20", "40", "60", "80", "100"])
        a2.set_xlabel("PLR (%)")
    fig.text(0.5, -0.02, "Faixa de operação (horas ligado): linha fina = P5–P95, barra = P25–P75, "
             "círculo = mediana", ha="center", fontsize=7.5, color=TINTA2)
    handles = [Line2D([], [], color=COR[e], lw=6) for e in ESTRATEGIAS]
    fig.legend(handles, [NOMES[e] for e in ESTRATEGIAS], ncol=4, loc="upper center",
               bbox_to_anchor=(0.5, 1.03), fontsize=8.5)
    return _formato_br(fig)


def fig_cop_sistema(ctx, res):
    CARGA, Q = ctx.CARGA, ctx.Q
    fig = Figure(figsize=(7.0, 4.4))
    ax = fig.subplots(2, 1, sharex=True, gridspec_kw={"height_ratios": [2.2, 1]})
    bordas = np.arange(500, 4400, 100)
    centro = 0.5 * (bordas[1:] + bordas[:-1])
    idx = np.digitize(CARGA, bordas) - 1
    for e in ESTRATEGIAS:
        cs = CARGA / res[e]["Wt"]
        med = [np.median(cs[idx == k]) if (idx == k).sum() >= 5 else np.nan for k in range(len(centro))]
        ax[0].plot(centro, med, color=COR[e], label=NOMES[e])
    for lim, txt in [(Q[0], "Q1"), (Q[2], "Q3"), (Q[0] + Q[1], "Q1+Q2"), (Q[1] + Q[2], "Q2+Q3")]:
        ax[0].axvline(lim, color=EIXO, lw=1, ls=(0, (6, 4)))
        ax[0].text(lim, 6.62, txt, fontsize=7, color=TINTA2, ha="center")
    ax[0].set_ylabel("COP do sistema\n(mediana por faixa)")
    ax[0].set_ylim(4.6, 6.6)
    ax[0].legend(ncol=2, loc="lower right", fontsize=8)
    ax[1].hist(CARGA, bins=bordas, color="#84b9f3", rwidth=0.9, zorder=3)
    ax[1].set_ylabel("Horas/ano")
    ax[1].set_xlabel("Carga térmica da planta (kWt)")
    ax[1].xaxis.set_major_formatter(FMT_BR)
    ax[1].grid(axis="x", visible=False)
    fig.tight_layout()
    return _formato_br(fig)


def fig_variantes(res, extra):
    itens = [(NOMES["A"], res["A"]), ("A com divisão ótima", extra["A com divisão ótima"]),
             (NOMES["B"], res["B"]), (NOMES["C"], res["C"]),
             ("D tempo real (sem previsão)", extra["D tempo real (sem previsão)"]),
             (NOMES["D"] + " (DP)", res["D"]),
             ("D sem limite de partidas*", extra["D sem limite de partidas"])]
    nomes = [n for n, _ in itens][::-1]
    vals = [r["Wt"].sum() / 1000 for _, r in itens][::-1]
    cores = [COR["D"] if n.startswith("D – Otimizada") else NEUTRO for n in nomes]
    fig = Figure(figsize=(7.0, 3.2))
    ax = fig.subplots()
    ax.barh(nomes, vals, color=cores, height=0.6, zorder=3)
    for y, v in enumerate(vals):
        ax.text(v + 8, y, milhar(v, 1), va="center", fontsize=8, color=TINTA)
    x0 = np.floor(min(vals) * 0.95 / 100) * 100      # 3.200 no cenário base, como no script
    ax.set_xlim(x0, max(vals) * 1.04)
    ax.set_xlabel(f"Consumo elétrico anual (MWh/ano) – eixo começa em {milhar(x0)}")
    ax.xaxis.set_major_formatter(FMT_BR)
    ax.grid(axis="y", visible=False)
    ax.text(1.0, -0.28, "* viola o limite de partidas/dia; mostrado só como limite teórico",
            transform=ax.transAxes, ha="right", fontsize=7, color=TINTA2)
    fig.tight_layout()
    return _formato_br(fig)


def fig_regressao(reg):
    fig = Figure(figsize=(7.2, 3.1))
    ax = fig.subplots(1, 2, gridspec_kw={"width_ratios": [1, 1.5]})
    y, yh = reg["y_h"], reg["yhat_h"]
    ax[0].scatter(yh, y, s=2, alpha=0.25, color=COR["A"], linewidths=0)
    lim = [min(y.min(), yh.min()), max(y.max(), yh.max())]
    ax[0].plot(lim, lim, color=TINTA2, lw=1.2, ls=(0, (6, 4)))
    ax[0].set_xlabel("E_base previsto (kWh/h)")
    ax[0].set_ylabel("E medido – Sequencial (kWh/h)")
    ax[0].set_title(f"(a) Modelo horário  R² = {reg['R2_h']:.3f}".replace(".", ","), loc="left")
    d = reg["diario"]
    ax[1].plot(d.index, d["E_med"] / 1000, color=COR["A"], lw=1.6, label="Medido (Sequencial)")
    ax[1].plot(d.index, d["E_prev"] / 1000, color=TINTA, lw=1.0, label="Linha de base (modelo)")
    ax[1].set_xlabel("Dia do ano")
    ax[1].set_ylabel("Energia (MWh/dia)")
    ax[1].set_title(f"(b) Agregado diário  R² = {reg['R2_d']:.3f}".replace(".", ","), loc="left")
    ax[1].legend(loc="upper center", ncol=2, fontsize=8)
    ax[1].set_ylim(d["E_med"].min() / 1000 * 0.85, d["E_med"].max() / 1000 * 1.12)
    fig.tight_layout()
    return _formato_br(fig)


def fig_ide_cusum(ide, cusum):
    fig = Figure(figsize=(7.2, 3.0))
    ax = fig.subplots(1, 2)
    for e in ESTRATEGIAS:
        ax[0].plot(range(1, 13), ide[NOMES[e]], color=COR[e], marker="o", ms=4, label=e)
    ax[0].axhline(1.0, color=TINTA2, lw=1.2, ls=(0, (6, 4)))
    ax[0].set_xticks(range(1, 13), [m[0] for m in MESES])
    ax[0].set_ylabel("IDE normalizado (E real / E base)")
    ax[0].set_title("(a) IDE mensal", loc="left")
    ax[0].legend(ncol=4, fontsize=8, loc="lower left")
    lo = min(0.8, float(np.nanmin(ide.values)) - 0.02)
    hi = max(1.05, float(np.nanmax(ide.values)) + 0.02)
    ax[0].set_ylim(lo, hi)
    dias = np.arange(1, len(cusum) + 1)
    ax[1].plot(dias, cusum / 1000, color=COR["D"])
    ax[1].fill_between(dias, 0, cusum / 1000, color=COR["D"], alpha=0.10, lw=0)
    ax[1].set_xlabel("Dia do ano")
    ax[1].set_ylabel("Energia evitada acumulada (MWh)")
    ax[1].set_title("(b) CUSUM da Estratégia D", loc="left")
    ax[1].text(len(cusum), cusum[-1] / 1000, f"{milhar(cusum[-1] / 1000, 0)} MWh", ha="right", va="bottom",
               fontsize=8, color=TINTA)
    fig.tight_layout()
    return _formato_br(fig)


def fig_sensibilidade(sens):
    fig = Figure(figsize=(7.2, 2.9))
    ax = fig.subplots(1, 2)
    curtos = ["Base", "Tarifa", "COP C1", "Ambos"]
    v = sens["Economia D vs A (R$/ano)"].values / 1000
    ax[0].bar(curtos, v, color=COR["D"], width=0.55, zorder=3)
    for x, val in enumerate(v):
        ax[0].text(x, val + 4, milhar(val, 0), ha="center", fontsize=8)
    ax[0].set_ylabel("Economia D vs. A (mil R$/ano)")
    ax[0].set_ylim(0, max(v.max(), 1) * 1.15)
    ax[0].grid(axis="x", visible=False)
    ax[0].set_title("(a) Economia financeira", loc="left")
    v2 = sens["Custo A (R$/ano)"].values / 1e6
    v3 = sens["Custo D (R$/ano)"].values / 1e6
    x = np.arange(len(curtos))
    ax[1].bar(x - 0.15, v2, width=0.28, color=COR["A"], label="A – Sequencial", zorder=3)
    ax[1].bar(x + 0.15, v3, width=0.28, color=COR["D"], label="D – Otimizada", zorder=3)
    ax[1].set_xticks(x, curtos)
    ax[1].set_ylabel("Custo anual (milhões R$)")
    ax[1].set_ylim(0, v2.max() * 1.18)
    ax[1].grid(axis="x", visible=False)
    ax[1].legend(fontsize=8, ncol=2, loc="upper left")
    ax[1].set_title("(b) Custo anual", loc="left")
    for a in ax:
        a.tick_params(axis="x", labelsize=8)
    fig.tight_layout()
    return _formato_br(fig)


def fig_normalizacao(norm):
    rot = ["Comparação ingênua\n(sem ajuste)", "IPMVP – linha de\nbase ajustada", "Economia real\n(simulada)"]
    v = [norm["economia_ingenua_MWh"], norm["economia_ipmvp_MWh"], norm["economia_real_MWh"]]
    cores = [NEUTRO, COR["D"], TINTA2]
    fig = Figure(figsize=(5.6, 2.8))
    ax = fig.subplots()
    ax.bar(rot, v, color=cores, width=0.55, zorder=3)
    for x, val in enumerate(v):
        ax.text(x, val + 8, f"{milhar(val, 0)} MWh", ha="center", fontsize=8.5)
    ax.set_ylabel("Economia no ano de\nverificação (MWh)")
    ax.set_ylim(min(0, min(v) * 1.18), max(max(v), 1) * 1.18)
    ax.grid(axis="x", visible=False)
    fig.tight_layout()
    return _formato_br(fig)


def gera_todas(R):
    """Dicionário nome -> Figure com as 10 figuras do relatório."""
    estilo()
    ctx, res = R.ctx, R.res
    return {
        "fig01_caracterizacao": fig_caracterizacao(ctx),
        "fig02_curvas_cop": fig_curvas_cop(ctx),
        "fig03_consumo_mensal": fig_consumo_mensal(R.men),
        "fig04_cop_faixas_operacao": fig_cop_faixas(ctx, res),
        "fig05_cop_sistema_carga": fig_cop_sistema(ctx, res),
        "fig06_variantes": fig_variantes(res, R.extra),
        "fig07_regressao_linha_base": fig_regressao(R.reg),
        "fig08_ide_cusum": fig_ide_cusum(R.ide["ide_mensal"].iloc[:12], R.ide["cusum"]),
        "fig09_sensibilidade": fig_sensibilidade(R.sens),
        "fig10_normalizacao": fig_normalizacao(R.norm),
    }

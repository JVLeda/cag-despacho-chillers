# -*- coding: utf-8 -*-
"""
Orquestração completa da simulação (equivale ao `main()` do script de referência),
dividida em fases que emitem EVENTOS para a interface desenhar em tempo real.

Fases (tempo real "híbrido"):
  1. Cenário base, dia a dia: A, B, C (com e sem intertravamento), tabela W* do
     Nelder–Mead, D tempo real e D sem limite – tudo causal, desenhado ao vivo.
  2. Programação dinâmica + linha de base OLS; a D (que só é conhecida depois de
     percorrer o ano inteiro), o CUSUM e o IDE são então REPRODUZIDOS dia a dia.
  3. Validação do Nelder–Mead (SLSQP e busca exaustiva).
  4. Sensibilidade (COP do Chiller 1) – nova simulação completa.
  5. Normalização (ano de verificação) – nova simulação completa; custo das partidas.
  6. Tabelas finais, verificação das restrições, resumo e figuras.

Eventos (dicionários com a chave "tipo"):
  "inicio"   – dados para preparar os gráficos;
  "fase"     – número e nome da fase;
  "lote"     – um dia simulado (fase 1) ou reproduzido (fase 2);
  "progresso"– fração concluída e texto;
  "sens"     – tabela de sensibilidade pronta;
  "fim"      – objeto Resultados.
O controle (pausa/cancelar/velocidade) é verificado entre lotes.
"""

import threading
import time
from types import SimpleNamespace

import numpy as np

from . import ESTRATEGIAS
from . import otimizador_numba
from .analises import custo_das_partidas, sensibilidade, tabela_variantes, valida_otimizador
from .dp import programacao_dinamica
from .indicadores import (avalia, consumo_mensal, faixas_plr, potencia_horas, tabela_anual,
                          verifica_restricoes)
from .linha_base import carga_normalizacao, ide_e_economia, linha_de_base, resultado_normalizacao
from .regras import REGRAS, SimuladorRegra, simulador_D_tempo_real


class Cancelado(Exception):
    """Simulação interrompida pelo usuário."""


class Controle:
    """Pausa, cancelamento e velocidade, compartilhados entre interface e simulação."""

    def __init__(self, atraso=0.0):
        self._rodando = threading.Event()
        self._rodando.set()
        self.cancelado = False
        self.atraso = atraso              # segundos de espera por lote (dia) animado

    def pausar(self):
        self._rodando.clear()

    def retomar(self):
        self._rodando.set()

    def cancelar(self):
        self.cancelado = True
        self._rodando.set()

    @property
    def pausado(self):
        return not self._rodando.is_set()

    def checa(self):
        if self.cancelado:
            raise Cancelado()
        self._rodando.wait()
        if self.cancelado:
            raise Cancelado()

    def espera(self, seg):
        """Espera 'seg' segundos (animação) sem deixar de atender pausa/cancelar."""
        fim = time.perf_counter() + seg
        while True:
            self.checa()
            falta = fim - time.perf_counter()
            if falta <= 0:
                return
            time.sleep(min(falta, 0.03))


def inicios_dos_dias(ctx):
    """Índice da 1ª hora de cada dia (lotes de animação)."""
    return np.flatnonzero(np.r_[True, ctx.DIA[1:] != ctx.DIA[:-1]])


# =============================================================================
# Simulação de um cenário (equivale a simula_todas do script)
# =============================================================================
class Cenario:
    """Simula as 4 estratégias para um cenário (COP e/ou carga modificados).
    completo=True também calcula as variantes usadas na análise crítica.
    O laço horário avança em lotes de 1 dia (`avanca_dia`) para permitir animação."""

    def __init__(self, ctx, fator_cop, carga_h=None, completo=True, otim=otimizador_numba):
        self.ctx, self.fc, self.completo, self.otim = ctx, fator_cop, completo, otim
        self.carga_h = ctx.CARGA if carga_h is None else carga_h
        nh = len(self.carga_h)
        self.W = np.full((nh, 2 ** ctx.N_CH), np.inf)
        self.Xtab = np.zeros((nh, 2 ** ctx.N_CH, ctx.N_CH))
        self.sims = {e: SimuladorRegra(ctx, esc, div, self.carga_h) for e, (esc, div) in REGRAS.items()}
        if completo:
            self.sims_livres = {e: SimuladorRegra(ctx, esc, div, self.carga_h, limitar_partidas=False)
                                for e, (esc, div) in REGRAS.items()}
            self.sim_tr = simulador_D_tempo_real(ctx, self.W, self.Xtab, self.carga_h)
        self.inicios = list(inicios_dos_dias(ctx)) + [nh]

    def avanca_dia(self, d):
        """Simula as horas do dia d (todas as camadas causais)."""
        h0, h1 = self.inicios[d], self.inicios[d + 1]
        self.otim.tabela_otima(self.ctx, self.carga_h, self.fc, h0, h1, self.W, self.Xtab)
        for s in self.sims.values():
            s.avanca(h1)
        if self.completo:
            for s in self.sims_livres.values():
                s.avanca(h1)
            self.sim_tr.avanca(h1)
        return h0, h1

    def finaliza(self):
        """Programação dinâmica, avaliação e verificação das restrições."""
        ctx, fc, carga_h = self.ctx, self.fc, self.carga_h
        nh = len(carga_h)
        res, extra = {}, {}
        for e, s in self.sims.items():
            X, combo, ev = s.resultado()
            res[e] = avalia(ctx, X, fc)
            res[e]["combo"], res[e]["eventos"] = combo, ev
        combo = programacao_dinamica(ctx, self.W)
        X = self.Xtab[np.arange(nh), combo]
        combo_livre = np.argmin(self.W, axis=1)               # ignora partidas
        X_livre = self.Xtab[np.arange(nh), combo_livre]
        res["D"] = avalia(ctx, X, fc)
        res["D"]["combo"] = combo
        verif = {e: verifica_restricoes(ctx, res[e], e, carga_h) for e in ESTRATEGIAS}
        if self.completo:
            # (i) D sem o limite de partidas (limite inferior teórico)
            extra["D sem limite de partidas"] = avalia(ctx, X_livre, fc)
            # (ii) D em tempo real (sem previsão do dia, com intertravamento)
            Xr, _, evr = self.sim_tr.resultado()
            extra["D tempo real (sem previsão)"] = avalia(ctx, Xr, fc)
            extra["D tempo real (sem previsão)"]["eventos"] = evr
            # (iii) A com as MESMAS máquinas ligadas, mas divisão ótima (NM):
            #       separa o ganho de "como dividir" do ganho de "quais ligar"
            XA = self.Xtab[np.arange(nh), res["A"]["combo"]]
            extra["A com divisão ótima"] = avalia(ctx, XA, fc)
            # (iv) regras A, B, C sem o intertravamento (violam as 2 partidas/dia)
            for e, s in self.sims_livres.items():
                Xs, _, _ = s.resultado()
                extra[f"{e} sem intertravamento"] = avalia(ctx, Xs, fc)
            extra["W_tab"], extra["X_tab"] = self.W, self.Xtab
        return res, extra, verif


def simula_todas(ctx, fator_cop=None, carga_h=None, completo=True, otim=otimizador_numba,
                 ao_dia=None):
    """Atalho sem animação: roda o cenário inteiro (usado nos testes)."""
    fc = ctx.fator() if fator_cop is None else fator_cop
    cen = Cenario(ctx, fc, carga_h, completo, otim)
    for d in range(len(cen.inicios) - 1):
        cen.avanca_dia(d)
        if ao_dia:
            ao_dia(d)
    return cen.finaliza()


# =============================================================================
# Execução completa com eventos
# =============================================================================
FASES = {1: "Simulação do cenário base (ao vivo)",
         2: "Programação dinâmica, linha de base e reprodução da D",
         3: "Validação do Nelder–Mead",
         4: "Sensibilidade (COP do Chiller 1)",
         5: "Normalização e custo das partidas",
         6: "Tabelas, restrições e figuras"}
# faixa da barra de progresso ocupada por cada fase
FAIXA = {1: (0.00, 0.40), 2: (0.40, 0.62), 3: (0.62, 0.70), 4: (0.70, 0.82),
         5: (0.82, 0.96), 6: (0.96, 1.00)}


def executa(ctx, emit=None, controle=None, otim=otimizador_numba, gerar_figuras=True):
    """Roda TODAS as simulações e análises do script de referência.
    emit(evento) recebe os eventos; controle = pausa/cancelar/velocidade.
    Retorna um objeto Resultados (SimpleNamespace)."""
    emit = emit or (lambda ev: None)
    controle = controle or Controle()
    t0 = time.time()
    par = ctx.parametros
    fc = ctx.fator()
    inicios = list(inicios_dos_dias(ctx)) + [ctx.H]
    nd = len(inicios) - 1

    def fase(n):
        emit({"tipo": "fase", "fase": n, "nome": FASES[n]})
        progresso(n, 0.0)

    def progresso(n, frac, texto=None):
        a, b = FAIXA[n]
        emit({"tipo": "progresso", "frac": a + (b - a) * min(max(frac, 0.0), 1.0),
              "fase": n, "texto": texto or FASES[n]})

    emit({"tipo": "inicio", "H": ctx.H, "n_dias": nd, "inicios": inicios,
          "carga": ctx.CARGA, "tarifa": ctx.TARIFA, "mes": ctx.MES, "dia": ctx.DIA,
          "datas": ctx.dados["Data_Hora"]})

    # ---------------- Fase 1: cenário base ao vivo ---------------------------
    fase(1)
    base = Cenario(ctx, fc, completo=True, otim=otim)
    ar24 = None
    for d in range(nd):
        controle.checa()
        h0, h1 = base.avanca_dia(d)
        hs = np.arange(h0, h1)
        if ar24 is None or len(ar24) != len(hs):
            ar24 = np.arange(len(hs))
        Xl = base.Xtab[hs, np.argmin(base.W[h0:h1], axis=1)]
        X = {e: base.sims[e].X[h0:h1].copy() for e in "ABC"}
        X["Dtr"] = base.sim_tr.X[h0:h1].copy()
        X["Dsl"] = Xl
        emit({"tipo": "lote", "fase": 1, "dia": d, "h0": h0, "h1": h1, "X": X,
              "Wt": {k: potencia_horas(ctx, v, fc) for k, v in X.items()}})
        progresso(1, (d + 1) / nd, f"Simulando o cenário base – dia {d + 1} de {nd}")
        if controle.atraso > 0:
            controle.espera(controle.atraso)

    # ---------------- Fase 2: DP + linha de base + reprodução ----------------
    fase(2)
    controle.checa()
    res, extra, verif = base.finaliza()
    reg = linha_de_base(ctx, res)
    ide = ide_e_economia(ctx, res, reg)
    emit({"tipo": "linha_base", "e_base": ide["e_base"], "R2": reg["R2_h"],
          "coef": reg["fit_h"].params.values.tolist()})
    evit = ide["e_base"] - res["D"]["Wt"]
    for d in range(nd):
        controle.checa()
        h0, h1 = inicios[d], inicios[d + 1]
        emit({"tipo": "lote", "fase": 2, "dia": d, "h0": h0, "h1": h1,
              "X": {"D": res["D"]["X"][h0:h1]}, "Wt": {"D": res["D"]["Wt"][h0:h1]},
              "e_base": ide["e_base"][h0:h1], "evitada": evit[h0:h1],
              "cusum": float(ide["cusum"][d])})
        progresso(2, (d + 1) / nd, f"Reproduzindo a estratégia D (programação dinâmica) – dia {d + 1} de {nd}")
        if controle.atraso > 0:
            controle.espera(controle.atraso)

    # ---------------- Fase 3: validação do otimizador ------------------------
    fase(3)

    def prog_val(i, n):
        controle.checa()
        if i % 5 == 0 or i == n:
            progresso(3, i / n, f"Validando o Nelder–Mead – amostra {i} de {n}")

    val = valida_otimizador(ctx, otim.despacho_otimo, par.n_validacao, par.semente_validacao, prog_val)

    # ---------------- Fase 4: sensibilidade ----------------------------------
    fase(4)

    def prog_cen(n_fase, rotulo):
        def f(d):
            controle.checa()
            if d % 5 == 4 or d == nd - 1:
                progresso(n_fase, (d + 1) / nd, f"{rotulo} – dia {d + 1} de {nd}")
        return f

    fator_sens = [par.sens_fator_cop_c1] + [1.0] * (ctx.N_CH - 1)
    res_cop, _, verif_cop = simula_todas(ctx, ctx.fator(fator_sens), completo=False, otim=otim,
                                         ao_dia=prog_cen(4, "Re-simulando com COP do Chiller 1 alterado"))
    sens, sens_det = sensibilidade(ctx, res, res_cop, par.sens_fator_tarifa)
    emit({"tipo": "sens", "tabela": sens})

    # ---------------- Fase 5: normalização e custo das partidas --------------
    fase(5)
    carga2, T2, P2, fit_c = carga_normalizacao(ctx, par.norm_dT, par.norm_dP)
    res2, _, verif_norm = simula_todas(ctx, fc, carga_h=carga2, completo=False, otim=otim,
                                       ao_dia=prog_cen(5, "Simulando o ano de verificação (normalização)"))
    norm = resultado_normalizacao(ctx, res, reg, res2, T2, P2, fit_c, par.norm_dT, par.norm_dP)
    norm_extra = {"carga_media_base": float(ctx.CARGA.mean()), "carga_media_nova": float(carga2.mean())}
    controle.checa()
    progresso(5, 0.95, "Custo das partidas (programação dinâmica com penalidade)")
    part = custo_das_partidas(ctx, extra["W_tab"], par.penalidades_partida)

    # ---------------- Fase 6: tabelas finais ---------------------------------
    fase(6)
    R = SimpleNamespace()
    R.ctx, R.res, R.extra, R.verif = ctx, res, extra, verif
    R.verif_sens, R.verif_norm = verif_cop, verif_norm
    R.tab = tabela_anual(ctx, res)
    R.men = consumo_mensal(ctx, res)
    R.men_c = consumo_mensal(ctx, res, "custo", 1)
    R.faixas = faixas_plr(ctx, res)
    R.val, R.reg, R.ide, R.norm, R.norm_extra = val, reg, ide, norm, norm_extra
    R.sens, R.sens_det, R.part = sens, sens_det, part
    R.variantes = tabela_variantes(ctx, res, extra)
    R.tempo_s = time.time() - t0
    R.resumo = monta_resumo(R)
    R.figuras = {}
    if gerar_figuras:
        from .figuras import gera_todas
        progresso(6, 0.3, "Gerando as figuras do relatório")
        R.figuras = gera_todas(R)
    progresso(6, 1.0, "Concluído")
    emit({"tipo": "fim", "resultado": R})
    return R


def monta_resumo(R):
    """Resumo em JSON – mesmas chaves do resultados/resumo.json do script."""
    ctx, res, extra = R.ctx, R.res, R.extra
    dados, CARGA, Q, PAR = ctx.dados, ctx.CARGA, ctx.Q, ctx.PAR
    val, reg, ide = R.val, R.reg, R.ide
    return {
        "parametros": dict(PAR), "chillers": [dict(c) for c in ctx.CHILLERS],
        "carga": {"media": CARGA.mean(), "min": CARGA.min(), "max": CARGA.max(),
                  "total_MWht": CARGA.sum() / 1000, "horas_ponta": int(ctx.PONTA.sum()),
                  "T_media": dados["Temp_Externa_C"].mean(), "T_min": dados["Temp_Externa_C"].min(),
                  "T_max": dados["Temp_Externa_C"].max(), "P_media": dados["Producao_ton_h"].mean(),
                  "P_min": dados["Producao_ton_h"].min(), "P_max": dados["Producao_ton_h"].max(),
                  "corr": dados[["Temp_Externa_C", "Producao_ton_h", "Carga_Termica_kWt"]].corr().values.tolist(),
                  "horas_acima": {str(int(v)): int((CARGA > v).sum()) for v in
                                  [Q[0], Q[1], Q[2], Q[0] + Q[1], Q[0] + Q[2], Q[1] + Q[2], 3 * Q[0]]}},
        "tabela_anual": R.tab.to_dict("records"),
        "mensal_MWh": R.men.round(3).to_dict("list"), "mensal_R$": R.men_c.round(2).to_dict("list"),
        "faixas": R.faixas.to_dict("records"),
        "eventos": {e: res[e].get("eventos") for e in "ABC"},
        "eventos_D_tempo_real": extra["D tempo real (sem previsão)"]["eventos"],
        "combos_D": {ctx.nome_combo(k): int((res["D"]["combo"] == k).sum()) for k in ctx.COMBOS},
        "combos_A": {ctx.nome_combo(k): int((res["A"]["combo"] == k).sum()) for k in ctx.COMBOS},
        "combos_B": {ctx.nome_combo(k): int((res["B"]["combo"] == k).sum()) for k in ctx.COMBOS},
        "combos_C": {ctx.nome_combo(k): int((res["C"]["combo"] == k).sum()) for k in ctx.COMBOS},
        "variantes": R.variantes.to_dict("records"),
        "validacao": {"n": len(val), "max_abs_NM_exaustiva": float(val["NM − exaustiva (kW)"].abs().max()),
                      "min_NM_SLSQP": float(val["NM − SLSQP (kW)"].min()),
                      "max_NM_SLSQP": float(val["NM − SLSQP (kW)"].max()),
                      "n_NM_melhor_SLSQP_01kW": int((val["NM − SLSQP (kW)"] < -0.1).sum())},
        "regressao": {"coef_h": reg["coef_h"].to_dict("records"), "coef_d": reg["coef_d"].to_dict("records"),
                      "est_h": reg["est_h"], "est_d": reg["est_d"]},
        "ide": {"anual": ide["ide_mensal"].loc["Ano"].to_dict(),
                "mensal": ide["ide_mensal"].iloc[:12].to_dict("list"),
                "intensidade": ide["intensidade"].to_dict("records"),
                "economia_MWh": ide["economia_MWh"], "fracao": ide["fracao"],
                "incerteza_relativa_95": ide["incerteza_relativa_95"]},
        "normalizacao": R.norm,
        "sensibilidade": R.sens.to_dict("records"),
        "sens_detalhe": {k: v.to_dict("records") for k, v in R.sens_det.items()},
        "custo_partidas": R.part.to_dict("records"),
        "tempo_execucao_s": R.tempo_s,
    }

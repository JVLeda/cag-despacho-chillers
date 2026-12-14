# -*- coding: utf-8 -*-
"""
3c) Programação dinâmica com limite de partidas (cópia do script de referência).

Estado = (máquinas ligadas, partidas já usadas no dia por máquina)
       = 8 × 3 × 3 × 3 = 216 estados (com 2 partidas/dia). Uma "partida" é
desligado -> ligado. Na virada do dia os contadores de partidas voltam a zero,
mas o estado ligado/desligado continua (máquina ligada às 23h que segue ligada
à 0h não conta partida). Antes da 1ª hora do ano todas as máquinas estão desligadas.

Diferença: as tabelas de predecessores dependem do máximo de partidas escolhido
na interface, então são calculadas por contexto (e guardadas em ctx._dp).
"""

import itertools

import numpy as np


def _predecessores(N_CH, MAX_PARTIDAS, ESTADOS, IDX, novo_dia):
    """Para cada estado-destino, lista os estados de origem possíveis e o
    número de partidas da transição."""
    NE = len(ESTADOS)
    pred = [[] for _ in range(NE)]
    for (s0, c0), k0 in IDX.items():
        for s1 in range(2 ** N_CH):
            novas = s1 & ~s0                         # máquinas que partem agora
            base = (0,) * N_CH if novo_dia else c0
            c1 = tuple(base[i] + ((novas >> i) & 1) for i in range(N_CH))
            if max(c1) <= MAX_PARTIDAS:
                pred[IDX[(s1, c1)]].append((k0, bin(novas).count("1")))
    K = max(len(p) for p in pred)
    P = np.full((NE, K), NE, int)                    # NE = estado "fantasma" (custo ∞)
    N = np.zeros((NE, K))
    for k, lst in enumerate(pred):
        for j, (k0, npart) in enumerate(lst):
            P[k, j], N[k, j] = k0, npart
    return P, N


def tabelas_dp(ctx):
    """Estados e predecessores (pré-calculados uma vez por contexto)."""
    if ctx._dp is None:
        N_CH, MAXP = ctx.N_CH, ctx.MAX_PARTIDAS
        ESTADOS = [(s, c) for s in range(2 ** N_CH)
                   for c in itertools.product(range(MAXP + 1), repeat=N_CH)]
        IDX = {e: k for k, e in enumerate(ESTADOS)}
        P0, N0 = _predecessores(N_CH, MAXP, ESTADOS, IDX, False)
        P1, N1 = _predecessores(N_CH, MAXP, ESTADOS, IDX, True)
        ctx._dp = {"ESTADOS": ESTADOS, "IDX": IDX, "NE": len(ESTADOS),
                   "PRED_MESMO_DIA": P0, "NPART_MESMO_DIA": N0,
                   "PRED_NOVO_DIA": P1, "NPART_NOVO_DIA": N1,
                   "S_DO_ESTADO": np.array([s for s, _ in ESTADOS])}
    return ctx._dp


def programacao_dinamica(ctx, W, eps=None):
    """Recursão de Bellman:  V_h(e) = W[h, s(e)] + min_{e'} [V_{h-1}(e') + ε·partidas]
    Retorna a combinação ótima de cada hora (vetor H)."""
    eps = ctx.parametros.eps_partida if eps is None else eps
    t = tabelas_dp(ctx)
    NE, IDX, S_DO_ESTADO = t["NE"], t["IDX"], t["S_DO_ESTADO"]
    DIA, N_CH = ctx.DIA, ctx.N_CH
    nh = W.shape[0]
    V = np.full(NE + 1, np.inf)
    V[IDX[(0, (0,) * N_CH)]] = 0.0                    # tudo desligado antes de h = 0
    volta = np.zeros((nh, NE), np.int32)
    ar = np.arange(NE)
    for h in range(nh):
        novo = (h == 0) or (DIA[h] != DIA[h - 1])
        P = t["PRED_NOVO_DIA"] if novo else t["PRED_MESMO_DIA"]
        NP = t["NPART_NOVO_DIA"] if novo else t["NPART_MESMO_DIA"]
        cand = V[P] + eps * NP               # custo de chegar por cada origem
        j = np.argmin(cand, axis=1)
        melhor = cand[ar, j]
        volta[h] = P[ar, j]
        Vn = np.full(NE + 1, np.inf)
        Vn[:NE] = melhor + W[h, S_DO_ESTADO]          # + energia da hora (kWh)
        V = Vn
    # Reconstrução do caminho ótimo (de trás para frente)
    e = int(np.argmin(V[:NE]))
    combo = np.zeros(nh, int)
    for h in range(nh - 1, -1, -1):
        combo[h] = S_DO_ESTADO[e]
        e = volta[h, e]
    return combo

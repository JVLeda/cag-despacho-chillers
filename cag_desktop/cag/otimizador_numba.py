# -*- coding: utf-8 -*-
"""
Nelder–Mead adaptativo + grade grossa + "reparo" compilados com Numba.

É o MESMO algoritmo de `otimizador.py` (cópia do script de referência),
reescrito com laços explícitos para o compilador. Cuidados para reproduzir as
mesmas contas, na mesma ordem (e portanto os mesmos resultados):
  • ordenação ESTÁVEL do simplex (inserção, igual a argsort(kind="stable"));
  • centróide = soma das linhas em ordem / n (igual a mean(axis=0));
  • potência da grade e do reparo: a·(PLR²) + b·PLR + c (como `potencia`);
    potência penalizada do objetivo: (a·PLR)·PLR + b·PLR + c (como `w_pen`);
  • argmin devolve o PRIMEIRO mínimo (igual ao numpy).
`nogil=True` libera o GIL: a interface continua respondendo durante o cálculo.
A diferença para a versão Python é da ordem de 1e-12 kW (conferido em test_nm_numba.py).
"""

import sys

import numpy as np
from numba import njit

# Cache de compilação em disco só ao rodar pelo código-fonte; no executável
# (PyInstaller) o Numba compila ao abrir o programa, em segundo plano.
_CACHE = not getattr(sys, "frozen", False)

M_PEN = 1e5          # penalidade (kW por unidade de PLR violada)
PASSO_NM = 0.025     # passo do simplex inicial usado em despacho_otimo
TOL_NM = 1e-7
KMAX_NM = 400


@njit(cache=_CACHE, nogil=True)
def _w_pen(p, q, a, b, c, f, plr_min):
    """Potência com o PLR preso a [PLR mín.; 1] + tamanho da violação."""
    if p < plr_min:
        pc = plr_min
    elif p > 1.0:
        pc = 1.0
    else:
        pc = p
    return q * pc / (f * (a * pc * pc + b * pc + c)), abs(p - pc)


@njit(cache=_CACHE, nogil=True)
def _pot(q, a, b, c, f, plr):
    """W = Q·PLR / COP(PLR), COP = f·(a·PLR² + b·PLR + c)  (função `potencia`)."""
    return q * plr / (f * (a * (plr * plr) + b * plr + c))


@njit(cache=_CACHE, nogil=True)
def _objetivo(z, n, q, a, b, c, f, carga, plr_min):
    """Objetivo penalizado: as n primeiras máquinas são livres; a última fecha Σx = carga."""
    w_tot = 0.0
    pen = 0.0
    resto = carga
    for j in range(n):
        w, v = _w_pen(z[j], q[j], a[j], b[j], c[j], f[j], plr_min)
        w_tot += w
        pen += v
        resto -= q[j] * z[j]
    w, v = _w_pen(resto / q[n], q[n], a[n], b[n], c[n], f[n], plr_min)
    return w_tot + w + M_PEN * (pen + v)


@njit(cache=_CACHE, nogil=True)
def _nelder_mead(x0, n, q, a, b, c, f, carga, plr_min, passo, tol, kmax):
    """Algoritmo 1 do Anexo I (Gao & Han, 2012) – ver otimizador.nelder_mead_adaptativo."""
    ne = max(n, 2)
    alfa = 1.0
    beta = 1.0 + 2.0 / ne
    gama = 0.75 - 1.0 / (2.0 * ne)
    delta = 1.0 - 1.0 / ne
    S = np.empty((n + 1, n))
    for i in range(n + 1):
        for j in range(n):
            S[i, j] = x0[j] + (passo if (i >= 1 and j == i - 1) else 0.0)
    F = np.empty(n + 1)
    for i in range(n + 1):
        F[i] = _objetivo(S[i], n, q, a, b, c, f, carga, plr_min)
    xb = np.empty(n)
    xr = np.empty(n)
    xe = np.empty(n)
    xc = np.empty(n)
    idx = np.empty(n + 1, np.int64)
    k = 0
    while k < kmax:
        # [6] ordenação estável por inserção
        for i in range(n + 1):
            idx[i] = i
        for i in range(1, n + 1):
            j = i
            while j > 0 and F[idx[j - 1]] > F[idx[j]]:
                t = idx[j - 1]
                idx[j - 1] = idx[j]
                idx[j] = t
                j -= 1
        S2 = np.empty_like(S)
        F2 = np.empty_like(F)
        for i in range(n + 1):
            S2[i] = S[idx[i]]
            F2[i] = F[idx[i]]
        S = S2
        F = F2
        # [7] centróide dos n melhores
        for j in range(n):
            s = S[0, j]
            for i in range(1, n):
                s += S[i, j]
            xb[j] = s / n
        # [8] reflexão
        for j in range(n):
            xr[j] = xb[j] + alfa * (xb[j] - S[n, j])
        fr = _objetivo(xr, n, q, a, b, c, f, carga, plr_min)
        if F[0] <= fr and fr < F[n - 1]:                  # [9]
            S[n] = xr
            F[n] = fr
        elif fr < F[0]:                                   # [11]
            for j in range(n):
                xe[j] = xb[j] + beta * (xr[j] - xb[j])    # [12] expansão
            fe = _objetivo(xe, n, q, a, b, c, f, carga, plr_min)
            if fe < fr:
                S[n] = xe
                F[n] = fe
            else:
                S[n] = xr
                F[n] = fr
        else:                                             # [18]
            if fr < F[n]:
                for j in range(n):
                    xc[j] = xb[j] + gama * (xr[j] - xb[j])      # contração externa
            else:
                for j in range(n):
                    xc[j] = xb[j] - gama * (xb[j] - S[n, j])    # contração interna
            fcc = _objetivo(xc, n, q, a, b, c, f, carga, plr_min)
            if fcc < F[n]:
                S[n] = xc
                F[n] = fcc
            else:                                         # encolhimento
                for i in range(1, n + 1):
                    for j in range(n):
                        S[i, j] = S[0, j] + delta * (S[i, j] - S[0, j])
                    F[i] = _objetivo(S[i], n, q, a, b, c, f, carga, plr_min)
        k += 1
        diam = 0.0
        dfm = 0.0
        for i in range(1, n + 1):
            for j in range(n):
                d = abs(S[i, j] - S[0, j])
                if d > diam:
                    diam = d
            d = abs(F[i] - F[0])
            if d > dfm:
                dfm = d
        if diam <= tol or dfm <= tol:
            break
    ib = 0
    for i in range(1, n + 1):
        if F[i] < F[ib]:
            ib = i
    return S[ib].copy(), F[ib], k


@njit(cache=_CACHE, nogil=True)
def _grade(n, q, a, b, c, f, carga, plr_min, grade):
    """Busca grossa (passo 0,05) do ponto inicial – ver otimizador.melhor_ponto_grade."""
    G = grade.size
    best = np.inf
    achou = False
    x0 = np.empty(n)
    if n == 1:
        for i0 in range(G):
            p0 = grade[i0]
            pu = (carga - q[0] * p0) / q[1]
            if pu >= plr_min - 1e-9 and pu <= 1 + 1e-9:
                w = _pot(q[0], a[0], b[0], c[0], f[0], p0) + _pot(q[1], a[1], b[1], c[1], f[1], pu)
                if w < best:
                    best = w
                    x0[0] = p0
                    achou = True
    else:   # n == 2
        for i0 in range(G):
            p0 = grade[i0]
            for i1 in range(G):
                p1 = grade[i1]
                pu = (carga - (q[0] * p0 + q[1] * p1)) / q[2]
                if pu >= plr_min - 1e-9 and pu <= 1 + 1e-9:
                    w = (_pot(q[0], a[0], b[0], c[0], f[0], p0)
                         + _pot(q[1], a[1], b[1], c[1], f[1], p1)) \
                        + _pot(q[2], a[2], b[2], c[2], f[2], pu)
                    if w < best:
                        best = w
                        x0[0] = p0
                        x0[1] = p1
                        achou = True
    if not achou:                          # carga no limite: parte do mesmo PLR
        s = q[0]
        for j in range(1, n):
            s += q[j]
        v = carga / (s + q[n])
        for j in range(n):
            x0[j] = v
    return x0


@njit(cache=_CACHE, nogil=True)
def _despacho(q, a, b, c, f, qmin, carga, plr_min, grade):
    """Despacho ótimo de UMA combinação (máquinas em ordem crescente de índice).
    Retorna (W total kWe, cargas kWt de cada máquina da combinação); W = inf se inviável."""
    k = q.size
    smin = qmin[0]
    smax = q[0]
    for j in range(1, k):
        smin += qmin[j]
        smax += q[j]
    x = np.zeros(k)
    if not (smin - 1e-9 <= carga and carga <= smax + 1e-9):
        return np.inf, x
    if k == 1:
        x[0] = carga
        return _pot(q[0], a[0], b[0], c[0], f[0], carga / q[0]), x
    n = k - 1
    x0 = _grade(n, q, a, b, c, f, carga, plr_min, grade)
    z, fz, it = _nelder_mead(x0, n, q, a, b, c, f, carga, plr_min, PASSO_NM, TOL_NM, KMAX_NM)
    # PLR de cada máquina (a última fecha o balanço) e "reparo" final
    dot = 0.0
    for j in range(n):
        dot += q[j] * z[j]
    p = np.empty(k)
    for j in range(n):
        p[j] = z[j]
    p[n] = (carga - dot) / q[n]
    for j in range(k):
        p[j] = min(max(p[j], plr_min), 1.0)
        x[j] = p[j] * q[j]
    resid = carga
    soma = x[0]
    for j in range(1, k):
        soma += x[j]
    resid = carga - soma
    # ordem decrescente de capacidade (estável)
    ordem = np.empty(k, np.int64)
    for j in range(k):
        ordem[j] = j
    for i in range(1, k):
        j = i
        while j > 0 and q[ordem[j - 1]] < q[ordem[j]]:
            t = ordem[j - 1]
            ordem[j - 1] = ordem[j]
            ordem[j] = t
            j -= 1
    for t in range(k):
        i = ordem[t]
        ajuste = min(max(resid, qmin[i] - x[i]), q[i] - x[i])
        x[i] += ajuste
        resid -= ajuste
    w = 0.0
    for j in range(k):
        w += _pot(q[j], a[j], b[j], c[j], f[j], x[j] / q[j])
    return w, x


@njit(cache=_CACHE, nogil=True)
def _tabela(carga_h, h0, h1, Q, COEF, fc, QMIN, plr_min, grade, W, X):
    """Preenche W[h, mask] e X[h, mask, :] para h em [h0, h1) – ver tabela_otima."""
    nch = Q.size
    for h in range(h0, h1):
        carga = carga_h[h]
        for mask in range(1, 2 ** nch):
            k = 0
            for i in range(nch):
                if (mask >> i) & 1:
                    k += 1
            m = np.empty(k, np.int64)
            t = 0
            for i in range(nch):
                if (mask >> i) & 1:
                    m[t] = i
                    t += 1
            q = np.empty(k)
            a = np.empty(k)
            b = np.empty(k)
            c = np.empty(k)
            f = np.empty(k)
            qm = np.empty(k)
            for t in range(k):
                i = m[t]
                q[t] = Q[i]
                a[t] = COEF[i, 0]
                b[t] = COEF[i, 1]
                c[t] = COEF[i, 2]
                f[t] = fc[i]
                qm[t] = QMIN[i]
            w, x = _despacho(q, a, b, c, f, qm, carga, plr_min, grade)
            if np.isfinite(w):
                W[h, mask] = w
                for t in range(k):
                    X[h, mask, m[t]] = x[t]


# ---- Interface Python ----------------------------------------------------------
def _fc(ctx, fator_cop):
    return np.ones(ctx.N_CH) if fator_cop is None else np.asarray(fator_cop, float)


def tabela_otima(ctx, carga_h=None, fator_cop=None, h0=0, h1=None, W=None, X=None):
    """Mesma assinatura de otimizador.tabela_otima, compilada."""
    carga_h = ctx.CARGA if carga_h is None else np.asarray(carga_h, float)
    nh = len(carga_h)
    h1 = nh if h1 is None else h1
    if W is None:
        W = np.full((nh, 2 ** ctx.N_CH), np.inf)
        X = np.zeros((nh, 2 ** ctx.N_CH, ctx.N_CH))
    _tabela(carga_h, h0, h1, ctx.Q, ctx.COEF, _fc(ctx, fator_cop), ctx.QMIN,
            float(ctx.PLR_MIN), ctx.GRADE_GROSSA, W, X)
    return W, X


def despacho_otimo(ctx, mask, carga, fator_cop=None):
    """Mesma assinatura de otimizador.despacho_otimo (retorna W, X ou inf, None)."""
    m = ctx.membros(mask)
    fc = _fc(ctx, fator_cop)
    w, xm = _despacho(ctx.Q[m], ctx.COEF[m, 0], ctx.COEF[m, 1], ctx.COEF[m, 2], fc[m],
                      ctx.QMIN[m], float(carga), float(ctx.PLR_MIN), ctx.GRADE_GROSSA)
    if not np.isfinite(w):
        return np.inf, None
    x = np.zeros(ctx.N_CH)
    x[m] = xm
    return w, x


def aquecer():
    """Compila as funções (≈ 10–20 s na 1ª vez; depois vem do cache em disco)."""
    Q = np.array([1000.0, 1700.0, 2400.0])
    COEF = np.array([[-3.0, 4.8, 3.6], [-3.8, 5.9, 3.7], [-4.2, 6.7, 3.8]])
    grade = np.round(np.arange(0.2, 1.0 + 1e-9, 0.05), 4)
    W = np.full((2, 8), np.inf)
    X = np.zeros((2, 8, 3))
    _tabela(np.array([1500.0, 3000.0]), 0, 2, Q, COEF, np.ones(3), 0.2 * Q, 0.2, grade, W, X)

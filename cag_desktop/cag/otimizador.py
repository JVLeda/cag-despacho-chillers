# -*- coding: utf-8 -*-
"""
Estratégia D – camadas 3a e 3b do script de referência (versão Python pura).

O problema de cada hora é misto (discreto + contínuo):
  min  Σ_i  W_i(x_i) = Σ_i x_i / COP_i(x_i/Q_i)
  s.a. Σ_i x_i = carga,   0,2·Q_i ≤ x_i ≤ Q_i  (máquinas ligadas),
       partidas_i(dia) ≤ 2.
  3a) Nelder–Mead adaptativo (Anexo I) -> melhor divisão contínua de carga
      para cada uma das 7 combinações de máquinas, em cada hora;
  3b) tabela W*(hora, combinação) com a potência mínima de cada combinação;
  3c) programação dinâmica (módulo dp.py).

Esta é a versão de REFERÊNCIA, copiada do script. O programa usa a versão
compilada (otimizador_numba.py), que faz exatamente as mesmas contas; os testes
comparam as duas.
"""

import numpy as np

from .modelo import potencia, viavel


# ---- 3a) Nelder–Mead com parâmetros adaptativos (Gao & Han, 2012) ----------
def nelder_mead_adaptativo(f, x0, passo=0.05, tol=1e-7, kmax=400):
    """Implementação fiel ao Algoritmo 1 do Anexo I (números de linha entre
    colchetes). Minimiza f: R^n -> R sem usar derivadas.
    Retorna (x*, f(x*), número de iterações)."""
    x0 = np.asarray(x0, float)
    n = x0.size                                            # [1] n = dim(x0)
    # [2] Parâmetros adaptativos. Para n = 1 a fórmula dá δ = 0 (encolhimento
    # degenerado); por isso usa-se n_ef = max(n, 2), que para n = 2 reproduz
    # exatamente os valores clássicos (α=1, β=2, γ=0,5, δ=0,5).
    ne = max(n, 2)
    alfa, beta = 1.0, 1.0 + 2.0 / ne                       # reflexão, expansão
    gama, delta = 0.75 - 1.0 / (2.0 * ne), 1.0 - 1.0 / ne  # contração, encolhimento
    # [3] Simplex inicial: x0 e mais n vértices deslocados de 'passo' em cada eixo
    S = np.vstack([x0, x0 + passo * np.eye(n)])            # (n+1) vértices × n
    F = np.array([f(v) for v in S])
    k = 0                                                  # [4]
    while k < kmax:                                        # [5]
        ordem = np.argsort(F, kind="stable")               # [6] f(x1) ≤ ... ≤ f(xn+1)
        S, F = S[ordem], F[ordem]
        xb = S[:-1].mean(axis=0)                           # [7] centróide dos n melhores
        xr = xb + alfa * (xb - S[-1])                      # [8] reflexão
        fr = f(xr)
        if F[0] <= fr < F[-2]:                             # [9]
            S[-1], F[-1] = xr, fr                          # [10] aceita a reflexão
        elif fr < F[0]:                                    # [11]
            xe = xb + beta * (xr - xb)                     # [12] expansão
            fe = f(xe)
            if fe < fr:                                    # [13]
                S[-1], F[-1] = xe, fe                      # [14] aceita a expansão
            else:
                S[-1], F[-1] = xr, fr                      # [16] aceita a reflexão
        else:                                              # [18]
            if fr < F[-1]:                                 # [19]
                xc = xb + gama * (xr - xb)                 # [20] contração externa
            else:
                xc = xb - gama * (xb - S[-1])              # [22] contração interna
            fc = f(xc)                                     # [24]
            if fc < F[-1]:                                 # [25]
                S[-1], F[-1] = xc, fc                      # [26] aceita a contração
            else:                                          # [27-30] encolhimento
                for i in range(1, n + 1):
                    S[i] = S[0] + delta * (S[i] - S[0])
                    F[i] = f(S[i])
        k += 1                                             # [33]
        diam = np.abs(S[1:] - S[0]).max()                  # [34] critério de parada
        if diam <= tol or np.abs(F[1:] - F[0]).max() <= tol:
            break                                          # [35]
    i_best = int(np.argmin(F))
    return S[i_best].copy(), float(F[i_best]), k           # [38] x* = x1


def melhor_ponto_grade(ctx, livres, ult, carga, fator_cop=None):
    """Busca exaustiva GROSSA (passo 0,05 de PLR) usada só para escolher o
    ponto inicial do Nelder–Mead na bacia do mínimo global."""
    Q, PLR_MIN = ctx.Q, ctx.PLR_MIN
    grades = np.meshgrid(*[ctx.GRADE_GROSSA] * len(livres), indexing="ij")
    pl = [g.ravel() for g in grades]
    p_ult = (carga - sum(Q[i] * p for i, p in zip(livres, pl))) / Q[ult]
    ok = (p_ult >= PLR_MIN - 1e-9) & (p_ult <= 1 + 1e-9)
    if not ok.any():                      # carga no limite: parte do mesmo PLR
        return np.full(len(livres), carga / (Q[livres].sum() + Q[ult]))
    w = (sum(potencia(ctx, i, p[ok], fator_cop) for i, p in zip(livres, pl))
         + potencia(ctx, ult, p_ult[ok], fator_cop))
    k = int(np.argmin(w))
    return np.array([p[ok][k] for p in pl])


def despacho_otimo(ctx, mask, carga, fator_cop=None, x0=None):
    """Melhor divisão da carga entre as máquinas da combinação 'mask'.
    Variáveis livres: PLR das n−1 primeiras máquinas; a última (a maior)
    fecha o balanço de energia (Σx = carga), o que elimina a restrição de
    igualdade. Os limites 0,2 ≤ PLR ≤ 1 entram como penalidade exata (L1)
    de valor muito alto, de modo que o mínimo fica sempre dentro da região
    viável. Retorna (potência total kWe, vetor de cargas kWt)."""
    Q, QMIN, COEF, PLR_MIN, N_CH = ctx.Q, ctx.QMIN, ctx.COEF, ctx.PLR_MIN, ctx.N_CH
    m = ctx.membros(mask)
    if not viavel(ctx, mask, carga):
        return np.inf, None
    if len(m) == 1:                       # uma máquina: não há o que otimizar
        x = np.zeros(N_CH)
        x[m[0]] = carga
        return potencia(ctx, m[0], carga / Q[m[0]], fator_cop), x
    livres, ult = m[:-1], m[-1]
    M = 1e5                               # penalidade (kW por unidade de PLR violada)
    # Coeficientes em floats "puros" (bem mais rápido que numpy p/ 2-3 números)
    fc = [1.0] * N_CH if fator_cop is None else list(fator_cop)
    par_l = [(Q[i], *COEF[i], fc[i]) for i in livres]
    q_u, a_u, b_u, c_u = Q[ult], *COEF[ult]
    f_u = fc[ult]

    def w_pen(p, q, a, b, c, f):
        """Potência com o PLR preso a [0,2; 1] + tamanho da violação."""
        pc = PLR_MIN if p < PLR_MIN else (1.0 if p > 1.0 else p)
        return q * pc / (f * (a * pc * pc + b * pc + c)), abs(p - pc)

    def objetivo(z):
        w_tot, pen, resto = 0.0, 0.0, carga
        for zj, (q, a, b, c, f) in zip(z, par_l):
            w, v = w_pen(zj, q, a, b, c, f)
            w_tot += w
            pen += v
            resto -= q * zj
        w, v = w_pen(resto / q_u, q_u, a_u, b_u, c_u, f_u)   # última máquina fecha Σx = carga
        return w_tot + w + M * (pen + v)

    def plrs(z):
        return np.append(z, (carga - np.dot(Q[livres], z)) / Q[ult])

    # Ponto de partida GLOBAL: a potência de cada máquina, W = Q·PLR/COP(PLR),
    # é côncava em PLR baixo (o COP sobe rápido) e convexa em PLR alto, logo a
    # soma pode ter mais de um mínimo local (ótimos "nas quinas", com máquinas
    # em 20 % ou 100 %). O NM é um método LOCAL; por isso ele parte do melhor
    # ponto de uma grade grossa (passo 0,05 de PLR) e só refina a solução.
    if x0 is None:
        x0 = melhor_ponto_grade(ctx, livres, ult, carga, fator_cop)
    z, fz, _ = nelder_mead_adaptativo(objetivo, x0, passo=0.025)
    # "Reparo" final: garante limites e balanço exatos (ajuste < 1e-6)
    p = np.clip(plrs(z), PLR_MIN, 1.0)
    x = np.zeros(N_CH)
    x[m] = p * Q[m]
    resid = carga - x.sum()
    for i in sorted(m, key=lambda i: -Q[i]):
        ajuste = np.clip(resid, QMIN[i] - x[i], Q[i] - x[i])
        x[i] += ajuste
        resid -= ajuste
    w = sum(potencia(ctx, i, x[i] / Q[i], fator_cop) for i in m)
    return w, x


# ---- 3b) Tabela de potência mínima por hora e combinação -------------------
def tabela_otima(ctx, carga_h=None, fator_cop=None, h0=0, h1=None, W=None, X=None):
    """W[h, mask] = potência mínima (kWe) da combinação 'mask' na hora h
    (inf se a combinação não consegue atender a carga com PLR ∈ [0,2; 1]).
    X[h, mask, :] = cargas (kWt) de cada máquina nessa solução.
    Preenche só as horas [h0, h1) – permite calcular a tabela em lotes."""
    carga_h = ctx.CARGA if carga_h is None else carga_h
    nh = len(carga_h)
    h1 = nh if h1 is None else h1
    if W is None:
        W = np.full((nh, 2 ** ctx.N_CH), np.inf)
        X = np.zeros((nh, 2 ** ctx.N_CH, ctx.N_CH))
    for h in range(h0, h1):
        carga = carga_h[h]
        for mask in ctx.COMBOS:
            w, x = despacho_otimo(ctx, mask, carga, fator_cop)
            if x is not None:
                W[h, mask], X[h, mask] = w, x
    return W, X

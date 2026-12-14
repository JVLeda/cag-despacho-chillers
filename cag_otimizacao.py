#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
===============================================================================
 TRABALHO FINAL – FÍSICA GERAL II – UNIFESSPA (IGE / Campus II)
 Otimização Energética e Despacho de uma Central de Água Gelada (CAG)
 Docente: Prof. Me. Hugo Riviere Silva Moraes
===============================================================================

O que este script faz (na ordem em que aparece no código):

  1. Lê a planilha do docente (curvas COP × PLR, tarifas e as 8.760 horas de
     carga térmica, temperatura externa e produção).
  2. Modela cada chiller pela 1ª Lei aplicada ao ciclo de refrigeração:
           W_el = Q_evap / COP(PLR),   COP(PLR) = a·PLR² + b·PLR + c
  3. Simula as quatro estratégias de despacho pedidas no guia:
       A – Sequencial (linha de base atual)
       B – Igualitária (mesma carga em kWt nas máquinas ligadas)
       C – Proporcional à capacidade (mesmo PLR em todas as máquinas ligadas)
       D – Otimizada: Nelder–Mead adaptativo (Gao & Han, 2012 – Anexo I) para
           repartir a carga + programação dinâmica para escolher, hora a hora,
           as máquinas ligadas respeitando no máximo 2 partidas/dia/chiller.
     Todas respeitam PLR ≥ 20 % e ≤ 2 partidas por dia (verificado no final).
  4. Calcula consumo (MWh), custo (R$), economia frente à Sequencial, consumo
     mensal e a distribuição de PLR de cada máquina.
  5. Gera os gráficos do relatório (consumo mensal, COP × PLR com as faixas de
     operação, COP do sistema × carga, etc.).
  6. Constrói a linha de base energética (ISO 50001 / IPMVP) por regressão
     linear multivariada OLS (statsmodels):  E_base = β0 + β1·T_ext + β2·P_prod
     e define o Indicador de Desempenho Energético (IDE) normalizado.
  7. Faz a análise de sensibilidade (+10 % na tarifa; −10 % no COP do Chiller 1).
  8. Exporta tudo para "resultados/Resultados_CAG.xlsx" e "resultados/*.png".

Uso:
    python cag_otimizacao.py  [caminho/Dados_CAG_8760h_Completo.xlsx]

Dependências (pip install ...):
    numpy pandas scipy matplotlib statsmodels openpyxl

Tempo de execução típico: 1 a 3 minutos (o Nelder–Mead roda ~35 mil vezes
por cenário simulado). Resultados são determinísticos (reprodutíveis).
===============================================================================
"""

import sys
import json
import time
import itertools
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
import statsmodels.api as sm
import matplotlib
matplotlib.use("Agg")                      # gera PNG sem precisar de janela
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

# =============================================================================
# 0. CONFIGURAÇÃO GERAL E LEITURA DOS DADOS
# =============================================================================
PASTA = Path(__file__).resolve().parent
ARQ_DADOS = Path(sys.argv[1]) if len(sys.argv) > 1 else PASTA / "Dados_CAG_8760h_Completo.xlsx"
PASTA_SAIDA = PASTA / "resultados"
PASTA_SAIDA.mkdir(exist_ok=True)

ESTRATEGIAS = ["A", "B", "C", "D"]
NOMES = {"A": "A – Sequencial", "B": "B – Igualitária",
         "C": "C – Proporcional", "D": "D – Otimizada"}


def ler_parametros(arquivo):
    """Lê a aba 'Curvas_COP': parâmetros operacionais, tarifas e coeficientes
    a, b, c de cada chiller. A busca é feita pelo texto da 1ª coluna, para não
    depender da posição exata das células."""
    bruto = pd.read_excel(arquivo, sheet_name="Curvas_COP", header=None)
    rotulo = bruto[0].astype(str).str.strip()

    def valor(texto, col=1):
        linha = bruto[rotulo.str.startswith(texto)]
        return float(linha.iloc[0, col])

    par = {
        "PLR_MIN": valor("Carga Parcial Mínima"),          # 0,20
        "MAX_PARTIDAS": int(valor("Máximo de Partidas")),  # 2 por dia
        "KWT_POR_TR": valor("Fator de Conversão"),         # 3,51685 kWt/TR
        "TARIFA_PONTA": valor("Tarifa Horário de Ponta"),  # R$/kWh
        "TARIFA_FP": valor("Tarifa Horário Fora"),          # R$/kWh
    }
    chillers = []
    for nome in ["Chiller 1", "Chiller 2", "Chiller 3"]:
        cap_tr = valor(nome, 1)
        a, b, c = valor(nome, 3), valor(nome, 4), valor(nome, 5)
        chillers.append({"nome": nome, "cap_TR": cap_tr,
                         "cap_kWt": cap_tr * par["KWT_POR_TR"], "a": a, "b": b, "c": c})
    return par, chillers


PAR, CHILLERS = ler_parametros(ARQ_DADOS)
PLR_MIN = PAR["PLR_MIN"]
MAX_PARTIDAS = PAR["MAX_PARTIDAS"]
Q = np.array([ch["cap_kWt"] for ch in CHILLERS])       # capacidades nominais (kWt)
COEF = np.array([[ch["a"], ch["b"], ch["c"]] for ch in CHILLERS])  # a, b, c
QMIN = PLR_MIN * Q                                      # carga mínima por máquina (kWt)
N_CH = len(Q)

# Perfil horário (8.760 linhas)
dados = pd.read_excel(ARQ_DADOS, sheet_name="Perfil_Horario_8760h")
dados["Data_Hora"] = pd.to_datetime(dados["Data_Hora"])
CARGA = dados["Carga_Termica_kWt"].to_numpy(float)     # kWt (calor a retirar)
TARIFA = dados["Tarifa_kWh"].to_numpy(float)           # R$/kWh de cada hora
DIA = (dados["Dia_Ano"].to_numpy(int) - 1)             # 0..364
MES = dados["Mes"].to_numpy(int)
H = len(CARGA)

# Todas as combinações possíveis de máquinas ligadas, codificadas em bits:
#   bit 0 = Chiller 1, bit 1 = Chiller 2, bit 2 = Chiller 3  (1..7; 0 = tudo desligado)
COMBOS = list(range(1, 2 ** N_CH))


def membros(mask):
    """Índices dos chillers ligados numa combinação (ex.: 0b101 -> [0, 2])."""
    return [i for i in range(N_CH) if (mask >> i) & 1]


def nome_combo(mask):
    return "+".join(f"C{i + 1}" for i in membros(mask)) if mask else "—"


# =============================================================================
# 1. MODELO TERMODINÂMICO DE CADA CHILLER
# =============================================================================
#   COP = Q_evap / W_el  (1ª Lei: Q_cond = Q_evap + W_el)
#   O COP varia com a carga parcial (PLR) segundo o polinômio do fabricante.
#   Potência elétrica de uma máquina com carga x (kWt):  W = x / COP(x / Q_nom)
#   'fator_cop' permite simular degradação (ex.: 0,9 = −10 % no COP).

def cop(i, plr, fator_cop=None):
    a, b, c = COEF[i]
    f = 1.0 if fator_cop is None else fator_cop[i]
    return f * (a * plr ** 2 + b * plr + c)


def potencia(i, plr, fator_cop=None):
    """Potência elétrica (kWe) do chiller i operando no fator de carga 'plr'."""
    return Q[i] * plr / cop(i, plr, fator_cop)


def viavel(mask, carga):
    """Uma combinação só pode atender a carga se  Σ 0,2·Q ≤ carga ≤ Σ Q."""
    m = membros(mask)
    return QMIN[m].sum() - 1e-9 <= carga <= Q[m].sum() + 1e-9


# =============================================================================
# 2. ESTRATÉGIAS BASEADAS EM REGRAS (A, B e C)
# =============================================================================
# Cada estratégia tem duas partes:
#   (i)  escolha do conjunto de máquinas ligadas;
#   (ii) regra de divisão da carga entre elas.
# O limite de 2 partidas/dia é garantido por um INTERTRAVAMENTO ANTI-CICLAGEM
# (lógica típica de CLP): quando um chiller faz a sua 2ª partida do dia, ele
# fica travado ligado até a virada do dia (00h), porque não poderia partir de
# novo. Assim nunca existe 3ª partida. O simulador abaixo é comum às três.

# ---- (ii) Regras de divisão de carga ---------------------------------------
def divide_sequencial(carga, m):
    """A: todas as máquinas ligadas recebem primeiro o mínimo (20 %); o que
    sobra enche as máquinas na ordem 1 → 2 → 3 até 100 %. Equivale a: C1 a
    100 %, a seguinte recebe o restante e, se o restante for menor que 20 %,
    ela fica em 20 % e a anterior é aliviada (como descrito no guia)."""
    x = np.zeros(N_CH)
    x[m] = QMIN[m]
    resto = carga - QMIN[m].sum()
    for i in sorted(m):
        add = min(Q[i] - x[i], resto)
        x[i] += add
        resto -= add
    return x


def divide_igual(carga, m):
    """B: a mesma carga absoluta (kWt) em cada máquina. Quando isso levaria
    alguma máquina para fora de [20 %, 100 %], ela fica no limite e o restante
    é dividido igualmente entre as demais (divisão igualitária com saturação,
    resolvida por bisseção em λ:  x_i = clip(λ, 0,2·Q_i, Q_i),  Σ x_i = carga)."""
    lo, hi = 0.0, Q[m].max()
    for _ in range(100):
        lam = 0.5 * (lo + hi)
        if np.clip(lam, QMIN[m], Q[m]).sum() < carga:
            lo = lam
        else:
            hi = lam
    x = np.zeros(N_CH)
    x[m] = np.clip(0.5 * (lo + hi), QMIN[m], Q[m])
    x[m] *= carga / x[m].sum()            # remove o resíduo numérico da bisseção
    return x


def divide_proporcional(carga, m):
    """C: todas as máquinas ligadas com o MESMO PLR = carga / Σ Q_ligadas."""
    x = np.zeros(N_CH)
    x[m] = Q[m] * carga / Q[m].sum()
    return x


# ---- (i) Regras de escolha das máquinas ligadas -----------------------------
# 'obrig' = máquinas travadas ligadas (intertravamento) ; 'proib' = máquinas
# que já fizeram 2 partidas e estão desligadas (não podem partir de novo).
def _ok(mask, obrig, proib):
    return (mask & obrig) == obrig and (mask & proib) == 0


# Ordem de preferência "menor número de máquinas" (B e C): primeiro conjuntos
# com menos máquinas; empate -> maior capacidade (a maior máquina sozinha
# atende mais carga, logo minimiza o número de máquinas).
ORDEM_MENOR_N = sorted(COMBOS, key=lambda k: (len(membros(k)), -Q[membros(k)].sum()))


def escolhe_A(carga, obrig, proib):
    """A: liga 1; se não der, 1+2; se não der, 1+2+3 (somadas as travadas)."""
    for k in (0b001, 0b011, 0b111):
        mask = k | obrig
        if _ok(mask, obrig, proib) and viavel(mask, carga):
            return mask
    return None


def escolhe_B(carga, obrig, proib):
    """B: menor número de chillers capazes de receber partes IGUAIS dentro de
    [20 %, 100 %]. Se nenhum conjunto permite partes exatamente iguais (carga
    > 3.517 kWt), usa todas as máquinas permitidas com divisão saturada."""
    for mask in ORDEM_MENOR_N:
        m = membros(mask)
        parte = carga / len(m)
        if _ok(mask, obrig, proib) and np.all(parte >= QMIN[m] - 1e-9) and np.all(parte <= Q[m] + 1e-9):
            return mask
    for mask in sorted(COMBOS, key=lambda k: (-len(membros(k)), -Q[membros(k)].sum())):
        if _ok(mask, obrig, proib) and viavel(mask, carga):
            return mask
    return None


def escolhe_C(carga, obrig, proib):
    """C: menor número de chillers que atende a carga com o mesmo PLR em
    [20 %, 100 %] (equivale a Σ0,2·Q ≤ carga ≤ ΣQ)."""
    for mask in ORDEM_MENOR_N:
        if _ok(mask, obrig, proib) and viavel(mask, carga):
            return mask
    return None


def simula_regra(escolhe, divide, carga_h=None, limitar_partidas=True):
    """Simula hora a hora uma estratégia de regras com intertravamento de
    partidas. Retorna (cargas por máquina [H×3], combinação [H], eventos).
    limitar_partidas=False desliga o intertravamento (só para comparação)."""
    carga_h = CARGA if carga_h is None else carga_h
    X = np.zeros((len(carga_h), N_CH))
    combo = np.zeros(len(carga_h), int)
    ligado_ant = 0                       # estado da hora anterior (bits)
    partidas = np.zeros(N_CH, int)       # partidas já feitas no dia
    travado = 0                          # máquinas travadas ligadas
    eventos = {"horas_com_trava_ativa": 0, "liberacoes_forcadas": 0, "violacoes": 0}
    for h, carga in enumerate(carga_h):
        if h == 0 or DIA[h] != DIA[h - 1]:       # virada do dia: zera contadores
            partidas[:] = 0
            travado = 0
        if limitar_partidas:
            proib = sum(1 << i for i in range(N_CH)
                        if partidas[i] >= MAX_PARTIDAS and not (ligado_ant >> i) & 1)
        else:
            proib, travado = 0, 0
        mask = escolhe(carga, travado, proib)
        if mask is None:                         # caso raro: solta a trava
            eventos["liberacoes_forcadas"] += 1
            mask = escolhe(carga, 0, proib)
        if mask is None:                         # não deveria ocorrer
            eventos["violacoes"] += 1
            mask = escolhe(carga, 0, 0)
        if travado and mask != escolhe(carga, 0, 0):
            eventos["horas_com_trava_ativa"] += 1   # a trava mudou a decisão
        novos = mask & ~ligado_ant
        for i in membros(novos):
            partidas[i] += 1
            if limitar_partidas and partidas[i] >= MAX_PARTIDAS:
                travado |= 1 << i                # 2ª partida -> trava até 00h
        travado &= mask
        X[h] = divide(carga, membros(mask))
        combo[h] = mask
        ligado_ant = mask
    return X, combo, eventos


# =============================================================================
# 3. ESTRATÉGIA D – OTIMIZADA
# =============================================================================
# O problema de cada hora é misto (discreto + contínuo):
#   min  Σ_i  W_i(x_i) = Σ_i x_i / COP_i(x_i/Q_i)
#   s.a. Σ_i x_i = carga,   0,2·Q_i ≤ x_i ≤ Q_i  (máquinas ligadas),
#        partidas_i(dia) ≤ 2.
# Resolvemos em três camadas:
#   3a) Nelder–Mead adaptativo (Anexo I) -> melhor divisão contínua de carga
#       para cada uma das 7 combinações de máquinas, em cada hora;
#   3b) tabela W*(hora, combinação) com a potência mínima de cada combinação;
#   3c) programação dinâmica (Bellman) sobre as 8.760 h escolhe a sequência de
#       combinações de menor energia anual sem ultrapassar 2 partidas/dia.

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


GRADE_GROSSA = np.round(np.arange(PLR_MIN, 1.0 + 1e-9, 0.05), 4)


def melhor_ponto_grade(livres, ult, carga, fator_cop=None):
    """Busca exaustiva GROSSA (passo 0,05 de PLR) usada só para escolher o
    ponto inicial do Nelder–Mead na bacia do mínimo global."""
    grades = np.meshgrid(*[GRADE_GROSSA] * len(livres), indexing="ij")
    pl = [g.ravel() for g in grades]
    p_ult = (carga - sum(Q[i] * p for i, p in zip(livres, pl))) / Q[ult]
    ok = (p_ult >= PLR_MIN - 1e-9) & (p_ult <= 1 + 1e-9)
    if not ok.any():                      # carga no limite: parte do mesmo PLR
        return np.full(len(livres), carga / (Q[livres].sum() + Q[ult]))
    w = sum(potencia(i, p[ok], fator_cop) for i, p in zip(livres, pl)) + potencia(ult, p_ult[ok], fator_cop)
    k = int(np.argmin(w))
    return np.array([p[ok][k] for p in pl])


def despacho_otimo(mask, carga, fator_cop=None, x0=None):
    """Melhor divisão da carga entre as máquinas da combinação 'mask'.
    Variáveis livres: PLR das n−1 primeiras máquinas; a última (a maior)
    fecha o balanço de energia (Σx = carga), o que elimina a restrição de
    igualdade. Os limites 0,2 ≤ PLR ≤ 1 entram como penalidade exata (L1)
    de valor muito alto, de modo que o mínimo fica sempre dentro da região
    viável. Retorna (potência total kWe, vetor de cargas kWt)."""
    m = membros(mask)
    if not viavel(mask, carga):
        return np.inf, None
    if len(m) == 1:                       # uma máquina: não há o que otimizar
        x = np.zeros(N_CH)
        x[m[0]] = carga
        return potencia(m[0], carga / Q[m[0]], fator_cop), x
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
        x0 = melhor_ponto_grade(livres, ult, carga, fator_cop)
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
    w = sum(potencia(i, x[i] / Q[i], fator_cop) for i in m)
    return w, x


# ---- 3b) Tabela de potência mínima por hora e combinação -------------------
def tabela_otima(carga_h=None, fator_cop=None, verbose=True):
    """W[h, mask] = potência mínima (kWe) da combinação 'mask' na hora h
    (inf se a combinação não consegue atender a carga com PLR ∈ [0,2; 1]).
    X[h, mask, :] = cargas (kWt) de cada máquina nessa solução."""
    carga_h = CARGA if carga_h is None else carga_h
    nh = len(carga_h)
    W = np.full((nh, 2 ** N_CH), np.inf)
    X = np.zeros((nh, 2 ** N_CH, N_CH))
    t0 = time.time()
    for h, carga in enumerate(carga_h):
        for mask in COMBOS:
            w, x = despacho_otimo(mask, carga, fator_cop)
            if x is not None:
                W[h, mask], X[h, mask] = w, x
        if verbose and (h + 1) % 2190 == 0:
            print(f"      Nelder–Mead: {h + 1}/{nh} horas ({time.time() - t0:.0f} s)")
    return W, X


# ---- 3c) Programação dinâmica com limite de partidas -----------------------
# Estado = (máquinas ligadas, partidas já usadas no dia por máquina)
#        = 8 × 3 × 3 × 3 = 216 estados. Uma "partida" é desligado -> ligado.
# Na virada do dia os contadores de partidas voltam a zero, mas o estado
# ligado/desligado continua (máquina ligada às 23h que segue ligada à 0h não
# conta partida). Antes da 1ª hora do ano todas as máquinas estão desligadas.
EPS_PARTIDA = 1e-3   # kWh fictício por partida: entre soluções de mesma energia,
                     # prefere a de menos partidas (desempate, efeito desprezível)

ESTADOS = [(s, c) for s in range(2 ** N_CH)
           for c in itertools.product(range(MAX_PARTIDAS + 1), repeat=N_CH)]
IDX = {e: k for k, e in enumerate(ESTADOS)}
NE = len(ESTADOS)


def _predecessores(novo_dia):
    """Para cada estado-destino, lista os estados de origem possíveis e o
    número de partidas da transição. Pré-calculado uma única vez."""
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


PRED_MESMO_DIA, NPART_MESMO_DIA = _predecessores(False)
PRED_NOVO_DIA, NPART_NOVO_DIA = _predecessores(True)
S_DO_ESTADO = np.array([s for s, _ in ESTADOS])


def programacao_dinamica(W, eps=EPS_PARTIDA):
    """Recursão de Bellman:  V_h(e) = W[h, s(e)] + min_{e'} [V_{h-1}(e') + ε·partidas]
    Retorna a combinação ótima de cada hora (vetor H)."""
    nh = W.shape[0]
    V = np.full(NE + 1, np.inf)
    V[IDX[(0, (0,) * N_CH)]] = 0.0                    # tudo desligado antes de h = 0
    volta = np.zeros((nh, NE), np.int32)
    for h in range(nh):
        novo = (h == 0) or (DIA[h] != DIA[h - 1])
        P = PRED_NOVO_DIA if novo else PRED_MESMO_DIA
        NP = NPART_NOVO_DIA if novo else NPART_MESMO_DIA
        cand = V[P] + eps * NP               # custo de chegar por cada origem
        j = np.argmin(cand, axis=1)
        melhor = cand[np.arange(NE), j]
        volta[h] = P[np.arange(NE), j]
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


def simula_otimizada(carga_h=None, fator_cop=None, verbose=True):
    """Estratégia D completa: tabela NM (3a/3b) + programação dinâmica (3c).
    Também devolve a solução 'hora a hora sem limite de partidas' (limite
    inferior teórico) para medir quanto a restrição de partidas custa."""
    carga_h = CARGA if carga_h is None else carga_h
    W, Xtab = tabela_otima(carga_h, fator_cop, verbose)
    combo = programacao_dinamica(W)
    X = Xtab[np.arange(len(carga_h)), combo]
    combo_livre = np.argmin(W, axis=1)               # ignora partidas
    X_livre = Xtab[np.arange(len(carga_h)), combo_livre]
    return X, combo, X_livre, combo_livre, W, Xtab


def simula_D_tempo_real(W, Xtab):
    """Variante causal da D (sem previsão de carga): a cada hora escolhe a
    combinação de menor potência entre as permitidas pelo MESMO
    intertravamento de partidas usado em A, B e C. Mostra quanto da economia
    se mantém num controlador simples, sem previsão do perfil do dia."""
    relogio = {"h": 0}                    # hora corrente (o simulador anda em ordem)

    def escolhe(carga, obrig, proib):
        h = relogio["h"]
        validas = [k for k in COMBOS if _ok(k, obrig, proib) and np.isfinite(W[h, k])]
        return min(validas, key=lambda k: W[h, k]) if validas else None

    def divide(carga, m):
        x = Xtab[relogio["h"], sum(1 << i for i in m)].copy()
        relogio["h"] += 1
        return x

    return simula_regra(escolhe, divide)


# =============================================================================
# 4. INDICADORES
# =============================================================================
def avalia(X, fator_cop=None, tarifa=None):
    """A partir das cargas por máquina (H×3) calcula PLR, COP, potência por
    máquina, potência total, custo horário e partidas."""
    tarifa = TARIFA if tarifa is None else tarifa
    plr = X / Q
    lig = X > 1e-9
    W = np.zeros_like(X)
    copm = np.full_like(X, np.nan)
    for i in range(N_CH):
        W[lig[:, i], i] = potencia(i, plr[lig[:, i], i], fator_cop)
        copm[lig[:, i], i] = cop(i, plr[lig[:, i], i], fator_cop)
    Wt = W.sum(1)                                    # kWe = kWh em 1 hora
    ant = np.vstack([np.zeros((1, N_CH), bool), lig[:-1]])
    partidas = lig & ~ant
    part_dia = np.zeros((365, N_CH), int)
    np.add.at(part_dia, DIA, partidas.astype(int))
    return {"X": X, "PLR": plr, "LIG": lig, "W": W, "COP": copm, "Wt": Wt,
            "custo": Wt * tarifa, "partidas": partidas, "part_dia": part_dia}


def verifica_restricoes(r, nome):
    """Confere as restrições obrigatórias em TODAS as horas."""
    plr_on = r["PLR"][r["LIG"]]
    erro_balanco = np.max(np.abs(r["X"].sum(1) - CARGA_ATUAL["v"]))
    ok_plr = plr_on.min() >= PLR_MIN - 1e-6 and plr_on.max() <= 1 + 1e-6
    ok_part = r["part_dia"].max() <= MAX_PARTIDAS
    print(f"   [{nome}] PLR ∈ [{plr_on.min():.3f}; {plr_on.max():.3f}]  "
          f"partidas/dia máx = {r['part_dia'].max(0)}  "
          f"erro de balanço = {erro_balanco:.1e} kWt  -> "
          f"{'OK' if (ok_plr and ok_part and erro_balanco < 1e-3) else 'FALHA'}")
    assert ok_plr and ok_part and erro_balanco < 1e-3, f"Restrição violada em {nome}"


CARGA_ATUAL = {"v": CARGA}


def simula_todas(fator_cop=None, carga_h=None, verbose=True, completo=True):
    """Roda as 4 estratégias para um cenário (COP e/ou carga modificados).
    completo=True também calcula as variantes usadas na análise crítica."""
    carga_h = CARGA if carga_h is None else carga_h
    CARGA_ATUAL["v"] = carga_h
    res, extra = {}, {}
    regras = {"A": (escolhe_A, divide_sequencial),
              "B": (escolhe_B, divide_igual),
              "C": (escolhe_C, divide_proporcional)}
    for e, (esc, div) in regras.items():
        X, combo, ev = simula_regra(esc, div, carga_h)
        res[e] = avalia(X, fator_cop)
        res[e]["combo"], res[e]["eventos"] = combo, ev
    X, combo, Xl, combol, W, Xtab = simula_otimizada(carga_h, fator_cop, verbose)
    res["D"] = avalia(X, fator_cop)
    res["D"]["combo"] = combo
    for e in ESTRATEGIAS:
        verifica_restricoes(res[e], e)
    if completo:
        # (i) D sem o limite de partidas (limite inferior teórico)
        extra["D sem limite de partidas"] = avalia(Xl, fator_cop)
        # (ii) D em tempo real (sem previsão do dia, com intertravamento)
        Xr, _, evr = simula_D_tempo_real(W, Xtab)
        extra["D tempo real (sem previsão)"] = avalia(Xr, fator_cop)
        extra["D tempo real (sem previsão)"]["eventos"] = evr
        # (iii) A com as MESMAS máquinas ligadas, mas divisão ótima (NM):
        #       separa o ganho de "como dividir" do ganho de "quais ligar"
        XA = Xtab[np.arange(len(carga_h)), res["A"]["combo"]]
        extra["A com divisão ótima"] = avalia(XA, fator_cop)
        # (iv) regras A, B, C sem o intertravamento (violam as 2 partidas/dia)
        for e, (esc, div) in regras.items():
            Xs, _, _ = simula_regra(esc, div, carga_h, limitar_partidas=False)
            extra[f"{e} sem intertravamento"] = avalia(Xs, fator_cop)
        extra["W_tab"], extra["X_tab"] = W, Xtab
    return res, extra


def tabela_anual(res, fator_tarifa=1.0):
    """Tabela comparativa anual (consumo, custo e economias vs. Sequencial)."""
    linhas = []
    EA = res["A"]["Wt"].sum() / 1000
    CA = res["A"]["custo"].sum() * fator_tarifa
    for e in ESTRATEGIAS:
        E = res[e]["Wt"].sum() / 1000                    # MWh/ano
        C = res[e]["custo"].sum() * fator_tarifa          # R$/ano
        ponta = TARIFA == PAR["TARIFA_PONTA"]
        linhas.append({
            "Estratégia": NOMES[e],
            "Consumo (MWh/ano)": E,
            "Custo (R$/ano)": C,
            "Economia energia (MWh/ano)": EA - E,
            "Economia energia (%)": 100 * (EA - E) / EA,
            "Economia financeira (R$/ano)": CA - C,
            "Economia financeira (%)": 100 * (CA - C) / CA,
            "COP médio do sistema": CARGA_ATUAL["v"].sum() / res[e]["Wt"].sum(),
            "Consumo na ponta (MWh)": res[e]["Wt"][ponta].sum() / 1000,
            "Custo na ponta (R$)": res[e]["custo"][ponta].sum() * fator_tarifa,
            "Partidas no ano (C1/C2/C3)": "/".join(str(v) for v in res[e]["partidas"].sum(0)),
            "Horas ligado (C1/C2/C3)": "/".join(str(v) for v in res[e]["LIG"].sum(0)),
        })
    return pd.DataFrame(linhas)


# =============================================================================
# 5. VALIDAÇÃO DO OTIMIZADOR (Nelder–Mead × SLSQP × busca exaustiva)
# =============================================================================
def valida_otimizador(n_amostras=300, semente=42):
    """Sorteia horas e combinações, resolve com (i) o Nelder–Mead do Anexo I,
    (ii) scipy SLSQP com restrições explícitas e (iii) busca exaustiva em
    grade fina (passo 0,001 de PLR). Mostra que o NM acha o ótimo global."""
    rng = np.random.default_rng(semente)
    linhas = []
    multi = [k for k in COMBOS if len(membros(k)) >= 2]
    while len(linhas) < n_amostras:
        h = int(rng.integers(H))
        mask = int(rng.choice(multi))
        carga = CARGA[h]
        if not viavel(mask, carga):
            continue
        m = membros(mask)
        w_nm, _ = despacho_otimo(mask, carga)
        # (ii) SLSQP
        fobj = lambda p: sum(potencia(i, pi) for i, pi in zip(m, p))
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
        wg = sum(potencia(i, p[okg]) for i, p in zip(livres, pl)) + potencia(ult, p_ult[okg])
        linhas.append({"hora": h, "combinação": nome_combo(mask), "carga_kWt": carga,
                       "W_NelderMead_kW": w_nm, "W_SLSQP_kW": sl.fun,
                       "W_busca_exaustiva_kW": wg.min(),
                       "NM − SLSQP (kW)": w_nm - sl.fun,
                       "NM − exaustiva (kW)": w_nm - wg.min()})
    return pd.DataFrame(linhas)


# =============================================================================
# 6. AGREGAÇÕES (mensal, distribuição de PLR, sistema)
# =============================================================================
def consumo_mensal(res, chave="Wt", escala=1 / 1000):
    """Tabela 12 × estratégias (MWh/mês ou R$/mês)."""
    return pd.DataFrame({NOMES[e]: pd.Series(res[e][chave] * escala).groupby(MES).sum()
                         for e in ESTRATEGIAS}).rename_axis("Mês")


def faixas_plr(res):
    """Percentis do PLR de cada máquina quando ligada, por estratégia, e o
    COP médio ponderado pela energia (Σ carga / Σ potência)."""
    linhas = []
    for e in ESTRATEGIAS:
        for i in range(N_CH):
            on = res[e]["LIG"][:, i]
            p = res[e]["PLR"][on, i]
            linhas.append({"Estratégia": NOMES[e], "Chiller": CHILLERS[i]["nome"],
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


# =============================================================================
# 7. GRÁFICOS
# =============================================================================
# Paleta categórica fixa (validada para daltonismo: ΔE adjacente ≥ 11,8) e
# tintas de texto/grade discretas. Cada estratégia tem sempre a mesma cor.
COR = {"A": "#257de0", "B": "#f47230", "C": "#00b894", "D": "#f2a600"}
COR_CH = ["#257de0", "#f47230", "#00b894"]
TINTA, TINTA2, GRADE, EIXO, NEUTRO = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#b5b5b5"
MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]


def estilo():
    plt.rcParams.update({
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


def salva(fig, nome):
    # troca o formatador numérico padrão (ponto decimal) pelo brasileiro
    from matplotlib.ticker import ScalarFormatter
    for a in fig.axes:
        for eixo in (a.xaxis, a.yaxis):
            if isinstance(eixo.get_major_formatter(), ScalarFormatter):
                eixo.set_major_formatter(FuncFormatter(_num_br))
    fig.savefig(PASTA_SAIDA / nome, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_caracterizacao():
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.0), gridspec_kw={"width_ratios": [1.25, 1]})
    mapa = CARGA.reshape(365, 24).T / 1000
    im = ax[0].imshow(mapa, aspect="auto", cmap="Blues", origin="lower",
                      extent=[0.5, 365.5, -0.5, 23.5])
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
    salva(fig, "fig01_caracterizacao.png")


def fig_curvas_cop():
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    p = np.linspace(0.05, 1.0, 200)
    for i, ch in enumerate(CHILLERS):
        ax.plot(p * 100, cop(i, p), color=COR_CH[i], label=f"{ch['nome']} ({ch['cap_TR']:.0f} TR)")
        pot = -ch["b"] / (2 * ch["a"])
        ax.plot(pot * 100, cop(i, pot), "o", ms=6, color=COR_CH[i], mec="white", mew=1.5)
        ax.annotate(f"máx. {cop(i, pot):.2f} em {pot * 100:.0f} %".replace(".", ","), (pot * 100, cop(i, pot)),
                    textcoords="offset points", xytext=(6, 4), fontsize=8, color=TINTA2)
    ax.axvspan(0, PLR_MIN * 100, color="#f2f2f2", zorder=0)
    ax.axvline(PLR_MIN * 100, color=TINTA2, lw=1.2, ls=(0, (6, 4)))
    ax.text(PLR_MIN * 100 - 1, 3.15, "PLR mín.\n20 %", ha="right", va="bottom", fontsize=8, color=TINTA2)
    ax.set_xlim(0, 100)
    ax.set_ylim(3.0, 6.8)
    ax.set_xlabel("Fator de carga parcial – PLR (%)")
    ax.set_ylabel("COP (kWt/kWe)")
    ax.legend(loc="lower right")
    fig.tight_layout()
    salva(fig, "fig02_curvas_cop.png")


def fig_consumo_mensal(men):
    fig, ax = plt.subplots(figsize=(7.2, 3.3))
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
    salva(fig, "fig03_consumo_mensal.png")


def fig_cop_faixas(res):
    fig = plt.figure(figsize=(7.4, 4.6))
    gs = fig.add_gridspec(2, 3, height_ratios=[1.35, 1], hspace=0.08, wspace=0.12)
    p = np.linspace(PLR_MIN, 1, 200)
    for i, ch in enumerate(CHILLERS):
        a1 = fig.add_subplot(gs[0, i])
        a2 = fig.add_subplot(gs[1, i], sharex=a1)
        a1.plot(p, cop(i, p), color=TINTA, lw=2)
        pot = -ch["b"] / (2 * ch["a"])
        for a in (a1, a2):
            a.axvline(pot, color=TINTA2, lw=1.2, ls=(0, (6, 4)))
        a1.text(pot, cop(i, p).min() + 0.02, f" ótimo\n {pot * 100:.0f} %", fontsize=7.5, color=TINTA2, va="bottom")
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
    handles = [plt.Line2D([], [], color=COR[e], lw=6) for e in ESTRATEGIAS]
    fig.legend(handles, [NOMES[e] for e in ESTRATEGIAS], ncol=4, loc="upper center",
               bbox_to_anchor=(0.5, 1.03), fontsize=8.5)
    salva(fig, "fig04_cop_faixas_operacao.png")


def fig_cop_sistema(res):
    fig, ax = plt.subplots(2, 1, figsize=(7.0, 4.4), sharex=True, gridspec_kw={"height_ratios": [2.2, 1]})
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
    salva(fig, "fig05_cop_sistema_carga.png")


def fig_variantes(res, extra):
    itens = [(NOMES["A"], res["A"]), ("A com divisão ótima", extra["A com divisão ótima"]),
             (NOMES["B"], res["B"]), (NOMES["C"], res["C"]),
             ("D tempo real (sem previsão)", extra["D tempo real (sem previsão)"]),
             (NOMES["D"] + " (DP)", res["D"]),
             ("D sem limite de partidas*", extra["D sem limite de partidas"])]
    nomes = [n for n, _ in itens][::-1]
    vals = [r["Wt"].sum() / 1000 for _, r in itens][::-1]
    cores = [COR["D"] if n.startswith("D – Otimizada") else NEUTRO for n in nomes]
    fig, ax = plt.subplots(figsize=(7.0, 3.2))
    ax.barh(nomes, vals, color=cores, height=0.6, zorder=3)
    for y, v in enumerate(vals):
        ax.text(v + 8, y, milhar(v, 1), va="center", fontsize=8, color=TINTA)
    ax.set_xlim(3200, max(vals) * 1.04)
    ax.set_xlabel("Consumo elétrico anual (MWh/ano) – eixo começa em 3.200")
    ax.xaxis.set_major_formatter(FMT_BR)
    ax.grid(axis="y", visible=False)
    ax.text(1.0, -0.28, "* viola o limite de 2 partidas/dia; mostrado só como limite teórico",
            transform=ax.transAxes, ha="right", fontsize=7, color=TINTA2)
    fig.tight_layout()
    salva(fig, "fig06_variantes.png")


def fig_regressao(reg):
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.1), gridspec_kw={"width_ratios": [1, 1.5]})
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
    salva(fig, "fig07_regressao_linha_base.png")


def fig_ide_cusum(ide, cusum):
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.0))
    for e in ESTRATEGIAS:
        ax[0].plot(range(1, 13), ide[NOMES[e]], color=COR[e], marker="o", ms=4, label=e)
    ax[0].axhline(1.0, color=TINTA2, lw=1.2, ls=(0, (6, 4)))
    ax[0].set_xticks(range(1, 13), [m[0] for m in MESES])
    ax[0].set_ylabel("IDE normalizado (E real / E base)")
    ax[0].set_title("(a) IDE mensal", loc="left")
    ax[0].legend(ncol=4, fontsize=8, loc="lower left")
    ax[0].set_ylim(0.8, 1.05)
    ax[1].plot(np.arange(1, 366), cusum / 1000, color=COR["D"])
    ax[1].fill_between(np.arange(1, 366), 0, cusum / 1000, color=COR["D"], alpha=0.10, lw=0)
    ax[1].set_xlabel("Dia do ano")
    ax[1].set_ylabel("Energia evitada acumulada (MWh)")
    ax[1].set_title("(b) CUSUM da Estratégia D", loc="left")
    ax[1].text(365, cusum[-1] / 1000, f"{milhar(cusum[-1] / 1000, 0)} MWh", ha="right", va="bottom",
               fontsize=8, color=TINTA)
    fig.tight_layout()
    salva(fig, "fig08_ide_cusum.png")


def fig_sensibilidade(sens):
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.9))
    curtos = ["Base", "Tarifa +10 %", "COP C1 −10 %", "Ambos"]
    v = sens["Economia D vs A (R$/ano)"].values / 1000
    ax[0].bar(curtos, v, color=COR["D"], width=0.55, zorder=3)
    for x, val in enumerate(v):
        ax[0].text(x, val + 4, milhar(val, 0), ha="center", fontsize=8)
    ax[0].set_ylabel("Economia D vs. A (mil R$/ano)")
    ax[0].set_ylim(0, v.max() * 1.15)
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
    salva(fig, "fig09_sensibilidade.png")


def fig_normalizacao(norm):
    rot = ["Comparação ingênua\n(sem ajuste)", "IPMVP – linha de\nbase ajustada", "Economia real\n(simulada)"]
    v = [norm["economia_ingenua_MWh"], norm["economia_ipmvp_MWh"], norm["economia_real_MWh"]]
    cores = [NEUTRO, COR["D"], TINTA2]
    fig, ax = plt.subplots(figsize=(5.6, 2.8))
    ax.bar(rot, v, color=cores, width=0.55, zorder=3)
    for x, val in enumerate(v):
        ax.text(x, val + 8, f"{milhar(val, 0)} MWh", ha="center", fontsize=8.5)
    ax.set_ylabel("Economia no ano de\nverificação (MWh)")
    ax.set_ylim(0, max(v) * 1.18)
    ax.grid(axis="x", visible=False)
    fig.tight_layout()
    salva(fig, "fig10_normalizacao.png")


# =============================================================================
# 8. LINHA DE BASE ENERGÉTICA (ISO 50001 / IPMVP) – REGRESSÃO OLS
# =============================================================================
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


def linha_de_base(res):
    """E_base = β0 + β1·T_ext + β2·P_prod  ajustado sobre a Estratégia A
    (período de referência). Modelo horário (pedido no guia) e modelo diário
    (consolidação recomendada pelo IPMVP, seção 4.8.4)."""
    d = dados[["Dia_Ano", "Mes", "Temp_Externa_C", "Producao_ton_h"]].copy()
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


def ide_e_economia(res, reg):
    """IDE normalizado = E_real / E_base(T, P) – mensal e anual (ISO 50006).
    Economia (energia evitada, IPMVP Eq. 1a) = Σ [E_base(T, P) − E_real]."""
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
        "kWh_e por TR·h (= 3,517/COP)": [res[e]["Wt"].sum() / (CARGA.sum() / PAR["KWT_POR_TR"]) for e in ESTRATEGIAS],
        "kWh_e por t produzida": [res[e]["Wt"].sum() / dados["Producao_ton_h"].sum() for e in ESTRATEGIAS],
        "IDE normalizado (anual)": [res[e]["Wt"].sum() / e_base.sum() for e in ESTRATEGIAS]})
    return {"e_base": e_base, "ide_mensal": ide, "cusum": cusum, "intensidade": intens,
            "economia_MWh": evit.sum() / 1000, "fracao": F, "incerteza_relativa_95": U}


def cenario_normalizacao(res, reg, dT=1.5, dP=0.08):
    """Demonstra a normalização: um 'ano de verificação' hipotético mais quente
    (+dT °C) e com mais produção (+dP). A nova carga vem de um modelo da carga
    térmica ajustado nos dados (Carga = γ0 + γ1·T + γ2·P). Compara:
      • economia ingênua  = E_A(ano base) − E_D(ano novo)      (sem ajustes)
      • economia IPMVP    = E_base(T_novo, P_novo) − E_D(ano novo)
      • economia 'real'   = E_A(ano novo) − E_D(ano novo)      (contrafactual simulado)"""
    Xc = sm.add_constant(dados[["Temp_Externa_C", "Producao_ton_h"]])
    fit_c = sm.OLS(CARGA, Xc).fit()
    T2 = dados["Temp_Externa_C"].values + dT
    P2 = dados["Producao_ton_h"].values * (1 + dP)
    carga2 = CARGA + fit_c.params.iloc[1] * dT + fit_c.params.iloc[2] * (P2 - dados["Producao_ton_h"].values)
    carga2 = np.clip(carga2, QMIN.min(), Q.sum())
    print(f"   Cenário de normalização: carga média {CARGA.mean():.0f} -> {carga2.mean():.0f} kWt")
    res2, _ = simula_todas(carga_h=carga2, verbose=False, completo=False)
    CARGA_ATUAL["v"] = CARGA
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


# =============================================================================
# 9. ANÁLISE DE SENSIBILIDADE
# =============================================================================
def sensibilidade(res_base):
    """(a) tarifa +10 %: o despacho não muda (D minimiza energia), os custos
    escalam por 1,10; (b) COP do Chiller 1 −10 %: TODAS as estratégias são
    simuladas de novo (a D re-otimiza e passa a evitar o Chiller 1)."""
    print("   Sensibilidade: COP do Chiller 1 −10 % (nova otimização)...")
    res_cop, _ = simula_todas(fator_cop=[0.9, 1.0, 1.0], verbose=False, completo=False)
    CARGA_ATUAL["v"] = CARGA
    cen = [("Base", res_base, 1.0), ("(a) Tarifa +10 %", res_base, 1.1),
           ("(b) COP Chiller 1 −10 %", res_cop, 1.0), ("(a) + (b) combinados", res_cop, 1.1)]
    linhas, detalhes = [], {}
    for nome, r, ft in cen:
        tab = tabela_anual(r, ft)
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


def custo_das_partidas(W):
    """Compromisso energia × número de partidas: refaz a programação dinâmica
    atribuindo um 'custo equivalente' (kWh) a cada partida (desgaste)."""
    linhas = []
    for eps in [EPS_PARTIDA, 5.0, 20.0, 50.0, 100.0]:
        combo = programacao_dinamica(W, eps)
        e = W[np.arange(H), combo].sum() / 1000
        lig = np.array([[(c >> i) & 1 for i in range(N_CH)] for c in combo], bool)
        part = lig & ~np.vstack([np.zeros((1, N_CH), bool), lig[:-1]])
        linhas.append({"Penalidade por partida (kWh)": eps, "Consumo D (MWh/ano)": e,
                       "Partidas/ano C1": int(part[:, 0].sum()), "Partidas/ano C2": int(part[:, 1].sum()),
                       "Partidas/ano C3": int(part[:, 2].sum()), "Partidas/ano total": int(part.sum())})
    return pd.DataFrame(linhas)


# =============================================================================
# 10. EXPORTAÇÃO PARA EXCEL
# =============================================================================
def exporta_excel(arquivo, res, tab, faixas, val, reg, ide, norm, sens, part, variantes):
    """Planilha de resultados. Os totais anuais/mensais e os custos horários
    são FÓRMULAS do Excel sobre a aba 'Horario' (auditáveis). Os demais
    blocos (regressão, sensibilidade...) são valores calculados por este script.
    O Excel recalcula as fórmulas ao abrir o arquivo."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter as col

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
                    v = float(v)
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
    combos_txt = {e: [nome_combo(int(m)) for m in res[e]["combo"]] if "combo" in res[e] else None
                  for e in ESTRATEGIAS}
    for h in range(H):
        r = h + 2
        linha = [dh[h], int(MES[h]), int(DIA[h] + 1), int(dados["Hora"].iat[h]),
                 dados["Posto_Tarifario"].iat[h], float(TARIFA[h]),
                 float(dados["Temp_Externa_C"].iat[h]), float(dados["Producao_ton_h"].iat[h]), float(CARGA[h])]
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
                f"=MAX(Partidas_Diarias!{col(3 + k * 3)}2:{col(5 + k * 3)}366)"]
        fm = [None, NUM1, BRL, NUM1, PCT, BRL, PCT, NUM2, NUM1, BRL, None, None, "0"]
        for j, (v, f) in enumerate(zip(vals, fm), 1):
            c = wr.cell(r, j, v)
            c.font = F
            if f:
                c.number_format = f
    wr["A9"] = ("Totais calculados por fórmulas sobre a aba 'Horario'. Tarifas: ponta R$ "
                f"{PAR['TARIFA_PONTA']:.2f}/kWh (dias úteis 18h–21h), fora de ponta R$ {PAR['TARIFA_FP']:.2f}/kWh.")
    wr["A10"] = ("Restrições verificadas em todas as horas: PLR ≥ 20 % em toda máquina ligada e ≤ 2 partidas/dia "
                 "por chiller (coluna M ≤ 2).")
    for c in ("A9", "A10"):
        wr[c].font = FN
    # Variantes (análise crítica)
    wr["A12"] = "Variantes usadas na análise crítica (valores do script)"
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

    # ---------------- Aba Partidas_Diarias -----------------------------------
    wp = wb.create_sheet("Partidas_Diarias")
    cab(wp, 1, ["Dia_Ano", "Data"] + [f"{e} | C{i + 1}" for e in ESTRATEGIAS for i in range(N_CH)],
        [8, 11] + [8] * 12)
    datas = dados.groupby("Dia_Ano")["Data_Hora"].first().dt.strftime("%Y-%m-%d").tolist()
    for d in range(365):
        wp.cell(d + 2, 1, d + 1)
        wp.cell(d + 2, 2, datas[d])
        for k, e in enumerate(ESTRATEGIAS):
            for i in range(N_CH):
                wp.cell(d + 2, 3 + 3 * k + i, int(res[e]["part_dia"][d, i]))
    wp.cell(368, 2, "Máximo").font = Font(name="Arial", size=10, bold=True)
    for j in range(3, 15):
        wp.cell(368, j, f"=MAX({col(j)}2:{col(j)}366)").font = Font(name="Arial", size=10, bold=True)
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
    est = pd.DataFrame({"Indicador": list(reg["est_h"].keys()), "Valor": list(reg["est_h"].values())})
    lin = escreve_df(wg, est, lin + 1, {"Valor": "0.0000"})
    wg.cell(lin + 1, 1, "Modelo DIÁRIO (n = 365; E em kWh/dia, T média do dia, P em t/dia)").font = \
        Font(name="Arial", size=10, bold=True)
    lin = escreve_df(wg, reg["coef_d"], lin + 2, fmt)
    est = pd.DataFrame({"Indicador": list(reg["est_d"].keys()), "Valor": list(reg["est_d"].values())})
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
    wi["A18"] = ("Coluna B (amarela) = previsão do modelo horário de linha de base somada no mês (valor do script). "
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
    nd = pd.DataFrame({"Grandeza": list(norm.keys()), "Valor": [str(v) if isinstance(v, list) else v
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
        ("Gerado automaticamente por cag_otimizacao.py a partir de Dados_CAG_8760h_Completo.xlsx.", F),
        ("", F),
        ("Abas", Font(name="Arial", size=10, bold=True)),
        ("Resumo_Anual – tabela comparativa anual (fórmulas sobre a aba Horario) e variantes da análise crítica.", F),
        ("Mensal – consumo (MWh/mês) e custo (R$/mês) por estratégia (fórmulas SUMIFS).", F),
        ("Horario – despacho das 8.760 h: combinação ligada, PLR de cada chiller, potência e custo.", F),
        ("Partidas_Diarias – partidas por dia e por chiller (a linha 'Máximo' deve ser ≤ 2).", F),
        ("Faixas_PLR – percentis de PLR, horas ligado e COP médio de cada máquina por estratégia.", F),
        ("Regressao – linha de base OLS (horária e diária) com R², erro padrão, t, p-valor, CV(RMSE).", F),
        ("IDE_Mensal – IDE normalizado mensal e intensidades energéticas.", F),
        ("Sensibilidade – tarifa +10 %, COP do Chiller 1 −10 %, custo das partidas e normalização.", F),
        ("Validacao_NM – comparação do otimizador com SLSQP e busca exaustiva.", F),
        ("", F),
        ("Premissas", Font(name="Arial", size=10, bold=True)),
    ]
    for ch in CHILLERS:
        texto.append((f"{ch['nome']}: {ch['cap_TR']:.0f} TR = {ch['cap_kWt']:.1f} kWt; "
                      f"COP = {ch['a']}·PLR² + {ch['b']}·PLR + {ch['c']}", F))
    texto += [
        (f"PLR mínimo = {PLR_MIN:.0%}; máximo de {MAX_PARTIDAS} partidas/dia por chiller; "
         f"1 TR = {PAR['KWT_POR_TR']} kWt.", F),
        (f"Tarifa ponta = R$ {PAR['TARIFA_PONTA']}/kWh (dias úteis 18h–21h); "
         f"fora de ponta = R$ {PAR['TARIFA_FP']}/kWh (fonte: planilha do docente).", F),
        ("Partida = transição desligado→ligado; contadores zeram às 00h; antes da 1ª hora do ano tudo desligado.", F),
        ("A/B/C: intertravamento anti-ciclagem (após a 2ª partida do dia a máquina fica ligada até 00h).", F),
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
    wb.save(arquivo)


# =============================================================================
# 11. PROGRAMA PRINCIPAL
# =============================================================================
def main():
    t0 = time.time()
    estilo()
    print("=" * 78)
    print(" CAG – 3 chillers | capacidades (kWt):", ", ".join(f"{q:.1f}" for q in Q),
          f"| total {Q.sum():.1f} kWt")
    print(f" Carga: média {CARGA.mean():.0f} kWt, mín {CARGA.min():.0f}, máx {CARGA.max():.0f} kWt")
    print("=" * 78)

    print("1) Simulando as 4 estratégias nas 8.760 h (cenário base)...")
    res, extra = simula_todas()
    tab = tabela_anual(res)
    men = consumo_mensal(res)
    men_c = consumo_mensal(res, "custo", 1)
    faixas = faixas_plr(res)

    print("2) Validando o Nelder–Mead (SLSQP e busca exaustiva)...")
    val = valida_otimizador(200)
    print(f"   máx |NM − exaustiva| = {val['NM − exaustiva (kW)'].abs().max():.2e} kW ; "
          f"NM − SLSQP: mín {val['NM − SLSQP (kW)'].min():.3f} kW")

    print("3) Linha de base (OLS), IDE e normalização (ISO 50001 / IPMVP)...")
    reg = linha_de_base(res)
    ide = ide_e_economia(res, reg)
    norm = cenario_normalizacao(res, reg)

    print("4) Sensibilidade e custo das partidas...")
    sens, sens_det = sensibilidade(res)
    part = custo_das_partidas(extra["W_tab"])

    # Tabela de variantes (análise crítica)
    EA = res["A"]["Wt"].sum()
    var_lista = [(NOMES["A"], res["A"]), ("A sem intertravamento*", extra["A sem intertravamento"]),
                 ("A com divisão ótima (mesmas máquinas)", extra["A com divisão ótima"]),
                 (NOMES["B"], res["B"]), ("B sem intertravamento*", extra["B sem intertravamento"]),
                 (NOMES["C"], res["C"]), ("C sem intertravamento*", extra["C sem intertravamento"]),
                 ("D tempo real (sem previsão)", extra["D tempo real (sem previsão)"]),
                 (NOMES["D"] + " (programação dinâmica)", res["D"]),
                 ("D sem limite de partidas*", extra["D sem limite de partidas"])]
    variantes = pd.DataFrame([{
        "Variante": n, "Consumo (MWh/ano)": r["Wt"].sum() / 1000, "Custo (R$/ano)": r["custo"].sum(),
        "Economia vs A (%)": (EA - r["Wt"].sum()) / EA,
        "Máx. partidas/dia C1/C2/C3": "/".join(str(v) for v in r["part_dia"].max(0)),
        "Partidas/ano C1/C2/C3": "/".join(str(v) for v in r["partidas"].sum(0)),
        "Respeita ≤ 2 partidas/dia": "sim" if r["part_dia"].max() <= MAX_PARTIDAS else "NÃO"}
        for n, r in var_lista])

    print("5) Gerando gráficos...")
    fig_caracterizacao()
    fig_curvas_cop()
    fig_consumo_mensal(men)
    fig_cop_faixas(res)
    fig_cop_sistema(res)
    fig_variantes(res, extra)
    fig_regressao(reg)
    fig_ide_cusum(ide["ide_mensal"].iloc[:12], ide["cusum"])
    fig_sensibilidade(sens)
    fig_normalizacao(norm)

    print("6) Exportando Resultados_CAG.xlsx...")
    exporta_excel(PASTA_SAIDA / "Resultados_CAG.xlsx", res, tab, faixas, val, reg, ide, norm, sens,
                  part, variantes)

    # Resumo em JSON (usado para montar o relatório)
    resumo = {
        "parametros": PAR, "chillers": CHILLERS,
        "carga": {"media": CARGA.mean(), "min": CARGA.min(), "max": CARGA.max(),
                  "total_MWht": CARGA.sum() / 1000, "horas_ponta": int((TARIFA == PAR["TARIFA_PONTA"]).sum()),
                  "T_media": dados["Temp_Externa_C"].mean(), "T_min": dados["Temp_Externa_C"].min(),
                  "T_max": dados["Temp_Externa_C"].max(), "P_media": dados["Producao_ton_h"].mean(),
                  "P_min": dados["Producao_ton_h"].min(), "P_max": dados["Producao_ton_h"].max(),
                  "corr": dados[["Temp_Externa_C", "Producao_ton_h", "Carga_Termica_kWt"]].corr().values.tolist(),
                  "horas_acima": {str(int(v)): int((CARGA > v).sum()) for v in
                                  [Q[0], Q[1], Q[2], Q[0] + Q[1], Q[0] + Q[2], Q[1] + Q[2], 3 * Q[0]]}},
        "tabela_anual": tab.to_dict("records"),
        "mensal_MWh": men.round(3).to_dict("list"), "mensal_R$": men_c.round(2).to_dict("list"),
        "faixas": faixas.to_dict("records"),
        "eventos": {e: res[e].get("eventos") for e in "ABC"},
        "eventos_D_tempo_real": extra["D tempo real (sem previsão)"]["eventos"],
        "combos_D": {nome_combo(k): int((res["D"]["combo"] == k).sum()) for k in COMBOS},
        "combos_A": {nome_combo(k): int((res["A"]["combo"] == k).sum()) for k in COMBOS},
        "combos_B": {nome_combo(k): int((res["B"]["combo"] == k).sum()) for k in COMBOS},
        "combos_C": {nome_combo(k): int((res["C"]["combo"] == k).sum()) for k in COMBOS},
        "variantes": variantes.to_dict("records"),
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
        "normalizacao": norm,
        "sensibilidade": sens.to_dict("records"),
        "sens_detalhe": {k: v.to_dict("records") for k, v in sens_det.items()},
        "custo_partidas": part.to_dict("records"),
        "tempo_execucao_s": time.time() - t0,
    }
    with open(PASTA_SAIDA / "resumo.json", "w", encoding="utf-8") as f:
        json.dump(resumo, f, ensure_ascii=False, indent=1, default=float)

    # ---- Resumo no console --------------------------------------------------
    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 20)
    print("\nTABELA COMPARATIVA ANUAL")
    print(tab.iloc[:, :7].to_string(index=False, float_format=lambda v: milhar(v, 1)))
    print("\nSENSIBILIDADE")
    print(sens.iloc[:, [0, 5, 6, 7, 8]].to_string(index=False, float_format=lambda v: milhar(v, 1)))
    e = reg["est_h"]
    print(f"\nLINHA DE BASE (horária): E = {reg['fit_h'].params.iloc[0]:.2f} + "
          f"{reg['fit_h'].params.iloc[1]:.3f}·T + {reg['fit_h'].params.iloc[2]:.4f}·P   "
          f"R² = {e['R2']:.4f}  CV(RMSE) = {e['CV(RMSE) %']:.2f} %")
    print(f"\nConcluído em {time.time() - t0:.0f} s. Arquivos em: {PASTA_SAIDA}")


if __name__ == "__main__":
    main()

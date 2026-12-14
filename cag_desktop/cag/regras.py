# -*- coding: utf-8 -*-
"""
Estratégias baseadas em regras A, B e C (seção 2 do script de referência).

Cada estratégia tem duas partes:
  (i)  escolha do conjunto de máquinas ligadas;
  (ii) regra de divisão da carga entre elas.
O limite de 2 partidas/dia é garantido por um INTERTRAVAMENTO ANTI-CICLAGEM
(lógica típica de CLP): quando um chiller faz a sua 2ª partida do dia, ele
fica travado ligado até a virada do dia (00h), porque não poderia partir de
novo. Assim nunca existe 3ª partida.

Diferença em relação ao script: o simulador virou uma classe que avança em
LOTES de horas (`SimuladorRegra.avanca`), para a interface poder desenhar os
gráficos enquanto a simulação anda. A lógica de cada hora é a mesma, linha a
linha. As funções de escolha recebem também a hora `h` (usada só pela variante
"D tempo real", que no script lia a hora de um relógio interno).
"""

import numpy as np

from .modelo import viavel


# ---- (ii) Regras de divisão de carga ---------------------------------------
def divide_sequencial(ctx, h, carga, m):
    """A: todas as máquinas ligadas recebem primeiro o mínimo (20 %); o que
    sobra enche as máquinas na ordem 1 → 2 → 3 até 100 %. Equivale a: C1 a
    100 %, a seguinte recebe o restante e, se o restante for menor que 20 %,
    ela fica em 20 % e a anterior é aliviada (como descrito no guia)."""
    Q, QMIN = ctx.Q, ctx.QMIN
    x = np.zeros(ctx.N_CH)
    x[m] = QMIN[m]
    resto = carga - QMIN[m].sum()
    for i in sorted(m):
        add = min(Q[i] - x[i], resto)
        x[i] += add
        resto -= add
    return x


def divide_igual(ctx, h, carga, m):
    """B: a mesma carga absoluta (kWt) em cada máquina. Quando isso levaria
    alguma máquina para fora de [20 %, 100 %], ela fica no limite e o restante
    é dividido igualmente entre as demais (divisão igualitária com saturação,
    resolvida por bisseção em λ:  x_i = clip(λ, 0,2·Q_i, Q_i),  Σ x_i = carga)."""
    Q, QMIN = ctx.Q, ctx.QMIN
    # A bisseção usa floats do Python em vez de np.clip(...).sum() em vetores de
    # 2–3 números: mesmas contas, na mesma ordem (soma sequencial, como o numpy
    # faz para vetores pequenos), ~30× mais rápido. Conferido em test_regras.py.
    qs = [float(Q[i]) for i in m]
    qm = [float(QMIN[i]) for i in m]
    lo, hi = 0.0, max(qs)
    for _ in range(100):
        lam = 0.5 * (lo + hi)
        s = 0.0
        for a, b in zip(qm, qs):
            s += min(max(lam, a), b)              # = np.clip(λ, 0,2·Q_i, Q_i)
        if s < carga:
            lo = lam
        else:
            hi = lam
    x = np.zeros(ctx.N_CH)
    x[m] = np.clip(0.5 * (lo + hi), QMIN[m], Q[m])
    x[m] *= carga / x[m].sum()            # remove o resíduo numérico da bisseção
    return x


def divide_proporcional(ctx, h, carga, m):
    """C: todas as máquinas ligadas com o MESMO PLR = carga / Σ Q_ligadas."""
    Q = ctx.Q
    x = np.zeros(ctx.N_CH)
    x[m] = Q[m] * carga / Q[m].sum()
    return x


# ---- (i) Regras de escolha das máquinas ligadas -----------------------------
# 'obrig' = máquinas travadas ligadas (intertravamento) ; 'proib' = máquinas
# que já fizeram 2 partidas e estão desligadas (não podem partir de novo).
def _ok(mask, obrig, proib):
    return (mask & obrig) == obrig and (mask & proib) == 0


def escolhe_A(ctx, h, carga, obrig, proib):
    """A: liga 1; se não der, 1+2; se não der, 1+2+3 (somadas as travadas)."""
    for k in (0b001, 0b011, 0b111):
        mask = k | obrig
        if _ok(mask, obrig, proib) and viavel(ctx, mask, carga):
            return mask
    return None


def escolhe_B(ctx, h, carga, obrig, proib):
    """B: menor número de chillers capazes de receber partes IGUAIS dentro de
    [20 %, 100 %]. Se nenhum conjunto permite partes exatamente iguais (carga
    > 3.517 kWt), usa todas as máquinas permitidas com divisão saturada."""
    Q, QMIN = ctx.Q, ctx.QMIN
    for mask in ctx.ORDEM_MENOR_N:
        m = ctx.membros(mask)
        parte = carga / len(m)
        if _ok(mask, obrig, proib) and np.all(parte >= QMIN[m] - 1e-9) and np.all(parte <= Q[m] + 1e-9):
            return mask
    for mask in ctx.ORDEM_MAIOR_N:
        if _ok(mask, obrig, proib) and viavel(ctx, mask, carga):
            return mask
    return None


def escolhe_C(ctx, h, carga, obrig, proib):
    """C: menor número de chillers que atende a carga com o mesmo PLR em
    [20 %, 100 %] (equivale a Σ0,2·Q ≤ carga ≤ ΣQ)."""
    for mask in ctx.ORDEM_MENOR_N:
        if _ok(mask, obrig, proib) and viavel(ctx, mask, carga):
            return mask
    return None


REGRAS = {"A": (escolhe_A, divide_sequencial),
          "B": (escolhe_B, divide_igual),
          "C": (escolhe_C, divide_proporcional)}


# ---- Simulador comum (intertravamento de partidas) --------------------------
class SimuladorRegra:
    """Simula hora a hora uma estratégia de regras com intertravamento de
    partidas. `avanca(h1)` processa as horas ainda não simuladas até h1 (exclusive).
    Ao final: X (cargas por máquina [H×3]), combo [H] e eventos.
    limitar_partidas=False desliga o intertravamento (só para comparação)."""

    def __init__(self, ctx, escolhe, divide, carga_h=None, limitar_partidas=True):
        self.ctx = ctx
        self.escolhe = escolhe
        self.divide = divide
        self.carga_h = ctx.CARGA if carga_h is None else carga_h
        self.limitar = limitar_partidas
        n = len(self.carga_h)
        self.X = np.zeros((n, ctx.N_CH))
        self.combo = np.zeros(n, int)
        self.ligado_ant = 0                       # estado da hora anterior (bits)
        self.partidas = np.zeros(ctx.N_CH, int)   # partidas já feitas no dia
        self.travado = 0                          # máquinas travadas ligadas
        self.eventos = {"horas_com_trava_ativa": 0, "liberacoes_forcadas": 0, "violacoes": 0}
        self.h = 0                                # próxima hora a simular

    def avanca(self, h1):
        ctx, esc, div = self.ctx, self.escolhe, self.divide
        DIA, N_CH, MAXP = ctx.DIA, ctx.N_CH, ctx.MAX_PARTIDAS
        partidas, eventos = self.partidas, self.eventos
        ligado_ant, travado = self.ligado_ant, self.travado
        for h in range(self.h, h1):
            carga = self.carga_h[h]
            if h == 0 or DIA[h] != DIA[h - 1]:       # virada do dia: zera contadores
                partidas[:] = 0
                travado = 0
            if self.limitar:
                proib = sum(1 << i for i in range(N_CH)
                            if partidas[i] >= MAXP and not (ligado_ant >> i) & 1)
            else:
                proib, travado = 0, 0
            mask = esc(ctx, h, carga, travado, proib)
            if mask is None:                         # caso raro: solta a trava
                eventos["liberacoes_forcadas"] += 1
                mask = esc(ctx, h, carga, 0, proib)
            if mask is None:                         # não deveria ocorrer
                eventos["violacoes"] += 1
                mask = esc(ctx, h, carga, 0, 0)
            if travado and mask != esc(ctx, h, carga, 0, 0):
                eventos["horas_com_trava_ativa"] += 1   # a trava mudou a decisão
            novos = mask & ~ligado_ant
            for i in ctx.membros(novos):
                partidas[i] += 1
                if self.limitar and partidas[i] >= MAXP:
                    travado |= 1 << i                # 2ª partida -> trava até 00h
            travado &= mask
            self.X[h] = div(ctx, h, carga, ctx.membros(mask))
            self.combo[h] = mask
            ligado_ant = mask
        self.ligado_ant, self.travado = ligado_ant, travado
        self.h = max(self.h, h1)
        return self

    def resultado(self):
        return self.X, self.combo, self.eventos


def simula_regra(ctx, escolhe, divide, carga_h=None, limitar_partidas=True):
    """Equivalente direto do `simula_regra` do script (ano inteiro de uma vez)."""
    sim = SimuladorRegra(ctx, escolhe, divide, carga_h, limitar_partidas)
    return sim.avanca(len(sim.carga_h)).resultado()


def simulador_D_tempo_real(ctx, W, Xtab, carga_h=None):
    """Variante causal da D (sem previsão de carga): a cada hora escolhe a
    combinação de menor potência entre as permitidas pelo MESMO
    intertravamento de partidas usado em A, B e C. Mostra quanto da economia
    se mantém num controlador simples, sem previsão do perfil do dia.
    W e Xtab só precisam estar preenchidos até a hora que for simulada."""

    def escolhe(ctx_, h, carga, obrig, proib):
        validas = [k for k in ctx_.COMBOS if _ok(k, obrig, proib) and np.isfinite(W[h, k])]
        return min(validas, key=lambda k: W[h, k]) if validas else None

    def divide(ctx_, h, carga, m):
        return Xtab[h, sum(1 << i for i in m)].copy()

    return SimuladorRegra(ctx, escolhe, divide, carga_h)

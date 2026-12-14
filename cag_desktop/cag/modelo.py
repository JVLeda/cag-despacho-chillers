# -*- coding: utf-8 -*-
"""
Modelo termodinâmico de cada chiller (seção 1 do script de referência).

  COP = Q_evap / W_el  (1ª Lei: Q_cond = Q_evap + W_el)
  O COP varia com a carga parcial (PLR) segundo o polinômio do fabricante:
        COP(PLR) = a·PLR² + b·PLR + c
  Potência elétrica de uma máquina com carga x (kWt):  W = x / COP(x / Q_nom)
  'fator_cop' permite simular degradação (ex.: 0,9 = −10 % no COP).
"""


def cop(ctx, i, plr, fator_cop=None):
    a, b, c = ctx.COEF[i]
    f = 1.0 if fator_cop is None else fator_cop[i]
    return f * (a * plr ** 2 + b * plr + c)


def potencia(ctx, i, plr, fator_cop=None):
    """Potência elétrica (kWe) do chiller i operando no fator de carga 'plr'."""
    return ctx.Q[i] * plr / cop(ctx, i, plr, fator_cop)


def viavel(ctx, mask, carga):
    """Uma combinação só pode atender a carga se  Σ 0,2·Q ≤ carga ≤ Σ Q."""
    m = ctx.membros(mask)
    return ctx.QMIN[m].sum() - 1e-9 <= carga <= ctx.Q[m].sum() + 1e-9

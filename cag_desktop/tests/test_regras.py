# -*- coding: utf-8 -*-
"""A bisseção rápida da Estratégia B tem de dar exatamente o mesmo resultado
da versão do script (np.clip + sum) em todas as horas e combinações."""

import numpy as np

from cag.regras import divide_igual


def divide_igual_script(ctx, carga, m):
    """Cópia literal do script de referência."""
    Q, QMIN = ctx.Q, ctx.QMIN
    lo, hi = 0.0, Q[m].max()
    for _ in range(100):
        lam = 0.5 * (lo + hi)
        if np.clip(lam, QMIN[m], Q[m]).sum() < carga:
            lo = lam
        else:
            hi = lam
    x = np.zeros(ctx.N_CH)
    x[m] = np.clip(0.5 * (lo + hi), QMIN[m], Q[m])
    x[m] *= carga / x[m].sum()
    return x


def test_divide_igual_identica_ao_script(ctx):
    rng = np.random.default_rng(1)
    horas = rng.choice(ctx.H, 1500, replace=False)
    for h in horas:
        carga = ctx.CARGA[h]
        for mask in ctx.COMBOS:
            m = ctx.membros(mask)
            if ctx.QMIN[m].sum() - 1e-9 <= carga <= ctx.Q[m].sum() + 1e-9:
                assert np.array_equal(divide_igual(ctx, h, carga, m), divide_igual_script(ctx, carga, m))

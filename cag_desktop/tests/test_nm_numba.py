# -*- coding: utf-8 -*-
"""O Nelder–Mead compilado (Numba) deve dar o mesmo despacho que a versão
Python copiada do script, em 2.000 pares (hora, combinação) sorteados."""

import numpy as np

from cag import otimizador, otimizador_numba


def test_numba_igual_python(ctx):
    rng = np.random.default_rng(7)
    fc = ctx.fator()
    n = 0
    pior_w, pior_x = 0.0, 0.0
    while n < 2000:
        h = int(rng.integers(ctx.H))
        mask = int(rng.integers(1, 8))
        carga = ctx.CARGA[h]
        w_py, x_py = otimizador.despacho_otimo(ctx, mask, carga, fc)
        w_nb, x_nb = otimizador_numba.despacho_otimo(ctx, mask, carga, fc)
        if x_py is None:
            assert x_nb is None and not np.isfinite(w_nb)
            continue
        pior_w = max(pior_w, abs(w_py - w_nb))
        pior_x = max(pior_x, float(np.abs(x_py - x_nb).max()))
        n += 1
    assert pior_w < 1e-6, pior_w
    assert pior_x < 1e-6, pior_x


def test_tabela_em_lotes_igual_a_inteira(ctx):
    """Calcular a tabela W* dia a dia (para a animação) não muda nada."""
    W1, X1 = otimizador_numba.tabela_otima(ctx, h1=24 * 20)
    W2 = np.full_like(W1, np.inf)
    X2 = np.zeros_like(X1)
    for d in range(20):
        otimizador_numba.tabela_otima(ctx, h0=24 * d, h1=24 * (d + 1), W=W2, X=X2)
    assert np.array_equal(W1, W2) and np.array_equal(X1, X2)

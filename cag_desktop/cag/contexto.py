# -*- coding: utf-8 -*-
"""
Contexto de uma simulação: dados da planilha + parâmetros escolhidos + grandezas
derivadas. Substitui as variáveis globais do script de referência
(Q, QMIN, COEF, CARGA, TARIFA, DIA, MES, H, COMBOS, ORDEM_MENOR_N, GRADE_GROSSA ...),
com os MESMOS nomes, para que o código portado fique fácil de comparar.
"""

import numpy as np

from .dados import eh_ponta


def membros_de(mask, n_ch):
    """Índices dos chillers ligados numa combinação (ex.: 0b101 -> [0, 2])."""
    return [i for i in range(n_ch) if (mask >> i) & 1]


class Contexto:
    def __init__(self, dados, par):
        self.dados_planilha = dados
        self.parametros = par
        self.dados = dados.perfil                      # DataFrame horário (8.760 linhas)

        # Parâmetros no mesmo formato do dicionário PAR do script
        self.PAR = {"PLR_MIN": par.plr_min, "MAX_PARTIDAS": int(par.max_partidas),
                    "KWT_POR_TR": par.kwt_por_tr, "TARIFA_PONTA": par.tarifa_ponta,
                    "TARIFA_FP": par.tarifa_fp}
        self.CHILLERS = [{"nome": ch.nome, "cap_TR": ch.cap_TR,
                          "cap_kWt": ch.cap_TR * par.kwt_por_tr, "a": ch.a, "b": ch.b, "c": ch.c}
                         for ch in par.chillers]
        self.PLR_MIN = par.plr_min
        self.MAX_PARTIDAS = int(par.max_partidas)
        self.Q = np.array([ch["cap_kWt"] for ch in self.CHILLERS])            # kWt nominais
        self.COEF = np.array([[ch["a"], ch["b"], ch["c"]] for ch in self.CHILLERS])
        self.QMIN = self.PLR_MIN * self.Q                                     # carga mínima (kWt)
        self.N_CH = len(self.Q)
        # Fator de COP do cenário base (1,0 = curva do fabricante)
        self.FATOR_COP = np.array([ch.fator_cop for ch in par.chillers], float)

        # Perfil horário
        d = self.dados
        self.CARGA = d["Carga_Termica_kWt"].to_numpy(float)
        self.PONTA = eh_ponta(d["Posto_Tarifario"])
        # Tarifa de cada hora remapeada pelo posto tarifário (com as tarifas da
        # planilha isso é idêntico à coluna 'Tarifa_kWh' – conferido nos testes)
        self.TARIFA = np.where(self.PONTA, par.tarifa_ponta, par.tarifa_fp).astype(float)
        self.DIA = d["Dia_Ano"].to_numpy(int) - 1                            # 0..364
        self.MES = d["Mes"].to_numpy(int)
        self.H = len(self.CARGA)
        self.N_DIAS = int(self.DIA.max()) + 1

        # Combinações de máquinas ligadas (bits: bit0 = C1, bit1 = C2, bit2 = C3)
        self.COMBOS = list(range(1, 2 ** self.N_CH))
        # Ordem "menor número de máquinas" (B e C); empate -> maior capacidade
        self.ORDEM_MENOR_N = sorted(self.COMBOS, key=lambda k: (len(self.membros(k)),
                                                                -self.Q[self.membros(k)].sum()))
        # Ordem usada pela B quando nenhuma divisão exatamente igual é possível
        self.ORDEM_MAIOR_N = sorted(self.COMBOS, key=lambda k: (-len(self.membros(k)),
                                                                -self.Q[self.membros(k)].sum()))
        self.GRADE_GROSSA = np.round(np.arange(self.PLR_MIN, 1.0 + 1e-9, 0.05), 4)
        self._dp = None                                # tabelas da DP (calculadas sob demanda)

    # ------------------------------------------------------------------
    def membros(self, mask):
        return membros_de(mask, self.N_CH)

    def nome_combo(self, mask):
        return "+".join(f"C{i + 1}" for i in self.membros(mask)) if mask else "—"

    def fator(self, extra=None):
        """Fator de COP efetivo: base × extra (extra = cenário de sensibilidade)."""
        f = self.FATOR_COP.copy()
        if extra is not None:
            f = f * np.asarray(extra, float)
        return f

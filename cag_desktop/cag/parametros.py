# -*- coding: utf-8 -*-
"""
Parâmetros editáveis pela interface.

Os valores-padrão vêm da planilha (`Parametros.da_planilha`) e reproduzem
exatamente o script de referência. A interface só altera cópias deste objeto.
"""

import copy
from dataclasses import dataclass, field


@dataclass
class ChillerParam:
    nome: str
    cap_TR: float          # capacidade nominal (TR)
    a: float               # COP(PLR) = a·PLR² + b·PLR + c
    b: float
    c: float
    fator_cop: float = 1.0  # 0,9 = COP 10 % pior (degradação); 1,0 = curva do fabricante


@dataclass
class Parametros:
    plr_min: float = 0.20
    max_partidas: int = 2
    kwt_por_tr: float = 3.51685
    tarifa_ponta: float = 1.45            # R$/kWh – aplicada às horas do posto 'Ponta'
    tarifa_fp: float = 0.62               # R$/kWh – demais horas
    chillers: list = field(default_factory=list)
    # Programação dinâmica
    eps_partida: float = 1e-3             # kWh fictício por partida (só desempate)
    penalidades_partida: list = field(default_factory=lambda: [1e-3, 5.0, 20.0, 50.0, 100.0])
    # Sensibilidade
    sens_fator_tarifa: float = 1.10       # (a) tarifa +10 %
    sens_fator_cop_c1: float = 0.90       # (b) COP do Chiller 1 −10 %
    # Normalização (ano de verificação hipotético)
    norm_dT: float = 1.5                  # °C
    norm_dP: float = 0.08                 # +8 % de produção
    # Validação do otimizador
    n_validacao: int = 200
    semente_validacao: int = 42

    @classmethod
    def da_planilha(cls, dados):
        """Parâmetros iguais aos lidos da planilha (cenário de referência)."""
        p = dados.par
        return cls(plr_min=p["PLR_MIN"], max_partidas=int(p["MAX_PARTIDAS"]),
                   kwt_por_tr=p["KWT_POR_TR"], tarifa_ponta=p["TARIFA_PONTA"],
                   tarifa_fp=p["TARIFA_FP"],
                   chillers=[ChillerParam(ch["nome"], ch["cap_TR"], ch["a"], ch["b"], ch["c"])
                             for ch in dados.chillers])

    def copia(self):
        return copy.deepcopy(self)

    def valida(self):
        """Lista de problemas (vazia se tudo certo) – checada antes de simular."""
        erros = []
        if not 0.0 < self.plr_min < 1.0:
            erros.append("O PLR mínimo deve estar entre 0 % e 100 %.")
        if not 1 <= self.max_partidas <= 5:
            erros.append("O máximo de partidas por dia deve estar entre 1 e 5.")
        if self.tarifa_ponta < 0 or self.tarifa_fp < 0:
            erros.append("As tarifas não podem ser negativas.")
        for ch in self.chillers:
            if ch.cap_TR <= 0:
                erros.append(f"{ch.nome}: a capacidade deve ser positiva.")
            if ch.fator_cop <= 0:
                erros.append(f"{ch.nome}: o fator de COP deve ser positivo.")
            # o COP precisa ser positivo em toda a faixa [PLR mín.; 1]
            n = 50
            for k in range(n + 1):
                plr = self.plr_min + (1 - self.plr_min) * k / n
                if ch.a * plr * plr + ch.b * plr + ch.c <= 0:
                    erros.append(f"{ch.nome}: a curva COP(PLR) fica ≤ 0 dentro da faixa de operação.")
                    break
        if self.sens_fator_tarifa <= 0 or self.sens_fator_cop_c1 <= 0:
            erros.append("Os fatores de sensibilidade devem ser positivos.")
        if not self.penalidades_partida:
            erros.append("Informe ao menos uma penalidade por partida.")
        if self.n_validacao < 1:
            erros.append("A validação precisa de ao menos 1 amostra.")
        return erros

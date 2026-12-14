# -*- coding: utf-8 -*-
"""
Núcleo de simulação da Central de Água Gelada (CAG) – sem dependência de Qt.

Este pacote é o mesmo modelo do script de referência `cag_otimizacao.py`
(Trabalho Final de Física Geral II – UNIFESSPA), reorganizado em módulos e
sem variáveis globais, para poder ser chamado pela interface gráfica:

    dados.py        leitura e validação da planilha (abas Curvas_COP e Perfil_Horario_8760h)
    parametros.py   parâmetros editáveis (tarifas, PLR mínimo, partidas, curvas, cenários)
    contexto.py     objeto Contexto = dados + parâmetros + grandezas derivadas
    modelo.py       COP(PLR), potência elétrica, viabilidade de uma combinação
    regras.py       estratégias A, B e C (com intertravamento anti-ciclagem)
    otimizador.py   Nelder–Mead adaptativo (Gao & Han, 2012) – versão Python de referência
    otimizador_numba.py  o mesmo algoritmo compilado com Numba (≈ 30× mais rápido)
    dp.py           programação dinâmica com limite de partidas/dia
    indicadores.py  avaliação horária, restrições, tabela anual, mensal, faixas de PLR
    linha_base.py   linha de base OLS, IDE, CUSUM, incerteza e normalização (IPMVP)
    analises.py     validação do otimizador, sensibilidade e custo das partidas
    pipeline.py     orquestra todas as etapas e emite eventos de progresso para a interface
    figuras.py      as 10 figuras do relatório (matplotlib)
    exportar.py     Excel (com fórmulas), CSV e resumo JSON
"""

ESTRATEGIAS = ["A", "B", "C", "D"]
NOMES = {"A": "A – Sequencial", "B": "B – Igualitária",
         "C": "C – Proporcional", "D": "D – Otimizada"}

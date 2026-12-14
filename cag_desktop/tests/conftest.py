# -*- coding: utf-8 -*-
"""Fixtures comuns: planilha original, oráculo (resumo.json do script) e a
execução completa do pipeline (feita UMA vez por sessão de testes)."""

import json
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]            # cag_desktop/
TRABALHO = RAIZ.parent                                 # pasta com o script de referência
sys.path.insert(0, str(RAIZ))

PLANILHA = TRABALHO / "Dados_CAG_8760h_Completo.xlsx"
ORACULO = TRABALHO / "resultados" / "resumo.json"


@pytest.fixture(scope="session")
def dados():
    from cag.dados import ler_planilha
    return ler_planilha(PLANILHA)


@pytest.fixture(scope="session")
def ctx(dados):
    from cag.contexto import Contexto
    from cag.parametros import Parametros
    return Contexto(dados, Parametros.da_planilha(dados))


@pytest.fixture(scope="session")
def oraculo():
    with open(ORACULO, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="session")
def resultado(ctx):
    from cag.pipeline import executa
    return executa(ctx, gerar_figuras=False)

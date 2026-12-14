# -*- coding: utf-8 -*-
"""Leitura da planilha: tarifas remapeadas pelo posto e recusa de arquivos
fora do formato (sem coluna, com célula vazia, com número de horas errado)."""

import shutil

import numpy as np
import pandas as pd
import pytest

from cag.contexto import Contexto
from cag.dados import ErroPlanilha, ler_planilha
from cag.parametros import Parametros
from conftest import PLANILHA


def test_tarifa_remapeada_igual_a_coluna(dados, ctx):
    assert np.array_equal(ctx.TARIFA, dados.perfil["Tarifa_kWh"].to_numpy(float))
    assert int(ctx.PONTA.sum()) == 783


def test_tarifa_alterada_pela_interface(dados):
    p = Parametros.da_planilha(dados)
    p.tarifa_ponta, p.tarifa_fp = 2.0, 0.5
    c = Contexto(dados, p)
    assert np.all(c.TARIFA[c.PONTA] == 2.0) and np.all(c.TARIFA[~c.PONTA] == 0.5)


def _grava(tmp_path, perfil, nome):
    """Copia a planilha original trocando só a aba horária."""
    arq = tmp_path / nome
    curvas = pd.read_excel(PLANILHA, sheet_name="Curvas_COP", header=None)
    with pd.ExcelWriter(arq) as w:
        curvas.to_excel(w, sheet_name="Curvas_COP", header=False, index=False)
        perfil.to_excel(w, sheet_name="Perfil_Horario_8760h", index=False)
    return arq


@pytest.fixture(scope="module")
def perfil():
    return pd.read_excel(PLANILHA, sheet_name="Perfil_Horario_8760h")


def test_recusa_coluna_faltando(tmp_path, perfil):
    arq = _grava(tmp_path, perfil.drop(columns=["Carga_Termica_kWt"]), "sem_coluna.xlsx")
    with pytest.raises(ErroPlanilha, match="faltam as colunas"):
        ler_planilha(arq)


def test_recusa_celula_vazia(tmp_path, perfil):
    p = perfil.copy()
    p.loc[100, "Temp_Externa_C"] = np.nan
    with pytest.raises(ErroPlanilha, match="vazias"):
        ler_planilha(_grava(tmp_path, p, "vazia.xlsx"))


def test_recusa_ano_bissexto(tmp_path, perfil):
    p = pd.concat([perfil, perfil.tail(24)], ignore_index=True)
    with pytest.raises(ErroPlanilha, match="8760"):
        ler_planilha(_grava(tmp_path, p, "bissexto.xlsx"))


def test_recusa_aba_faltando(tmp_path):
    arq = tmp_path / "sem_aba.xlsx"
    pd.DataFrame({"x": [1]}).to_excel(arq, sheet_name="Outra", index=False)
    with pytest.raises(ErroPlanilha, match="Curvas_COP"):
        ler_planilha(arq)


def test_aceita_copia_valida(tmp_path):
    arq = tmp_path / "copia.xlsx"
    shutil.copy(PLANILHA, arq)
    assert len(ler_planilha(arq).perfil) == 8760

# -*- coding: utf-8 -*-
"""
Leitura e validação da planilha de entrada (mesmo formato da planilha do docente).

  • aba 'Curvas_COP'           – parâmetros operacionais, tarifas e coeficientes a, b, c;
  • aba 'Perfil_Horario_8760h' – 8.760 horas de carga térmica, temperatura, produção e tarifa.

A leitura dos parâmetros é a mesma do script de referência (`ler_parametros`):
procura o texto da 1ª coluna, sem depender da posição exata das células.
Qualquer problema vira um `ErroPlanilha` com mensagem em português, para a
interface mostrar ao usuário.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

HORAS_ANO = 8760
DIAS_ANO = 365

# Colunas obrigatórias da aba horária
COLUNAS = ["Data_Hora", "Mes", "Dia_Ano", "Hora", "Posto_Tarifario", "Tarifa_kWh",
           "Temp_Externa_C", "Producao_ton_h", "Carga_Termica_kWt"]
NOMES_CHILLERS = ["Chiller 1", "Chiller 2", "Chiller 3"]


class ErroPlanilha(Exception):
    """Planilha fora do formato esperado (mensagem pronta para o usuário)."""


@dataclass
class DadosCAG:
    """Conteúdo da planilha, exatamente como lido (sem alterações do usuário)."""
    arquivo: Path
    par: dict            # PLR_MIN, MAX_PARTIDAS, KWT_POR_TR, TARIFA_PONTA, TARIFA_FP
    chillers: list       # [{nome, cap_TR, cap_kWt, a, b, c}, ...]
    perfil: pd.DataFrame  # aba horária (8.760 linhas)

    @property
    def ponta(self):
        """Máscara booleana das horas do posto 'Ponta'."""
        return eh_ponta(self.perfil["Posto_Tarifario"])


def eh_ponta(posto):
    """True nas horas cujo posto tarifário é 'Ponta' (não 'Fora de Ponta')."""
    return posto.astype(str).str.strip().str.lower().eq("ponta").to_numpy()


def _ler_parametros(arquivo):
    """Aba 'Curvas_COP' (cópia fiel de `ler_parametros` do script de referência)."""
    bruto = pd.read_excel(arquivo, sheet_name="Curvas_COP", header=None)
    rotulo = bruto[0].astype(str).str.strip()

    def valor(texto, col=1):
        linha = bruto[rotulo.str.startswith(texto)]
        if linha.empty:
            raise ErroPlanilha(f"Aba 'Curvas_COP': não encontrei a linha que começa com '{texto}'.")
        v = linha.iloc[0, col]
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ErroPlanilha(f"Aba 'Curvas_COP': valor inválido na linha '{texto}' (coluna {col + 1}): {v!r}.")
        if not np.isfinite(v):
            raise ErroPlanilha(f"Aba 'Curvas_COP': valor vazio na linha '{texto}' (coluna {col + 1}).")
        return v

    par = {
        "PLR_MIN": valor("Carga Parcial Mínima"),          # 0,20
        "MAX_PARTIDAS": int(valor("Máximo de Partidas")),  # 2 por dia
        "KWT_POR_TR": valor("Fator de Conversão"),         # 3,51685 kWt/TR
        "TARIFA_PONTA": valor("Tarifa Horário de Ponta"),  # R$/kWh
        "TARIFA_FP": valor("Tarifa Horário Fora"),          # R$/kWh
    }
    chillers = []
    for nome in NOMES_CHILLERS:
        cap_tr = valor(nome, 1)
        a, b, c = valor(nome, 3), valor(nome, 4), valor(nome, 5)
        chillers.append({"nome": nome, "cap_TR": cap_tr,
                         "cap_kWt": cap_tr * par["KWT_POR_TR"], "a": a, "b": b, "c": c})
    return par, chillers


def _valida_perfil(df):
    """Confere colunas, número de horas, valores vazios e a estrutura 365 dias × 24 h."""
    faltam = [c for c in COLUNAS if c not in df.columns]
    if faltam:
        raise ErroPlanilha("Aba 'Perfil_Horario_8760h': faltam as colunas " + ", ".join(faltam) + ".")
    if len(df) != HORAS_ANO:
        raise ErroPlanilha(f"A aba horária tem {len(df)} linhas; o programa aceita exatamente "
                           f"{HORAS_ANO} horas (365 dias × 24 h). Anos bissextos não são aceitos.")
    vazias = [c for c in COLUNAS if df[c].isna().any()]
    if vazias:
        raise ErroPlanilha("Há células vazias nas colunas: " + ", ".join(vazias) + ".")
    for c in ["Mes", "Dia_Ano", "Hora", "Tarifa_kWh", "Temp_Externa_C", "Producao_ton_h",
              "Carga_Termica_kWt"]:
        if not pd.api.types.is_numeric_dtype(df[c]):
            raise ErroPlanilha(f"A coluna '{c}' deve ser numérica.")
    dia = df["Dia_Ano"].to_numpy(int)
    if not np.array_equal(dia, np.repeat(np.arange(1, DIAS_ANO + 1), 24)):
        raise ErroPlanilha("A coluna 'Dia_Ano' deve ir de 1 a 365, com 24 horas seguidas em cada dia.")
    mes = df["Mes"].to_numpy(int)
    if mes.min() < 1 or mes.max() > 12 or np.any(np.diff(mes) < 0):
        raise ErroPlanilha("A coluna 'Mes' deve ir de 1 a 12, em ordem.")
    if (df["Carga_Termica_kWt"] <= 0).any():
        raise ErroPlanilha("A carga térmica deve ser positiva em todas as horas.")
    try:
        pd.to_datetime(df["Data_Hora"])
    except Exception:
        raise ErroPlanilha("A coluna 'Data_Hora' tem datas inválidas.")
    postos = set(df["Posto_Tarifario"].astype(str).str.strip().str.lower())
    if not postos <= {"ponta", "fora de ponta", "fora ponta", "fora_ponta", "fp"}:
        raise ErroPlanilha("A coluna 'Posto_Tarifario' deve conter apenas 'Ponta' ou 'Fora de Ponta'.")


def ler_planilha(arquivo):
    """Lê e valida a planilha. Retorna DadosCAG ou levanta ErroPlanilha."""
    arquivo = Path(arquivo)
    if not arquivo.exists():
        raise ErroPlanilha(f"Arquivo não encontrado: {arquivo}")
    try:
        abas = pd.ExcelFile(arquivo).sheet_names
    except Exception as e:
        raise ErroPlanilha(f"Não consegui abrir o arquivo como planilha Excel ({e}).")
    for aba in ("Curvas_COP", "Perfil_Horario_8760h"):
        if aba not in abas:
            raise ErroPlanilha(f"A planilha não tem a aba '{aba}'.")
    par, chillers = _ler_parametros(arquivo)
    perfil = pd.read_excel(arquivo, sheet_name="Perfil_Horario_8760h")
    _valida_perfil(perfil)
    perfil["Data_Hora"] = pd.to_datetime(perfil["Data_Hora"])
    return DadosCAG(arquivo=arquivo, par=par, chillers=chillers, perfil=perfil)

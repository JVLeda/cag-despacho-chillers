# CAG – Despacho ótimo de chillers

Trabalho final de Física Geral II (UNIFESSPA). O trabalho compara quatro estratégias para
operar uma central de água gelada com 3 chillers (300, 500 e 700 TR) ao longo das 8.760 h
do ano:

| Estratégia | Consumo (MWh/ano) | Custo (R$/ano) | Economia vs. A |
|---|---:|---:|---:|
| A – Sequencial | 3.892,48 | 2.784.630 | – |
| B – Igualitária | 3.507,79 | 2.522.939 | 9,40 % |
| C – Proporcional | 3.422,49 | 2.454.879 | 11,84 % |
| **D – Otimizada** (Nelder–Mead + programação dinâmica) | **3.412,54** | **2.448.074** | **12,09 %** |

## Conteúdo

- `cag_otimizacao.py`: código-fonte comentado do trabalho. Faz todas as análises e gera `resultados/`.
- `Dados_CAG_8760h_Completo.xlsx`: planilha do docente (curvas COP e perfil horário).
- `resultados/`: saídas do código (Resultados_CAG.xlsx, as 10 figuras e resumo.json).
- `relatorio/`: relatório técnico em PDF e o fonte LaTeX (compilar com XeLaTeX).
- `cag_desktop/`: programa com interface gráfica. Refaz as análises, mostra os gráficos em tempo real
  e exporta Excel, CSV, JSON e figuras.

## Como rodar no VS Code

Requer [Python 3.13](https://www.python.org/downloads/) (3.11 ou mais novo) e a extensão Python do VS Code.

1. Abra esta pasta no VS Code (*Arquivo › Abrir pasta*).
2. Aperte **F5** e escolha **"CAG – abrir o programa"**.
3. Na primeira vez, o programa cria sozinho o ambiente `cag_desktop\.venv` e instala as
   bibliotecas. Isso leva alguns minutos e o andamento aparece no terminal. Das próximas
   vezes, ele abre direto.

Para rodar o script do trabalho, aperte **F5** e escolha **"Script de referência
(cag_otimizacao.py)"**. Essa opção usa o mesmo ambiente, então abra o programa uma vez antes.

Sem o VS Code, rode no terminal, de dentro desta pasta:

```powershell
py -3.13 cag_desktop\CAG.py
```

## Usando o programa

1. **Simulação**: clique em **Iniciar simulação**. Os gráficos crescem dia a dia. Use
   **Acompanhar** para ver todas as estratégias ou só uma.
2. **Resultados**: tabela anual, consumo mensal e verificação das restrições
   (PLR ≥ 20 % e no máximo 2 partidas por dia).
3. **Parâmetros**: altere tarifas, PLR mínimo, partidas por dia ou as curvas dos chillers e
   simule de novo. Também é por aqui que se carrega outra planilha.
4. **Exportar**: Excel, CSV, JSON e as 10 figuras. **☾/☀** alterna o tema; **📷 Print** salva
   um print da janela.

## Executável para Windows

Sem Python: baixe `CAG_Despacho_Chillers_Windows.zip` em
[Releases › v1.0](https://github.com/JVLeda/cag-despacho-chillers/releases/tag/v1.0), extraia a pasta e abra
`CAG\CAG.exe`.

## Testes

Os resultados do programa são conferidos contra `resultados/resumo.json`, com tolerância de 0,01 %.
No repositório completo, rode:

```powershell
cd cag_desktop
.venv\Scripts\python.exe -m pytest tests -q
```

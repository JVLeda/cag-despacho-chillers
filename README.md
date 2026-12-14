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

- `cag_otimizacao.py`: script de referência. Faz todas as análises e gera `resultados/`.
- `Dados_CAG_8760h_Completo.xlsx`: planilha de dados (curvas COP e perfil horário).
- `resultados/`: saída do script (resumo.json, Excel e as 10 figuras).
- `relatorio/`: relatório técnico (PDF e LaTeX).
- `cag_desktop/`: programa com interface gráfica, que simula e mostra os gráficos em tempo real.

## Baixar o programa pronto (Windows)

Baixe o arquivo **CAG_Despacho_Chillers_Windows.zip** em
[Releases › v1.0](https://github.com/JVLeda/cag-despacho-chillers/releases/tag/v1.0) e extraia a pasta.
Depois abra `CAG\CAG.exe`; não precisa instalar Python.

Os prints da apresentação (temas claro e escuro) estão em [capturas_apresentacao/](capturas_apresentacao).

## Como rodar o programa com interface (código-fonte)

Requer Windows e [Python 3.13](https://www.python.org/downloads/).

```powershell
cd cag_desktop
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe CAG.py
```

No VS Code, abra a pasta `cag_desktop` e aperte **F5**. Mais detalhes em
[cag_desktop/LEIA-ME.md](cag_desktop/LEIA-ME.md).

## Como rodar o script de referência

```powershell
cag_desktop\.venv\Scripts\python.exe cag_otimizacao.py
```

## Testes

Os resultados do programa são conferidos contra `resultados/resumo.json`, com tolerância de 0,01 %:

```powershell
cd cag_desktop
.venv\Scripts\python.exe -m pytest tests -q
```

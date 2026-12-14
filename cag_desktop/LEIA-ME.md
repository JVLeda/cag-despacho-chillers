# CAG – Despacho ótimo de chillers (programa com interface)

Interface gráfica para o script `cag_otimizacao.py`: simula as estratégias A, B, C e D nas
8.760 h do ano, com gráficos atualizados em tempo real, e confere os resultados contra
`resultados/resumo.json` (diferença máxima de 0,01 %).

## Como rodar no VS Code

1. Abra a pasta `cag_desktop` no VS Code (*Arquivo › Abrir pasta*).
2. Na primeira vez, crie o ambiente e instale as bibliotecas pelo terminal do VS Code:

   ```powershell
   py -3.13 -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

   (Se a pasta `.venv` já existir, pule este passo.)
3. Pressione **F5** (configuração *“CAG – abrir o programa”*) ou rode:

   ```powershell
   .venv\Scripts\python.exe CAG.py
   ```

A planilha `Dados_CAG_8760h_Completo.xlsx` da pasta acima é carregada automaticamente.
Outra planilha no mesmo formato pode ser aberta pelo botão **Carregar planilha**.

## Roteiro de apresentação (menos de 3 minutos)

1. **Simulação** – clique em **Iniciar simulação**. Os gráficos de consumo acumulado,
   consumo mensal, COP e CUSUM crescem dia a dia (a velocidade fica no controle deslizante;
   **Pausar** e **Cancelar** funcionam a qualquer momento). Os cartões no topo mostram a
   economia da Estratégia D em relação à A.
2. **Resultados** – tabela anual (D: 3.412,54 MWh, economia de R$ 336.556 = 12,09 %),
   consumo mensal e a verificação das restrições (PLR ≥ 20 % e no máximo 2 partidas/dia).
3. **Parâmetros** – tarifas, PLR mínimo, partidas/dia e curvas COP×PLR de cada chiller
   podem ser alterados; basta clicar em **Iniciar simulação** de novo.
4. **Exportar** – Excel completo, CSV, JSON e as 10 figuras do relatório (PNG/SVG/PDF).

Outros recursos:

- **Acompanhar** (tela Simulação): mostra todas as estratégias juntas ou só uma
  (A, B, C ou D). Os gráficos e os indicadores do topo passam a falar da estratégia escolhida.
- **☾ Escuro / ☀ Claro**: alterna o tema. A escolha fica salva para a próxima vez.
- **📷 Print**: salva um print da janela inteira, em resolução dobrada, na pasta
  *Imagens\CAG_capturas*.
- `python ferramentas/gera_prints.py` gera sozinho todos os prints da apresentação
  (temas claro e escuro) na pasta `capturas_apresentacao`.

A rodada completa leva cerca de 1 minuto: as fases 1–2 são animadas; as análises
seguintes (linha de base, validação do Nelder–Mead, sensibilidade, normalização)
aparecem na barra de progresso.

## Testes

```powershell
.venv\Scripts\python.exe -m pytest tests -q
```

Comparam tudo com `resultados/resumo.json` e verificam as restrições, o otimizador em
Numba contra a versão em Python, a leitura de planilhas e a pausa/cancelamento.

## Organização

- `cag/` – cálculo (mesma lógica do script de referência, sem variáveis globais).
- `app/` – interface (PySide6 + pyqtgraph).
- `tests/` – testes automatizados.

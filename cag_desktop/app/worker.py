# -*- coding: utf-8 -*-
"""Threads de trabalho: a simulação (e as exportações) rodam fora da thread da
interface e conversam com ela por sinais do Qt – a janela nunca trava."""

import traceback

from PySide6.QtCore import QThread, Signal

from cag.pipeline import Cancelado, Controle, executa


class SimulacaoThread(QThread):
    """Roda cag.pipeline.executa e repassa cada evento pelo sinal 'evento'."""
    evento = Signal(object)

    def __init__(self, ctx, atraso):
        super().__init__()
        self.ctx = ctx
        self.controle = Controle(atraso)

    def run(self):
        try:
            executa(self.ctx, emit=self.evento.emit, controle=self.controle,
                    gerar_figuras=False)   # figuras só ao exportar (simulação mais curta)
        except Cancelado:
            self.evento.emit({"tipo": "cancelado"})
        except Exception as e:  # mostra o erro na interface em vez de fechar o programa
            self.evento.emit({"tipo": "erro", "msg": str(e), "trace": traceback.format_exc()})


class TarefaThread(QThread):
    """Executa uma função qualquer em segundo plano (exportações, aquecimento do Numba)."""
    concluida = Signal(object)
    falhou = Signal(str)

    def __init__(self, funcao, *args):
        super().__init__()
        self.funcao, self.args = funcao, args

    def run(self):
        try:
            self.concluida.emit(self.funcao(*self.args))
        except Exception as e:
            self.falhou.emit(f"{e}\n\n{traceback.format_exc()}")

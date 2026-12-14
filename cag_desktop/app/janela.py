# -*- coding: utf-8 -*-
"""Janela principal: barra lateral (4 páginas), barra de execução (carregar,
iniciar, pausar, cancelar, velocidade, exportar) e barra de progresso."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMainWindow,
                               QMenu, QMessageBox, QProgressBar, QPushButton, QSlider, QStackedWidget, QToolButton,
                               QVBoxLayout, QWidget)

from cag import exportar, otimizador_numba
from cag.contexto import Contexto
from cag.dados import ErroPlanilha, ler_planilha
from . import tema
from .tela_ao_vivo import TelaAoVivo
from .tela_parametros import TelaParametros
from .tela_resultados import TelaResultados
from .worker import SimulacaoThread, TarefaThread

VELOCIDADES = [(3, "3 dias/s"), (8, "8 dias/s"), (15, "15 dias/s"), (30, "30 dias/s"),
               (60, "60 dias/s"), (0, "máxima")]
PAGINAS = [("◉", "Simulação", "As 8.760 horas do ano simuladas em tempo real"),
           ("▦", "Resultados", "Tabela comparativa e verificação das restrições"),
           ("⚙", "Parâmetros", "Planilha, tarifas, restrições e chillers")]


class Janela(QMainWindow):
    def __init__(self, planilha_inicial=None):
        super().__init__()
        self.setWindowTitle("CAG – Despacho Ótimo de Chillers")
        self.resize(1480, 920)
        self.dados = None
        self.R = None
        self.sim = None
        self.tarefas = []
        self.pronto_numba = False

        fundo = QWidget()
        fundo.setObjectName("fundo")
        self.setCentralWidget(fundo)
        raiz = QHBoxLayout(fundo)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)
        raiz.addWidget(self._barra_lateral())
        direita = QVBoxLayout()
        direita.setContentsMargins(0, 0, 0, 0)
        direita.setSpacing(0)
        direita.addWidget(self._barra_topo())
        self.pilha = QStackedWidget()
        self.t_par = TelaParametros()
        self.t_vivo = TelaAoVivo()
        self.t_res = TelaResultados()
        for t in (self.t_vivo, self.t_res, self.t_par):
            self.pilha.addWidget(t)
        direita.addWidget(self.pilha, 1)
        raiz.addLayout(direita, 1)
        self.t_par.carregar.connect(self.carregar_planilha)
        self.statusBar().showMessage("Preparando o otimizador (compilação na 1ª execução)…")
        self.vai_para(0)
        self._atualiza_botoes()

        if planilha_inicial:
            self._abre(planilha_inicial, silencioso=True)
        # compila o Nelder–Mead (Numba) em segundo plano
        t = TarefaThread(otimizador_numba.aquecer)
        t.concluida.connect(self._numba_pronto)
        t.falhou.connect(lambda m: QMessageBox.critical(self, "Erro ao preparar o otimizador", m))
        self._roda(t)

    # ------------------------------------------------------------------ layout
    def _barra_lateral(self):
        f = QFrame()
        f.setObjectName("barraLateral")
        f.setFixedWidth(232)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(16, 20, 16, 16)
        lay.setSpacing(4)
        topo = QHBoxLayout()
        ic = QLabel("❄")
        ic.setObjectName("logoIcone")
        ic.setFixedSize(42, 42)
        ic.setAlignment(Qt.AlignCenter)
        topo.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(0)
        t = QLabel("CAG")
        t.setObjectName("logoTitulo")
        s = QLabel("Despacho ótimo de chillers")
        s.setObjectName("logoSub")
        col.addWidget(t)
        col.addWidget(s)
        topo.addLayout(col, 1)
        lay.addLayout(topo)
        lay.addSpacing(22)
        self.grupo_nav = QButtonGroup(self)
        self.grupo_nav.setExclusive(True)
        for i, (ic, nome, _) in enumerate(PAGINAS):
            b = QPushButton(f"  {ic}    {nome}")
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.vai_para(i))
            self.grupo_nav.addButton(b, i)
            lay.addWidget(b)
        lay.addStretch(1)
        r = QLabel("Física Geral II · UNIFESSPA\nCentral de Água Gelada – 3 chillers\n300 · 500 · 700 TR")
        r.setObjectName("rodapeLateral")
        lay.addWidget(r)
        return f

    def _barra_topo(self):
        f = QFrame()
        f.setObjectName("barraTopo")
        v = QVBoxLayout(f)
        v.setContentsMargins(22, 14, 22, 12)
        v.setSpacing(10)
        h = QHBoxLayout()
        h.setSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.l_titulo = QLabel()
        self.l_titulo.setObjectName("tituloPagina")
        self.l_sub = QLabel()
        self.l_sub.setObjectName("subPagina")
        col.addWidget(self.l_titulo)
        col.addWidget(self.l_sub)
        h.addLayout(col, 1)

        self.b_carregar = QPushButton("Carregar planilha")
        self.b_carregar.clicked.connect(self.carregar_planilha)
        self.b_iniciar = QPushButton("▶  Iniciar simulação")
        self.b_iniciar.setObjectName("primario")
        self.b_iniciar.clicked.connect(self.iniciar)
        self.b_pausar = QPushButton("⏸  Pausar")
        self.b_pausar.clicked.connect(self.pausar)
        self.b_cancelar = QPushButton("■  Cancelar")
        self.b_cancelar.setObjectName("perigo")
        self.b_cancelar.clicked.connect(self.cancelar)
        for b in (self.b_iniciar, self.b_pausar, self.b_cancelar):
            b.setCursor(Qt.PointingHandCursor)
            h.addWidget(b)
        self.b_carregar.hide()     # a planilha é trocada pela tela Parâmetros
        h.addSpacing(10)
        vel = QVBoxLayout()
        vel.setSpacing(2)
        self.l_vel = QLabel()
        self.l_vel.setObjectName("textoProgresso")
        self.s_vel = QSlider(Qt.Horizontal)
        self.s_vel.setRange(0, len(VELOCIDADES) - 1)
        self.s_vel.setValue(4)
        self.s_vel.setFixedWidth(150)
        self.s_vel.valueChanged.connect(self._velocidade)
        vel.addWidget(self.l_vel)
        vel.addWidget(self.s_vel)
        h.addLayout(vel)
        h.addSpacing(10)
        self.b_exportar = QToolButton()
        self.b_exportar.setText("⤓  Exportar")
        self.b_exportar.setPopupMode(QToolButton.InstantPopup)
        self.b_exportar.setCursor(Qt.PointingHandCursor)
        m = QMenu(self)
        m.addAction("Planilha Excel completa (.xlsx)…", lambda: self.exporta("excel"))
        m.addAction("Tabelas em CSV (pasta)…", lambda: self.exporta("csv"))
        m.addAction("Resumo JSON…", lambda: self.exporta("json"))
        m.addSeparator()
        m.addAction("Todas as figuras (PNG/SVG/PDF)…", lambda: self.exporta("figuras"))
        self.b_exportar.setMenu(m)
        h.addWidget(self.b_exportar)
        self.b_print = QPushButton("📷  Print")
        self.b_print.setToolTip("Salva um print da janela inteira (PNG) na pasta Imagens\\CAG_capturas")
        self.b_print.clicked.connect(self.capturar_tela)
        self.b_tema = QPushButton()
        self.b_tema.setToolTip("Alternar entre tema claro e escuro")
        self.b_tema.clicked.connect(self.alterna_tema)
        for b in (self.b_print, self.b_tema):
            b.setCursor(Qt.PointingHandCursor)
            h.addWidget(b)
        self._rotulo_tema()
        v.addLayout(h)

        p = QHBoxLayout()
        self.l_prog = QLabel("Pronto")
        self.l_prog.setObjectName("textoProgresso")
        self.barra = QProgressBar()
        self.barra.setRange(0, 1000)
        self.barra.setTextVisible(False)
        self.l_pct = QLabel("0 %")
        self.l_pct.setObjectName("textoProgresso")
        self.l_pct.setFixedWidth(44)
        self.l_pct.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        p.addWidget(self.l_prog, 0)
        p.addWidget(self.barra, 1)
        p.addWidget(self.l_pct)
        v.addLayout(p)
        self._velocidade(self.s_vel.value())
        return f

    # ------------------------------------------------------------- tema e prints
    def _rotulo_tema(self):
        self.b_tema.setText("☀  Claro" if tema.atual() == "escuro" else "☾  Escuro")

    def alterna_tema(self):
        tema.aplica(QApplication.instance(), "claro" if tema.atual() == "escuro" else "escuro")
        self._rotulo_tema()
        if self.R is not None:
            self.t_res.mostra(self.R)          # recria as tabelas com as cores novas

    def captura(self, arquivo, escala=2.0):
        """Print da janela inteira em alta resolução (escala × a resolução da tela)."""
        from PySide6.QtGui import QPixmap
        img = QPixmap(self.size() * escala)
        img.setDevicePixelRatio(escala)
        img.fill(Qt.transparent)
        self.render(img)
        img.save(str(arquivo))
        return arquivo

    def capturar_tela(self):
        from datetime import datetime
        from PySide6.QtCore import QStandardPaths
        pasta = Path(QStandardPaths.writableLocation(QStandardPaths.PicturesLocation)) / "CAG_capturas"
        pasta.mkdir(parents=True, exist_ok=True)
        nome = PAGINAS[self.pilha.currentIndex()][1].lower().replace("ç", "c").replace("ã", "a")
        arq = pasta / f"{datetime.now():%Y%m%d_%H%M%S}_{nome}.png"
        self.captura(arq)
        self.statusBar().showMessage(f"Print salvo em {arq}", 8000)

    def vai_para(self, i):
        self.pilha.setCurrentIndex(i)
        self.grupo_nav.button(i).setChecked(True)
        _, nome, sub = PAGINAS[i]
        self.l_titulo.setText(nome)
        if self.dados is not None:
            sub += f"  ·  {self.dados.arquivo.name}"
        self.l_sub.setText(sub)

    # ------------------------------------------------------------- estado
    def _rodando(self):
        return self.sim is not None and self.sim.isRunning()

    def _atualiza_botoes(self):
        rodando = self._rodando()
        self.b_iniciar.setEnabled(not rodando and self.dados is not None and self.pronto_numba)
        self.b_carregar.setEnabled(not rodando)
        self.b_pausar.setEnabled(rodando)
        self.b_cancelar.setEnabled(rodando)
        self.b_exportar.setEnabled(self.R is not None and not rodando)
        self.t_par.setEnabled(not rodando)

    def _numba_pronto(self, _):
        self.pronto_numba = True
        self.statusBar().showMessage("Otimizador pronto." if self.dados else
                                     "Otimizador pronto. Carregue a planilha de dados.", 6000)
        self._atualiza_botoes()

    def _velocidade(self, i):
        v, txt = VELOCIDADES[i]
        self.l_vel.setText(f"Velocidade da animação: {txt}")
        if self.sim is not None:
            self.sim.controle.atraso = 1.0 / v if v else 0.0

    def _roda(self, t):
        """Mantém referência à thread até ela terminar."""
        self.tarefas.append(t)
        t.finished.connect(lambda: self.tarefas.remove(t) if t in self.tarefas else None)
        t.start()

    # ------------------------------------------------------------- planilha
    def carregar_planilha(self):
        ini = str(self.dados.arquivo.parent) if self.dados else str(Path.home())
        arq, _ = QFileDialog.getOpenFileName(self, "Abrir planilha de dados", ini, "Planilhas Excel (*.xlsx *.xlsm)")
        if arq:
            self._abre(arq)

    def _abre(self, arq, silencioso=False):
        self.setCursor(Qt.WaitCursor)
        try:
            self.dados = ler_planilha(arq)
        except ErroPlanilha as e:
            if not silencioso:
                QMessageBox.warning(self, "Planilha inválida", f"Não foi possível usar esta planilha:\n\n{e}")
            return
        except Exception as e:
            if not silencioso:
                QMessageBox.critical(self, "Erro ao ler a planilha", str(e))
            return
        finally:
            self.unsetCursor()
        self.t_par.define_dados(self.dados)
        self.R = None
        self.statusBar().showMessage(f"Planilha carregada: {self.dados.arquivo.name}", 6000)
        self.vai_para(self.pilha.currentIndex())
        self._atualiza_botoes()

    # ------------------------------------------------------------- execução
    def iniciar(self):
        par, erros = self.t_par.le()
        if erros:
            QMessageBox.warning(self, "Parâmetros inválidos", "Corrija antes de simular:\n\n• " + "\n• ".join(erros))
            self.vai_para(2)
            return
        ctx = Contexto(self.dados, par)
        v, _ = VELOCIDADES[self.s_vel.value()]
        self.ctx = ctx
        self.R = None
        self.sim = SimulacaoThread(ctx, 1.0 / v if v else 0.0)
        self.sim.evento.connect(self._evento)
        self.sim.finished.connect(self._terminou)
        self.b_pausar.setText("⏸  Pausar")
        self.sim.start()
        self.vai_para(0)
        self._atualiza_botoes()

    def pausar(self):
        if not self._rodando():
            return
        c = self.sim.controle
        if c.pausado:
            c.retomar()
            self.b_pausar.setText("⏸  Pausar")
            self.statusBar().showMessage("Simulação retomada.", 3000)
        else:
            c.pausar()
            self.b_pausar.setText("▶  Retomar")
            self.statusBar().showMessage("Simulação pausada.")

    def cancelar(self):
        if self._rodando():
            self.sim.controle.cancelar()
            self.l_prog.setText("Cancelando…")

    def _evento(self, ev):
        t = ev["tipo"]
        if t == "inicio":
            self.t_vivo.prepara(self.ctx, ev)
        elif t in ("lote", "linha_base", "fase"):
            self.t_vivo.recebe(ev)
        if t == "progresso":
            self.barra.setValue(int(1000 * ev["frac"]))
            self.l_pct.setText(f"{100 * ev['frac']:.0f} %")
            self.l_prog.setText(f"Fase {ev['fase']}/6 · {ev['texto']}")
        elif t == "fim":
            self.R = ev["resultado"]
            self.t_vivo.finaliza(self.R)
            self.t_res.mostra(self.R)
            self.l_prog.setText(f"Concluído em {self.R.tempo_s:.1f} s – resultados e figuras disponíveis")
            ok = all(v["ok"] for v in self.R.verif.values())
            self.statusBar().showMessage("Simulação concluída. " + ("Todas as restrições foram atendidas."
                                                                    if ok else "ATENÇÃO: há restrições violadas "
                                                                    "(veja Resultados › Restrições)."))
        elif t == "cancelado":
            self.t_vivo.para()
            self.l_prog.setText("Simulação cancelada")
            self.barra.setValue(0)
            self.l_pct.setText("0 %")
        elif t == "erro":
            self.t_vivo.para()
            self.l_prog.setText("Erro na simulação")
            QMessageBox.critical(self, "Erro na simulação", ev["msg"] + "\n\n" + ev["trace"][-1500:])

    def _terminou(self):
        self.b_pausar.setText("⏸  Pausar")
        self._atualiza_botoes()

    # ------------------------------------------------------------- exportação
    def exporta(self, tipo):
        if self.R is None:
            return
        base = str(self.dados.arquivo.parent)
        if tipo == "excel":
            arq, _ = QFileDialog.getSaveFileName(self, "Salvar planilha de resultados",
                                                 str(Path(base) / "Resultados_CAG.xlsx"), "Excel (*.xlsx)")
            if not arq:
                return
            fn, args, msg = exportar.exporta_excel, (self.R, arq), f"Planilha salva em {arq}"
        elif tipo == "json":
            arq, _ = QFileDialog.getSaveFileName(self, "Salvar resumo", str(Path(base) / "resumo.json"),
                                                 "JSON (*.json)")
            if not arq:
                return
            fn, args, msg = exportar.exporta_json, (self.R, arq), f"Resumo salvo em {arq}"
        else:
            pasta = QFileDialog.getExistingDirectory(self, "Escolha a pasta de destino", base)
            if not pasta:
                return
            if tipo == "csv":
                fn, args, msg = exportar.exporta_csv, (self.R, pasta), f"CSVs salvos em {pasta}"
            else:
                fmt, ok = QInputDialog.getItem(self, "Formato das figuras", "Formato:", ["PNG", "SVG", "PDF"], 0, False)
                if not ok:
                    return
                fn, args, msg = exportar.exporta_figuras, (self.R, pasta, fmt.lower()), \
                    f"10 figuras ({fmt}) salvas em {pasta}"
        self.statusBar().showMessage("Exportando…")
        self.b_exportar.setEnabled(False)
        t = TarefaThread(fn, *args)

        def ok(_):
            self.statusBar().showMessage(msg, 10000)
            self._atualiza_botoes()

        def erro(m):
            QMessageBox.critical(self, "Erro na exportação", m)
            self._atualiza_botoes()

        t.concluida.connect(ok)
        t.falhou.connect(erro)
        self._roda(t)

    def closeEvent(self, e):
        if self._rodando():
            self.sim.controle.cancelar()
            self.sim.wait(5000)
        super().closeEvent(e)

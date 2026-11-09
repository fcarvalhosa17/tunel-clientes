"""Janela principal: lista de clientes a esquerda, abas de navegacao a direita."""
import ipaddress
import logging
import threading

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
                               QMessageBox, QPushButton, QSplitter, QTabWidget, QToolBar, QVBoxLayout, QWidget)

import config
import dialogos
import hostkeys
from config import Erro
from navegador import Aba, novo_perfil, url_do_texto

log = logging.getLogger("janela")
CORES = {"ok": "#15803d", "neutro": "#111111", "erro": "#b91c1c"}
MOTIVOS = {"ociosidade": "encerrado por ociosidade", "queda": "a conexão com o cliente caiu"}


class Sinais(QObject):
    """Ponte das threads do tunel para a interface."""
    conectado = Signal(str)
    falhou = Signal(object, str)
    encerrado = Signal(str, str)


class Janela(QMainWindow):
    def __init__(self, gerente):
        super().__init__()
        self.gerente = gerente
        self.sinais = Sinais()
        self.sinais.conectado.connect(self._conectado)
        self.sinais.falhou.connect(self._falhou)
        self.sinais.encerrado.connect(self._encerrado)
        gerente.ao_encerrar = self.sinais.encerrado.emit
        self.prefs = QSettings("tunel-clientes", "app")
        self.clientes = {}
        self.ocupado = False
        self.perfil = None

        self.setWindowTitle("Tunel Clientes")
        self.resize(1280, 800)

        # --- painel de clientes
        lateral = QWidget()
        col = QVBoxLayout(lateral)
        self.busca = QLineEdit()
        self.busca.setPlaceholderText("Buscar por nome, id, endereço ou tag")
        self.busca.setClearButtonEnabled(True)
        self.busca.textChanged.connect(self._render)
        self.lista = QListWidget()
        self.lista.itemDoubleClicked.connect(lambda it: self.conectar(it.data(Qt.ItemDataRole.UserRole)))
        self.lista.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.lista.customContextMenuRequested.connect(self._menu_cliente)
        self.lista.currentItemChanged.connect(lambda *_: self._botoes())
        self.bt_conectar = QPushButton("Conectar")
        self.bt_conectar.clicked.connect(self._alternar)
        bt_novo, bt_config = QPushButton("Novo cliente"), QPushButton("Configurações")
        bt_novo.clicked.connect(self._novo_cliente)
        bt_config.clicked.connect(lambda: self.configuracoes())
        linha = QHBoxLayout()
        linha.addWidget(self.bt_conectar)
        linha.addWidget(bt_novo)
        col.addWidget(self.busca)
        col.addWidget(self.lista)
        col.addLayout(linha)
        col.addWidget(bt_config)

        # --- navegador
        direita = QWidget()
        col2 = QVBoxLayout(direita)
        col2.setContentsMargins(0, 0, 0, 0)
        barra = QToolBar()
        self.endereco = QLineEdit()
        self.endereco.setPlaceholderText("IP do aparelho, ex.: 192.168.0.10 ou https://192.168.0.10:8443")
        self.endereco.returnPressed.connect(self.navegar)
        for texto, atalho, acao in (
            ("◀", QKeySequence.StandardKey.Back, lambda: self._aba() and self._aba().back()),
            ("▶", QKeySequence.StandardKey.Forward, lambda: self._aba() and self._aba().forward()),
            ("⟳", QKeySequence.StandardKey.Refresh, lambda: self._aba() and self._aba().reload()),
        ):
            a = QAction(texto, self)
            a.setShortcut(atalho)
            a.triggered.connect(acao)
            barra.addAction(a)
        barra.addWidget(self.endereco)
        nova = QAction("+ Aba", self)
        nova.setShortcut(QKeySequence.StandardKey.AddTab)
        nova.triggered.connect(lambda: self.abrir_aba() and self.endereco.setFocus())
        barra.addAction(nova)
        self.abas = QTabWidget()
        self.abas.setTabsClosable(True)
        self.abas.setDocumentMode(True)
        self.abas.tabCloseRequested.connect(self._fechar_aba)
        self.abas.currentChanged.connect(lambda *_: self._sincronizar_endereco())
        col2.addWidget(barra)
        col2.addWidget(self.abas)

        divisor = QSplitter()
        divisor.addWidget(lateral)
        divisor.addWidget(direita)
        divisor.setSizes([300, 980])
        # faixa de estado da conexao no topo: verde conectado, preto desconectado, vermelho erro
        self.estado = QLabel()
        self.estado.setWordWrap(True)
        self.estado.setMargin(8)
        central = QWidget()
        topo = QVBoxLayout(central)
        topo.setContentsMargins(0, 0, 0, 0)
        topo.setSpacing(0)
        topo.addWidget(self.estado)
        topo.addWidget(divisor)
        self.setCentralWidget(central)
        self._estado("● Desconectado", "neutro")
        if self.prefs.value("geometria"):
            self.restoreGeometry(self.prefs.value("geometria"))

        self._sessao_limpa()
        self.carregar_lista()

    # ------------------------------------------------------------ lista de clientes
    def carregar_lista(self):
        try:
            self.clientes = config.carregar()[1]
        except Erro as e:
            self.clientes = {}
            self.statusBar().showMessage(e.mensagem)
        self._render()

    def _recentes(self):
        return [str(x) for x in (self.prefs.value("recentes") or [])]

    def _render(self):
        q = self.busca.text().strip().lower()
        ativa = self.gerente.ativa.id if self.gerente.ativa else None
        recentes = self._recentes()
        ordem = lambda c: (recentes.index(c["id"]) if c["id"] in recentes else 99, c["nome"].lower())
        atual = self.lista.currentItem().data(Qt.ItemDataRole.UserRole) if self.lista.currentItem() else None
        self.lista.clear()
        for c in sorted(self.clientes.values(), key=ordem):
            if q and q not in " ".join([c["nome"], c["id"], c["host"], *c["tags"]]).lower():
                continue
            it = QListWidgetItem(("● " if c["id"] == ativa else "") + f"{c['nome']}   ({c['host']})")
            it.setData(Qt.ItemDataRole.UserRole, c["id"])
            it.setToolTip(f"id: {c['id']}\nusuário: {c['user'] or '(padrão não definido)'}")
            if c["id"] == ativa:
                f = QFont(it.font())
                f.setBold(True)
                it.setFont(f)
                it.setForeground(QColor(CORES["ok"]))
            self.lista.addItem(it)
            if c["id"] in (atual, ativa):
                self.lista.setCurrentItem(it)
        self._botoes()

    def _selecionado(self):
        it = self.lista.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _botoes(self):
        ativa = self.gerente.ativa
        sel = self._selecionado()
        if ativa and (sel is None or sel == ativa.id):
            self.bt_conectar.setText("Desconectar")
            self.bt_conectar.setEnabled(not self.ocupado)
        else:
            self.bt_conectar.setText("Conectar")
            self.bt_conectar.setEnabled(not self.ocupado and sel is not None)

    def _alternar(self):
        ativa, sel = self.gerente.ativa, self._selecionado()
        if ativa and (sel is None or sel == ativa.id):
            self.desconectar()
        elif sel:
            self.conectar(sel)

    def _menu_cliente(self, pos):
        it = self.lista.itemAt(pos)
        if not it:
            return
        cid = it.data(Qt.ItemDataRole.UserRole)
        menu = QMenu(self)
        menu.addAction("Conectar", lambda: self.conectar(cid))
        menu.addAction("Editar…", lambda: self._editar_cliente(cid))
        menu.addAction("Esquecer chave do servidor", lambda: self._esquecer_chave(cid))
        menu.addSeparator()
        menu.addAction("Remover", lambda: self._remover_cliente(cid))
        menu.exec(self.lista.mapToGlobal(pos))

    def _novo_cliente(self):
        dlg = dialogos.Cliente(self)
        if dlg.exec():
            self.carregar_lista()

    def _editar_cliente(self, cid):
        try:
            dlg = dialogos.Cliente(self, cid)
        except Erro as e:
            return QMessageBox.warning(self, "Editar cliente", e.mensagem)
        if dlg.exec():
            self.carregar_lista()
            if self.gerente.ativa and self.gerente.ativa.id == cid:
                self.statusBar().showMessage("Alterações valem a partir da próxima conexão.", 8000)

    def _remover_cliente(self, cid):
        nome = self.clientes.get(cid, {}).get("nome", cid)
        if QMessageBox.question(self, "Remover cliente", f"Remover {nome} ({cid})?") != QMessageBox.StandardButton.Yes:
            return
        if self.gerente.ativa and self.gerente.ativa.id == cid:
            self.desconectar()
        try:
            if self.clientes.get(cid, {}).get("senha_propria"):
                config.apagar_senha(cid)  # antes de remover: a credencial depende do cliente existir
            config.remover_cliente(cid)
        except Erro as e:
            QMessageBox.warning(self, "Remover cliente", e.mensagem)
        self.carregar_lista()

    def _esquecer_chave(self, cid):
        c = self.clientes.get(cid)
        if not c:
            return
        aviso = (f"Esquecer a chave gravada do servidor {c['host']}:{c['port']}?\n\n"
                 "Faça isso só se o servidor do cliente foi trocado ou reinstalado. "
                 "Na próxima conexão a chave nova será aceita e gravada.")
        if QMessageBox.question(self, "Esquecer chave do servidor", aviso) == QMessageBox.StandardButton.Yes:
            hostkeys.esquecer(c["host"], c["port"])
            self.statusBar().showMessage(f"Chave do servidor de {c['nome']} esquecida.", 8000)

    def configuracoes(self, aviso=None):
        dlg = dialogos.Configuracoes(self, aviso)
        dlg.exec()
        self.carregar_lista()

    # ------------------------------------------------------------ conexao
    def conectar(self, cid):
        if self.ocupado or not cid:
            return
        nome = self.clientes.get(cid, {}).get("nome", cid)
        self.ocupado = True
        self._botoes()
        self.lista.setEnabled(False)
        self._estado(f"◌ Conectando a {nome}…", "neutro")

        def trabalhar():
            try:
                self.gerente.conectar(cid)
                self.sinais.conectado.emit(cid)
            except Erro as e:
                self.sinais.falhou.emit(e, cid)
            except Exception as e:
                log.exception("falha inesperada ao conectar")
                self.sinais.falhou.emit(Erro("erro_interno", f"Erro inesperado: {e}"), cid)

        threading.Thread(target=trabalhar, daemon=True).start()

    def _fim_tentativa(self):
        self.ocupado = False
        self.lista.setEnabled(True)
        self._render()

    def _conectado(self, cid):
        c = self.clientes.get(cid, {"nome": cid})
        recentes = [cid, *[x for x in self._recentes() if x != cid]][:5]
        self.prefs.setValue("recentes", recentes)
        self._sessao_limpa()
        self.setWindowTitle(f"Tunel Clientes — {c['nome']}")
        self._estado(f"● Conectado a {c['nome']} ({c.get('host', '')}). Digite o IP do aparelho na barra de endereço.", "ok")
        self._fim_tentativa()
        self.endereco.setFocus()

    def _falhou(self, e, cid):
        self._fim_tentativa()
        self.setWindowTitle("Tunel Clientes")
        c = self.clientes.get(cid, {"nome": cid, "senha_propria": False})
        self._estado(f"✖ Erro ao conectar a {c['nome']}: {e.mensagem}", "erro")
        if e.codigo == "usuario_nao_definido" or (e.codigo == "senha_nao_cadastrada" and not c.get("senha_propria")):
            self.configuracoes("Cadastre seu login SSH para conectar.")
            if config.tem_senha():
                self.conectar(cid)
        elif e.codigo == "senha_nao_cadastrada":
            if dialogos.pedir_senha_cliente(self, cid, c["nome"]):
                self.conectar(cid)
        elif e.codigo == "hostkey_mudou":
            QMessageBox.critical(
                self, "Chave do servidor mudou",
                f"{e.mensagem}\n\nSe o servidor foi trocado de verdade, use o botão direito no cliente, "
                "Esquecer chave do servidor, e conecte de novo. Se não foi, não conecte.")
        else:
            QMessageBox.warning(self, f"Não foi possível conectar a {c['nome']}", e.mensagem)

    def desconectar(self):
        self.gerente.desconectar()
        self._sessao_limpa()
        self.setWindowTitle("Tunel Clientes")
        self._estado("● Desconectado", "neutro")
        self._render()

    def _encerrado(self, cid, motivo):
        nome = self.clientes.get(cid, {}).get("nome", cid)
        self._sessao_limpa()
        self.setWindowTitle("Tunel Clientes")
        self._estado(f"✖ Túnel de {nome} {MOTIVOS.get(motivo, 'encerrado')}. Desconectado.", "erro")
        self._render()

    def _estado(self, texto, tipo):
        self.estado.setText(texto)
        self.estado.setStyleSheet(f"background: {CORES[tipo]}; color: white; font-weight: bold;")

    # ------------------------------------------------------------ abas
    def _sessao_limpa(self):
        """Fecha as abas e troca o perfil: nada de um cliente sobra para o outro."""
        while self.abas.count():
            w = self.abas.widget(0)
            self.abas.removeTab(0)
            w.deleteLater()
        antigo, self.perfil = self.perfil, novo_perfil(self)
        if antigo:
            QTimer.singleShot(3000, antigo.deleteLater)  # depois das paginas
        self.abrir_aba()

    def abrir_aba(self):
        aba = Aba(self.perfil, self.abrir_aba)
        i = self.abas.addTab(aba, "Nova aba")
        aba.titleChanged.connect(lambda t, a=aba: self._titulo(a, t))
        aba.urlChanged.connect(lambda *_: self._sincronizar_endereco())
        aba.loadFinished.connect(lambda ok, a=aba: self._carregou(a, ok))
        aba.alternativa = None  # https a tentar se o http falhar
        self.abas.setCurrentIndex(i)
        return aba

    def _carregou(self, aba, ok):
        alternativa, aba.alternativa = aba.alternativa, None
        if not ok and alternativa:
            self.statusBar().showMessage(f"Sem resposta em http; tentando {alternativa.toString()}", 8000)
            aba.load(alternativa)

    def _titulo(self, aba, titulo):
        i = self.abas.indexOf(aba)
        if i >= 0:
            self.abas.setTabText(i, (titulo or "Nova aba")[:30])

    def _fechar_aba(self, i):
        w = self.abas.widget(i)
        self.abas.removeTab(i)
        w.deleteLater()
        if not self.abas.count():
            self.abrir_aba()

    def _aba(self):
        return self.abas.currentWidget()

    def _sincronizar_endereco(self):
        aba = self._aba()
        url = aba.url().toString() if aba else ""
        self.endereco.setText("" if url in ("", "about:blank") else url)

    def navegar(self):
        texto = self.endereco.text().strip()
        url = url_do_texto(texto)
        host = url.host()
        try:
            ip = ipaddress.IPv4Address(host)
        except ValueError:
            ip = None
        if ip is None:
            self.statusBar().showMessage("Digite o IP do aparelho. Nomes não passam pelo túnel.", 8000)
        elif not self.gerente.ativa and not self._fora_do_tunel(ip):
            self.statusBar().showMessage("Conecte um cliente antes de abrir um aparelho.", 8000)
            return
        aba = self._aba() or self.abrir_aba()
        # sem http:// ou https:// digitado: tenta http e, se nao responder, https
        aba.alternativa = None
        if "://" not in texto:
            alternativa = url_do_texto(texto)
            alternativa.setScheme("https")
            aba.alternativa = alternativa
        aba.load(url)

    @staticmethod
    def _fora_do_tunel(ip):
        try:
            excluir = config.carregar()[0]["excluir"]
        except Erro:
            return False
        return any(ip in ipaddress.IPv4Network(r, strict=False) for r in excluir)

    def closeEvent(self, ev):
        self.prefs.setValue("geometria", self.saveGeometry())
        self.gerente.desconectar()
        super().closeEvent(ev)

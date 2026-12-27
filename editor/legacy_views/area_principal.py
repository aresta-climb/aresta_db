# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import contextlib
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QSize, Qt, Signal
from PySide6.QtGui import QAction, QCloseEvent, QFont, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressDialog,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTextEdit,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from editor.controllers.compilacao_controller import CompilacaoController
from editor.controllers.croqui_controller import CroquiController
from editor.core.flags_experimentais import FlagsExperimentais
from editor.core.instancia_unica import (
    ativar_janela_existente,
    encerrar_servidor_local,
    iniciar_trava_croqui,
)
from editor.core.registro_log import obter_logger
from editor.core.serializacao_util import carregar_yaml
from editor.legacy_views.widget_editor_imagens import WidgetEditorImagens
from editor.models.compilacao_log import CompilacaoLog
from editor.models.croqui_model import CroquiModel
from editor.views.dialogos_mensagem import (
    BotaoPadrao,
    confirmar_acao,
    exibir_aviso,
    exibir_erro,
    exibir_informacao,
)
from editor.views.estilo import Icones
from editor.views.gerenciador_tarefas_background import GerenciadorTarefasBackground
from editor.views.notificacao import NotificacaoToast
from editor.views.widget_saida_compilacao import WidgetSaidaCompilacao

from ..core.historico import GerenciadorHistorico
from ..core.monitor_inatividade import MonitorInatividade
from ..core.servidor_celular import ServidorCelular
from .dialogo_conexao_celular import DialogoConexaoCelular

logger = obter_logger("views.area_principal")


class DialogoPublicar(QDialog):
    """Diálogo para coletar informações para o Pull Request."""

    def __init__(self, titulo_padrao: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Publicar no GitHub")
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.edit_titulo: QLineEdit = QLineEdit(f"Croqui: {titulo_padrao}")
        self.edit_descricao: QTextEdit = QTextEdit()
        self.edit_descricao.setPlaceholderText("Descreva as alterações feitas...")

        form.addRow("Título da PR:", self.edit_titulo)
        form.addRow("Descrição:", self.edit_descricao)
        layout.addLayout(form)

        botoes = QHBoxLayout()
        self.btn_cancelar: QPushButton = QPushButton("Cancelar")
        self.btn_cancelar.clicked.connect(self.reject)
        self.btn_publicar: QPushButton = QPushButton("Publicar Agora")
        self.btn_publicar.setDefault(True)
        self.btn_publicar.clicked.connect(self.accept)

        botoes.addStretch()
        botoes.addWidget(self.btn_cancelar)
        botoes.addWidget(self.btn_publicar)
        layout.addLayout(botoes)

    def obter_dados(self) -> dict[str, str]:
        return {"titulo": self.edit_titulo.text(), "descricao": self.edit_descricao.toPlainText()}


class PaginaBase(QWidget):
    """Classe base para as páginas do editor."""

    def __init__(
        self, titulo: str, parent: QWidget | None = None, criar_placeholder: bool = False
    ) -> None:
        super().__init__(parent)
        self.setFont(QFont("Segoe UI", 9))
        self.titulo: str = titulo
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label: QLabel | None = None
        if criar_placeholder:
            layout.setContentsMargins(10, 10, 10, 10)
            self.label = QLabel(f"Página: {titulo}\n(A Implementar)", self)
            self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.label.setStyleSheet("font-size: 24px; color: #666; font-weight: bold;")
            layout.addWidget(self.label)
        self.setStyleSheet(".PaginaBase { background-color: #ffffff; border-radius: 10px; }")

    def obter_acoes_contextuais(self) -> list[QAction]:
        """Retorna uma lista de QActions específicas desta página."""
        return []


class PaginaPainel(PaginaBase):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        flags_experimentais: FlagsExperimentais | None = None,
    ) -> None:
        super().__init__("Painel", parent, criar_placeholder=False)
        from editor.views.widget_painel_qualidade import WidgetPainelQualidade

        self.painel: WidgetPainelQualidade = WidgetPainelQualidade(
            parent=self,
            flags_experimentais=flags_experimentais,
        )
        layout = self.layout()
        if layout:
            layout.addWidget(self.painel)

    def carregar_painel(
        self,
        model: CroquiModel,
        controller: CroquiController | None = None,
        resultado_inicial: Any | None = None,
    ) -> None:
        self.painel.set_model_e_controller(model, controller, resultado_inicial=resultado_inicial)


class PaginaDados(PaginaBase):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        flags_experimentais: FlagsExperimentais | None = None,
    ) -> None:
        super().__init__("Dados", parent, criar_placeholder=False)
        self._flags_experimentais: FlagsExperimentais = (
            flags_experimentais if flags_experimentais is not None else FlagsExperimentais()
        )
        self._editor_dados: Any | None = None
        self._dados_pendentes: tuple[CroquiModel, CroquiController] | None = None
        self._foco_pendente_conectado: bool = False

    def tem_editor_instanciado(self) -> bool:
        return self._editor_dados is not None

    def _obter_callback_traducao_ia(self) -> Callable[[str], None] | None:
        janela = self.window()
        callback_ia = getattr(janela, "abrir_e_enviar_prompt_agente_ia", None)
        if self._flags_experimentais.acp and callable(callback_ia):

            def _despachar_prompt_ia(prompt: str) -> None:
                callback_ia(prompt)

            return _despachar_prompt_ia
        return None

    def garantir_editor_criado(self) -> Any:
        """Instancia `WidgetEditorDados` sob demanda na primeira abertura da aba Dados."""
        if self._editor_dados is None and self._dados_pendentes is not None:
            from editor.views.widget_editor_dados import WidgetEditorDados

            model, controller = self._dados_pendentes
            if self._foco_pendente_conectado:
                with contextlib.suppress(RuntimeError, TypeError):
                    model.foco_requisitado.disconnect(self._ao_foco_pendente_requisitado)
                self._foco_pendente_conectado = False
            self._editor_dados = WidgetEditorDados(
                model,
                controller,
                parent=self,
                flags_experimentais=self._flags_experimentais,
                ao_solicitar_traducao_ia=self._obter_callback_traducao_ia(),
            )
            layout = self.layout()
            if layout:
                layout.addWidget(self._editor_dados)
        return self._editor_dados

    @property
    def editor_dados(self) -> Any:
        return self.garantir_editor_criado()

    def carregar_dados(self, model: CroquiModel, controller: CroquiController) -> None:
        if self._dados_pendentes is not None and self._foco_pendente_conectado:
            model_antigo, _ = self._dados_pendentes
            with contextlib.suppress(RuntimeError, TypeError):
                model_antigo.foco_requisitado.disconnect(self._ao_foco_pendente_requisitado)
            self._foco_pendente_conectado = False
        self._dados_pendentes = (model, controller)
        if self._editor_dados is None:
            model.foco_requisitado.connect(self._ao_foco_pendente_requisitado)
            self._foco_pendente_conectado = True
            return
        from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

        layout = self.layout()
        if layout:
            for w_md in self._editor_dados.findChildren(WidgetEditorMarkdown):
                w_md.temporizador.descartar()
            if hasattr(self._editor_dados, "encerrar_recursos"):
                self._editor_dados.encerrar_recursos()
            layout.removeWidget(self._editor_dados)
            self._editor_dados.deleteLater()

        self._editor_dados = WidgetEditorDados(
            model,
            controller,
            parent=self,
            flags_experimentais=self._flags_experimentais,
            ao_solicitar_traducao_ia=self._obter_callback_traducao_ia(),
        )
        if layout:
            layout.addWidget(self._editor_dados)

    def encerrar_recursos(self) -> None:
        """Desconecta pílulas inline e fecha eventuais popovers ativos do editor de dados."""
        if self._editor_dados is not None and hasattr(self._editor_dados, "encerrar_recursos"):
            self._editor_dados.encerrar_recursos()

    def _ao_foco_pendente_requisitado(self, uri: str) -> None:
        if self._editor_dados is None and uri.startswith("page:dados"):
            editor = self.garantir_editor_criado()
            if editor is not None:
                editor._on_foco_requisitado(uri)


class PaginaImagens(PaginaBase):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Imagens", parent, criar_placeholder=False)
        self._editor: WidgetEditorImagens | None = None
        self._dados_pendentes: tuple[str | Path | None, Any | None, Any | None] | None = None

    def tem_editor_instanciado(self) -> bool:
        return self._editor is not None

    def garantir_editor_criado(self) -> WidgetEditorImagens:
        """Instancia `WidgetEditorImagens` sob demanda na primeira abertura da aba Imagens."""
        if self._editor is None:
            self._editor = WidgetEditorImagens("", modo_integrado=True, parent=self)
            layout = self.layout()
            if layout:
                layout.addWidget(self._editor)
            if self._dados_pendentes is not None:
                caminho_db, model, controller = self._dados_pendentes
                self._aplicar_carregamento(caminho_db, model, controller)
        return self._editor

    @property
    def editor(self) -> WidgetEditorImagens:
        return self.garantir_editor_criado()

    @editor.setter
    def editor(self, valor: WidgetEditorImagens | None) -> None:
        self._editor = valor

    def _aplicar_carregamento(
        self, caminho_db: str | Path | None, model: Any | None = None, controller: Any | None = None
    ) -> None:
        assert self._editor is not None
        if model:
            self._editor.croqui_model = model
        if controller:
            self._editor.croqui_controller = controller
        if caminho_db:
            self._editor.folder_path = str(caminho_db)
            self._editor.imagens_path = str(Path(caminho_db) / "imagens")
        self._editor.load_images_list()

    def carregar_imagens(
        self, caminho_db: str | Path | None, model: Any | None = None, controller: Any | None = None
    ) -> None:
        if self._editor is None:
            antigo = self._dados_pendentes
            model_efetivo = model if model is not None else (antigo[1] if antigo else None)
            ctrl_efetivo = controller if controller is not None else (antigo[2] if antigo else None)
            self._dados_pendentes = (caminho_db, model_efetivo, ctrl_efetivo)
            return
        self._aplicar_carregamento(caminho_db, model, controller)


class PaginaMapas(PaginaBase):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Mapas", parent, criar_placeholder=False)
        self.editor: Any | None = None
        self._dados_carregamento_pendentes: dict[str, Any] | None = None

    def garantir_editor_criado(self) -> Any:
        """Instancia e conecta o WidgetEditorMapas sob demanda (lazy loading)."""
        if self.editor is None:
            from editor.views.widget_editor_mapas import WidgetEditorMapas

            layout = self.layout()
            self.editor = WidgetEditorMapas(parent=self)
            if layout:
                layout.addWidget(self.editor)
            if self._dados_carregamento_pendentes:
                dados = self._dados_carregamento_pendentes
                self._aplicar_carregamento(
                    dados["model"],
                    dados["undo_stack"],
                    dados.get("caminho_db"),
                    dados.get("controller"),
                )
        return self.editor

    def carregar_mapas(
        self,
        model: Any | None,
        undo_stack: Any | None,
        caminho_db: str | Path | None = None,
        controller: Any | None = None,
    ) -> None:
        if self.editor is None:
            self._dados_carregamento_pendentes = {
                "model": model,
                "undo_stack": undo_stack,
                "caminho_db": caminho_db,
                "controller": controller,
            }
            return
        self._aplicar_carregamento(model, undo_stack, caminho_db, controller)

    def _aplicar_carregamento(
        self,
        model: Any | None,
        undo_stack: Any | None,
        caminho_db: str | Path | None = None,
        controller: Any | None = None,
    ) -> None:
        if model and self.editor:
            from editor.controllers.mapas_controller import MapasController

            mapas_controller = MapasController(model, undo_stack)
            if caminho_db:
                mapas_controller.set_caminho_db(Path(caminho_db))
            self.editor.mapas_controller = mapas_controller
            self.editor.croqui_model = model
            self.editor.croqui_controller = controller or getattr(
                mapas_controller, "croqui_controller", None
            )
            if getattr(self.editor, "_model_imagem_conectado", None) is not model:
                conectado_img = getattr(self.editor, "_model_imagem_conectado", None)
                if conectado_img is not None and hasattr(conectado_img, "imagem_alterada"):
                    try:
                        conectado_img.imagem_alterada.disconnect(self.editor._on_imagem_alterada)
                    except Exception as exc:
                        logger.warning(
                            "Falha ao desconectar imagem_alterada no PaginaMapas: %s",
                            exc,
                        )
                if hasattr(model, "imagem_alterada"):
                    model.imagem_alterada.connect(self.editor._on_imagem_alterada)
                    self.editor._model_imagem_conectado = model
            if hasattr(self.editor, "painel_referencias") and self.editor.painel_referencias:
                self.editor.painel_referencias.mapas_controller = mapas_controller
            self.editor.configurar_lista_mapas()


class PaginaNavegacao(PaginaBase):
    """Página geográfica de navegação offline do pico instanciada sob demanda (lazy loading)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Navegação", parent, criar_placeholder=False)
        self.editor: Any | None = None
        self._dados_pendentes: tuple[Any, Any] | None = None

    def garantir_editor_criado(self) -> Any:
        """Instancia `WidgetEditorNavegacao` apenas no primeiro acesso à aba Navegação."""
        if self.editor is None:
            from PySide6.QtGui import QUndoStack

            from aresta_api.proto.generated import croqui_pb2
            from editor.views.widget_editor_navegacao import WidgetEditorNavegacao

            if self._dados_pendentes is not None:
                model, undo_stack = self._dados_pendentes
            else:
                model = CroquiModel(croqui_pb2.Croqui())
                undo_stack = QUndoStack(self)
            self.editor = WidgetEditorNavegacao(model=model, undo_stack=undo_stack, parent=self)
            layout = self.layout()
            if layout:
                layout.addWidget(self.editor)
        return self.editor

    def carregar_navegacao(self, model: Any | None, undo_stack: Any | None) -> None:
        if model is None or undo_stack is None:
            return
        self._dados_pendentes = (model, undo_stack)
        if self.editor is not None:
            self.editor.encerrar_recursos()
            layout = self.layout()
            if layout:
                layout.removeWidget(self.editor)
            self.editor.deleteLater()
            self.editor = None
            self.garantir_editor_criado()

    def encerrar_recursos(self) -> None:
        if self.editor is not None and hasattr(self.editor, "encerrar_recursos"):
            self.editor.encerrar_recursos()


class PaginaBetas(PaginaBase):
    def __init__(self, parent: QWidget | None = None, *, habilitar_acp: bool = False) -> None:
        super().__init__("Betas", parent, criar_placeholder=False)
        self._habilitar_acp: bool = bool(habilitar_acp)
        self.painel: Any | None = None
        self._dados_pendentes: tuple[Any, Any] | None = None

    def garantir_painel_criado(self) -> Any:
        """Instancia e conecta o PainelCuradoria sob demanda (lazy loading)."""
        if self.painel is None:
            layout = self.layout()
            from coleta_de_betas.curadoria.painel_curadoria import PainelCuradoria

            janela = self.window()
            callback_mcp = getattr(janela, "_exibir_conexao_mcp", None)
            callback_ia = getattr(janela, "abrir_e_enviar_prompt_agente_ia", None)
            self.painel = PainelCuradoria(
                ao_solicitar_conexao_mcp=callback_mcp if callable(callback_mcp) else None,
                ao_solicitar_avaliacao_ia=(
                    callback_ia if self._habilitar_acp and callable(callback_ia) else None
                ),
                habilitar_acp=self._habilitar_acp,
                parent=self,
            )
            if layout:
                layout.addWidget(self.painel)
            if self._dados_pendentes is not None:
                self.painel.carregar_dados(self._dados_pendentes[0], self._dados_pendentes[1])
        return self.painel

    def carregar_betas(
        self,
        caminho_db: str | Path | None = None,
        model: Any | None = None,
        controller: Any | None = None,
    ) -> None:
        _ = caminho_db
        if model is not None and controller is not None:
            self._dados_pendentes = (model, controller)
            if self.painel is not None:
                self.painel.carregar_dados(model, controller)

    def encerrar_recursos(self) -> None:
        """Encerra workers e hidratações assíncronas do PainelCuradoria caso instanciado."""
        if self.painel is not None and hasattr(self.painel, "encerrar_recursos"):
            self.painel.encerrar_recursos(esperar_workers=True)


class PaginaHistorico(PaginaBase):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Histórico", parent, criar_placeholder=True)


class PaginaTraducoes(PaginaBase):
    """Página dedicada para traduções offline-first do croqui com instanciação lazy."""

    def __init__(self, parent: QWidget | None = None, *, habilitar_acp: bool = False) -> None:
        super().__init__("Traduções", parent, criar_placeholder=False)
        self._habilitar_acp: bool = bool(habilitar_acp)
        self.editor: Any | None = None
        self._dados_pendentes: tuple[Any, Any] | None = None

    def tem_editor_instanciado(self) -> bool:
        """Retorna True se o WidgetEditorTraducoes já foi construído sob demanda."""
        return self.editor is not None

    def garantir_editor_criado(self) -> Any:
        """Instancia e conecta o WidgetEditorTraducoes sob demanda (lazy loading)."""
        if self.editor is None:
            layout = self.layout()
            from editor.views.widget_editor_traducoes import WidgetEditorTraducoes

            janela = self.window()
            callback_mcp = getattr(janela, "_exibir_conexao_mcp", None)
            callback_ia = getattr(janela, "abrir_e_enviar_prompt_agente_ia", None)
            self.editor = WidgetEditorTraducoes(
                parent=self,
                habilitar_acp=self._habilitar_acp,
                ao_solicitar_traducao_ia=(
                    callback_ia if self._habilitar_acp and callable(callback_ia) else None
                ),
                ao_solicitar_conexao_mcp=callback_mcp if callable(callback_mcp) else None,
            )
            if layout:
                layout.addWidget(self.editor)
            if self._dados_pendentes is not None:
                self.editor.carregar_dados(self._dados_pendentes[0], self._dados_pendentes[1])
        return self.editor

    def carregar_traducoes(self, model: Any, historico: Any) -> None:
        """Armazena referências e atualiza o editor caso já instanciado."""
        self._dados_pendentes = (model, historico)
        if self.editor is not None:
            self.editor.carregar_dados(model, historico)

    def forcar_consolidacao_pendente(self) -> None:
        """Consolida imediatamente edições pendentes no temporizador do editor de traduções."""
        if self.editor is not None and hasattr(self.editor, "forcar_consolidacao_pendente"):
            self.editor.forcar_consolidacao_pendente()

    def encerrar_recursos(self) -> None:
        """Descarta timers pendentes e desconecta sinais do editor de traduções."""
        if self.editor is not None and hasattr(self.editor, "encerrar_recursos"):
            self.editor.encerrar_recursos()


class JanelaPrincipal(QMainWindow):
    # Sinal emitido quando o usuário deseja voltar para a tela de carregamento
    solicitar_abrir_novo = Signal()
    salvamento_finalizado = Signal()
    janela_fechada = Signal(object)

    def __init__(
        self,
        storage: Any | None = None,
        auth: Any | None = None,
        workspace: Any | None = None,
        parent: QWidget | None = None,
        iniciar_rede_mcp: bool = False,
        diretorio_sessao_mcp: Path | None = None,
        servidor_mcp: Any | None = None,
        callback_abrir_croqui_mcp: Callable[[Path], dict[str, Any] | None] | None = None,
        servico_submissao: Any | None = None,
        fabrica_servidor_celular: Callable[..., Any] | None = None,
        fabrica_dialogo_celular: Callable[..., Any] | None = None,
        servico_loja: Any | None = None,
        ativar_trava_croqui: bool | None = None,
        pacote_croqui: Any | None = None,
        adiar_recuperacao_sessao: bool = False,
        gerenciador_agente_ia: Any | None = None,
        carregar_catalogo_ia_automatico: bool | None = None,
        flags_experimentais: FlagsExperimentais | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFont(QFont("Segoe UI", 9))
        self.flags_experimentais: FlagsExperimentais = (
            flags_experimentais if flags_experimentais is not None else FlagsExperimentais()
        )
        self._pacote_croqui_inicial: Any | None = pacote_croqui
        self._adiar_recuperacao_sessao: bool = bool(adiar_recuperacao_sessao)
        self._recuperacao_sessao_pendente: tuple[Any, int] | None = None
        self._inicializando_janela: bool = True
        self.storage: Any | None = storage
        if auth is None:
            from editor.core.gerenciador_sessao import GerenciadorSessao

            auth = GerenciadorSessao()
        self.auth: Any | None = auth
        self.workspace: Any | None = workspace
        self.servico_submissao: Any | None = servico_submissao
        self.fabrica_servidor_celular: Callable[..., Any] | None = fabrica_servidor_celular
        self.fabrica_dialogo_celular: Callable[..., Any] | None = fabrica_dialogo_celular
        self.servico_loja: Any | None = servico_loja
        self.croqui_data: dict[str, Any] | None = None
        self.croqui_model: CroquiModel | None = None
        self.croqui_controller: CroquiController | None = None
        self._acoes_contextuais: list[QAction] = []
        self._worker_pr: Any | None = None

        self.servidor_celular: ServidorCelular | None = None
        self.monitor_inatividade: MonitorInatividade | None = None
        self.dialogo_celular: DialogoConexaoCelular | None = None
        self.servidor_mcp: Any | None = servidor_mcp
        self._servidor_mcp_compartilhado: bool = servidor_mcp is not None
        self._callback_abrir_croqui_mcp: Callable[[Path], dict[str, Any] | None] | None = (
            callback_abrir_croqui_mcp
        )
        self.despachante_mcp: Any | None = (
            getattr(servidor_mcp, "despachante", None) if servidor_mcp is not None else None
        )
        self._diretorio_sessao_mcp: Path | None = diretorio_sessao_mcp
        self._iniciar_rede_mcp: bool = iniciar_rede_mcp
        self._ativar_trava_croqui: bool = (
            iniciar_rede_mcp if ativar_trava_croqui is None else bool(ativar_trava_croqui)
        )
        self.servidor_trava_croqui: Any | None = None
        self._id_trava_croqui: str = ""
        self.historico: GerenciadorHistorico = GerenciadorHistorico(self)
        self.historico.obter_pilha().cleanChanged.connect(self._on_clean_changed)

        self._salvando: bool = False
        self._traducoes_em_salvamento: tuple[dict[str, Any], set[str]] | None = None
        self._operacoes_disco_pausadas: int = 0
        self._monitor_inatividade_estava_ativo: bool = False
        self._publish_controller: Any | None = None
        self._tarefa_sincronizacao: Any | None = None
        self._tarefa_resolucao_conflito: Any | None = None
        self._tarefa_recarregamento: Any | None = None
        self._tarefas_finalizando: set[Any] = set()
        self._ctx_sync_atual: tuple[Any, ...] | None = None
        self._callback_recarregamento_atual: Callable[[], None] | None = None
        self._recarga_pendente: tuple[bool, Callable[[], None] | None] | None = None
        self._acoes_pos_salvamento: list[Callable[[], None]] = []
        self._fechar_apos_salvar: bool = False
        self._forcar_fechamento: bool = False
        self._fechando_janela: bool = False
        self._sincronizando_painel_ia: bool = False
        self._chave_sessao_ia: str = f"janela-{uuid.uuid4().hex[:8]}"
        self._gerenciador_agente_ia_injetado: Any | None = gerenciador_agente_ia
        self._carregar_catalogo_ia_automatico: bool | None = carregar_catalogo_ia_automatico
        self._gerenciador_agente_ia_proprio: bool = False
        self.gerenciador_agente_ia: Any | None = None
        self.painel_agente_ia: Any | None = None
        self._callback_sucesso_salvar: Callable[[], None] | None = None
        self.label_status_salvamento: QLabel | None = None
        self.dlg_espera: QProgressDialog | None = None
        self.gerenciador_tarefas_bg: GerenciadorTarefasBackground = GerenciadorTarefasBackground(
            janela_dona=self,
            esta_salvando=lambda: self._salvando,
            ao_notificar=self.exibir_notificacao,
            parent=self,
        )
        self.salvamento_finalizado.connect(self.gerenciador_tarefas_bg.drenar_mutacoes_pendentes)
        self.salvamento_finalizado.connect(self._drenar_acoes_pos_salvamento)

        self.atualizar_titulo()
        self.resize(1200, 800)

        # Componentes do Painel de Saída de Compilação
        self.compilacao_log: CompilacaoLog = CompilacaoLog()
        self.widget_saida_compilacao: WidgetSaidaCompilacao = WidgetSaidaCompilacao(self)
        self.compilacao_controller: CompilacaoController = CompilacaoController(
            self.compilacao_log, self.widget_saida_compilacao
        )
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.widget_saida_compilacao)
        self.widget_saida_compilacao.hide()

        # Estilo Global
        self.setStyleSheet("""
            QMainWindow {
                background-color: #f5f6f7;
            }
            QToolBar {
                background-color: #ffffff;
                border: none;
                padding: 5px;
            }
            #toolbar_superior {
                border-bottom: 1px solid #ddd;
            }
            #toolbar_lateral {
                border-right: 1px solid #ddd;
                spacing: 10px;
            }
            QToolButton {
                border-radius: 5px;
                padding: 5px;
            }
            QToolButton:hover {
                background-color: #f0f0f0;
            }
            QToolButton:checked {
                background-color: #e0e0e0;
            }
            
            /* Barras de Rolagem Modernas */
            QScrollBar:vertical {
                border: none;
                background: transparent;
                width: 10px;
                margin: 0px;
            }
            QScrollBar::handle:vertical {
                background: #c1c1c1;
                min-height: 20px;
                border-radius: 5px;
            }
            QScrollBar::handle:vertical:hover {
                background: #a8a8a8;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                background: none;
            }

            QScrollBar:horizontal {
                border: none;
                background: transparent;
                height: 10px;
                margin: 0px;
            }
            QScrollBar::handle:horizontal {
                background: #c1c1c1;
                min-width: 20px;
                border-radius: 5px;
            }
            QScrollBar::handle:horizontal:hover {
                background: #a8a8a8;
            }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
                width: 0px;
            }
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
                background: none;
            }
        """)

        self._setup_ui()

        if self.workspace:
            self.carregar_croqui(pacote_precarregado=self._pacote_croqui_inicial)
            self._pacote_croqui_inicial = None

        self._inicializando_janela = False
        self.iniciar_servidor_mcp(
            diretorio_sessao=self._diretorio_sessao_mcp,
            iniciar_rede=self._iniciar_rede_mcp,
            aguardar_pronto=False,
        )
        if self.flags_experimentais.acp:
            self._inicializar_painel_agente_ia()

    def _setup_ui(self) -> None:
        # 1. Configura as Toolbars (Superior e Lateral)
        self._setup_toolbars()

        # 2. Configura as Ações (Globais e de Navegação)
        self._setup_acoes_globais()
        self._setup_navegacao_lateral()

        # 3. Área Central (Stacked Widget)
        self.container_central = QWidget(self)
        self.layout_central = QVBoxLayout(self.container_central)
        self.layout_central.setContentsMargins(10, 10, 10, 10)

        self.stack = QStackedWidget(self)
        self.layout_central.addWidget(self.stack)

        self.setCentralWidget(self.container_central)

        self._setup_paginas()
        self.historico.sinal_foco_requisitado.connect(self._on_foco_requisitado)

    def _setup_toolbars(self) -> None:
        self.toolbar_superior = QToolBar("Barra Superior")
        self.toolbar_superior.setObjectName("toolbar_superior")
        self.toolbar_superior.setMovable(False)
        self.toolbar_superior.setIconSize(QSize(24, 24))

        # Logo do aplicativo (montanha verde musgo / azul no beta)
        self.espacador_superior = QLabel()
        self.espacador_superior.setFixedWidth(93)
        self.espacador_superior.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap

        from editor.core.configuracao_canal import obter_configuracao_canal

        config_canal = obter_configuracao_canal()
        caminho_logo_app = config_canal.obter_caminho_recurso("logo_app.png")
        pixmap = QPixmap(str(caminho_logo_app))

        if not pixmap.isNull():
            pixmap = pixmap.scaled(
                24,
                24,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

            # Aplica bordas arredondadas ao pixmap
            rounded = QPixmap(pixmap.size())
            rounded.fill(QColor("transparent"))

            painter = QPainter(rounded)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            path = QPainterPath()
            path.addRoundedRect(0, 0, pixmap.width(), pixmap.height(), 4, 4)
            painter.setClipPath(path)
            painter.drawPixmap(0, 0, pixmap)
            painter.end()

            pixmap = rounded

        self.espacador_superior.setPixmap(pixmap)

        # Define o ícone da janela
        caminho_icone_janela = config_canal.obter_caminho_icone_aplicacao()
        self._caminho_icone_janela = caminho_icone_janela
        self.setWindowIcon(QIcon(str(caminho_icone_janela)))

        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar_superior)

        self.toolbar_lateral = QToolBar("Barra Lateral")
        self.toolbar_lateral.setObjectName("toolbar_lateral")
        self.toolbar_lateral.setMovable(False)
        self.toolbar_lateral.setIconSize(QSize(28, 28))
        self.toolbar_lateral.setMinimumWidth(112)
        self.toolbar_lateral.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.toolbar_lateral.setStyleSheet(Icones.QSS_BARRA_LATERAL)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.toolbar_lateral)

    def atualizar_titulo(self) -> None:
        """Atualiza o título da janela baseado no workspace, nome do croqui e estado de modificação."""
        from editor.core.configuracao_canal import obter_configuracao_canal

        config_canal = obter_configuracao_canal()
        versao = QCoreApplication.applicationVersion()
        titulo_base = config_canal.titulo_janela(versao)

        if self.workspace:
            tag = self.workspace.obter_tag_titulo()
            if tag:
                titulo_base += f" - {tag}"

        if self.croqui_data:
            nome_croqui = self.croqui_data.get("nome", "Sem Nome")
            titulo_base += f" - {nome_croqui}"

        if not self.historico.obter_pilha().isClean():
            titulo_base += " *"

        self.setWindowTitle(titulo_base)

    def _on_clean_changed(self, is_clean: bool) -> None:
        """Atualiza o título da janela baseado no estado limpo da pilha de histórico."""
        self.atualizar_titulo()

    def _setup_acoes_globais(self) -> None:
        self.acao_abrir = QAction(Icones.obter("novo"), "Abrir Novo", self)
        self.acao_abrir.setToolTip("Abrir Novo")
        self.acao_abrir.triggered.connect(self._on_abrir_novo_clicado)

        self.acao_salvar = QAction(Icones.obter("salvar"), "Salvar", self)
        self.acao_salvar.setToolTip("Salvar")
        self.acao_salvar.setShortcuts(QKeySequence.StandardKey.Save)
        self.acao_salvar.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.acao_salvar.triggered.connect(self.salvar_croqui)

        self.acao_desfazer = QAction(Icones.obter("desfazer"), "Desfazer", self)
        self.acao_desfazer.setToolTip("Desfazer")
        self.acao_desfazer.setShortcuts(QKeySequence.StandardKey.Undo)
        self.acao_desfazer.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.acao_desfazer.setEnabled(False)
        self.acao_desfazer.triggered.connect(self.desfazer)

        self.acao_refazer = QAction(Icones.obter("refazer"), "Refazer", self)
        self.acao_refazer.setToolTip("Refazer")
        self.acao_refazer.setShortcuts(QKeySequence.StandardKey.Redo)
        self.acao_refazer.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.acao_refazer.setEnabled(False)
        self.acao_refazer.triggered.connect(self.refazer)

        # Sincroniza a pilha global do QUndoStack com a disponibilidade das ações
        self.historico.obter_pilha().canUndoChanged.connect(self.acao_desfazer.setEnabled)
        self.historico.obter_pilha().canRedoChanged.connect(self.acao_refazer.setEnabled)

        self.acao_celular = QAction(Icones.obter_celular(conectado=False), "Celular", self)
        self.acao_celular.setToolTip("Conectar com celular...")
        self.acao_celular.triggered.connect(self._exibir_conexao_celular)

        if self.flags_experimentais.acp:
            self.acao_agente_ia = QAction(Icones.obter("ia"), "Agente IA", self)
            self.acao_agente_ia.setToolTip("Mostrar ou ocultar o painel do Agente de IA")
            self.acao_agente_ia.setCheckable(True)
            self.acao_agente_ia.toggled.connect(self._ao_alternar_painel_agente_ia)
        else:
            self.acao_agente_ia = QAction(
                Icones.obter("ia"), "Conectar Agente de IA (MCP)...", self
            )
            self.acao_agente_ia.setToolTip("Conectar Agente de IA (MCP)...")
            self.acao_agente_ia.setCheckable(False)
            self.acao_agente_ia.triggered.connect(self._exibir_conexao_mcp)

        self.acao_publicar = QAction(Icones.obter("publicar"), "Propor Mudança", self)
        self.acao_publicar.setToolTip("Enviar proposta de mudança no croqui")
        self.acao_publicar.triggered.connect(self.publicar_croqui)

        self.acao_sincronizar = QAction(Icones.obter("sincronizar"), "Sincronizar", self)
        self.acao_sincronizar.setToolTip("Sincronizar com a branch remota")
        self.acao_sincronizar.triggered.connect(lambda: self.sincronizar_croqui(silencioso=False))

        self.atualizar_estado_sincronizacao()

        if self.workspace and not self.workspace.can_publish_pr():
            self.acao_publicar.setEnabled(False)
            self.acao_publicar.setToolTip(
                "Envio de proposta de mudança não suportado no Local Mode."
            )
            self.acao_abrir.setEnabled(False)
            self.acao_abrir.setToolTip("Abrir outro croqui não suportado no Local Mode.")

        # Adiciona o espaçador primeiro para alinhar com a área de conteúdo
        self.toolbar_superior.addWidget(self.espacador_superior)
        self.toolbar_superior.addSeparator()

        self.toolbar_superior.addAction(self.acao_abrir)
        self.toolbar_superior.addAction(self.acao_salvar)
        self.addAction(self.acao_salvar)
        self.toolbar_superior.addSeparator()
        self.toolbar_superior.addAction(self.acao_desfazer)
        self.addAction(self.acao_desfazer)
        self.toolbar_superior.addAction(self.acao_refazer)
        self.addAction(self.acao_refazer)
        self.toolbar_superior.addAction(self.acao_celular)
        self.toolbar_superior.addAction(self.acao_agente_ia)
        self.toolbar_superior.addSeparator()
        self.toolbar_superior.addAction(self.acao_publicar)
        self.toolbar_superior.addAction(self.acao_sincronizar)

        self.espacador_direita_toolbar = QWidget(self)
        self.espacador_direita_toolbar.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        self._acao_espacador_direita_toolbar = self.toolbar_superior.addWidget(
            self.espacador_direita_toolbar
        )
        self._acao_pilulas_background = self.toolbar_superior.addWidget(
            self.gerenciador_tarefas_bg.container_pilulas
        )
        self._acao_pilulas_background.setVisible(False)
        self.gerenciador_tarefas_bg.visibilidade_pilulas_alterada.connect(
            self._acao_pilulas_background.setVisible
        )

    def _setup_navegacao_lateral(self) -> None:
        self.acao_nav_painel = QAction(Icones.obter("painel"), "Painel", self)
        self.acao_nav_painel.setToolTip("Painel")
        self.acao_nav_painel.setCheckable(True)
        self.acao_nav_painel.setChecked(True)
        self.acao_nav_painel.triggered.connect(lambda: self._trocar_pagina(0))

        self.acao_nav_dados = QAction(Icones.obter("dados"), "Dados", self)
        self.acao_nav_dados.setToolTip("Dados")
        self.acao_nav_dados.setCheckable(True)
        self.acao_nav_dados.triggered.connect(lambda: self._trocar_pagina(1))

        self.acao_nav_imagens = QAction(Icones.obter("imagens"), "Imagens", self)
        self.acao_nav_imagens.setToolTip("Imagens")
        self.acao_nav_imagens.setCheckable(True)
        self.acao_nav_imagens.triggered.connect(lambda: self._trocar_pagina(2))

        self.acao_nav_mapas = QAction(Icones.obter("mapas"), "Mapas", self)
        self.acao_nav_mapas.setToolTip("Mapas")
        self.acao_nav_mapas.setCheckable(True)
        self.acao_nav_mapas.triggered.connect(lambda: self._trocar_pagina(3))

        self.acao_nav_navegacao = QAction(Icones.obter("navegacao"), "Navegação", self)
        self.acao_nav_navegacao.setToolTip("Navegação")
        self.acao_nav_navegacao.setCheckable(True)
        self.acao_nav_navegacao.setVisible(self.flags_experimentais.navegacao)
        self.acao_nav_navegacao.triggered.connect(lambda: self._trocar_pagina(4))

        self.acao_nav_betas = QAction(Icones.obter("betas"), "Betas", self)
        self.acao_nav_betas.setToolTip("Betas")
        self.acao_nav_betas.setCheckable(True)
        self.acao_nav_betas.triggered.connect(lambda: self._trocar_pagina(5))

        self.acao_nav_historico = QAction(Icones.obter("historico"), "Histórico", self)
        self.acao_nav_historico.setToolTip("Histórico")
        self.acao_nav_historico.setCheckable(True)
        self.acao_nav_historico.setVisible(False)  # TODO: Habilitar quando for implementado
        self.acao_nav_historico.triggered.connect(lambda: self._trocar_pagina(6))

        self.acao_nav_traducoes = QAction(Icones.obter("traducoes"), "Traduções", self)
        self.acao_nav_traducoes.setToolTip("Traduções")
        self.acao_nav_traducoes.setCheckable(True)
        self.acao_nav_traducoes.triggered.connect(lambda: self._trocar_pagina(7))

        self.grupo_nav: list[QAction] = [
            self.acao_nav_painel,
            self.acao_nav_dados,
            self.acao_nav_imagens,
            self.acao_nav_mapas,
            self.acao_nav_navegacao,
            self.acao_nav_betas,
            self.acao_nav_historico,
            self.acao_nav_traducoes,
        ]

        # Adiciona ações na toolbar lateral (setSpacing(4) cuidará do gap)
        self.toolbar_lateral.addActions(self.grupo_nav)

        # Força o tamanho do botão para garantir simetria
        for acao in self.grupo_nav:
            botao = self.toolbar_lateral.widgetForAction(acao)
            if botao:
                botao.setFixedSize(100, 62)

        # Garante o estilo de texto sob o ícone após adicionar as ações
        self.toolbar_lateral.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)

    def _setup_paginas(self) -> None:
        self.pagina_painel: PaginaPainel = PaginaPainel(
            self, flags_experimentais=self.flags_experimentais
        )
        self.pagina_dados: PaginaDados = PaginaDados(
            self, flags_experimentais=self.flags_experimentais
        )
        self.pagina_imagens: PaginaImagens = PaginaImagens(self)
        self.pagina_mapas: PaginaMapas = PaginaMapas(self)
        self.pagina_navegacao: PaginaNavegacao = PaginaNavegacao(self)
        self.pagina_betas: PaginaBetas = PaginaBetas(
            self, habilitar_acp=self.flags_experimentais.acp
        )
        self.pagina_historico: PaginaHistorico = PaginaHistorico(self)
        self.pagina_traducoes: PaginaTraducoes = PaginaTraducoes(
            self, habilitar_acp=self.flags_experimentais.acp
        )

        self.stack.addWidget(self.pagina_painel)
        self.stack.addWidget(self.pagina_dados)
        self.stack.addWidget(self.pagina_imagens)
        self.stack.addWidget(self.pagina_mapas)
        self.stack.addWidget(self.pagina_navegacao)
        self.stack.addWidget(self.pagina_betas)
        self.stack.addWidget(self.pagina_historico)
        self.stack.addWidget(self.pagina_traducoes)

        self.stack.setCurrentWidget(self.pagina_painel)

    def _trocar_pagina(self, indice: int) -> None:
        if hasattr(self, "pagina_traducoes") and self.pagina_traducoes is not None:
            self.pagina_traducoes.forcar_consolidacao_pendente()

        for i, acao in enumerate(self.grupo_nav):
            acao.setChecked(i == indice)

        if indice == 1:
            self.pagina_dados.garantir_editor_criado()
        elif indice == 2:
            ja_instanciado = self.pagina_imagens.tem_editor_instanciado()
            editor_imagens = self.pagina_imagens.garantir_editor_criado()
            if ja_instanciado:
                editor_imagens.sincronizar_com_disco()
        elif indice == 3:
            self.pagina_mapas.garantir_editor_criado()
        elif indice == 4:
            self.pagina_navegacao.garantir_editor_criado()
        elif indice == 5:
            self.pagina_betas.garantir_painel_criado()
        elif indice == 7:
            self.pagina_traducoes.garantir_editor_criado()

        self.stack.setCurrentIndex(indice)
        self._atualizar_acoes_contextuais()

        if getattr(self, "croqui_controller", None) and self.croqui_controller:
            mapa_paginas = {
                0: "page:painel",
                1: "page:dados",
                2: "page:imagens",
                3: "page:mapas",
                4: "page:navegacao",
                5: "page:betas",
                6: "page:historico",
                7: "page:traducoes",
            }
            self.croqui_controller.set_contexto(mapa_paginas.get(indice, "page:dados"))

    def _atualizar_acoes_contextuais(self) -> None:
        """Limpa as ações contextuais anteriores e adiciona as da nova página."""
        # Limpa anteriores
        for acao in self._acoes_contextuais:
            self.toolbar_superior.removeAction(acao)
        self._acoes_contextuais = []

        # Adiciona novas
        pagina_ativa = self.stack.currentWidget()
        if pagina_ativa and hasattr(pagina_ativa, "obter_acoes_contextuais"):
            acoes = pagina_ativa.obter_acoes_contextuais()
            self._acoes_contextuais = acoes
            for acao in acoes:
                self.toolbar_superior.insertAction(self._acao_espacador_direita_toolbar, acao)

    def _on_foco_requisitado(self, uri: str) -> None:
        if not uri:
            return
        from editor.core.contexto import ContextoUIPath

        ctx = ContextoUIPath(uri)

        if ctx.pagina == "painel":
            if self.stack.currentIndex() != 0:
                self._trocar_pagina(0)
        elif ctx.pagina == "dados":
            if self.stack.currentIndex() != 1:
                self._trocar_pagina(1)
            editor_dados = self.pagina_dados.garantir_editor_criado()
            if editor_dados is not None:
                editor_dados._on_foco_requisitado(uri)
        elif ctx.pagina == "imagens":
            if self.stack.currentIndex() != 2:
                self._trocar_pagina(2)
            if hasattr(self.pagina_imagens, "editor") and hasattr(
                self.pagina_imagens.editor, "select_image_by_name"
            ):
                nome_imagem = (
                    ctx.arquivo_mapa or ctx.caminho_local_arvore or uri.split("page:imagens/")[-1]
                )
                if nome_imagem.startswith("file:"):
                    nome_imagem = nome_imagem[5:]
                self.pagina_imagens.editor.select_image_by_name(nome_imagem)
        elif ctx.pagina == "mapas":
            if self.stack.currentIndex() != 3:
                self._trocar_pagina(3)
            else:
                self.pagina_mapas.garantir_editor_criado()
            editor = getattr(self.pagina_mapas, "editor", None)
            if ctx.arquivo_mapa and editor is not None and self.croqui_model:
                croqui_ro = (
                    self.croqui_model.obter_croqui_readonly()
                    if hasattr(self.croqui_model, "obter_croqui_readonly")
                    else getattr(self.croqui_model, "croqui", None)
                )
                if croqui_ro:
                    encontrou = False
                    if hasattr(croqui_ro, "HasField") and croqui_ro.HasField("mapas_gerais"):
                        for m_idx, mapa in enumerate(croqui_ro.mapas_gerais.conteudo.mapas):
                            from pathlib import Path

                            if (
                                mapa.caminho_imagem_mapa
                                and Path(mapa.caminho_imagem_mapa).name == ctx.arquivo_mapa
                            ):
                                if hasattr(editor, "selecionar_mapa_por_indices"):
                                    editor.selecionar_mapa_por_indices(-1, m_idx)
                                else:
                                    editor.set_mapa_atual(mapa, -1, m_idx)
                                encontrou = True
                                break
                    if not encontrou:
                        for sg_idx, sg in enumerate(croqui_ro.setores_ou_grupos):
                            if encontrou:
                                break
                            if getattr(sg, "setor", None) and (
                                sg.HasField("setor") if hasattr(sg, "HasField") else True
                            ):
                                for m_idx, mapa in enumerate(sg.setor.conteudo.mapas):
                                    from pathlib import Path

                                    if (
                                        mapa.caminho_imagem_mapa
                                        and Path(mapa.caminho_imagem_mapa).name == ctx.arquivo_mapa
                                    ):
                                        if hasattr(editor, "selecionar_mapa_por_indices"):
                                            editor.selecionar_mapa_por_indices(sg_idx, m_idx)
                                        else:
                                            editor.set_mapa_atual(mapa, sg_idx, m_idx)
                                        encontrou = True
                                        break
                                if encontrou:
                                    break
                                for e_idx, escalada in enumerate(sg.setor.conteudo.escaladas):
                                    for m_idx, mapa in enumerate(escalada.mapas):
                                        from pathlib import Path

                                        if (
                                            mapa.caminho_imagem_mapa
                                            and Path(mapa.caminho_imagem_mapa).name
                                            == ctx.arquivo_mapa
                                        ):
                                            if hasattr(editor, "selecionar_mapa_por_indices"):
                                                editor.selecionar_mapa_por_indices(
                                                    sg_idx,
                                                    m_idx,
                                                    e_idx=e_idx,
                                                    tipo="escalada_setor",
                                                )
                                            else:
                                                editor.set_mapa_atual(
                                                    mapa,
                                                    sg_idx,
                                                    m_idx,
                                                    e_idx=e_idx,
                                                    tipo="escalada_setor",
                                                )
                                            encontrou = True
                                            break
                                    if encontrou:
                                        break
                            elif getattr(sg, "grupo", None) and (
                                sg.HasField("grupo") if hasattr(sg, "HasField") else True
                            ):
                                for m_idx, mapa in enumerate(sg.grupo.conteudo.mapas):
                                    from pathlib import Path

                                    if (
                                        mapa.caminho_imagem_mapa
                                        and Path(mapa.caminho_imagem_mapa).name == ctx.arquivo_mapa
                                    ):
                                        if hasattr(editor, "selecionar_mapa_por_indices"):
                                            editor.selecionar_mapa_por_indices(sg_idx, m_idx)
                                        else:
                                            editor.set_mapa_atual(mapa, sg_idx, m_idx)
                                        encontrou = True
                                        break
                                if encontrou:
                                    break
                                for s_idx, subsetor in enumerate(sg.grupo.conteudo.setores):
                                    for m_idx, mapa in enumerate(subsetor.conteudo.mapas):
                                        from pathlib import Path

                                        if (
                                            mapa.caminho_imagem_mapa
                                            and Path(mapa.caminho_imagem_mapa).name
                                            == ctx.arquivo_mapa
                                        ):
                                            if hasattr(editor, "selecionar_mapa_por_indices"):
                                                editor.selecionar_mapa_por_indices(
                                                    sg_idx, m_idx, s_idx=s_idx
                                                )
                                            else:
                                                editor.set_mapa_atual(
                                                    mapa, sg_idx, m_idx, s_idx=s_idx
                                                )
                                            encontrou = True
                                            break
                                    if encontrou:
                                        break
                                    for e_idx, escalada in enumerate(subsetor.conteudo.escaladas):
                                        for m_idx, mapa in enumerate(escalada.mapas):
                                            from pathlib import Path

                                            if (
                                                mapa.caminho_imagem_mapa
                                                and Path(mapa.caminho_imagem_mapa).name
                                                == ctx.arquivo_mapa
                                            ):
                                                if hasattr(editor, "selecionar_mapa_por_indices"):
                                                    editor.selecionar_mapa_por_indices(
                                                        sg_idx,
                                                        m_idx,
                                                        s_idx=s_idx,
                                                        e_idx=e_idx,
                                                        tipo="escalada_subsetor",
                                                    )
                                                else:
                                                    editor.set_mapa_atual(
                                                        mapa,
                                                        sg_idx,
                                                        m_idx,
                                                        s_idx=s_idx,
                                                        e_idx=e_idx,
                                                        tipo="escalada_subsetor",
                                                    )
                                                encontrou = True
                                                break
                                        if encontrou:
                                            break
            elif ctx.caminho_local_arvore:
                self.pagina_mapas.garantir_editor_criado()
                editor = getattr(self.pagina_mapas, "editor", None)
                if editor is not None:
                    # Busca via node path
                    import re

                    sg_idx, s_idx, e_idx, m_idx = -1, -1, -1, -1
                    tipo = None

                    # 1. Escalada em Sub-setor de Grupo
                    match_esc_sub = re.search(
                        r"expando:setores_ou_grupos/item:(\d+).*?expando:setores/item:(\d+).*?expando:escaladas/item:(\d+).*?expando:mapas/item:(\d+)",
                        ctx.caminho_local_arvore,
                    )
                    if match_esc_sub:
                        sg_idx, s_idx, e_idx, m_idx = (
                            int(match_esc_sub.group(1)),
                            int(match_esc_sub.group(2)),
                            int(match_esc_sub.group(3)),
                            int(match_esc_sub.group(4)),
                        )
                        tipo = "escalada_subsetor"
                    else:
                        # 2. Escalada em Setor
                        match_esc_set = re.search(
                            r"expando:setores_ou_grupos/item:(\d+).*?expando:escaladas/item:(\d+).*?expando:mapas/item:(\d+)",
                            ctx.caminho_local_arvore,
                        )
                        if match_esc_set:
                            sg_idx, e_idx, m_idx = (
                                int(match_esc_set.group(1)),
                                int(match_esc_set.group(2)),
                                int(match_esc_set.group(3)),
                            )
                            tipo = "escalada_setor"
                        else:
                            # 3. Sub-setor de Grupo
                            match_s = re.search(
                                r"expando:setores_ou_grupos/item:(\d+).*?expando:setores/item:(\d+).*?expando:mapas/item:(\d+)",
                                ctx.caminho_local_arvore,
                            )
                            if match_s:
                                sg_idx, s_idx, m_idx = (
                                    int(match_s.group(1)),
                                    int(match_s.group(2)),
                                    int(match_s.group(3)),
                                )
                                tipo = "subsetor"
                            else:
                                # 4. Mapas Gerais do Croqui
                                match_mg = re.search(
                                    r"mapas_gerais.*?item:(\d+)",
                                    ctx.caminho_local_arvore,
                                )
                                if match_mg:
                                    m_idx = int(match_mg.group(1))
                                    tipo = "mapa_geral"
                                else:
                                    # 5. Setor ou Grupo
                                    match = re.search(
                                        r"expando:setores_ou_grupos/item:(\d+).*?expando:mapas/item:(\d+)",
                                        ctx.caminho_local_arvore,
                                    )
                                    if match:
                                        sg_idx, m_idx = (
                                            int(match.group(1)),
                                            int(match.group(2)),
                                        )
                                        tipo = "setor"

                    if m_idx >= 0 and hasattr(editor, "selecionar_mapa_por_indices"):
                        if e_idx >= 0:
                            editor.selecionar_mapa_por_indices(
                                sg_idx, m_idx, s_idx, e_idx=e_idx, tipo=tipo
                            )
                        else:
                            editor.selecionar_mapa_por_indices(sg_idx, m_idx, s_idx)
        elif ctx.pagina == "navegacao":
            if not self.flags_experimentais.navegacao:
                return
            idx_nav = self.stack.indexOf(self.pagina_navegacao)
            if self.stack.currentIndex() != idx_nav:
                self._trocar_pagina(idx_nav)
            editor_nav = self.pagina_navegacao.garantir_editor_criado()
            if editor_nav is not None and hasattr(editor_nav, "aplicar_contexto"):
                editor_nav.aplicar_contexto(uri)
        elif ctx.pagina == "betas":
            idx_betas = self.stack.indexOf(self.pagina_betas)
            if self.stack.currentIndex() != idx_betas:
                self._trocar_pagina(idx_betas)
            else:
                self.pagina_betas.garantir_painel_criado()
            painel = getattr(self.pagina_betas, "painel", None)
            if (
                painel is not None
                and ctx.caminho_local_arvore
                and hasattr(painel, "selecionar_escalada_por_uid")
            ):
                painel.selecionar_escalada_por_uid(ctx.caminho_local_arvore)
        elif ctx.pagina == "historico":
            idx_hist = self.stack.indexOf(self.pagina_historico)
            if self.stack.currentIndex() != idx_hist:
                self._trocar_pagina(idx_hist)
        elif ctx.pagina == "traducoes":
            idx_trad = self.stack.indexOf(self.pagina_traducoes)
            if self.stack.currentIndex() != idx_trad:
                self._trocar_pagina(idx_trad)
            editor_trad = self.pagina_traducoes.garantir_editor_criado()
            if editor_trad is not None and hasattr(editor_trad, "aplicar_contexto"):
                editor_trad.aplicar_contexto(uri)

    def _perguntar_recuperacao_sessao(self, total_acoes: int) -> bool:
        from PySide6.QtWidgets import QDialog

        from editor.views.dialogo_recuperacao_sessao import DialogoRecuperacaoSessao

        dialogo = DialogoRecuperacaoSessao(total_acoes=total_acoes, parent=self)
        return bool(dialogo.exec() == QDialog.DialogCode.Accepted)

    def processar_recuperacao_sessao_pendente(self) -> None:
        """Exibe o `DialogoRecuperacaoSessao` pendente quando a janela principal já está visível."""
        if self._recuperacao_sessao_pendente is None or self.croqui_model is None:
            return
        diario, total_acoes = self._recuperacao_sessao_pendente
        self._recuperacao_sessao_pendente = None
        if self._perguntar_recuperacao_sessao(total_acoes):
            self.historico.restaurar_do_diario(self.croqui_model, diario)
            self.pagina_painel.painel.atualizar_painel()
        else:
            diario.descartar_pendente()

    def carregar_croqui(
        self,
        sincronizar_remoto: bool = True,
        pacote_precarregado: Any | None = None,
    ) -> None:
        """Carrega os dados do croqui reutilizando pacote pré-carregado ou lendo do disco."""
        if not self.workspace:
            return

        self.gerenciador_tarefas_bg.encerrar_tudo()

        from editor.core.carregador_croqui import PacoteCroquiCarregado, carregar_pacote_croqui

        caminho_db = self.workspace.obter_caminho_database()
        pacote = (
            pacote_precarregado if isinstance(pacote_precarregado, PacoteCroquiCarregado) else None
        )
        if pacote is None:
            obter_sha = (
                self.workspace.obter_commit_base_sha
                if hasattr(self.workspace, "obter_commit_base_sha")
                else None
            )
            pacote = carregar_pacote_croqui(
                caminho_db,
                obter_commit_sha=obter_sha,
                flags_experimentais=self.flags_experimentais,
            )

        if pacote is not None:
            houve_migracao = pacote.houve_migracao
            self.croqui_data = pacote.croqui_data
            self.croqui_model = CroquiModel.criar_de_pacote_carregado(pacote)
            if hasattr(self.croqui_model, "foco_requisitado"):
                self.croqui_model.foco_requisitado.connect(self._on_foco_requisitado)
            self.croqui_controller = CroquiController(self.croqui_model, self.historico)
            resultado_qualidade_inicial: Any | None = pacote.resultado_qualidade_inicial

            diario = (
                self.workspace.obter_diario() if hasattr(self.workspace, "obter_diario") else None
            )
            from editor.core.diario import GerenciadorDiario

            if isinstance(diario, GerenciadorDiario):
                versao_croqui = int(self.croqui_model.obter_croqui_readonly().ultima_migracao)
                if houve_migracao or not diario.validar_ou_invalidar_versao_migracao(versao_croqui):
                    diario.invalidar_historico_completo()
                    diario.definir_ultima_migracao(versao_croqui)
                    self.historico.limpar()
                else:
                    self.historico.carregar_diario_salvo(self.croqui_model, diario)
                    if diario.tem_alteracoes_pendentes():
                        comandos_pendentes = diario.ler_diario_pendente()
                        if comandos_pendentes:
                            if self._adiar_recuperacao_sessao and not self.isVisible():
                                self._recuperacao_sessao_pendente = (
                                    diario,
                                    len(comandos_pendentes),
                                )
                            elif self._perguntar_recuperacao_sessao(len(comandos_pendentes)):
                                self.historico.restaurar_do_diario(self.croqui_model, diario)
                                resultado_qualidade_inicial = None
                            else:
                                diario.descartar_pendente()

                self.historico.definir_gerenciador_diario(diario)
            else:
                self.historico.definir_gerenciador_diario(None)
                self.historico.limpar()

            self.pagina_painel.carregar_painel(
                self.croqui_model,
                self.croqui_controller,
                resultado_inicial=resultado_qualidade_inicial,
            )
            self.pagina_dados.carregar_dados(self.croqui_model, self.croqui_controller)
            self.pagina_imagens.carregar_imagens(
                caminho_db, model=self.croqui_model, controller=self.croqui_controller
            )
            self.pagina_mapas.carregar_mapas(
                self.croqui_model, self.historico, caminho_db, controller=self.croqui_controller
            )
            self.pagina_navegacao.carregar_navegacao(self.croqui_model, self.historico)
            self.pagina_betas.carregar_betas(
                caminho_db, model=self.croqui_model, controller=self.croqui_controller
            )
            self.pagina_traducoes.carregar_traducoes(self.croqui_model, self.historico)

            from editor.core.telemetria import anexar_diario_escopo, registrar_contexto_croqui

            id_croqui = self.croqui_data.get("id", "") if self.croqui_data else ""
            registrar_contexto_croqui(id_croqui=id_croqui, commit_base_sha=pacote.commit_base_sha)
            self._atualizar_trava_croqui(id_croqui)
            if isinstance(diario, GerenciadorDiario):
                anexar_diario_escopo(diario)

            if self.servidor_mcp is not None and not self._inicializando_janela:
                self._registrar_ferramentas_mcp()

            self.atualizar_titulo()
            self.atualizar_estado_sincronizacao()
            if sincronizar_remoto:
                self.sincronizar_croqui(silencioso=True)

    def _forcar_consolidacao_dados_pendente(self) -> None:
        """Consolida imediatamente edições com temporizador pendente nas abas Dados e Traduções."""
        if (
            self.pagina_dados.tem_editor_instanciado()
            and self.pagina_dados.editor_dados
            and hasattr(self.pagina_dados.editor_dados, "form_padrao")
            and self.pagina_dados.editor_dados.form_padrao
        ):
            self.pagina_dados.editor_dados.form_padrao.forcar_consolidacao_pendente()
        if hasattr(self, "pagina_traducoes") and self.pagina_traducoes is not None:
            self.pagina_traducoes.forcar_consolidacao_pendente()

    def desfazer(self) -> None:
        """Consolida qualquer edição pendente (ex: debounce de Markdown) e executa Undo."""
        self._forcar_consolidacao_dados_pendente()
        self.historico.desfazer()

    def refazer(self) -> None:
        """Consolida qualquer edição pendente e executa Redo."""
        self._forcar_consolidacao_dados_pendente()
        self.historico.refazer()

    def pausar_operacoes_disco(self) -> None:
        """Pausa o auto-salvamento de forma estritamente não-bloqueante na thread Qt."""
        self._operacoes_disco_pausadas += 1
        if self._operacoes_disco_pausadas == 1 and self.monitor_inatividade is not None:
            self._monitor_inatividade_estava_ativo = True
            self.monitor_inatividade.parar()

    def executar_com_disco_pausado(self, acao: Callable[[], None]) -> None:
        """
        Pausa operações concorrentes de disco e executa `acao` imediatamente se não houver
        salvamento ativo; caso `_salvando` esteja em curso, encadeia `acao` no sinal
        `salvamento_finalizado` sem bloquear a thread Qt.
        """
        self.pausar_operacoes_disco()
        if not self._salvando:
            try:
                acao()
            except Exception:
                self.retomar_operacoes_disco()
                raise
            return
        self._acoes_pos_salvamento.append(acao)

    def _drenar_acoes_pos_salvamento(self) -> None:
        """Executa ações de disco enfileiradas enquanto `TarefaSalvamento` estava ativa."""
        if not self._acoes_pos_salvamento:
            return
        pendentes = list(self._acoes_pos_salvamento)
        self._acoes_pos_salvamento.clear()
        primeiro_erro: Exception | None = None
        for acao in pendentes:
            try:
                acao()
            except Exception as exc:
                logger.error("Erro ao executar ação pós-salvamento: %s", exc)
                self.retomar_operacoes_disco()
                if primeiro_erro is None:
                    primeiro_erro = exc
        if primeiro_erro is not None:
            raise primeiro_erro

    def retomar_operacoes_disco(self) -> None:
        """Retoma o auto-salvamento quando todas as operações exclusivas de disco terminarem."""
        if self._operacoes_disco_pausadas > 0:
            self._operacoes_disco_pausadas -= 1
        if (
            self._operacoes_disco_pausadas == 0
            and self._monitor_inatividade_estava_ativo
            and self.monitor_inatividade is not None
        ):
            self._monitor_inatividade_estava_ativo = False
            self.monitor_inatividade.iniciar()

    def salvar_croqui(self, callback_sucesso: Callable[[], None] | None = None) -> None:
        """Salva as alterações, compila e faz commit no git local se aplicável."""
        if not self.workspace or not self.croqui_data:
            return

        if self._salvando or self._operacoes_disco_pausadas > 0:
            return

        foco_atual = QApplication.focusWidget()
        if foco_atual:
            foco_atual.clearFocus()

        self._forcar_consolidacao_dados_pendente()

        caminho_db = self.workspace.obter_caminho_database()

        try:
            cache_md_memoria: dict[str, tuple[dict[str, Any] | None, str]] = {}
            corpos_brutos_md: dict[str, str] = {}
            traducoes_memoria: dict[str, Any] = {}
            if self.croqui_model is not None:
                self.croqui_data = self.croqui_model.extrair_arquivos_e_serializar(
                    caminho_db,
                    cache_md_out=cache_md_memoria,
                    corpos_brutos_md_out=corpos_brutos_md,
                    traducoes_out=traducoes_memoria,
                    persistir_no_disco=False,
                )

            if self.pagina_mapas.editor and hasattr(
                self.pagina_mapas.editor, "salvar_todas_mudancas"
            ):
                self.pagina_mapas.editor.salvar_todas_mudancas(mostrar_mensagem=False)

            if self.pagina_imagens.tem_editor_instanciado():
                self.pagina_imagens.editor.salvar_alteracoes(mostrar_mensagem=False)

            novo_id = str(self.croqui_data.get("id", "")) if self.croqui_data else ""
            id_atual_ws = (
                self.workspace.obter_id_croqui_atual()
                if hasattr(self.workspace, "obter_id_croqui_atual")
                else None
            )
            if isinstance(id_atual_ws, str) and id_atual_ws:
                id_atual = id_atual_ws
            else:
                nome_raiz = str(self.workspace.caminho_raiz.name)
                partes = nome_raiz.split("_", 1)
                id_atual = partes[1] if len(partes) > 1 and partes[0].isdigit() else nome_raiz

            self.historico.flush_diario_pendente()
            undo_index = self.historico.obter_pilha().index()

            import copy

            from editor.core.worker import TarefaSalvamento

            traducoes_salvar = dict(traducoes_memoria.get("salvar") or {})
            traducoes_remover = set(traducoes_memoria.get("remover") or set())
            self._traducoes_em_salvamento = (traducoes_salvar, traducoes_remover)

            self._worker_salvar = TarefaSalvamento(
                self.workspace,
                self.storage,
                caminho_db,
                copy.deepcopy(self.croqui_data),
                novo_id,
                id_atual,
                undo_index,
                cache_md=copy.deepcopy(cache_md_memoria),
                corpos_brutos_md=dict(corpos_brutos_md),
                traducoes_salvar=traducoes_salvar,
                traducoes_remover=traducoes_remover,
            )
            self._worker_salvar.sucesso.connect(self._on_salvar_sucesso)
            self._worker_salvar.erro.connect(self._on_salvar_erro)

            self._salvando = True
            self._pausar_despachante_mcp_salvamento()
            self._callback_sucesso_salvar = callback_sucesso

            if not self.label_status_salvamento:
                from PySide6.QtCore import Qt
                from PySide6.QtWidgets import QLabel

                self.label_status_salvamento = QLabel("Salvando...", self)
                self.label_status_salvamento.setStyleSheet(
                    "background-color: #28a745; color: white; padding: 5px; border-radius: 4px; font-weight: bold;"
                )
                self.label_status_salvamento.setAlignment(Qt.AlignmentFlag.AlignCenter)

            self.label_status_salvamento.resize(120, 30)
            self._posicionar_label_salvamento()
            self.label_status_salvamento.show()
            self.label_status_salvamento.raise_()

            self._worker_salvar.start()

        except Exception as e:
            self._salvando = False
            self._retomar_despachante_mcp_salvamento()
            import traceback

            from editor.views.dialogo_erro_salvamento import exibir_dialogo_erro_salvamento

            exibir_dialogo_erro_salvamento(
                self, e, traceback.format_exc(), reportar_telemetria=True
            )

    def _recarregar_dados_apos_salvamento(self) -> None:
        """Recarrega os dados do disco preservando a seleção do nó ativo na árvore."""
        if not self.workspace:
            return
        caminho_db = self.workspace.obter_caminho_database()

        # 1. Guarda a seleção atual da árvore
        caminho_selecionado = None
        if self.pagina_dados.tem_editor_instanciado() and self.pagina_dados.editor_dados:
            if hasattr(self.pagina_dados.editor_dados, "obter_caminho_no_selecionado"):
                caminho_selecionado = self.pagina_dados.editor_dados.obter_caminho_no_selecionado()

        # 2. Atualiza croqui_data a partir do croqui.yaml no disco
        yaml_path = caminho_db / "croqui.yaml"
        if yaml_path.exists():
            with open(yaml_path, encoding="utf-8") as f:
                self.croqui_data = carregar_yaml(f.read())

        # 3. Recarrega arquivos externos (mds com imagens atualizadas, etc.)
        if self.croqui_model is not None:
            self.croqui_model.carregar_arquivos_externos(caminho_db)

        # 4. Atualiza os componentes da interface
        if (
            hasattr(self, "pagina_dados")
            and self.croqui_model is not None
            and self.croqui_controller is not None
        ):
            self.pagina_dados.carregar_dados(self.croqui_model, self.croqui_controller)
            if caminho_selecionado and self.pagina_dados.editor_dados:
                if hasattr(self.pagina_dados.editor_dados, "selecionar_por_caminho_no"):
                    self.pagina_dados.editor_dados.selecionar_por_caminho_no(caminho_selecionado)

        self.pagina_imagens.carregar_imagens(
            caminho_db, model=self.croqui_model, controller=self.croqui_controller
        )
        if self.croqui_model is not None:
            self.pagina_mapas.carregar_mapas(
                self.croqui_model, self.historico, caminho_db, controller=self.croqui_controller
            )
            self.pagina_navegacao.carregar_navegacao(self.croqui_model, self.historico)
            self.pagina_betas.carregar_betas(
                caminho_db, model=self.croqui_model, controller=self.croqui_controller
            )
            self.pagina_traducoes.carregar_traducoes(self.croqui_model, self.historico)

    def _on_salvar_sucesso(
        self,
        caminho_retornado: Any,
        erros: list[str],
        houve_renomeacao: bool,
        undo_index: int,
        database_modificado: bool = False,
    ) -> None:
        self._salvando = False
        if self._traducoes_em_salvamento is not None:
            salvos_trad, removidos_trad = self._traducoes_em_salvamento
            self._traducoes_em_salvamento = None
            if self.croqui_model is not None and hasattr(
                self.croqui_model, "confirmar_traducoes_persistidas"
            ):
                self.croqui_model.confirmar_traducoes_persistidas(
                    salvos=salvos_trad,
                    removidos=removidos_trad,
                )
        if self.label_status_salvamento:
            self.label_status_salvamento.hide()

        self.historico.registrar_salvamento_concluido(undo_index)

        if erros:
            self.compilacao_controller.processar_resultado(erros)
            self.exibir_notificacao("Croqui salvo com avisos de compilação.")
        else:
            self.compilacao_controller.processar_resultado([])
            self.exibir_notificacao("Croqui salvo e compilado com sucesso!")

        if self.servidor_celular:
            id_croqui = str(self.croqui_data.get("id", "")) if self.croqui_data else ""
            logger.info(
                "Salvamento finalizado. Disparando recarregamento para o croqui: '%s'",
                id_croqui,
            )
            self.servidor_celular.emitir_recarregamento(id_croqui)
        else:
            logger.info("Servidor celular não está ativo neste momento.")

        if database_modificado:
            self._recarregar_dados_apos_salvamento()
        elif self.workspace:
            caminho_db = self.workspace.obter_caminho_database()
            if getattr(self, "croqui_model", None):
                self.pagina_mapas.carregar_mapas(self.croqui_model, self.historico, caminho_db)
            self.pagina_imagens.carregar_imagens(caminho_db)

        if self.croqui_model is not None and hasattr(self.croqui_model, "notificar_croqui_salvo"):
            self.croqui_model.notificar_croqui_salvo()

        id_atualizado = str(self.croqui_data.get("id", "")) if self.croqui_data else ""
        self._atualizar_trava_croqui(id_atualizado)
        if self.servidor_mcp is not None and self.workspace is not None and id_atualizado:
            self.servidor_mcp.definir_croqui_ativo(
                id_atualizado,
                str(self.workspace.obter_caminho_database()),
                croqui_aberto=True,
            )

        self._retomar_despachante_mcp_salvamento()
        if hasattr(self, "salvamento_finalizado"):
            self.salvamento_finalizado.emit()

        if self._callback_sucesso_salvar:
            cb = self._callback_sucesso_salvar
            self._callback_sucesso_salvar = None
            cb()

        if self._fechar_apos_salvar:
            if self.dlg_espera:
                self.dlg_espera.accept()
            self.close()

    def _on_salvar_erro(self, erro_msg: str | Exception, traceback_detalhado: str = "") -> None:
        self._salvando = False
        self._traducoes_em_salvamento = None
        if self.label_status_salvamento:
            self.label_status_salvamento.hide()

        from editor.views.dialogo_erro_salvamento import exibir_dialogo_erro_salvamento

        exibir_dialogo_erro_salvamento(self, erro_msg, traceback_detalhado)

        self._retomar_despachante_mcp_salvamento()
        if hasattr(self, "salvamento_finalizado"):
            self.salvamento_finalizado.emit()

        if self._fechar_apos_salvar:
            self._fechar_apos_salvar = False
            if hasattr(self, "dlg_fechamento") and self.dlg_fechamento:
                self.dlg_fechamento.reject()

    def _obter_publish_controller_mcp(self) -> Any:
        """Instancia e mantém referência ao PublishController vinculado à janela, preservando instância ativa."""
        if self._publish_controller is not None and self._publish_controller._tem_worker_ativo():
            return self._publish_controller

        from editor.controllers.publish_controller import PublishController

        kwargs_extras: dict[str, Any] = {}
        if self.servico_loja is not None:
            kwargs_extras["servico_loja"] = self.servico_loja
        if self.servico_submissao is not None:
            kwargs_extras["servico_submissao"] = self.servico_submissao

        self._publish_controller = PublishController(
            workspace=self.workspace,
            auth=self.auth,
            historico=self.historico,
            storage=self.storage,
            parent=self,
            **kwargs_extras,
        )
        return self._publish_controller

    def publicar_croqui(self) -> None:
        """Inicia o fluxo de publicação do croqui."""
        if not self.workspace:
            return
        self._obter_publish_controller_mcp().iniciar_publicacao()

    def atualizar_estado_sincronizacao(self) -> None:
        """Controla a habilitação contextual do botão de sincronização remota."""
        if not hasattr(self, "acao_sincronizar"):
            return

        if not self.workspace or not self.workspace.can_publish_pr():
            self.acao_sincronizar.setEnabled(False)
            self.acao_sincronizar.setToolTip("Sincronização remota não suportada no Local Mode.")
            return

        meta = (
            self.workspace.ler_metadados_experimentais()
            if hasattr(self.workspace, "ler_metadados_experimentais")
            else {}
        )
        pr_branch = meta.get("pull_request_branch") if isinstance(meta, dict) else None
        if isinstance(pr_branch, str) and pr_branch.strip():
            self.acao_sincronizar.setEnabled(True)
            self.acao_sincronizar.setToolTip(f"Sincronizar com a branch remota ({pr_branch})")
        else:
            self.acao_sincronizar.setEnabled(False)
            self.acao_sincronizar.setToolTip("Nenhuma Pull Request vinculada a este croqui.")

    def sincronizar_croqui(self, silencioso: bool = False) -> None:
        """Dispara o fluxo assíncrono de sincronização com a branch remota da PR."""
        if not self.workspace or not self.workspace.can_publish_pr():
            return

        meta = (
            self.workspace.ler_metadados_experimentais()
            if hasattr(self.workspace, "ler_metadados_experimentais")
            else {}
        )
        pr_branch = meta.get("pull_request_branch") if isinstance(meta, dict) else None
        if not isinstance(pr_branch, str) or not pr_branch.strip():
            return

        id_croqui = (
            self.croqui_data.get("id")
            if self.croqui_data
            else (
                self.workspace.caminho_raiz.name
                if getattr(self.workspace, "caminho_raiz", None)
                else ""
            )
        )
        if not id_croqui:
            return

        caminho_db = self.workspace.obter_caminho_database()
        if self.servico_submissao is not None:
            servico = self.servico_submissao
        else:
            from editor.core.servico_submissao import ServicoSubmissao

            caminho_repo = (
                self.storage.obter_caminho_base_repo()
                if self.storage is not None and hasattr(self.storage, "obter_caminho_base_repo")
                else None
            )
            servico = ServicoSubmissao(caminho_repo_base=caminho_repo)

        sessao = None
        if self.auth is not None and hasattr(self.auth, "obter_sessao"):
            sessao = self.auth.obter_sessao()

        from editor.core.worker import TarefaSincronizacaoPR

        if self._tarefa_sincronizacao is not None:
            return

        commit_base_sha = (
            self.workspace.obter_commit_base_sha()
            if hasattr(self.workspace, "obter_commit_base_sha")
            else None
        )
        self._ctx_sync_atual = (silencioso, servico, id_croqui, pr_branch, caminho_db, sessao)
        tarefa = TarefaSincronizacaoPR(
            servico_submissao=servico,
            id_croqui=id_croqui,
            nome_branch=pr_branch,
            caminho_database_croqui=caminho_db,
            sessao=sessao,
            commit_base_sha=commit_base_sha if isinstance(commit_base_sha, str) else None,
        )
        self._tarefa_sincronizacao = tarefa
        tarefa.sucesso.connect(self._tratar_sync_sucesso)
        tarefa.aviso.connect(self._tratar_sync_aviso)
        tarefa.erro.connect(self._tratar_sync_erro)
        tarefa.schema_incompativel.connect(self._tratar_sync_schema_incompativel)
        tarefa.conflito.connect(self._tratar_sync_conflito)
        tarefa.finished.connect(self._limpar_tarefa_sincronizacao)
        tarefa.finished.connect(tarefa.deleteLater)
        self.executar_com_disco_pausado(tarefa.start)

    @staticmethod
    def _tarefa_esta_rodando(tarefa: Any) -> bool:
        from PySide6.QtCore import QThread
        from shiboken6 import isValid

        return (
            bool(isValid(tarefa) and tarefa.isRunning())
            if isinstance(tarefa, QThread)
            else bool(tarefa.isRunning())
        )

    def _desanexar_tarefa(self, attr_nome: str) -> None:
        tarefa = getattr(self, attr_nome, None)
        if tarefa is not None:
            setattr(self, attr_nome, None)
            self._tarefas_finalizando.add(tarefa)

    def _limpar_tarefa_sincronizacao(self) -> None:
        self._tarefas_finalizando = {
            t for t in self._tarefas_finalizando if self._tarefa_esta_rodando(t)
        }

    def _tratar_sync_sucesso(self, resultado: Any) -> None:
        self._desanexar_tarefa("_tarefa_sincronizacao")
        silencioso = bool(self._ctx_sync_atual[0]) if self._ctx_sync_atual else False
        self._on_sincronizacao_sucesso(resultado, silencioso)

    def _tratar_sync_aviso(self, mensagem: str) -> None:
        self._desanexar_tarefa("_tarefa_sincronizacao")
        silencioso = bool(self._ctx_sync_atual[0]) if self._ctx_sync_atual else False
        self._on_sincronizacao_aviso(mensagem, silencioso)

    def _tratar_sync_erro(self, erro_msg: str) -> None:
        self._desanexar_tarefa("_tarefa_sincronizacao")
        silencioso = bool(self._ctx_sync_atual[0]) if self._ctx_sync_atual else False
        self._on_sincronizacao_erro(erro_msg, silencioso)

    def _tratar_sync_schema_incompativel(self, resultado: Any) -> None:
        self._desanexar_tarefa("_tarefa_sincronizacao")
        silencioso = bool(self._ctx_sync_atual[0]) if self._ctx_sync_atual else False
        self._on_sincronizacao_schema_incompativel(resultado, silencioso)

    def _tratar_sync_conflito(self, resultado: Any) -> None:
        self._desanexar_tarefa("_tarefa_sincronizacao")
        assert self._ctx_sync_atual is not None
        silencioso, servico, id_croqui, pr_branch, caminho_db, sessao = self._ctx_sync_atual
        self._on_sincronizacao_conflito(
            resultado, servico, id_croqui, pr_branch, caminho_db, sessao, silencioso
        )

    def _recarregar_apos_sincronizacao_externa(
        self, callback_concluido: Callable[[], None] | None = None
    ) -> None:
        """
        Invalida os diários obsoletos e recarrega o croqui de forma assíncrona via
        `TarefaCarregamentoCroqui`, mantendo o disco pausado até a aplicação em memória.
        """
        if self.workspace and hasattr(self.workspace, "obter_diario"):
            from editor.core.diario import GerenciadorDiario

            diario = self.workspace.obter_diario()
            if isinstance(diario, GerenciadorDiario):
                diario.invalidar_historico_completo()
        self.historico.limpar()
        if not self.workspace:
            if callback_concluido is not None:
                callback_concluido()
            return

        if self._tarefa_recarregamento is not None:
            self._recarga_pendente = (True, callback_concluido)
            return

        from editor.core.worker import TarefaCarregamentoCroqui

        caminho_db = self.workspace.obter_caminho_database()
        obter_sha = (
            self.workspace.obter_commit_base_sha
            if hasattr(self.workspace, "obter_commit_base_sha")
            else None
        )
        self._callback_recarregamento_atual = callback_concluido
        self.pausar_operacoes_disco()

        tarefa = TarefaCarregamentoCroqui(
            caminho_db,
            obter_commit_sha=obter_sha,
            flags_experimentais=self.flags_experimentais,
        )
        self._tarefa_recarregamento = tarefa
        tarefa.sucesso.connect(self._on_recarregamento_sucesso)
        tarefa.erro.connect(self._on_recarregamento_erro)
        tarefa.finished.connect(self._limpar_tarefa_recarregamento)
        tarefa.finished.connect(tarefa.deleteLater)
        tarefa.start()

    def _limpar_tarefa_recarregamento(self) -> None:
        self._tarefas_finalizando = {
            t for t in self._tarefas_finalizando if self._tarefa_esta_rodando(t)
        }
        if self._recarga_pendente is not None:
            _, cb_pendente = self._recarga_pendente
            self._recarga_pendente = None
            self._recarregar_apos_sincronizacao_externa(callback_concluido=cb_pendente)

    def _on_recarregamento_sucesso(self, pacote: Any) -> None:
        self._desanexar_tarefa("_tarefa_recarregamento")
        cb = self._callback_recarregamento_atual
        self._callback_recarregamento_atual = None
        self.carregar_croqui(sincronizar_remoto=False, pacote_precarregado=pacote)
        self.retomar_operacoes_disco()
        if cb is not None:
            cb()

    def _on_recarregamento_erro(self, msg: str) -> None:
        self._desanexar_tarefa("_tarefa_recarregamento")
        self._callback_recarregamento_atual = None
        self.retomar_operacoes_disco()
        exibir_erro(
            self,
            "Erro ao Recarregar Croqui",
            f"Não foi possível recarregar o croqui após a sincronização:\n{msg}",
            etapa="editor.recarregamento_pos_sync",
            erro=msg,
        )

    def _on_sincronizacao_sucesso(self, resultado: Any, silencioso: bool) -> None:
        """Callback executado quando novos commits remotos são mesclados com sucesso."""

        def _notificar() -> None:
            if not silencioso:
                exibir_informacao(
                    self,
                    "Sincronização Concluída",
                    getattr(resultado, "mensagem", "Atualizações remotas aplicadas com sucesso."),
                    etapa="editor.sincronizacao_pr",
                )
            elif hasattr(self, "exibir_notificacao"):
                self.exibir_notificacao("Atualizações da Pull Request aplicadas com sucesso.")

        self._recarregar_apos_sincronizacao_externa(callback_concluido=_notificar)
        self.retomar_operacoes_disco()

    def _on_sincronizacao_aviso(self, mensagem: str, silencioso: bool) -> None:
        """Callback quando o croqui já está atualizado."""
        self.retomar_operacoes_disco()
        if not silencioso:
            exibir_informacao(
                self,
                "Sincronização",
                mensagem,
                etapa="editor.sincronizacao_pr",
            )

    def _on_sincronizacao_schema_incompativel(self, resultado: Any, silencioso: bool) -> None:
        """Callback quando a PR remota foi migrada para versão de schema superior à do Editor."""
        self.retomar_operacoes_disco()
        mensagem = getattr(
            resultado,
            "mensagem",
            "A Pull Request foi atualizada para um formato mais recente. Atualize o Aresta Editor.",
        )
        if not silencioso:
            exibir_aviso(
                self,
                "Atualização Necessária",
                mensagem,
                etapa="editor.sincronizacao_pr.schema_incompativel",
            )
        elif hasattr(self, "exibir_notificacao"):
            self.exibir_notificacao(mensagem)

    def _on_sincronizacao_erro(self, erro_msg: str, silencioso: bool) -> None:
        """Callback em falha de conexão ou erro git na sincronização."""
        self.retomar_operacoes_disco()
        if not silencioso:
            exibir_aviso(
                self,
                "Falha na Sincronização",
                f"Não foi possível sincronizar com a branch remota:\n{erro_msg}",
                etapa="editor.sincronizacao_pr",
            )

    def _on_sincronizacao_conflito(
        self,
        resultado: Any,
        servico: Any,
        id_croqui: str,
        nome_branch: str,
        caminho_db: Path,
        sessao: Any | None,
        silencioso: bool = False,
    ) -> None:
        """
        Trata conflito detectado na sincronização: em modo silencioso preserva o rascunho sem
        diálogo destrutivo; em modo explícito abre o diálogo e executa a resolução em `QThread`.
        """
        self.retomar_operacoes_disco()
        if silencioso:
            if hasattr(self, "exibir_notificacao"):
                self.exibir_notificacao(
                    "Há alterações conflitantes na Pull Request remota. Use Sincronizar para revisar."
                )
            return

        if self._tarefa_resolucao_conflito is not None:
            return

        from editor.views.dialogos.dialogo_conflito_sincronizacao import (
            DecisaoConflito,
            DialogoConflitoSincronizacao,
        )

        dialogo = DialogoConflitoSincronizacao(
            id_croqui=id_croqui,
            nome_branch=nome_branch,
            arquivos_conflito=getattr(resultado, "arquivos_conflito", []),
            parent=self,
        )
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            decisao = dialogo.obter_decisao()
            if decisao in (DecisaoConflito.MANTER_LOCAL, DecisaoConflito.USAR_REMOTO):
                from editor.core.worker import TarefaResolucaoConflitoPR

                manter_local = decisao == DecisaoConflito.MANTER_LOCAL
                commit_base_sha = (
                    self.workspace.obter_commit_base_sha()
                    if self.workspace and hasattr(self.workspace, "obter_commit_base_sha")
                    else None
                )
                tarefa = TarefaResolucaoConflitoPR(
                    servico_submissao=servico,
                    id_croqui=id_croqui,
                    nome_branch=nome_branch,
                    caminho_database_croqui=caminho_db,
                    manter_local=manter_local,
                    sessao=sessao,
                    commit_base_sha=commit_base_sha if isinstance(commit_base_sha, str) else None,
                )
                self._tarefa_resolucao_conflito = tarefa
                tarefa.sucesso.connect(self._on_conflito_resolvido_sucesso)
                tarefa.erro.connect(self._on_conflito_resolvido_erro)
                tarefa.finished.connect(self._limpar_tarefa_resolucao_conflito)
                tarefa.finished.connect(tarefa.deleteLater)
                self.executar_com_disco_pausado(tarefa.start)

    def _limpar_tarefa_resolucao_conflito(self) -> None:
        self._tarefas_finalizando = {
            t for t in self._tarefas_finalizando if self._tarefa_esta_rodando(t)
        }

    def _on_conflito_resolvido_sucesso(self, res_conflito: Any) -> None:
        self._desanexar_tarefa("_tarefa_resolucao_conflito")
        self._recarregar_apos_sincronizacao_externa(
            callback_concluido=lambda: exibir_informacao(
                self,
                "Conflito Resolvido",
                getattr(res_conflito, "mensagem", "Conflito resolvido."),
                etapa="editor.sincronizacao_pr.conflito",
            )
        )
        self.retomar_operacoes_disco()

    def _on_conflito_resolvido_erro(self, msg: str) -> None:
        self._desanexar_tarefa("_tarefa_resolucao_conflito")
        self.retomar_operacoes_disco()
        exibir_erro(
            self,
            "Erro ao Resolver Conflito",
            f"Não foi possível resolver o conflito da Pull Request:\n{msg}",
            etapa="editor.sincronizacao_pr.conflito",
            erro=msg,
            ja_reportado=True,
        )

    def _descartar_diario_pendente(self) -> None:
        """Limpa o diário pendente caso o usuário feche sem salvar ou descarte as alterações."""
        if self.workspace and hasattr(self.workspace, "obter_diario"):
            diario = self.workspace.obter_diario()
            if diario and hasattr(diario, "descartar_pendente"):
                diario.descartar_pendente()

    def _on_abrir_novo_clicado(self) -> None:
        """Trata o clique no botão de voltar para a tela de carregamento."""
        if not self.historico.obter_pilha().isClean():
            resposta = confirmar_acao(
                self,
                "Modificações Pendentes",
                "Existem modificações não salvas. Deseja salvar antes de sair?",
                botoes=BotaoPadrao.Save | BotaoPadrao.Discard | BotaoPadrao.Cancel,
            )

            if resposta == BotaoPadrao.Save:
                self.salvar_croqui(callback_sucesso=self._concluir_abrir_novo)
            elif resposta == BotaoPadrao.Discard:
                self._descartar_diario_pendente()
                self._concluir_abrir_novo()
        else:
            self._descartar_diario_pendente()
            self._concluir_abrir_novo()

    def _concluir_abrir_novo(self) -> None:
        self._forcar_fechamento = True
        self.solicitar_abrir_novo.emit()
        self.close()

    def _atualizar_trava_croqui(self, id_croqui: str) -> None:
        """Mantém a trava IPC local sincronizada com o `id_croqui` atualmente aberto nesta janela."""
        id_limpo = str(id_croqui or "").strip()
        if not self._ativar_trava_croqui or not id_limpo:
            return
        if (
            self._id_trava_croqui == id_limpo
            and self.servidor_trava_croqui is not None
            and self.servidor_trava_croqui.isListening()
        ):
            return
        self.encerrar_trava_croqui()

        def _ativar_esta_janela() -> None:
            ativar_janela_existente(self)

        self.servidor_trava_croqui = iniciar_trava_croqui(
            id_limpo,
            callback_ativacao=_ativar_esta_janela,
        )
        self._id_trava_croqui = id_limpo if self.servidor_trava_croqui is not None else ""

    def encerrar_trava_croqui(self) -> None:
        """Libera a trava IPC local associada ao croqui desta janela."""
        encerrar_servidor_local(self.servidor_trava_croqui)
        self.servidor_trava_croqui = None
        self._id_trava_croqui = ""

    def _pausar_despachante_mcp_salvamento(self) -> None:
        if self.despachante_mcp is not None and hasattr(
            self.despachante_mcp, "pausar_durante_salvamento"
        ):
            self.despachante_mcp.pausar_durante_salvamento()

    def _retomar_despachante_mcp_salvamento(self) -> None:
        if self.despachante_mcp is not None and hasattr(
            self.despachante_mcp, "retomar_apos_salvamento"
        ):
            self.despachante_mcp.retomar_apos_salvamento()

    def _inicializar_painel_agente_ia(self) -> None:
        """Instancia e acopla o dock direito `PainelAgenteIa` persistindo sua visibilidade."""
        from editor.ia.catalogo_acp import GestorCatalogoAcp
        from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
        from editor.ia.preferencias_ia import RepositorioPreferenciasIa
        from editor.mcp.sessao import PORTA_MCP_PADRAO
        from editor.views.painel_agente_ia import PainelAgenteIa

        if self._gerenciador_agente_ia_injetado is not None:
            self.gerenciador_agente_ia = self._gerenciador_agente_ia_injetado
            self._gerenciador_agente_ia_proprio = False
        else:
            dir_base_ia: Path | None = None
            if self.storage is not None and hasattr(self.storage, "obter_diretorio_base"):
                cand = self.storage.obter_diretorio_base()
                if isinstance(cand, Path):
                    dir_base_ia = cand
            if dir_base_ia is None and isinstance(self._diretorio_sessao_mcp, Path):
                dir_base_ia = self._diretorio_sessao_mcp
            repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_base_ia)
            catalogo = GestorCatalogoAcp(diretorio_base=dir_base_ia)
            self.gerenciador_agente_ia = GerenciadorAgenteIa(
                catalogo=catalogo,
                repositorio_preferencias=repo_pref,
                parent=self,
            )
            self._gerenciador_agente_ia_proprio = True

        id_croqui = str(self.croqui_data.get("id", "")) if self.croqui_data else ""
        nome_croqui = str(self.croqui_data.get("nome", "")) if self.croqui_data else ""
        porta_mcp = (
            int(self.servidor_mcp.porta)
            if self.servidor_mcp is not None and self.servidor_mcp.porta
            else PORTA_MCP_PADRAO
        )

        sessao_handoff = self.gerenciador_agente_ia.consumir_handoff(
            chave_destino=self._chave_sessao_ia,
            id_croqui=id_croqui,
            nome_croqui=nome_croqui,
            porta_mcp=porta_mcp,
            historico=self.historico,
        )

        carregar_auto = (
            self._iniciar_rede_mcp
            if self._carregar_catalogo_ia_automatico is None
            else bool(self._carregar_catalogo_ia_automatico)
        )
        self.painel_agente_ia = PainelAgenteIa(
            gerenciador=self.gerenciador_agente_ia,
            chave_janela=self._chave_sessao_ia,
            porta_mcp=porta_mcp,
            id_croqui=id_croqui,
            nome_croqui=nome_croqui,
            historico=self.historico,
            ao_solicitar_conexao_mcp=self._garantir_servidor_mcp_para_painel_ia,
            dir_sessao_mcp=self._diretorio_sessao_mcp,
            carregar_catalogo_automatico=carregar_auto,
            parent=self,
        )
        if sessao_handoff is not None:
            self.painel_agente_ia.anexar_sessao_existente(sessao_handoff)

        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.painel_agente_ia)
        visivel_inicial = bool(self.gerenciador_agente_ia.preferencias.painel_agente_visivel)
        self._sincronizando_painel_ia = True
        try:
            self.painel_agente_ia.setVisible(visivel_inicial)
            self.acao_agente_ia.setChecked(visivel_inicial)
        finally:
            self._sincronizando_painel_ia = False
        self.painel_agente_ia.visibilityChanged.connect(self._ao_visibilidade_painel_ia_alterada)

    def _ao_alternar_painel_agente_ia(self, visivel: bool) -> None:
        if self._sincronizando_painel_ia or self.painel_agente_ia is None:
            return
        self._sincronizando_painel_ia = True
        try:
            self.painel_agente_ia.setVisible(visivel)
            if self.gerenciador_agente_ia is not None:
                self.gerenciador_agente_ia.repositorio_preferencias.definir_painel_visivel(visivel)
        finally:
            self._sincronizando_painel_ia = False

    def _ao_visibilidade_painel_ia_alterada(self, visivel: bool) -> None:
        if self._sincronizando_painel_ia or self._fechando_janela or not self.isVisible():
            return
        self._sincronizando_painel_ia = True
        try:
            self.acao_agente_ia.setChecked(visivel)
            if self.gerenciador_agente_ia is not None:
                self.gerenciador_agente_ia.repositorio_preferencias.definir_painel_visivel(visivel)
        finally:
            self._sincronizando_painel_ia = False

    def abrir_e_enviar_prompt_agente_ia(self, prompt: str) -> None:
        """Exibe o painel do Agente IA e despacha um prompt contextualizado no chat."""
        if self.painel_agente_ia is None:
            return
        self.acao_agente_ia.setChecked(True)
        self.painel_agente_ia.setVisible(True)
        self.painel_agente_ia.raise_()
        self.painel_agente_ia.despachar_prompt_programatico(prompt)

    def _encerrar_recursos_janela(self) -> None:
        """Encerra servidores locais, sessão ACP/cwd isolado e workers antes da destruição da janela."""
        self._fechando_janela = True
        self._retomar_despachante_mcp_salvamento()
        if self.painel_agente_ia is not None:
            self.painel_agente_ia.encerrar()
        if self.gerenciador_agente_ia is not None:
            self.gerenciador_agente_ia.encerrar_sessao_janela(self._chave_sessao_ia)
            if self._gerenciador_agente_ia_proprio:
                self.gerenciador_agente_ia.encerrar()
        self.gerenciador_tarefas_bg.encerrar_tudo()
        self.encerrar_trava_croqui()
        self._encerrar_servidor_celular()
        self._acoes_pos_salvamento.clear()
        tarefas_ativas = [
            getattr(self, attr_tarefa, None)
            for attr_tarefa in (
                "_tarefa_sincronizacao",
                "_tarefa_resolucao_conflito",
                "_tarefa_recarregamento",
            )
        ] + list(self._tarefas_finalizando)
        for tarefa in tarefas_ativas:
            if tarefa is not None and self._tarefa_esta_rodando(tarefa):
                tarefa.wait(2000)
        if hasattr(self, "pagina_painel") and self.pagina_painel is not None:
            self.pagina_painel.painel.desconectar_sinais()
        if hasattr(self, "pagina_dados") and self.pagina_dados is not None:
            self.pagina_dados.encerrar_recursos()
        if hasattr(self, "pagina_navegacao") and self.pagina_navegacao is not None:
            self.pagina_navegacao.encerrar_recursos()
        if hasattr(self, "pagina_betas") and self.pagina_betas is not None:
            self.pagina_betas.encerrar_recursos()
        if hasattr(self, "pagina_traducoes") and self.pagina_traducoes is not None:
            self.pagina_traducoes.encerrar_recursos()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Intercepta o fechamento da janela para verificar modificações."""
        self._forcar_consolidacao_dados_pendente()
        if hasattr(self, "historico") and self.historico:
            self.historico.flush_diario_pendente()

        if self._forcar_fechamento:
            self._encerrar_recursos_janela()
            if self._servidor_mcp_compartilhado and self.servidor_mcp is not None:
                self.servidor_mcp.definir_croqui_ativo("", croqui_aberto=False)
            else:
                self.encerrar_servidor_mcp()
            event.accept()
            return

        if self._salvando:
            self._fechar_apos_salvar = True
            self._mostrar_modal_espera("Finalizando salvamento...")
            event.ignore()
            return

        if not self.historico.obter_pilha().isClean():
            resposta = confirmar_acao(
                self,
                "Sair do Editor",
                "Existem modificações não salvas. Deseja salvar antes de sair?",
                botoes=BotaoPadrao.Save | BotaoPadrao.Discard | BotaoPadrao.Cancel,
            )

            if resposta == BotaoPadrao.Save:
                self._fechar_apos_salvar = True
                self.salvar_croqui()
                self._mostrar_modal_espera("Finalizando salvamento...")
                event.ignore()
            elif resposta == BotaoPadrao.Discard:
                self._descartar_diario_pendente()
                self._encerrar_recursos_janela()
                self.encerrar_servidor_mcp()
                event.accept()
                self.janela_fechada.emit(self)
            else:
                event.ignore()
        else:
            self._descartar_diario_pendente()
            self._encerrar_recursos_janela()
            self.encerrar_servidor_mcp()
            event.accept()
            self.janela_fechada.emit(self)

    def iniciar_servidor_mcp(
        self,
        porta_preferencial: int | None = None,
        diretorio_sessao: Path | None = None,
        iniciar_rede: bool = True,
        aguardar_pronto: bool = True,
    ) -> Any:
        """Inicializa (se necessário) o servidor MCP local e registra as ferramentas ativas."""
        from editor.mcp.despachante import DespachanteQt
        from editor.mcp.servidor import ServidorMCP

        if self.servidor_mcp is None:
            if self.despachante_mcp is None:
                self.despachante_mcp = DespachanteQt(self)
            dir_alvo = (
                diretorio_sessao if diretorio_sessao is not None else self._diretorio_sessao_mcp
            )
            self.servidor_mcp = ServidorMCP(
                despachante=self.despachante_mcp,
                porta_preferencial=porta_preferencial,
                diretorio_sessao=dir_alvo,
            )
        else:
            self.despachante_mcp = getattr(self.servidor_mcp, "despachante", None)
        self._registrar_ferramentas_mcp()
        if self.croqui_model is not None:
            raiz = self.croqui_model.obter_croqui_readonly()
            id_croqui = str(getattr(raiz, "id", "") or "")
            caminho_db = (
                str(self.workspace.obter_caminho_database())
                if self.workspace and hasattr(self.workspace, "obter_caminho_database")
                else ""
            )
            self.servidor_mcp.definir_croqui_ativo(id_croqui, caminho_db, croqui_aberto=True)
        if iniciar_rede and not self.servidor_mcp.esta_ativo:
            self.servidor_mcp.iniciar(aguardar_pronto=aguardar_pronto)
        return self.servidor_mcp

    def _registrar_ferramentas_mcp(self) -> None:
        """Registra as ferramentas de comandos, visão e ciclo de vida no ServidorMCP."""
        if self.servidor_mcp is None or self.croqui_model is None or self.croqui_controller is None:
            return
        from editor.mcp.registro_ferramentas import registrar_catalogo_ferramentas_croqui

        registrar_catalogo_ferramentas_croqui(
            servidor=self.servidor_mcp,
            croqui_model=self.croqui_model,
            croqui_controller=self.croqui_controller,
            historico=self.historico,
            workspace=self.workspace,
            storage=self.storage,
            provedor_widget_alvo=self._obter_widget_alvo_mcp,
            provedor_selecao_atual=self._obter_selecao_mcp,
            callback_abrir_croqui=self._callback_abrir_croqui_mcp,
            provedor_publish_controller=self._obter_publish_controller_mcp,
            flags_experimentais=self.flags_experimentais,
        )

    def _obter_widget_alvo_mcp(self, alvo: str) -> QWidget | None:
        """Retorna o widget correspondente ao viewport solicitado pela ferramenta de captura."""
        if alvo == "painel":
            return self.pagina_painel.painel
        if alvo == "mapas":
            widget_mapa: QWidget | None = self.pagina_mapas.garantir_editor_criado()
            return widget_mapa
        if alvo == "navegacao":
            if not self.flags_experimentais.navegacao:
                return None
            widget_nav: QWidget | None = self.pagina_navegacao.garantir_editor_criado()
            return widget_nav
        if alvo == "imagens":
            return self.pagina_imagens.editor
        if alvo == "dados":
            return self.pagina_dados.editor_dados or self.pagina_dados
        if alvo == "traducoes":
            widget_trad: QWidget | None = self.pagina_traducoes.garantir_editor_criado()
            return widget_trad
        return self

    def _obter_selecao_mcp(self) -> dict[str, Any]:
        """Retorna a página ativa e o caminho selecionado na árvore de dados."""
        mapa_paginas = {
            0: "painel",
            1: "dados",
            2: "imagens",
            3: "mapas",
            4: "navegacao",
            5: "betas",
            6: "historico",
            7: "traducoes",
        }
        pagina = mapa_paginas.get(self.stack.currentIndex(), "dados")
        caminho = ""
        if (
            self.pagina_dados.tem_editor_instanciado()
            and self.pagina_dados.editor_dados
            and hasattr(self.pagina_dados.editor_dados, "obter_caminho_no_selecionado")
        ):
            caminho = self.pagina_dados.editor_dados.obter_caminho_no_selecionado() or ""
        return {"pagina": pagina, "caminho": caminho}

    def _garantir_servidor_mcp_para_painel_ia(self) -> tuple[int, bool]:
        """Garante o servidor MCP ativo e retorna `(porta, ativo)` para a aba MCP embutida."""
        from editor.mcp.sessao import obter_porta_primaria_ativa

        servidor = self.iniciar_servidor_mcp(iniciar_rede=self._iniciar_rede_mcp)
        return obter_porta_primaria_ativa(
            porta_fallback=servidor.porta if servidor.esta_ativo else None,
            diretorio_base=servidor.diretorio_sessao,
        )

    def _exibir_conexao_mcp(self) -> None:
        """Garante que o servidor MCP está ativo e exibe o diálogo de configuração para agentes."""
        from editor.mcp.sessao import obter_porta_primaria_ativa
        from editor.views.dialogos.dialogo_conexao_mcp import DialogoConexaoMcp

        servidor = self.iniciar_servidor_mcp(iniciar_rede=True)
        porta_exibida, ativo = obter_porta_primaria_ativa(
            porta_fallback=servidor.porta if servidor.esta_ativo else None,
            diretorio_base=servidor.diretorio_sessao,
        )
        dialogo = DialogoConexaoMcp(
            porta=porta_exibida,
            servidor_ativo=ativo,
            dir_sessao=servidor.diretorio_sessao,
            parent=self,
        )
        dialogo.exec()

    def encerrar_servidor_mcp(self) -> None:
        """Encerra o servidor MCP local se estiver em execução."""
        if self.servidor_mcp is not None:
            self.servidor_mcp.parar()
            self.servidor_mcp = None

    def _mostrar_modal_espera(self, mensagem: str = "Aguarde...") -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QProgressDialog

        if not self.dlg_espera:
            self.dlg_espera = QProgressDialog(mensagem, "", 0, 0, self)
            self.dlg_espera.setWindowTitle("Aguarde")
            self.dlg_espera.setWindowModality(Qt.WindowModality.WindowModal)
            self.dlg_espera.setCancelButton(None)
        else:
            self.dlg_espera.setLabelText(mensagem)
        self.dlg_espera.show()

    def _precisa_salvar_para_servidor_celular(self) -> bool:
        """Verifica se há modificações não salvas no histórico ou artefatos de compilação ausentes."""
        if not self.workspace:
            return False
        pasta_compilado = self.workspace.obter_pasta_servidor_celular()
        return (
            not self.historico.obter_pilha().isClean()
            or not (pasta_compilado / "indice.binarypb").is_file()
            or not (pasta_compilado / "catalogo.db").is_file()
        )

    def _ao_detectar_inatividade_celular(self) -> None:
        """Salva automaticamente por inatividade apenas quando houver mudanças não salvas ou artefatos ausentes."""
        if self._precisa_salvar_para_servidor_celular():
            self.salvar_croqui()

    def _exibir_conexao_celular(self) -> None:
        """Salva/compila se necessário e inicia o servidor para conexão com o celular."""
        if not self.workspace:
            exibir_aviso(
                self,
                "Aviso",
                "Abra um croqui antes de conectar ao celular.",
                etapa="editor.servidor_celular.abrir",
            )
            return

        if self._precisa_salvar_para_servidor_celular() and self.croqui_data:
            self.salvar_croqui(callback_sucesso=self._abrir_dialogo_conexao_celular)
            return

        self._abrir_dialogo_conexao_celular()

    def _abrir_dialogo_conexao_celular(self) -> None:
        """Inicia o servidor e exibe o diálogo de conexão com o celular."""
        if not self.workspace:
            return

        # Inicia o servidor se não estiver rodando
        if not self.servidor_celular:
            pasta_compilado = self.workspace.obter_pasta_servidor_celular()
            if not pasta_compilado.exists():
                pasta_compilado.mkdir(parents=True, exist_ok=True)

            jwt_supabase = None
            if self.auth:
                if hasattr(self.auth, "recuperar_token"):
                    jwt_supabase = self.auth.recuperar_token()
                elif hasattr(self.auth, "obter_sessao"):
                    sessao_usr = self.auth.obter_sessao()
                    if sessao_usr and hasattr(sessao_usr, "jwt_supabase"):
                        jwt_supabase = sessao_usr.jwt_supabase

            fabrica_celular = self.fabrica_servidor_celular or ServidorCelular
            self.servidor_celular = fabrica_celular(
                pasta_compilado,
                jwt_token=jwt_supabase,
                parent=self,
            )
            self.servidor_celular.dispositivo_conectado.connect(self._ao_celular_conectado)
            self.servidor_celular.iniciar()

        # Inicia o monitor de inatividade (10 segundos)
        if not self.monitor_inatividade:
            self.monitor_inatividade = MonitorInatividade(timeout_ms=10000, parent=self)
            self.monitor_inatividade.inatividade_detectada.connect(
                self._ao_detectar_inatividade_celular
            )
            inst = QApplication.instance()
            if inst:
                inst.installEventFilter(self.monitor_inatividade)
            self.monitor_inatividade.iniciar()

        # Reusamos a instância para manter o estado visual (ex: "Conectado!")
        if not self.dialogo_celular:
            fabrica_dialogo = self.fabrica_dialogo_celular or DialogoConexaoCelular
            self.dialogo_celular = fabrica_dialogo(self.servidor_celular, self)
            self.dialogo_celular.solicitar_encerrar.connect(self._encerrar_servidor_celular)

        # Sincroniza o estado visual com o estado real do servidor antes de mostrar
        if self.servidor_celular.conectado:
            self.dialogo_celular._ao_dispositivo_conectado()

        self.dialogo_celular.exec()

    def _ao_celular_conectado(self) -> None:
        """Atualiza o ícone da toolbar quando o celular conecta."""
        self.acao_celular.setIcon(Icones.obter_celular(conectado=True))

    def _encerrar_servidor_celular(self) -> None:
        """Para o servidor e limpa os recursos de conexão."""
        if self.servidor_celular:
            self.servidor_celular.parar()
            self.servidor_celular = None

        if self.monitor_inatividade:
            self.monitor_inatividade.parar()
            inst = QApplication.instance()
            if inst:
                inst.removeEventFilter(self.monitor_inatividade)
            self.monitor_inatividade = None

        if self.dialogo_celular:
            self.dialogo_celular.encerrar_tarefa()
            self.dialogo_celular.close()
        self.dialogo_celular = None
        self.acao_celular.setIcon(Icones.obter_celular(conectado=False))

    def _posicionar_label_salvamento(self) -> None:
        """Posiciona o indicador 'Salvando...' no canto inferior direito com margem de 20px."""
        if self.label_status_salvamento:
            margem = 20
            x = self.width() - self.label_status_salvamento.width() - margem
            y = self.height() - self.label_status_salvamento.height() - margem
            self.label_status_salvamento.move(x, y)

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        from editor.plataforma import aplicar_icone_janela_nativa

        aplicar_icone_janela_nativa(int(self.winId()), getattr(self, "_caminho_icone_janela", None))

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if self.label_status_salvamento and not self.label_status_salvamento.isHidden():
            self._posicionar_label_salvamento()

    def exibir_notificacao(self, mensagem: str) -> None:
        """Exibe uma notificação temporária no canto inferior direito."""
        toast = NotificacaoToast(mensagem, parent=self)
        toast.show()
        toast.posicionar_no_canto(self)

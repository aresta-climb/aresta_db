# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Coordenação por sessão de `JanelaPrincipal` para janelas independentes em segundo plano
(coleta de betas e geração de malha rodoviária), faixa de vínculo visual com o croqui,
pílulas clicáveis persistentes na barra superior e retenção segura de mutações durante salvamento.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from editor.core.configuracao_canal import obter_configuracao_canal
from editor.core.instancia_unica import ativar_janela_existente
from editor.plataforma import AdaptadorPlataforma, obter_adaptador_plataforma

EstadoTarefaBackground = Literal["selecao", "rodando", "concluido", "erro"]

_ESTILOS_PILULA: dict[EstadoTarefaBackground, str] = {
    "selecao": (
        "QPushButton { background-color: #eceff1; color: #37474f; border: 1px solid #cfd8dc; "
        "border-radius: 12px; padding: 3px 10px; font-size: 11px; font-weight: 600; }"
        "QPushButton:hover { background-color: #cfd8dc; }"
    ),
    "rodando": (
        "QPushButton { background-color: #e3f2fd; color: #1565c0; border: 1px solid #90caf9; "
        "border-radius: 12px; padding: 3px 10px; font-size: 11px; font-weight: 600; }"
        "QPushButton:hover { background-color: #bbdefb; }"
    ),
    "concluido": (
        "QPushButton { background-color: #e8f5e9; color: #2e7d32; border: 1px solid #a5d6a7; "
        "border-radius: 12px; padding: 3px 10px; font-size: 11px; font-weight: 600; }"
        "QPushButton:hover { background-color: #c8e6c9; }"
    ),
    "erro": (
        "QPushButton { background-color: #fff3e0; color: #e65100; border: 1px solid #ffcc80; "
        "border-radius: 12px; padding: 3px 10px; font-size: 11px; font-weight: 600; }"
        "QPushButton:hover { background-color: #ffe0b2; }"
    ),
}


@runtime_checkable
class JanelaEncerravelCooperativamente(Protocol):
    """Protocolo opcional para janelas secundárias que cancelam/aguardam threads ao fechar o croqui."""

    def encerrar_cooperativamente(self) -> None: ...


def formatar_titulo_janela_background(
    titulo_base: str,
    nome_croqui: str = "",
    subtitulo: str = "",
) -> str:
    """Formata o título da janela secundária prefixando `[Croqui]` ou `[Croqui • Pico]`."""
    croqui_limpo = nome_croqui.strip()
    sub_limpo = subtitulo.strip()
    if croqui_limpo and sub_limpo:
        return f"[{croqui_limpo} • {sub_limpo}] {titulo_base}"
    if croqui_limpo:
        return f"[{croqui_limpo}] {titulo_base}"
    return titulo_base


def configurar_janela_independente_top_level(
    janela: QWidget,
    caminho_icone: Path | str | None = None,
) -> Path:
    """
    Remove owner/parent da janela e aplica `Qt.WindowType.Window` + ícone da aplicação para que
    ela possa ir para trás da `JanelaPrincipal` e minimizar independentemente no SO.
    """
    icone_resolvido = (
        Path(caminho_icone)
        if caminho_icone is not None
        else obter_configuracao_canal().obter_caminho_icone_aplicacao()
    )
    janela.setParent(None, Qt.WindowType.Window)
    janela.setWindowIcon(QIcon(str(icone_resolvido)))
    return icone_resolvido


def reforcar_icone_nativo_janela(
    janela: QWidget,
    caminho_icone: Path | str | None = None,
    adaptador_plataforma: AdaptadorPlataforma | None = None,
) -> None:
    """Reforça o ícone nativo (`WM_SETICON` no Win32) ao exibir uma janela top-level independente."""
    adaptador = adaptador_plataforma or obter_adaptador_plataforma()
    adaptador.aplicar_icone_janela_nativa(int(janela.winId()), caminho_icone)


class FaixaVinculoCroqui(QWidget):
    """
    Cabeçalho compacto exibido no topo das janelas independentes para identificar a qual
    croqui/pico a tarefa pertence e permitir focar a `JanelaPrincipal` correspondente.
    """

    def __init__(
        self,
        nome_croqui: str,
        subtitulo: str = "",
        ao_focar_editor: Callable[[], Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("faixa_vinculo_croqui")
        self.setStyleSheet(
            "#faixa_vinculo_croqui { background-color: #f0f4f8; border: 1px solid #d9e2ec; "
            "border-radius: 6px; }"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(8)

        self.label_contexto = QLabel(self)
        self.label_contexto.setWordWrap(True)
        self.label_contexto.setStyleSheet("color: #243b53; font-size: 11px; font-weight: 600;")
        layout.addWidget(self.label_contexto, stretch=1)

        self.btn_focar_editor: QPushButton | None = None
        if ao_focar_editor is not None:
            btn = QPushButton("Ir para o Editor ↗", self)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton { background-color: #ffffff; color: #1565c0; border: 1px solid #90caf9; "
                "border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: 600; }"
                "QPushButton:hover { background-color: #e3f2fd; }"
            )
            btn.clicked.connect(ao_focar_editor)
            layout.addWidget(btn)
            self.btn_focar_editor = btn

        self.atualizar_contexto(nome_croqui, subtitulo)

    def atualizar_contexto(self, nome_croqui: str, subtitulo: str = "") -> None:
        """Atualiza o texto do vínculo com o nome do croqui e subtítulo opcional (ex.: nome do Pico)."""
        croqui_txt = nome_croqui.strip() or "Croqui atual"
        sub_txt = subtitulo.strip()
        texto = f"📘 Croqui: {croqui_txt} • ⛰️ {sub_txt}" if sub_txt else f"📘 Croqui: {croqui_txt}"
        self.label_contexto.setText(texto)


@dataclass
class _EntradaTarefaBackground:
    chave: str
    janela: QWidget
    pilula: QPushButton
    estado: EstadoTarefaBackground


class GerenciadorTarefasBackground(QObject):
    """
    Orquestrador 1:1 de uma `JanelaPrincipal` para janelas independentes de tarefas em background,
    garantindo instância única por chave, pílulas clicáveis persistentes até o fechamento da janela
    e fila segura de mutações enquanto `_salvando` estiver ativo.
    """

    visibilidade_pilulas_alterada = Signal(bool)

    def __init__(
        self,
        janela_dona: QWidget,
        esta_salvando: Callable[[], bool] | None = None,
        ao_notificar: Callable[[str], None] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent if parent is not None else janela_dona)
        self.janela_dona = janela_dona
        self._esta_salvando = esta_salvando
        self._ao_notificar = ao_notificar
        self._tarefas: dict[str, _EntradaTarefaBackground] = {}
        self._mutacoes_pendentes: list[Callable[[], Any]] = []

        self.container_pilulas = QWidget(janela_dona)
        self.container_pilulas.setObjectName("container_pilulas_background")
        self.layout_pilulas = QHBoxLayout(self.container_pilulas)
        self.layout_pilulas.setContentsMargins(4, 0, 6, 0)
        self.layout_pilulas.setSpacing(6)
        self.container_pilulas.hide()

    def possui_tarefas_abertas(self) -> bool:
        """Retorna True se houver ao menos uma janela secundária registrada neste croqui."""
        return bool(self._tarefas)

    def obter_janela_tarefa(self, chave: str) -> QWidget | None:
        """Retorna a janela secundária ativa associada à `chave`, ou None."""
        entrada = self._tarefas.get(chave)
        return entrada.janela if entrada is not None else None

    def obter_pilula_tarefa(self, chave: str) -> QPushButton | None:
        """Retorna o botão-pílula na barra superior associado à `chave`, ou None."""
        entrada = self._tarefas.get(chave)
        return entrada.pilula if entrada is not None else None

    def focar_janela_dona(self) -> bool:
        """Restaura e traz para o primeiro plano a `JanelaPrincipal` dona deste gerenciador."""
        return ativar_janela_existente(self.janela_dona)

    def focar_janela_tarefa(self, chave: str) -> bool:
        """Restaura (se minimizada), exibe e traz para a frente a janela secundária de `chave`."""
        entrada = self._tarefas.get(chave)
        if entrada is None:
            return False
        entrada.janela.show()
        return ativar_janela_existente(entrada.janela)

    def abrir_ou_focar_tarefa(
        self,
        chave: str,
        fabrica_janela: Callable[[], QWidget],
        texto_pilula_inicial: str,
        estado_inicial: EstadoTarefaBackground = "rodando",
    ) -> tuple[QWidget, bool]:
        """
        Se `chave` já estiver aberta nesta `JanelaPrincipal`, foca a janela existente e retorna
        `(janela, False)`. Caso contrário, instancia via `fabrica_janela`, cria a pílula clicável
        na barra superior, exibe a janela e retorna `(janela, True)`.
        """
        existente = self._tarefas.get(chave)
        if existente is not None:
            self.focar_janela_tarefa(chave)
            return existente.janela, False

        pilula = QPushButton(texto_pilula_inicial, self.container_pilulas)
        pilula.setCursor(Qt.CursorShape.PointingHandCursor)
        pilula.setToolTip("Clique para trazer a janela de processamento para a frente")
        pilula.setStyleSheet(_ESTILOS_PILULA[estado_inicial])
        pilula.clicked.connect(lambda: self.focar_janela_tarefa(chave))
        self.layout_pilulas.addWidget(pilula)
        self.container_pilulas.show()
        self.visibilidade_pilulas_alterada.emit(True)

        janela = fabrica_janela()
        self._tarefas[chave] = _EntradaTarefaBackground(
            chave=chave,
            janela=janela,
            pilula=pilula,
            estado=estado_inicial,
        )
        janela.show()
        ativar_janela_existente(janela)
        return janela, True

    def atualizar_pilula(
        self,
        chave: str,
        texto: str,
        estado: EstadoTarefaBackground,
    ) -> None:
        """Atualiza o texto e o estilo visual da pílula mantendo-a visível até a janela fechar."""
        entrada = self._tarefas.get(chave)
        if entrada is None:
            return
        entrada.estado = estado
        entrada.pilula.setText(texto)
        entrada.pilula.setStyleSheet(_ESTILOS_PILULA[estado])

    def notificar(self, mensagem: str) -> None:
        """Dispara notificação transitória (Toast) na `JanelaPrincipal` quando configurada."""
        if self._ao_notificar is not None:
            self._ao_notificar(mensagem)

    def remover_tarefa(self, chave: str) -> None:
        """Remove o registro e a pílula da tarefa quando sua janela secundária é fechada."""
        entrada = self._tarefas.pop(chave, None)
        if entrada is None:
            return
        self.layout_pilulas.removeWidget(entrada.pilula)
        entrada.pilula.hide()
        entrada.pilula.setParent(None)
        entrada.pilula.deleteLater()
        if not self._tarefas:
            self.container_pilulas.hide()
            self.visibilidade_pilulas_alterada.emit(False)

    def executar_ou_agendar_mutacao(self, mutacao: Callable[[], Any]) -> None:
        """
        Executa `mutacao()` imediatamente na thread principal ou a retém em fila FIFO caso a
        `JanelaPrincipal` esteja no meio de um salvamento assíncrono (`_salvando == True`).
        """
        if self._esta_salvando is not None and self._esta_salvando():
            self._mutacoes_pendentes.append(mutacao)
            return
        mutacao()

    def drenar_mutacoes_pendentes(self) -> None:
        """Executa na ordem original as mutações retidas assim que o salvamento concluir."""
        while self._mutacoes_pendentes:
            if self._esta_salvando is not None and self._esta_salvando():
                return
            proxima = self._mutacoes_pendentes.pop(0)
            proxima()

    def encerrar_tudo(self) -> None:
        """
        Descarta mutações retidas e encerra cooperativamente todas as janelas secundárias e
        respectivas pílulas associadas a esta `JanelaPrincipal`.
        """
        self._mutacoes_pendentes.clear()
        for chave, entrada in list(self._tarefas.items()):
            if isinstance(entrada.janela, JanelaEncerravelCooperativamente):
                entrada.janela.encerrar_cooperativamente()
            else:
                entrada.janela.close()
            self.remover_tarefa(chave)

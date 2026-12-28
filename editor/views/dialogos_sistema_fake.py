# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de Fake determinístico em memória para diálogos modais Qt
(`QMessageBox`, `QFileDialog`, `QColorDialog`, `QInputDialog`, `QDesktopServices.openUrl`).

Segue o Princípio V do `AGENTS.md` (Fidelidade de Produção e Fakes Determinísticos).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from editor.views.dialogos_mensagem import BotaoPadrao
from editor.views.dialogos_sistema import definir_provedor_dialogos_sistema


@dataclass(frozen=True)
class RegistroMensagemDialogo:
    """Registra uma mensagem modal exibida via `dialogos_mensagem` durante o teste."""

    tipo: str
    titulo: str
    mensagem: str
    botoes: Any | None = None
    botao_padrao: Any | None = None


@dataclass(frozen=True)
class RegistroSelecaoArquivo:
    """Registra uma solicitação de seleção de arquivo(s)."""

    titulo: str
    diretorio: str
    filtro: str
    multiplo: bool


class ProvedorDialogosSistemaFake:
    """
    Fake determinístico em memória compatível com `ProvedorDialogosSistema`.

    Permite enfileirar respostas FIFO (arquivos, cores, inteiros, textos, itens e
    botões de `QMessageBox`) e inspecionar todas as chamadas realizadas pela UI.
    """

    def __init__(self) -> None:
        self._fila_arquivo: deque[tuple[str, str]] = deque()
        self._fila_arquivos: deque[tuple[list[str], str]] = deque()
        self._fila_cor: deque[QColor] = deque()
        self._fila_inteiro: deque[tuple[int, bool]] = deque()
        self._fila_texto: deque[tuple[str, bool]] = deque()
        self._fila_item: deque[tuple[str, bool]] = deque()
        self._fila_confirmacao: deque[Any] = deque()
        self._fila_aviso: deque[Any] = deque()
        self._fila_erro: deque[Any] = deque()
        self._fila_informacao: deque[Any] = deque()
        self._retorno_abrir_url: bool = True

        self.erros: list[RegistroMensagemDialogo] = []
        self.avisos: list[RegistroMensagemDialogo] = []
        self.informacoes: list[RegistroMensagemDialogo] = []
        self.confirmacoes: list[RegistroMensagemDialogo] = []
        self.urls_abertas: list[str] = []
        self.arquivos_solicitados: list[RegistroSelecaoArquivo] = []
        self.cores_solicitadas: list[tuple[QColor, str]] = []
        self.inteiros_solicitados: list[tuple[str, str, int, int, int]] = []
        self.textos_solicitados: list[tuple[str, str, str]] = []
        self.itens_solicitados: list[tuple[str, str, list[str]]] = []

    def enfileirar_arquivo_abrir(self, caminho: str, filtro: str = "") -> None:
        """Agenda a próxima resposta de `selecionar_arquivo_abrir`."""
        self._fila_arquivo.append((caminho, filtro))

    def enfileirar_arquivos_abrir(self, caminhos: Sequence[str], filtro: str = "") -> None:
        """Agenda a próxima resposta de `selecionar_arquivos_abrir`."""
        self._fila_arquivos.append((list(caminhos), filtro))

    def enfileirar_cor(self, cor: QColor | str) -> None:
        """Agenda a próxima cor retornada por `selecionar_cor`."""
        self._fila_cor.append(cor if isinstance(cor, QColor) else QColor(cor))

    def enfileirar_inteiro(self, valor: int, ok: bool = True) -> None:
        """Agenda a próxima resposta de `solicitar_inteiro`."""
        self._fila_inteiro.append((valor, ok))

    def enfileirar_texto(self, texto: str, ok: bool = True) -> None:
        """Agenda a próxima resposta de `solicitar_texto`."""
        self._fila_texto.append((texto, ok))

    def enfileirar_item(self, item: str, ok: bool = True) -> None:
        """Agenda a próxima resposta de `solicitar_item`."""
        self._fila_item.append((item, ok))

    def enfileirar_confirmacao(self, botao: Any) -> None:
        """Agenda o próximo botão retornado por `confirmar_acao`."""
        self._fila_confirmacao.append(botao)

    def enfileirar_aviso(self, botao: Any) -> None:
        """Agenda o próximo botão retornado por `exibir_aviso`."""
        self._fila_aviso.append(botao)

    def enfileirar_erro(self, botao: Any) -> None:
        """Agenda o próximo botão retornado por `exibir_erro`."""
        self._fila_erro.append(botao)

    def enfileirar_informacao(self, botao: Any) -> None:
        """Agenda o próximo botão retornado por `exibir_informacao`."""
        self._fila_informacao.append(botao)

    def configurar_retorno_abrir_url(self, sucesso: bool) -> None:
        """Define o valor booleano retornado por `abrir_url`."""
        self._retorno_abrir_url = sucesso

    def selecionar_arquivo_abrir(
        self,
        pai: QWidget | None,
        titulo: str,
        diretorio: str = "",
        filtro: str = "",
    ) -> tuple[str, str]:
        del pai
        self.arquivos_solicitados.append(
            RegistroSelecaoArquivo(
                titulo=titulo, diretorio=diretorio, filtro=filtro, multiplo=False
            )
        )
        return self._fila_arquivo.popleft() if self._fila_arquivo else ("", "")

    def selecionar_arquivos_abrir(
        self,
        pai: QWidget | None,
        titulo: str,
        diretorio: str = "",
        filtro: str = "",
    ) -> tuple[list[str], str]:
        del pai
        self.arquivos_solicitados.append(
            RegistroSelecaoArquivo(titulo=titulo, diretorio=diretorio, filtro=filtro, multiplo=True)
        )
        return self._fila_arquivos.popleft() if self._fila_arquivos else ([], "")

    def selecionar_cor(
        self,
        cor_inicial: QColor,
        pai: QWidget | None = None,
        titulo: str = "",
    ) -> QColor:
        del pai
        self.cores_solicitadas.append((QColor(cor_inicial), titulo))
        return self._fila_cor.popleft() if self._fila_cor else QColor()

    def solicitar_inteiro(
        self,
        pai: QWidget | None,
        titulo: str,
        rotulo: str,
        valor: int = 0,
        minimo: int = -2147483647,
        maximo: int = 2147483647,
        passo: int = 1,
    ) -> tuple[int, bool]:
        del pai, passo
        self.inteiros_solicitados.append((titulo, rotulo, valor, minimo, maximo))
        return self._fila_inteiro.popleft() if self._fila_inteiro else (valor, False)

    def solicitar_texto(
        self,
        pai: QWidget | None,
        titulo: str,
        rotulo: str,
        texto: str = "",
    ) -> tuple[str, bool]:
        del pai
        self.textos_solicitados.append((titulo, rotulo, texto))
        return self._fila_texto.popleft() if self._fila_texto else (texto, False)

    def solicitar_item(
        self,
        pai: QWidget | None,
        titulo: str,
        rotulo: str,
        itens: Sequence[str],
        atual: int = 0,
        editavel: bool = True,
    ) -> tuple[str, bool]:
        del pai, atual, editavel
        self.itens_solicitados.append((titulo, rotulo, list(itens)))
        return self._fila_item.popleft() if self._fila_item else ("", False)

    def abrir_url(self, url: QUrl | str) -> bool:
        texto = url.toString() if isinstance(url, QUrl) else str(url)
        self.urls_abertas.append(texto)
        return self._retorno_abrir_url

    def exibir_erro(self, pai: QWidget | None, titulo: str, mensagem: str) -> Any:
        del pai
        self.erros.append(RegistroMensagemDialogo(tipo="erro", titulo=titulo, mensagem=mensagem))
        return self._fila_erro.popleft() if self._fila_erro else BotaoPadrao.Ok

    def exibir_aviso(
        self,
        pai: QWidget | None,
        titulo: str,
        mensagem: str,
        *,
        botoes: Any | None = None,
        botao_padrao: Any | None = None,
    ) -> Any:
        del pai
        self.avisos.append(
            RegistroMensagemDialogo(
                tipo="aviso",
                titulo=titulo,
                mensagem=mensagem,
                botoes=botoes,
                botao_padrao=botao_padrao,
            )
        )
        return self._fila_aviso.popleft() if self._fila_aviso else BotaoPadrao.Ok

    def exibir_informacao(self, pai: QWidget | None, titulo: str, mensagem: str) -> Any:
        del pai
        self.informacoes.append(
            RegistroMensagemDialogo(tipo="informacao", titulo=titulo, mensagem=mensagem)
        )
        return self._fila_informacao.popleft() if self._fila_informacao else BotaoPadrao.Ok

    def confirmar_acao(
        self,
        pai: QWidget | None,
        titulo: str,
        mensagem: str,
        *,
        botoes: Any,
        botao_padrao: Any,
    ) -> Any:
        del pai
        self.confirmacoes.append(
            RegistroMensagemDialogo(
                tipo="confirmacao",
                titulo=titulo,
                mensagem=mensagem,
                botoes=botoes,
                botao_padrao=botao_padrao,
            )
        )
        return self._fila_confirmacao.popleft() if self._fila_confirmacao else BotaoPadrao.No


@contextmanager
def usar_dialogos_sistema_fake(
    provedor: ProvedorDialogosSistemaFake | None = None,
) -> Iterator[ProvedorDialogosSistemaFake]:
    """Instala um `ProvedorDialogosSistemaFake` durante o bloco e restaura o provedor anterior."""
    fake = provedor if provedor is not None else ProvedorDialogosSistemaFake()
    anterior = definir_provedor_dialogos_sistema(fake)
    try:
        yield fake
    finally:
        definir_provedor_dialogos_sistema(anterior)

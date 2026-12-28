# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Funil centralizado de diálogos modais nativos do sistema operacional (`QFileDialog`,
`QColorDialog`, `QInputDialog`, `QDesktopServices.openUrl`) e gancho de provedor
substituível para `dialogos_mensagem.py` (`QMessageBox`).

Permite injetar um provedor determinístico em memória (`ProvedorDialogosSistemaFake`)
nos testes de interface sem `unittest.mock` nem `monkeypatch.setattr`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Protocol

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import QColorDialog, QFileDialog, QInputDialog, QWidget


class ProvedorDialogosSistema(Protocol):
    """Contrato canônico de diálogos nativos e abertura de URLs do Editor Aresta."""

    def selecionar_arquivo_abrir(
        self,
        pai: QWidget | None,
        titulo: str,
        diretorio: str = "",
        filtro: str = "",
    ) -> tuple[str, str]:
        """Seleciona um único arquivo para abertura."""
        ...

    def selecionar_arquivos_abrir(
        self,
        pai: QWidget | None,
        titulo: str,
        diretorio: str = "",
        filtro: str = "",
    ) -> tuple[list[str], str]:
        """Seleciona múltiplos arquivos para abertura."""
        ...

    def selecionar_cor(
        self,
        cor_inicial: QColor,
        pai: QWidget | None = None,
        titulo: str = "",
    ) -> QColor:
        """Seleciona uma cor a partir de uma cor inicial."""
        ...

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
        """Solicita um valor inteiro ao usuário."""
        ...

    def solicitar_texto(
        self,
        pai: QWidget | None,
        titulo: str,
        rotulo: str,
        texto: str = "",
    ) -> tuple[str, bool]:
        """Solicita um texto curto ao usuário."""
        ...

    def solicitar_item(
        self,
        pai: QWidget | None,
        titulo: str,
        rotulo: str,
        itens: Sequence[str],
        atual: int = 0,
        editavel: bool = True,
    ) -> tuple[str, bool]:
        """Solicita a seleção de um item de uma lista."""
        ...

    def abrir_url(self, url: QUrl | str) -> bool:
        """Abre uma URL externa no navegador ou aplicativo do sistema."""
        ...

    def exibir_erro(self, pai: QWidget | None, titulo: str, mensagem: str) -> Any:
        """Exibe diálogo modal de erro."""
        ...

    def exibir_aviso(
        self,
        pai: QWidget | None,
        titulo: str,
        mensagem: str,
        *,
        botoes: Any | None = None,
        botao_padrao: Any | None = None,
    ) -> Any:
        """Exibe diálogo modal de aviso."""
        ...

    def exibir_informacao(self, pai: QWidget | None, titulo: str, mensagem: str) -> Any:
        """Exibe diálogo modal informativo."""
        ...

    def confirmar_acao(
        self,
        pai: QWidget | None,
        titulo: str,
        mensagem: str,
        *,
        botoes: Any,
        botao_padrao: Any,
    ) -> Any:
        """Solicita confirmação explícita de ação ao usuário."""
        ...


class ProvedorDialogosSistemaQt:
    """Implementação de produção delegando diretamente aos diálogos nativos do PySide6."""

    def __init__(
        self,
        *,
        fn_abrir_arquivo: Callable[..., tuple[str, str]] = QFileDialog.getOpenFileName,
        fn_abrir_arquivos: Callable[..., tuple[list[str], str]] = QFileDialog.getOpenFileNames,
        fn_escolher_cor: Callable[..., QColor] = QColorDialog.getColor,
        fn_pedir_inteiro: Callable[..., tuple[int, bool]] = QInputDialog.getInt,
        fn_pedir_texto: Callable[..., tuple[str, bool]] = QInputDialog.getText,
        fn_pedir_item: Callable[..., tuple[str, bool]] = QInputDialog.getItem,
        fn_abrir_url: Callable[[QUrl], bool] = QDesktopServices.openUrl,
    ) -> None:
        self._fn_abrir_arquivo = fn_abrir_arquivo
        self._fn_abrir_arquivos = fn_abrir_arquivos
        self._fn_escolher_cor = fn_escolher_cor
        self._fn_pedir_inteiro = fn_pedir_inteiro
        self._fn_pedir_texto = fn_pedir_texto
        self._fn_pedir_item = fn_pedir_item
        self._fn_abrir_url = fn_abrir_url

    def selecionar_arquivo_abrir(
        self,
        pai: QWidget | None,
        titulo: str,
        diretorio: str = "",
        filtro: str = "",
    ) -> tuple[str, str]:
        return self._fn_abrir_arquivo(pai, titulo, diretorio, filtro)

    def selecionar_arquivos_abrir(
        self,
        pai: QWidget | None,
        titulo: str,
        diretorio: str = "",
        filtro: str = "",
    ) -> tuple[list[str], str]:
        return self._fn_abrir_arquivos(pai, titulo, diretorio, filtro)

    def selecionar_cor(
        self,
        cor_inicial: QColor,
        pai: QWidget | None = None,
        titulo: str = "",
    ) -> QColor:
        return self._fn_escolher_cor(cor_inicial, pai, titulo)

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
        return self._fn_pedir_inteiro(pai, titulo, rotulo, valor, minimo, maximo, passo)

    def solicitar_texto(
        self,
        pai: QWidget | None,
        titulo: str,
        rotulo: str,
        texto: str = "",
    ) -> tuple[str, bool]:
        return self._fn_pedir_texto(pai, titulo, rotulo, text=texto)

    def solicitar_item(
        self,
        pai: QWidget | None,
        titulo: str,
        rotulo: str,
        itens: Sequence[str],
        atual: int = 0,
        editavel: bool = True,
    ) -> tuple[str, bool]:
        return self._fn_pedir_item(pai, titulo, rotulo, list(itens), atual, editavel)

    def abrir_url(self, url: QUrl | str) -> bool:
        qurl = url if isinstance(url, QUrl) else QUrl(str(url))
        return bool(self._fn_abrir_url(qurl))


_provedor_padrao = ProvedorDialogosSistemaQt()
_provedor_customizado: ProvedorDialogosSistema | None = None


def definir_provedor_dialogos_sistema(
    provedor: ProvedorDialogosSistema | None,
) -> ProvedorDialogosSistema | None:
    """Instala ou limpa o provedor customizado de diálogos do sistema, retornando o anterior."""
    global _provedor_customizado
    anterior = _provedor_customizado
    _provedor_customizado = provedor
    return anterior


def obter_provedor_dialogos_sistema_customizado() -> ProvedorDialogosSistema | None:
    """Retorna o provedor customizado ativo (em testes) ou None no modo produção padrão."""
    return _provedor_customizado


def obter_provedor_dialogos_sistema() -> ProvedorDialogosSistema | ProvedorDialogosSistemaQt:
    """Retorna o provedor ativo para diálogos de arquivo, cor, entrada e URL."""
    return _provedor_customizado if _provedor_customizado is not None else _provedor_padrao


def selecionar_arquivo_abrir(
    pai: QWidget | None,
    titulo: str,
    diretorio: str = "",
    filtro: str = "",
) -> tuple[str, str]:
    """Abre o seletor de arquivo único delegando ao provedor ativo."""
    return obter_provedor_dialogos_sistema().selecionar_arquivo_abrir(
        pai, titulo, diretorio, filtro
    )


def selecionar_arquivos_abrir(
    pai: QWidget | None,
    titulo: str,
    diretorio: str = "",
    filtro: str = "",
) -> tuple[list[str], str]:
    """Abre o seletor de múltiplos arquivos delegando ao provedor ativo."""
    return obter_provedor_dialogos_sistema().selecionar_arquivos_abrir(
        pai, titulo, diretorio, filtro
    )


def selecionar_cor(
    cor_inicial: QColor,
    pai: QWidget | None = None,
    titulo: str = "",
) -> QColor:
    """Abre o seletor de cor delegando ao provedor ativo."""
    return obter_provedor_dialogos_sistema().selecionar_cor(cor_inicial, pai, titulo)


def solicitar_inteiro(
    pai: QWidget | None,
    titulo: str,
    rotulo: str,
    valor: int = 0,
    minimo: int = -2147483647,
    maximo: int = 2147483647,
    passo: int = 1,
) -> tuple[int, bool]:
    """Solicita um valor inteiro delegando ao provedor ativo."""
    return obter_provedor_dialogos_sistema().solicitar_inteiro(
        pai, titulo, rotulo, valor, minimo, maximo, passo
    )


def solicitar_texto(
    pai: QWidget | None,
    titulo: str,
    rotulo: str,
    texto: str = "",
) -> tuple[str, bool]:
    """Solicita um texto livre delegando ao provedor ativo."""
    return obter_provedor_dialogos_sistema().solicitar_texto(pai, titulo, rotulo, texto)


def solicitar_item(
    pai: QWidget | None,
    titulo: str,
    rotulo: str,
    itens: Sequence[str],
    atual: int = 0,
    editavel: bool = True,
) -> tuple[str, bool]:
    """Solicita a seleção de um item de lista delegando ao provedor ativo."""
    return obter_provedor_dialogos_sistema().solicitar_item(
        pai, titulo, rotulo, itens, atual, editavel
    )


def abrir_url(url: QUrl | str) -> bool:
    """Abre uma URL externa no navegador do sistema delegando ao provedor ativo."""
    return obter_provedor_dialogos_sistema().abrir_url(url)

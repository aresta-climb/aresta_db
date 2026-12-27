# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de Fakes determinísticos para a fronteira desktop Qt, feed Appcast XML,
Sparkle e cofre Keychain do macOS (`editor.plataforma.macos.integracao`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class JanelaMacOSFake:
    """Dublê determinístico de `QWidget` para validação de elevação de janela no macOS."""

    chamadas_show_normal: int = 0
    chamadas_raise: int = 0
    chamadas_activate_window: int = 0

    def showNormal(self) -> None:
        self.chamadas_show_normal += 1

    def raise_(self) -> None:
        self.chamadas_raise += 1

    def activateWindow(self) -> None:
        self.chamadas_activate_window += 1


@dataclass
class ProvedorDesktopMacOSFake:
    """Dublê determinístico em memória para desktopFileName, janela ativa e AppDataLocation no macOS."""

    janela_ativa: JanelaMacOSFake | None = None
    diretorio_appdata: str = "/Users/usuario/Library/Application Support/EditorAresta"
    erro_desktop_file: Exception | None = None
    erro_janela_ativa: Exception | None = None
    desktop_file_names: list[str] = field(default_factory=list)

    def definir_desktop_file_name(self, identificador_app: str) -> None:
        if self.erro_desktop_file is not None:
            raise self.erro_desktop_file
        self.desktop_file_names.append(identificador_app)

    def obter_janela_ativa(self) -> Any | None:
        if self.erro_janela_ativa is not None:
            raise self.erro_janela_ativa
        return self.janela_ativa

    def obter_diretorio_appdata_qt(self) -> str:
        return self.diretorio_appdata


@dataclass
class ProvedorFeedAppcastMacOSFake:
    """Dublê determinístico em memória para download do feed XML Appcast (Sparkle)."""

    conteudo_xml: bytes = b"<rss><channel></channel></rss>"
    erro: Exception | None = None
    requisicoes: list[tuple[str, str, float]] = field(default_factory=list)

    def baixar_feed_xml(self, url: str, *, user_agent: str, timeout: float) -> bytes:
        self.requisicoes.append((url, user_agent, timeout))
        if self.erro is not None:
            raise self.erro
        return self.conteudo_xml


@dataclass
class ProvedorKeyringMacOSFake:
    """Dublê determinístico em memória para consulta e instalação do Keychain no macOS."""

    backend_inicial_operacional: bool = True
    falhar_consulta: bool = False
    falhar_instalacao: bool = False
    backends_instalados: list[str] = field(default_factory=list)

    def backend_atual_eh_operacional(self) -> bool:
        if self.falhar_consulta:
            raise RuntimeError("Falha determinística ao consultar keyring macOS")
        return self.backend_inicial_operacional

    def instalar_macos_keyring(self) -> Any:
        if self.falhar_instalacao:
            raise RuntimeError("Falha determinística ao instalar macOS.Keyring")
        self.backends_instalados.append("macOS.Keyring")
        self.backend_inicial_operacional = True
        return "macOS.Keyring"

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de Fakes determinísticos para a fronteira desktop Qt, HTTP
e cofre de credenciais (PortalKeyring, SecretService, KWallet) do Linux.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class JanelaLinuxFake:
    """Dublê determinístico de `QWidget` para validação de elevação de janela no Linux."""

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
class ProvedorDesktopLinuxFake:
    """Dublê determinístico em memória para identidade `.desktop` e janela ativa Qt no Linux."""

    janela_ativa: JanelaLinuxFake | None = None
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


@dataclass
class RespostaHttpLinuxFake:
    """Dublê determinístico de `requests.Response` para consulta de `version.json`."""

    status_code: int = 200
    payload_json: dict[str, Any] = field(default_factory=dict)
    erro_json: Exception | None = None

    def json(self) -> dict[str, Any]:
        if self.erro_json is not None:
            raise self.erro_json
        return dict(self.payload_json)


@dataclass
class ProvedorHttpLinuxFake:
    """Dublê determinístico em memória para requisições GET da checagem de atualizações no Linux."""

    resposta: RespostaHttpLinuxFake = field(default_factory=RespostaHttpLinuxFake)
    erro: Exception | None = None
    requisicoes: list[tuple[str, float]] = field(default_factory=list)

    def obter(self, url: str, *, timeout: float) -> RespostaHttpLinuxFake:
        self.requisicoes.append((url, timeout))
        if self.erro is not None:
            raise self.erro
        return self.resposta


@dataclass
class PortalChaveiroAtivoFake:
    """Dublê determinístico de uma instância ativa de `PortalKeyring`."""

    chave_mestra: bytes = b"1" * 32
    erro_chave_mestra: Exception | None = None
    consultas_chave_mestra: int = 0

    def get_master_key(self) -> bytes:
        self.consultas_chave_mestra += 1
        if self.erro_chave_mestra is not None:
            raise self.erro_chave_mestra
        return self.chave_mestra


@dataclass
class ProvedorKeyringLinuxFake:
    """Dublê determinístico em memória para descoberta e configuração do cofre Linux."""

    portal_esta_disponivel: bool = False
    erro_portal_disponivel: Exception | None = None
    portal_ativo_inicial: PortalChaveiroAtivoFake | None = None
    portal_a_instalar: PortalChaveiroAtivoFake = field(default_factory=PortalChaveiroAtivoFake)
    erro_instalar_portal: Exception | None = None
    backend_inicial_operacional: bool = True
    erro_consulta_backend: Exception | None = None
    erro_secret_service: Exception | None = None
    erro_kwallet: Exception | None = None
    portais_instalados: list[Path] = field(default_factory=list)
    backends_instalados: list[str] = field(default_factory=list)

    def portal_disponivel(self) -> bool:
        if self.erro_portal_disponivel is not None:
            raise self.erro_portal_disponivel
        return self.portal_esta_disponivel

    def obter_portal_ativo(self) -> Any | None:
        return self.portal_ativo_inicial

    def instalar_portal_keyring(self, caminho_cofre: Path) -> Any:
        if self.erro_instalar_portal is not None:
            raise self.erro_instalar_portal
        self.portais_instalados.append(caminho_cofre)
        self.portal_ativo_inicial = self.portal_a_instalar
        return self.portal_a_instalar

    def backend_atual_eh_operacional(self) -> bool:
        if self.erro_consulta_backend is not None:
            raise self.erro_consulta_backend
        return self.backend_inicial_operacional

    def instalar_secret_service(self) -> Any:
        if self.erro_secret_service is not None:
            raise self.erro_secret_service
        self.backends_instalados.append("SecretService")
        self.backend_inicial_operacional = True
        return "SecretService"

    def instalar_kwallet(self) -> Any:
        if self.erro_kwallet is not None:
            raise self.erro_kwallet
        self.backends_instalados.append("KWallet")
        self.backend_inicial_operacional = True
        return "KWallet"

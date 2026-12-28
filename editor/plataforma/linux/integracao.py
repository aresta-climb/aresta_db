# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca utilitária para integração com o ambiente de desktop Linux (XDG e Flatpak).
Implementa o AdaptadorLinux conforme o protocolo AdaptadorPlataforma.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Protocol

from editor.core.registro_log import obter_logger
from editor.plataforma.contrato import (
    AdaptadorPlataforma,
    ResultadoAtualizacao,
    StatusAtualizacao,
)

log = obter_logger("plataforma.linux")


class ProvedorDesktopLinux(Protocol):
    """Contrato para operações de identidade `.desktop` e elevação de janela Qt no Linux."""

    def definir_desktop_file_name(self, identificador_app: str) -> None:
        """Define o nome do arquivo `.desktop` no `QGuiApplication`."""
        ...

    def obter_janela_ativa(self) -> Any | None:
        """Retorna a janela ativa da aplicação Qt, quando existir."""
        ...


class ProvedorHttpLinux(Protocol):
    """Contrato para consulta HTTP do manifesto remoto de versão do canal Linux Flatpak."""

    def obter(self, url: str, *, timeout: float) -> Any:
        """Executa uma requisição HTTP GET e retorna objeto com `status_code` e `.json()`."""
        ...


class ProvedorKeyringLinux(Protocol):
    """Contrato para consulta e instalação dos backends de cofre de credenciais no Linux."""

    def portal_disponivel(self) -> bool:
        """Indica se o `PortalKeyring` (XDG Desktop Portal Secret) está disponível."""
        ...

    def obter_portal_ativo(self) -> Any | None:
        """Retorna a instância ativa de `PortalKeyring`, ou `None` se outro backend estiver ativo."""
        ...

    def instalar_portal_keyring(self, caminho_cofre: Path) -> Any:
        """Instala e retorna um novo `PortalKeyring` apontando para `caminho_cofre`."""
        ...

    def backend_atual_eh_operacional(self) -> bool:
        """Retorna True quando o backend atual do `keyring` não é o backend `fail`."""
        ...

    def instalar_secret_service(self) -> Any:
        """Instala e retorna o backend `SecretService.Keyring`."""
        ...

    def instalar_kwallet(self) -> Any:
        """Instala e retorna o backend `kwallet.DBusKeyring`."""
        ...


class _ProvedorDesktopLinuxQt:
    """Implementação de produção sobre PySide6 para identidade e foco de janela no Linux."""

    def definir_desktop_file_name(self, identificador_app: str) -> None:
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.setDesktopFileName(identificador_app)

    def obter_janela_ativa(self) -> Any | None:
        from PySide6.QtWidgets import QApplication

        return QApplication.activeWindow()


class _ProvedorHttpRequests:
    """Implementação de produção para consulta de versão remota via `requests`."""

    def obter(self, url: str, *, timeout: float) -> Any:
        import requests

        return requests.get(url, timeout=timeout)


class _ProvedorKeyringLinuxSistema:
    """Implementação de produção do provedor de cofre Linux (Portal, SecretService e KWallet)."""

    def portal_disponivel(self) -> bool:
        from editor.plataforma.linux.portal_keyring import PortalKeyring

        return PortalKeyring.is_available()

    def obter_portal_ativo(self) -> Any | None:
        import keyring

        from editor.plataforma.linux.portal_keyring import PortalKeyring

        backend_atual = keyring.get_keyring()
        return backend_atual if isinstance(backend_atual, PortalKeyring) else None

    def instalar_portal_keyring(self, caminho_cofre: Path) -> Any:
        import keyring

        from editor.plataforma.linux.portal_keyring import PortalKeyring

        instancia = PortalKeyring(storage_path=caminho_cofre)
        keyring.set_keyring(instancia)
        return instancia

    def backend_atual_eh_operacional(self) -> bool:
        import keyring
        from keyring.backends import fail

        return not isinstance(keyring.get_keyring(), fail.Keyring)

    def instalar_secret_service(self) -> Any:
        import keyring
        from keyring.backends import SecretService

        instancia = SecretService.Keyring()  # type: ignore[no-untyped-call]
        keyring.set_keyring(instancia)
        return instancia

    def instalar_kwallet(self) -> Any:
        import keyring
        from keyring.backends import kwallet

        instancia = kwallet.DBusKeyring()  # type: ignore[no-untyped-call]
        keyring.set_keyring(instancia)
        return instancia


class AdaptadorLinux(AdaptadorPlataforma):
    """Adaptador de integração nativa com o sistema operacional Linux."""

    URL_VERSAO_PADRAO: str = "https://serving.arestaclimb.com/flatpak/version.json"

    def __init__(
        self,
        *,
        versao_atual: str | None = None,
        url_versao: str | None = None,
        provedor_desktop: ProvedorDesktopLinux | None = None,
        provedor_http: ProvedorHttpLinux | None = None,
        provedor_keyring: ProvedorKeyringLinux | None = None,
    ) -> None:
        self._versao_atual: str | None = versao_atual
        self._url_versao: str = url_versao or self.URL_VERSAO_PADRAO
        self._provedor_desktop: ProvedorDesktopLinux = provedor_desktop or _ProvedorDesktopLinuxQt()
        self._provedor_http: ProvedorHttpLinux = provedor_http or _ProvedorHttpRequests()
        self._provedor_keyring: ProvedorKeyringLinux = (
            provedor_keyring or _ProvedorKeyringLinuxSistema()
        )

    def configurar_ambiente_plataforma(self) -> None:
        """Configura variáveis de ambiente do subsistema gráfico antes da inicialização do Qt."""
        # Suprime avisos e erros diagnósticos não-críticos de parse de keysyms (ex: dead_hamza) no libxkbcommon
        os.environ.setdefault("XKB_LOG_LEVEL", "critical")

    def configurar_presenca_barra_de_tarefas(
        self,
        identificador_janela: int,
        caminho_icone: Path | str | None = None,
    ) -> bool:
        """No Linux, a barra de tarefas é gerida nativamente pelo compositor/WM."""
        _ = (identificador_janela, caminho_icone)
        return True

    def configurar_identidade_processo(
        self,
        identificador_app: str,
        nome_exibicao: str = "",
        caminho_icone: Path | str | None = None,
    ) -> bool:
        """Configura o nome do arquivo desktop no QGuiApplication para o shell Linux."""
        _ = (nome_exibicao, caminho_icone)
        try:
            self._provedor_desktop.definir_desktop_file_name(identificador_app)
            return True
        except Exception as exc:
            log.warning("Falha ao configurar identidade do processo Linux: %s", exc)
            return False

    def aplicar_icone_janela_nativa(
        self,
        identificador_janela: int,
        caminho_icone: Path | str | None = None,
    ) -> bool:
        """No Linux, o ícone da janela é gerido pelo QIcon / arquivo .desktop."""
        _ = (identificador_janela, caminho_icone)
        return True

    def trazer_janela_para_frente(self, identificador_janela: int) -> bool:
        """Restaura e eleva a janela via APIs padrão do Qt."""
        _ = identificador_janela
        try:
            janela = self._provedor_desktop.obter_janela_ativa()
            if janela is not None:
                janela.showNormal()
                janela.raise_()
                janela.activateWindow()
            return True
        except Exception as exc:
            log.warning("Falha ao trazer janela para frente no Linux: %s", exc)
            return False

    def obter_diretorio_dados_usuario(self) -> Path:
        """Retorna o diretório canônico XDG ($XDG_DATA_HOME/EditorAresta ou ~/.local/share/EditorAresta)."""
        xdg_data = os.environ.get("XDG_DATA_HOME")
        if xdg_data:
            return Path(xdg_data) / "EditorAresta"
        return Path.home() / ".local" / "share" / "EditorAresta"

    def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
        """
        Consulta o endpoint remoto version.json para verificar se há atualizações
        disponíveis ou obrigatórias para o canal Linux Flatpak.
        """
        from packaging.version import parse as parse_version

        from editor.core.version import VERSION

        versao_local = self._versao_atual or VERSION
        try:
            resposta = self._provedor_http.obter(self._url_versao, timeout=3)
            if resposta.status_code != 200:
                log.warning(
                    "Falha ao consultar versão remota no Linux: HTTP %d", resposta.status_code
                )
                return ResultadoAtualizacao(status=StatusAtualizacao.ERRO_CHECAGEM)
            dados = resposta.json()
            versao_remota = str(dados.get("versao", "")).strip()
            obrigatoria = bool(dados.get("obrigatoria", False))
            if not versao_remota:
                return ResultadoAtualizacao(status=StatusAtualizacao.ERRO_CHECAGEM)

            if parse_version(versao_remota) > parse_version(versao_local):
                status = (
                    StatusAtualizacao.ATUALIZACAO_OBRIGATORIA
                    if obrigatoria
                    else StatusAtualizacao.ATUALIZACAO_DISPONIVEL
                )
                return ResultadoAtualizacao(
                    status=status,
                    versao_disponivel=versao_remota,
                    mensagem=dados.get("mensagem"),
                )
            return ResultadoAtualizacao(status=StatusAtualizacao.SEM_ATUALIZACAO)
        except Exception as exc:
            log.warning("Erro ao verificar atualizações no Linux: %s", exc)
            return ResultadoAtualizacao(status=StatusAtualizacao.ERRO_CHECAGEM)

    def solicitar_instalacao_atualizacao(
        self, resultado: ResultadoAtualizacao | None = None
    ) -> bool:
        """No Linux/Flatpak, o ciclo de vida e updates ocorrem fora do aplicativo."""
        _ = resultado
        return False

    def obter_nome_icone_preferencial(self) -> str:
        """Retorna o nome do arquivo de ícone nativo prioritário para o Linux (.png)."""
        return "logo_app.png"

    def configurar_cofre_credenciais(self) -> bool:
        """Garante a seleção do PortalKeyring ou SecretService/KWallet no Linux, retornando True se operacional."""
        try:
            if self._provedor_keyring.portal_disponivel():
                portal_ativo = self._provedor_keyring.obter_portal_ativo()
                if portal_ativo is None:
                    caminho_cofre = self.obter_diretorio_dados_usuario() / "keyring.enc"
                    portal_ativo = self._provedor_keyring.instalar_portal_keyring(caminho_cofre)
                    log.info(
                        "Cofre de credenciais configurado com PortalKeyring em: %s", caminho_cofre
                    )

                try:
                    portal_ativo.get_master_key()
                    return True
                except Exception as exc:
                    log.warning(
                        "PortalKeyring presente, mas chaveiro trancado ou inacessível: %s", exc
                    )
                    return False
            else:
                log.debug("PortalKeyring indisponível no ambiente atual.")
        except Exception as exc:
            log.warning("Falha ao inicializar PortalKeyring: %s", exc)

        try:
            if self._provedor_keyring.backend_atual_eh_operacional():
                log.info("Usando backend de keyring padrão operacional no Linux.")
                return True
        except Exception as exc:
            log.warning("Falha ao consultar backend de keyring padrão no Linux: %s", exc)
            return False

        try:
            self._provedor_keyring.instalar_secret_service()
            log.info("Cofre de credenciais configurado com SecretService")
            return True
        except Exception as exc:
            log.warning("SecretService indisponível no Linux: %s", exc)

        try:
            self._provedor_keyring.instalar_kwallet()
            log.info("Cofre de credenciais configurado com KWallet")
            return True
        except Exception as exc:
            log.warning("KWallet indisponível no Linux: %s", exc)

        return False

    def normalizar_caminho_estendido(self, caminho: Path | str) -> str:
        """Em sistemas POSIX Linux, resolve e retorna o caminho absoluto canônico."""
        if not caminho:
            return ""
        return str(Path(caminho).resolve())

    def validar_dependencias_nativas(self) -> list[str]:
        """Linux não requer bindings nativos extras além das dependências padrão verificadas no smoke test."""
        return []

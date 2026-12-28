# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca utilitária para integração com o macOS (Cocoa / Apple Silicon).
Implementa o AdaptadorMacOS conforme o protocolo AdaptadorPlataforma.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from PySide6.QtCore import QStandardPaths

from editor.core.registro_log import obter_logger
from editor.plataforma.contrato import (
    AdaptadorPlataforma,
    ResultadoAtualizacao,
    StatusAtualizacao,
)

log = obter_logger("plataforma.macos")


class ProvedorDesktopMacOS(Protocol):
    """Contrato para identidade de processo, elevação de janela e AppDataLocation no macOS."""

    def definir_desktop_file_name(self, identificador_app: str) -> None:
        """Define o identificador de aplicativo no `QGuiApplication`."""
        ...

    def obter_janela_ativa(self) -> Any | None:
        """Retorna a janela ativa da aplicação Qt, quando existir."""
        ...

    def obter_diretorio_appdata_qt(self) -> str:
        """Retorna o caminho gravável `AppDataLocation` informado pelo Qt."""
        ...


class ProvedorFeedAppcastMacOS(Protocol):
    """Contrato para download do feed XML Appcast (Sparkle) no macOS."""

    def baixar_feed_xml(self, url: str, *, user_agent: str, timeout: float) -> bytes:
        """Baixa e retorna os bytes brutos do feed XML Appcast."""
        ...


class ProvedorKeyringMacOS(Protocol):
    """Contrato para consulta e instalação do backend `macOS.Keyring`."""

    def backend_atual_eh_operacional(self) -> bool:
        """Retorna True quando o backend de keyring ativo não é o backend `fail`."""
        ...

    def instalar_macos_keyring(self) -> Any:
        """Instala e retorna o backend nativo `macOS.Keyring`."""
        ...


class _ProvedorDesktopMacOSQt:
    """Implementação de produção sobre PySide6 para o ambiente macOS."""

    def definir_desktop_file_name(self, identificador_app: str) -> None:
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.setDesktopFileName(identificador_app)

    def obter_janela_ativa(self) -> Any | None:
        from PySide6.QtWidgets import QApplication

        return QApplication.activeWindow()

    def obter_diretorio_appdata_qt(self) -> str:
        return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)


class _ProvedorFeedAppcastUrllib:
    """Implementação de produção para download do feed Appcast XML via `urllib.request`."""

    def baixar_feed_xml(self, url: str, *, user_agent: str, timeout: float) -> bytes:
        import urllib.request

        requisicao = urllib.request.Request(url, headers={"User-Agent": user_agent})
        with urllib.request.urlopen(requisicao, timeout=timeout) as resposta:
            return bytes(resposta.read())


class _ProvedorKeyringMacOSSistema:
    """Implementação de produção do provedor de cofre macOS usando `keyring`."""

    def backend_atual_eh_operacional(self) -> bool:
        import keyring
        from keyring.backends import fail

        return not isinstance(keyring.get_keyring(), fail.Keyring)

    def instalar_macos_keyring(self) -> Any:
        import keyring
        from keyring.backends import macOS

        instancia = macOS.Keyring()  # type: ignore[no-untyped-call]
        keyring.set_keyring(instancia)
        return instancia


def _verificar_sparkle_padrao() -> bool:
    """Invoca a ponte padrão do Sparkle Framework no macOS."""
    from editor.plataforma.macos.sparkle import solicitar_verificacao_sparkle

    return bool(solicitar_verificacao_sparkle())


class AdaptadorMacOS(AdaptadorPlataforma):
    """Adaptador de integração nativa com o sistema operacional macOS."""

    URL_FEED_PADRAO: str = "https://serving.arestaclimb.com/editor-macos/appcast.xml"

    def __init__(
        self,
        versao_atual: str | None = None,
        url_feed: str | None = None,
        *,
        provedor_desktop: ProvedorDesktopMacOS | None = None,
        provedor_feed: ProvedorFeedAppcastMacOS | None = None,
        provedor_keyring: ProvedorKeyringMacOS | None = None,
        verificador_sparkle: Callable[[], bool] | None = None,
    ) -> None:
        self._versao_atual: str | None = versao_atual
        self._url_feed: str = url_feed or self.URL_FEED_PADRAO
        self._provedor_desktop: ProvedorDesktopMacOS = provedor_desktop or _ProvedorDesktopMacOSQt()
        self._provedor_feed: ProvedorFeedAppcastMacOS = (
            provedor_feed or _ProvedorFeedAppcastUrllib()
        )
        self._provedor_keyring: ProvedorKeyringMacOS = (
            provedor_keyring or _ProvedorKeyringMacOSSistema()
        )
        self._verificador_sparkle: Callable[[], bool] = (
            verificador_sparkle or _verificar_sparkle_padrao
        )

    def configurar_ambiente_plataforma(self) -> None:
        """Configura variáveis de ambiente do subsistema gráfico antes da inicialização do Qt."""
        pass

    def configurar_presenca_barra_de_tarefas(
        self,
        identificador_janela: int,
        caminho_icone: Path | str | None = None,
    ) -> bool:
        """No macOS, a presença na Dock e alternador é gerenciada nativamente pelo sistema operacional."""
        _ = (identificador_janela, caminho_icone)
        return True

    def configurar_identidade_processo(
        self,
        identificador_app: str,
        nome_exibicao: str = "",
        caminho_icone: Path | str | None = None,
    ) -> bool:
        """Configura a identidade de aplicação no shell do sistema operacional."""
        _ = (nome_exibicao, caminho_icone)
        try:
            self._provedor_desktop.definir_desktop_file_name(identificador_app)
            return True
        except Exception as exc:
            log.warning("Falha ao definir desktopFileName no macOS: %s", exc)
            return False

    def aplicar_icone_janela_nativa(
        self,
        identificador_janela: int,
        caminho_icone: Path | str | None = None,
    ) -> bool:
        """No macOS, o ícone na Dock e janelas é gerido pelo bundle / QIcon."""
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
            log.warning("Falha ao ativar janela no macOS: %s", exc)
            return False

    def obter_diretorio_dados_usuario(self) -> Path:
        """
        Retorna o diretório canônico de dados do usuário no macOS
        (~/Library/Application Support/EditorAresta).
        """
        caminho_appdata = self._provedor_desktop.obter_diretorio_appdata_qt()
        if not caminho_appdata:
            return Path.home() / "Library" / "Application Support" / "EditorAresta"
        return Path(caminho_appdata)

    def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
        """
        Consulta o feed XML de atualizações do macOS (Sparkle Framework) no Cloudflare R2.
        Compara a versão remota com a local e reporta ATUALIZACAO_OBRIGATORIA quando houver
        versão crítica pendente.
        """
        try:
            import re
            import xml.etree.ElementTree as ET

            from editor.core.version import VERSION

            versao_local = self._versao_atual or VERSION
            conteudo_xml = self._provedor_feed.baixar_feed_xml(
                self._url_feed,
                user_agent=f"EditorAresta/{versao_local}",
                timeout=2.0,
            )

            raiz = ET.fromstring(conteudo_xml)
            canal = raiz.find("channel")
            if canal is None:
                return ResultadoAtualizacao(status=StatusAtualizacao.SEM_ATUALIZACAO)

            item = canal.find("item")
            if item is None:
                return ResultadoAtualizacao(status=StatusAtualizacao.SEM_ATUALIZACAO)

            enclosure = item.find("enclosure")
            if enclosure is None:
                return ResultadoAtualizacao(status=StatusAtualizacao.SEM_ATUALIZACAO)

            versao_remota = None
            for chave, valor in enclosure.attrib.items():
                if chave.endswith("version"):
                    versao_remota = valor
                    break

            if not versao_remota:
                return ResultadoAtualizacao(status=StatusAtualizacao.SEM_ATUALIZACAO)

            numeros_remoto = tuple(map(int, re.findall(r"\d+", versao_remota))) or (0,)
            numeros_local = tuple(map(int, re.findall(r"\d+", versao_local))) or (0,)

            if numeros_remoto > numeros_local:
                tem_critico = any(filho.tag.endswith("criticalUpdate") for filho in item)
                status = (
                    StatusAtualizacao.ATUALIZACAO_OBRIGATORIA
                    if tem_critico
                    else StatusAtualizacao.ATUALIZACAO_DISPONIVEL
                )
                return ResultadoAtualizacao(
                    status=status,
                    versao_disponivel=versao_remota,
                    mensagem="Nova versão do Editor Aresta disponível para macOS.",
                )

            return ResultadoAtualizacao(status=StatusAtualizacao.SEM_ATUALIZACAO)
        except Exception as exc:
            log.warning("Falha ao verificar atualizações no macOS: %s", exc)
            return ResultadoAtualizacao(status=StatusAtualizacao.SEM_ATUALIZACAO)

    def solicitar_instalacao_atualizacao(
        self, resultado: ResultadoAtualizacao | None = None
    ) -> bool:
        """Dispara a instalação da atualização no macOS via Sparkle Framework."""
        _ = resultado
        try:
            return bool(self._verificador_sparkle())
        except Exception as exc:
            log.warning("Falha ao solicitar verificação Sparkle no macOS: %s", exc)
            return False

    def obter_nome_icone_preferencial(self) -> str:
        """Retorna o nome do arquivo de ícone nativo prioritário para o macOS (.icns)."""
        return "logo.icns"

    def configurar_cofre_credenciais(self) -> bool:
        """Garante a seleção do Keychain no macOS para contornar limitações do PyInstaller."""
        try:
            if self._provedor_keyring.backend_atual_eh_operacional():
                return True
        except Exception as exc:
            log.warning("Falha ao inspecionar backend padrão do keyring no macOS: %s", exc)
            return False

        try:
            self._provedor_keyring.instalar_macos_keyring()
            return True
        except Exception as exc:
            log.warning("Falha ao configurar Keyring macOS: %s", exc)
            return False

    def normalizar_caminho_estendido(self, caminho: Path | str) -> str:
        """Em sistemas POSIX macOS, resolve e retorna o caminho absoluto canônico."""
        if not caminho:
            return ""
        return str(Path(caminho).resolve())

    def validar_dependencias_nativas(self) -> list[str]:
        """macOS não requer bindings nativos extras além das dependências padrão verificadas no smoke test."""
        return []

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Serviço autônomo para gerenciamento de atualizações via Microsoft Store no Windows.
Utiliza a API WinRT StoreContext para consulta assíncrona e instalação in-app.
"""

import sys
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from editor.plataforma.contrato import ResultadoAtualizacao, StatusAtualizacao


def obter_pacote_atual() -> Any:
    """
    Tenta obter o objeto Package.current via WinRT no Windows.
    Retorna o pacote ou levanta OSError/ImportError em ambiente não-Windows ou sem identidade de pacote.
    """
    if sys.platform != "win32":
        raise OSError(15700, "Ambiente não-Windows: identidade de pacote MSIX não suportada.")
    try:
        from winrt.windows.applicationmodel import Package

        return Package.current
    except Exception as e:
        raise OSError(15700, f"Processo sem identidade de pacote: {e}")


def obter_contexto_loja() -> Any:
    """
    Obtém a instância padrão de StoreContext via WinRT no Windows.
    """
    if sys.platform != "win32":
        raise OSError(15700, "Ambiente não-Windows: StoreContext não suportado.")
    try:
        from winrt.windows.services.store import StoreContext

        return StoreContext.get_default()
    except Exception as e:
        raise OSError(15700, f"Falha ao obter StoreContext: {e}")


class ServicoLoja:
    """
    Serviço autônomo (Library-First) para gerenciamento de atualizações via Microsoft Store.
    Fornece verificação assíncrona, estratégia híbrida de instalação e bypass em dev.
    """

    ID_PRODUTO_PADRAO = "9N6CQNH78WN8"  # ID oficial do produto na Microsoft Store

    def __init__(self, id_produto: str | None = None) -> None:
        self.id_produto: str = id_produto or self.ID_PRODUTO_PADRAO

    def possui_identidade_pacote(self) -> bool:
        """
        Verifica se o processo atual está executando dentro de um pacote MSIX com identidade.
        """
        try:
            pacote = obter_pacote_atual()
            return pacote is not None and hasattr(pacote, "id") and bool(pacote.id.name)
        except Exception as exc:
            from editor.core.registro_log import obter_logger

            obter_logger("servico_loja").warning("Pacote MSIX não detectado: %s", exc)
            return False

    def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
        """
        Consulta a Microsoft Store por atualizações disponíveis.
        Se executado fora da Store (ex: ambiente dev), retorna status NAO_APLICAVEL.
        """
        if not self.possui_identidade_pacote():
            return ResultadoAtualizacao(
                status=StatusAtualizacao.NAO_APLICAVEL,
                mensagem="Executando fora do ambiente Microsoft Store (bypass ativo).",
            )

        try:
            contexto = obter_contexto_loja()
            if hasattr(contexto, "get_app_and_optional_store_package_updates"):
                updates = contexto.get_app_and_optional_store_package_updates()
            elif hasattr(contexto, "get_app_and_optional_store_package_updates_async"):
                updates = contexto.get_app_and_optional_store_package_updates_async()
            else:
                updates = []

            if not updates:
                return ResultadoAtualizacao(
                    status=StatusAtualizacao.SEM_ATUALIZACAO,
                    mensagem="O aplicativo está na versão mais recente.",
                )

            eh_obrigatoria = any(getattr(u, "is_mandatory", False) for u in updates)
            primeiro_update = updates[0]

            versao_str = None
            try:
                pkg_version = primeiro_update.package.id.version
                versao_str = f"{pkg_version.major}.{pkg_version.minor}.{pkg_version.build}.{pkg_version.revision}"
            except Exception as exc_ver:
                from editor.core.registro_log import obter_logger

                obter_logger("servico_loja").warning(
                    "Falha ao ler versão do pacote na Microsoft Store: %s", exc_ver
                )

            status = (
                StatusAtualizacao.ATUALIZACAO_OBRIGATORIA
                if eh_obrigatoria
                else StatusAtualizacao.ATUALIZACAO_DISPONIVEL
            )

            return ResultadoAtualizacao(
                status=status,
                versao_disponivel=versao_str,
                mensagem="Nova versão disponível na Microsoft Store.",
                pacotes_atualizacao=list(updates),
            )

        except Exception as e:
            from editor.core.telemetria import reportar_erro

            reportar_erro(
                e,
                etapa="microsoft_store_verificar_atualizacao",
                mensagem="Erro ao consultar atualizações na Microsoft Store",
            )
            return ResultadoAtualizacao(
                status=StatusAtualizacao.ERRO_CHECAGEM,
                mensagem=f"Erro ao consultar a Microsoft Store: {e!s}",
            )

    def solicitar_instalacao_atualizacao(
        self, resultado: ResultadoAtualizacao | None = None, parent_hwnd: Any = None
    ) -> bool:
        """
        Executa a instalação da atualização adotando a estratégia híbrida:
        1. Tenta acionar a UI in-app nativa via WinRT (RequestDownloadAndInstallStorePackageUpdatesAsync).
        2. Se falhar ou não estiver disponível, faz o fallback abrindo o protocolo ms-windows-store://.
        """
        try:
            pacotes = resultado.pacotes_atualizacao if resultado else []
            if not pacotes:
                res = self.verificar_atualizacoes_disponiveis()
                pacotes = res.pacotes_atualizacao

            if pacotes:
                contexto = obter_contexto_loja()
                if hasattr(contexto, "request_download_and_install_store_package_updates"):
                    contexto.request_download_and_install_store_package_updates(pacotes)
                    return True
                elif hasattr(contexto, "request_download_and_install_store_package_updates_async"):
                    contexto.request_download_and_install_store_package_updates_async(pacotes)
                    return True

            return self.abrir_pagina_na_loja()
        except Exception as exc_inst:
            from editor.core.registro_log import obter_logger

            obter_logger("servico_loja").warning(
                "Falha ao instalar atualização diretamente pela Store; abrindo página: %s",
                exc_inst,
            )
            return self.abrir_pagina_na_loja()

    def abrir_pagina_na_loja(self, id_produto: str | None = None) -> bool:
        """
        Abre a página do produto diretamente na Microsoft Store via protocolo URI e comanda o encerramento do app.
        """
        pid = id_produto or self.id_produto
        url_loja = f"ms-windows-store://pdp/?ProductId={pid}"
        aberto = QDesktopServices.openUrl(QUrl(url_loja))
        QApplication.quit()
        return aberto

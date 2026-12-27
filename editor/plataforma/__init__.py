# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca de integração nativa e abstração de plataforma do Editor Aresta.
Fornece uma fachada agnóstica para serviços específicos do sistema operacional (Windows, Linux, macOS).
"""

import sys
from pathlib import Path

from editor.plataforma.contrato import (
    AdaptadorPlataforma,
    ResultadoAtualizacao,
    StatusAtualizacao,
)

__all__ = [
    "AdaptadorPlataforma",
    "ResultadoAtualizacao",
    "StatusAtualizacao",
    "aplicar_icone_janela_nativa",
    "configurar_ambiente_plataforma",
    "configurar_cofre_credenciais",
    "configurar_identidade_processo",
    "configurar_presenca_barra_de_tarefas",
    "definir_adaptador_plataforma",
    "limpar_cache_adaptadores_plataforma",
    "normalizar_caminho_estendido",
    "obter_adaptador_plataforma",
    "obter_diretorio_dados_usuario",
    "obter_identificador_plataforma",
    "obter_nome_icone_preferencial",
    "solicitar_instalacao_atualizacao",
    "trazer_janela_para_frente",
    "validar_dependencias_nativas",
    "verificar_atualizacoes_disponiveis",
]


class _AdaptadorPadraoFallback:
    """Adaptador padrão neutro para ambientes de testes ou plataformas genéricas."""

    def configurar_ambiente_plataforma(self) -> None:
        pass

    def configurar_presenca_barra_de_tarefas(
        self,
        identificador_janela: int,
        caminho_icone: Path | str | None = None,
    ) -> bool:
        _ = (identificador_janela, caminho_icone)
        return True

    def configurar_identidade_processo(
        self,
        identificador_app: str,
        nome_exibicao: str = "",
        caminho_icone: Path | str | None = None,
    ) -> bool:
        _ = (identificador_app, nome_exibicao, caminho_icone)
        return True

    def aplicar_icone_janela_nativa(
        self,
        identificador_janela: int,
        caminho_icone: Path | str | None = None,
    ) -> bool:
        _ = (identificador_janela, caminho_icone)
        return True

    def trazer_janela_para_frente(self, identificador_janela: int) -> bool:
        _ = identificador_janela
        return True

    def obter_diretorio_dados_usuario(self) -> Path:
        return Path.home() / ".local" / "share" / "EditorAresta"

    def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
        return ResultadoAtualizacao(status=StatusAtualizacao.NAO_APLICAVEL)

    def solicitar_instalacao_atualizacao(
        self, resultado: ResultadoAtualizacao | None = None
    ) -> bool:
        _ = resultado
        return False

    def obter_nome_icone_preferencial(self) -> str:
        return "logo_app.png"

    def configurar_cofre_credenciais(self) -> bool:
        return False

    def normalizar_caminho_estendido(self, caminho: Path | str) -> str:
        if not caminho:
            return ""
        return str(Path(caminho).resolve())

    def validar_dependencias_nativas(self) -> list[str]:
        return []


_ADAPTADORES_POR_PLATAFORMA: dict[str, AdaptadorPlataforma] = {}
_ADAPTADOR_SOBRESCRITO: AdaptadorPlataforma | None = None


def definir_adaptador_plataforma(
    adaptador: AdaptadorPlataforma | None,
) -> AdaptadorPlataforma | None:
    """
    Sobrescreve o adaptador retornado por `obter_adaptador_plataforma()` quando não há
    plataforma explícita informada. Passe `None` para restaurar a resolução automática.
    Retorna a sobrescrita anterior.
    """
    global _ADAPTADOR_SOBRESCRITO
    anterior = _ADAPTADOR_SOBRESCRITO
    _ADAPTADOR_SOBRESCRITO = adaptador
    return anterior


def limpar_cache_adaptadores_plataforma() -> None:
    """Limpa o cache interno de instâncias de adaptadores de plataforma."""
    _ADAPTADORES_POR_PLATAFORMA.clear()


def obter_identificador_plataforma() -> str:
    """Retorna o identificador canônico da plataforma em execução (`sys.platform`)."""
    return sys.platform


def obter_adaptador_plataforma(plataforma: str | None = None) -> AdaptadorPlataforma:
    """
    Retorna o adaptador concreto correspondente ao sistema operacional em execução
    (ou à `plataforma` informada explicitamente).
    Carrega sob demanda o módulo correspondente preservando o arranque rápido.
    """
    if plataforma is None and _ADAPTADOR_SOBRESCRITO is not None:
        return _ADAPTADOR_SOBRESCRITO

    identificador = sys.platform if plataforma is None else plataforma
    if identificador.startswith("win"):
        chave = "win32"
    elif identificador.startswith("linux"):
        chave = "linux"
    elif identificador == "darwin":
        chave = "darwin"
    else:
        chave = "padrao"

    if chave in _ADAPTADORES_POR_PLATAFORMA:
        return _ADAPTADORES_POR_PLATAFORMA[chave]

    adaptador: AdaptadorPlataforma
    if chave == "win32":
        from editor.plataforma.windows.integracao import AdaptadorWindows

        adaptador = AdaptadorWindows()
    elif chave == "linux":
        from editor.plataforma.linux.integracao import AdaptadorLinux

        adaptador = AdaptadorLinux()
    elif chave == "darwin":
        from editor.plataforma.macos.integracao import AdaptadorMacOS

        adaptador = AdaptadorMacOS()
    else:
        adaptador = _AdaptadorPadraoFallback()

    _ADAPTADORES_POR_PLATAFORMA[chave] = adaptador
    return adaptador


def configurar_ambiente_plataforma(*, plataforma: str | None = None) -> None:
    """Configura o ambiente do subsistema gráfico antes da criação da aplicação Qt."""
    obter_adaptador_plataforma(plataforma=plataforma).configurar_ambiente_plataforma()


def configurar_presenca_barra_de_tarefas(
    identificador_janela: int,
    caminho_icone: Path | str | None = None,
) -> bool:
    """Qualifica janelas sem bordas na barra de tarefas e alternador de janelas."""
    return obter_adaptador_plataforma().configurar_presenca_barra_de_tarefas(
        identificador_janela, caminho_icone=caminho_icone
    )


def configurar_identidade_processo(
    identificador_app: str,
    nome_exibicao: str = "",
    caminho_icone: Path | str | None = None,
) -> bool:
    """Configura o identificador explícito do processo e metadados visuais no sistema operacional."""
    return obter_adaptador_plataforma().configurar_identidade_processo(
        identificador_app,
        nome_exibicao=nome_exibicao,
        caminho_icone=caminho_icone,
    )


def aplicar_icone_janela_nativa(
    identificador_janela: int,
    caminho_icone: Path | str | None = None,
) -> bool:
    """Reforça o ícone nativo de uma janela de nível superior no sistema operacional."""
    return obter_adaptador_plataforma().aplicar_icone_janela_nativa(
        identificador_janela, caminho_icone=caminho_icone
    )


def trazer_janela_para_frente(identificador_janela: int) -> bool:
    """Traz uma janela para o primeiro plano da área de trabalho."""
    return obter_adaptador_plataforma().trazer_janela_para_frente(identificador_janela)


def obter_diretorio_dados_usuario() -> Path:
    """Retorna o caminho canônico do diretório de dados do usuário."""
    return obter_adaptador_plataforma().obter_diretorio_dados_usuario()


def verificar_atualizacoes_disponiveis() -> ResultadoAtualizacao:
    """Consulta o canal da plataforma por atualizações disponíveis."""
    return obter_adaptador_plataforma().verificar_atualizacoes_disponiveis()


def solicitar_instalacao_atualizacao(resultado: ResultadoAtualizacao | None = None) -> bool:
    """Dispara a instalação da atualização disponível."""
    return obter_adaptador_plataforma().solicitar_instalacao_atualizacao(resultado)


def obter_nome_icone_preferencial() -> str:
    """Retorna o nome do arquivo de ícone nativo prioritário para o sistema operacional corrente."""
    return obter_adaptador_plataforma().obter_nome_icone_preferencial()


def configurar_cofre_credenciais() -> bool:
    """Configura o backend seguro do cofre de credenciais delegando ao adaptador ativo."""
    return bool(obter_adaptador_plataforma().configurar_cofre_credenciais())


def normalizar_caminho_estendido(caminho: Path | str) -> str:
    """Normaliza o caminho estendido para manipulação resiliente no sistema operacional ativo."""
    return obter_adaptador_plataforma().normalizar_caminho_estendido(caminho)


def validar_dependencias_nativas() -> list[str]:
    """Valida dependências nativas específicas do sistema operacional ativo para smoke tests."""
    return obter_adaptador_plataforma().validar_dependencias_nativas()

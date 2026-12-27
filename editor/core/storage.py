# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import os
from pathlib import Path


def obter_nomes_arquivos_navegacao() -> tuple[str, str]:
    """Retorna os nomes canônicos `(mapa_navegacao, base_navegacao)` do croqui."""
    return "mapa_navegacao.yaml", "base_navegacao.yaml"


def obter_diretorio_base_app() -> Path:
    """
    Retorna o caminho canônico do diretório de dados do aplicativo para o sistema operacional ativo,
    respeitando a variável de ambiente ARESTA_DIRETORIO_DADOS quando definida.
    """
    override_env = os.environ.get("ARESTA_DIRETORIO_DADOS", "").strip()
    if override_env:
        return Path(override_env)

    from editor.plataforma import obter_diretorio_dados_usuario

    return obter_diretorio_dados_usuario()


class GerenciadorCaminhos:
    """
    Biblioteca para gerenciar caminhos de armazenamento local do Editor Aresta.
    """

    def __init__(self, diretorio_base: Path | str | None = None) -> None:
        self.nome_app: str = "editor_aresta"
        self._diretorio_base: Path | None = (
            Path(diretorio_base) if diretorio_base is not None else None
        )

    def obter_diretorio_base(self) -> Path:
        """
        Retorna o caminho base para os dados do aplicativo.
        """
        if self._diretorio_base is not None:
            return self._diretorio_base
        return obter_diretorio_base_app()

    def obter_caminho_recurso_interno(
        self,
        caminho_relativo: str,
        *,
        meipass: str | Path | None = None,
    ) -> Path:
        """
        Retorna o caminho absoluto para um recurso interno empacotado (ex: imagens).
        Lida corretamente com o sys._MEIPASS quando compilado com PyInstaller
        e respeita sobreposições de canais ativos (ex: canal Beta).
        """
        from editor.core.configuracao_canal import obter_configuracao_canal

        config = obter_configuracao_canal()
        if config.eh_beta:
            nome_arquivo = Path(caminho_relativo).name
            caminho_canal = config.obter_caminho_recurso(nome_arquivo)
            if caminho_canal.exists():
                return caminho_canal

        import sys

        meipass_efetivo = meipass if meipass is not None else getattr(sys, "_MEIPASS", None)
        if meipass_efetivo is not None:
            base_path = Path(meipass_efetivo)
        else:
            # Como storage.py está em editor/core, voltamos um nível para chegar em editor/
            base_path = Path(__file__).resolve().parent.parent

        return base_path / caminho_relativo

    def obter_caminho_base_repo(self) -> Path:
        """
        Retorna o caminho para o repositório aresta_db local.
        """
        return self.obter_diretorio_base() / "aresta_db"

    def obter_caminho_croquis_experimentais(self) -> Path:
        """
        Retorna o caminho para a pasta de croquis locais (experimentais).
        """
        return self.obter_diretorio_base() / "croquis"

    def obter_caminho_diarios_locais(self) -> Path:
        """
        Retorna o caminho para o diretório de diários locais (persistência temporária do modo repositório).
        """
        return self.obter_diretorio_base() / "diarios_locais"

    def obter_caminho_lixeira(self) -> Path:
        """
        Retorna o caminho para o diretório temporário interno da lixeira (.trash_interna).
        """
        return self.obter_diretorio_base() / ".trash_interna"

    def inicializar_diretorios(self) -> None:
        """
        Cria a estrutura de pastas necessária se não existir.
        """
        self.obter_diretorio_base().mkdir(parents=True, exist_ok=True)
        self.obter_caminho_base_repo().mkdir(parents=True, exist_ok=True)
        self.obter_caminho_croquis_experimentais().mkdir(parents=True, exist_ok=True)
        self.obter_caminho_diarios_locais().mkdir(parents=True, exist_ok=True)
        self.obter_caminho_lixeira().mkdir(parents=True, exist_ok=True)

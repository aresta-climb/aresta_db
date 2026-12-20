# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

import pytest

from editor.ia.preferencias_ia import (
    ErroPreferenciasIa,
    PreferenciasIa,
    RepositorioPreferenciasIa,
)


def test_carregar_retorna_padroes_quando_arquivo_nao_existe(tmp_path: Path) -> None:
    repo = RepositorioPreferenciasIa(diretorio_base=tmp_path)

    prefs = repo.carregar()

    assert prefs == PreferenciasIa(
        painel_agente_visivel=True,
        agente_selecionado_id="",
        agente_comando_customizado="",
        agente_args_customizados=[],
        modelo_preferido="",
    )


def test_salvar_e_carregar_persiste_todos_os_campos(tmp_path: Path) -> None:
    repo = RepositorioPreferenciasIa(diretorio_base=tmp_path)
    originais = PreferenciasIa(
        painel_agente_visivel=False,
        agente_selecionado_id="antigravity-acp",
        agente_comando_customizado="meu-agente",
        agente_args_customizados=["acp", "--stdio"],
        modelo_preferido="gemini-4-carbon-high",
    )

    repo.salvar(originais)
    carregadas = repo.carregar()

    assert carregadas == originais
    assert repo.caminho_arquivo.is_file()


def test_atualizar_visibilidade_painel_preserva_demais_campos(tmp_path: Path) -> None:
    repo = RepositorioPreferenciasIa(diretorio_base=tmp_path)
    repo.salvar(
        PreferenciasIa(
            painel_agente_visivel=True,
            agente_selecionado_id="antigravity-acp",
            modelo_preferido="gemini-4-hydrogen-medium",
        )
    )

    atualizadas = repo.definir_painel_visivel(False)

    assert atualizadas.painel_agente_visivel is False
    assert atualizadas.agente_selecionado_id == "antigravity-acp"
    assert atualizadas.modelo_preferido == "gemini-4-hydrogen-medium"
    assert repo.carregar().painel_agente_visivel is False


def test_carregar_falha_explicita_para_json_corrompido(tmp_path: Path) -> None:
    repo = RepositorioPreferenciasIa(diretorio_base=tmp_path)
    repo.caminho_arquivo.parent.mkdir(parents=True, exist_ok=True)
    repo.caminho_arquivo.write_text("{json invalido", encoding="utf-8")

    with pytest.raises(ErroPreferenciasIa, match="JSON inválido"):
        repo.carregar()


def test_carregar_falha_explicita_quando_raiz_nao_eh_objeto(tmp_path: Path) -> None:
    repo = RepositorioPreferenciasIa(diretorio_base=tmp_path)
    repo.caminho_arquivo.parent.mkdir(parents=True, exist_ok=True)
    repo.caminho_arquivo.write_text('["lista"]', encoding="utf-8")

    with pytest.raises(ErroPreferenciasIa, match="objeto JSON"):
        repo.carregar()


def test_carregar_falha_explicita_quando_args_customizados_nao_eh_lista_de_strings(
    tmp_path: Path,
) -> None:
    repo = RepositorioPreferenciasIa(diretorio_base=tmp_path)
    repo.caminho_arquivo.parent.mkdir(parents=True, exist_ok=True)
    repo.caminho_arquivo.write_text('{"agente_args_customizados": "invalido"}', encoding="utf-8")

    with pytest.raises(ErroPreferenciasIa, match="agente_args_customizados"):
        repo.carregar()


def test_diretorio_base_padrao_usa_storage_do_editor() -> None:
    from editor.core.storage import obter_diretorio_base_app

    repo = RepositorioPreferenciasIa()

    assert repo.caminho_arquivo == obter_diretorio_base_app() / "preferencias_ia.json"


def test_possui_agente_configurado_reflete_id_ou_comando_customizado() -> None:
    assert PreferenciasIa().possui_agente_configurado() is False
    assert (
        PreferenciasIa(agente_selecionado_id="antigravity-acp").possui_agente_configurado() is True
    )
    assert PreferenciasIa(agente_comando_customizado="meu-cli").possui_agente_configurado() is True

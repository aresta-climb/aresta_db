# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes de conformidade e integridade dos manifestos Flatpak e metadados AppStream.
Valida o app-id com.arestaclimb.Editor, declaração de permissões de sandbox e metadados.
"""

import xml.etree.ElementTree as ET
from pathlib import Path

from editor.core.serializacao_util import carregar_yaml

PASTA_RAIZ = Path(__file__).resolve().parent.parent
PASTA_FLATPAK = PASTA_RAIZ / "editor" / "flatpak"
ARQUIVO_MANIFESTO = PASTA_FLATPAK / "com.arestaclimb.Editor.yaml"
ARQUIVO_METAINFO = PASTA_FLATPAK / "com.arestaclimb.Editor.metainfo.xml"
ARQUIVO_DESKTOP = PASTA_FLATPAK / "com.arestaclimb.Editor.desktop"


def test_manifesto_flatpak_estrutural() -> None:
    """Valida a estrutura do manifesto Flatpak YAML."""
    assert ARQUIVO_MANIFESTO.exists(), f"Manifesto Flatpak não encontrado em {ARQUIVO_MANIFESTO}"

    conteudo = ARQUIVO_MANIFESTO.read_text(encoding="utf-8")
    dados = carregar_yaml(conteudo)
    assert isinstance(dados, dict)

    assert dados.get("app-id") == "com.arestaclimb.Editor"
    assert dados.get("command") == "EditorAresta"

    finish_args = dados.get("finish-args", [])
    assert isinstance(finish_args, list)

    # Permissões mínimas de GUI e Rede
    assert "--share=network" in finish_args
    assert "--socket=fallback-x11" in finish_args or "--socket=x11" in finish_args
    assert "--socket=wayland" in finish_args
    assert "--share=ipc" in finish_args
    assert "--env=XKB_LOG_LEVEL=critical" in finish_args


def test_metainfo_appstream_estrutural() -> None:
    """Valida o arquivo AppStream XML contra requisitos do Flathub."""
    assert ARQUIVO_METAINFO.exists(), f"Metadados AppStream não encontrados em {ARQUIVO_METAINFO}"

    arvore = ET.parse(ARQUIVO_METAINFO)
    raiz = arvore.getroot()

    assert raiz.tag in ("component", "application")
    id_el = raiz.find("id")
    assert id_el is not None and id_el.text == "com.arestaclimb.Editor"

    nome_el = raiz.find("name")
    assert nome_el is not None and "Editor Aresta" in (nome_el.text or "")

    licenca_meta = raiz.find("metadata_license")
    assert licenca_meta is not None and licenca_meta.text is not None

    licenca_projeto = raiz.find("project_license")
    assert licenca_projeto is not None and licenca_projeto.text == "MPL-2.0"

    desenvolvedor = raiz.find("developer")
    assert desenvolvedor is not None, (
        "Elemento <developer> obrigatório ausente no metainfo AppStream"
    )
    assert desenvolvedor.get("id") == "com.arestaclimb", (
        "ID do desenvolvedor deve ser com.arestaclimb"
    )
    nome_dev = desenvolvedor.find("name")
    assert nome_dev is not None and nome_dev.text == "Aresta Climb", (
        "Nome do desenvolvedor deve ser 'Aresta Climb'"
    )

    resumo = raiz.find("summary")
    assert resumo is not None and resumo.text, "Elemento <summary> ausente ou vazio"
    assert not resumo.text.strip().endswith("."), (
        "O resumo (<summary>) não deve terminar com ponto final segundo AppStream"
    )

    categorias = raiz.find("categories")
    assert categorias is not None
    lista_categorias = [c.text for c in categorias.findall("category")]
    assert len(lista_categorias) > 0


def test_arquivo_desktop_estrutural() -> None:
    """Valida o arquivo de atalho de desktop Linux."""
    assert ARQUIVO_DESKTOP.exists(), f"Arquivo .desktop não encontrado em {ARQUIVO_DESKTOP}"

    linhas = ARQUIVO_DESKTOP.read_text(encoding="utf-8").splitlines()
    assert "[Desktop Entry]" in linhas
    assert any(l.strip() == "Type=Application" for l in linhas)
    assert any("Name=Editor Aresta" in l for l in linhas)
    assert any("Exec=EditorAresta" in l for l in linhas)
    assert any("Icon=com.arestaclimb.Editor" in l for l in linhas)
    assert any("Categories=" in l for l in linhas)


def test_manifesto_flatpak_contem_precompilacao_e_limpeza_testes() -> None:
    """Garante que o manifesto Flatpak pré-compila bytecode (.pyc) e remove arquivos de teste em produção."""
    conteudo = ARQUIVO_MANIFESTO.read_text(encoding="utf-8")
    dados = carregar_yaml(conteudo)

    assert dados.get("default-branch") == "stable"

    modulos = dados.get("modules", [])
    modulo_editor = next(
        (m for m in modulos if isinstance(m, dict) and m.get("name") == "aresta-editor"), None
    )
    assert modulo_editor is not None, "Módulo aresta-editor não encontrado no manifesto"

    build_commands = modulo_editor.get("build-commands", [])
    assert any("compileall" in cmd for cmd in build_commands), (
        "Deve conter etapa de pré-compilação compileall"
    )
    assert any("*_test.py" in cmd and "-delete" in cmd for cmd in build_commands), (
        "Deve conter remoção de arquivos de teste"
    )
    assert any("*_fake.py" in cmd and "-delete" in cmd for cmd in build_commands), (
        "Deve conter remoção de arquivos *_fake.py"
    )
    assert any("editor/caos" in cmd for cmd in build_commands), (
        "Deve conter remoção explícita de editor/caos do pacote final"
    )
    fonte_editor = next(
        s
        for s in modulo_editor.get("sources", [])
        if isinstance(s, dict) and s.get("dest") == "editor"
    )
    assert "caos" in fonte_editor.get("skip", []), (
        "Fonte editor/ do manifesto Flatpak deve ignorar a pasta caos/"
    )


def test_manifesto_flatpak_mantem_sandbox_fechado_e_empacota_estritamente_7_skills() -> None:
    """Garante sandbox Flatpak sem org.freedesktop.Flatpak e empacotamento restrito das 7 skills."""
    from editor.mcp.ferramentas_conhecimento import SKILLS_DOMINIO_CROQUI

    conteudo = ARQUIVO_MANIFESTO.read_text(encoding="utf-8")
    dados = carregar_yaml(conteudo)
    finish_args = dados.get("finish-args", [])
    assert not any("org.freedesktop.Flatpak" in arg for arg in finish_args)

    modulos = dados.get("modules", [])
    modulo_editor = next(
        m for m in modulos if isinstance(m, dict) and m.get("name") == "aresta-editor"
    )
    build_commands = modulo_editor.get("build-commands", [])
    assert any("skills_croqui" in cmd for cmd in build_commands)

    sources = modulo_editor.get("sources", [])
    dests_skills = [
        src.get("dest", "")
        for src in sources
        if isinstance(src, dict) and str(src.get("dest", "")).startswith("skills_croqui/")
    ]
    assert set(dests_skills) == {f"skills_croqui/{s}" for s in SKILLS_DOMINIO_CROQUI}
    assert "openspec" not in conteudo
    assert "triagem-de-feedbacks" not in conteudo

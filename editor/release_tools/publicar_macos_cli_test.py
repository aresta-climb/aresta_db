# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários para a CLI de publicação do canal macOS no Cloudflare R2.
"""

import importlib
import sys
from pathlib import Path

import pytest

from editor.release_tools import publicar_macos_cli
from editor.release_tools.publicador_r2_macos import PublicadorR2MacOS
from editor.release_tools.publicar_macos_cli import main
from editor.release_tools.servidor_http_release_fake import ServidorHttpReleaseFake
from serving.cliente_r2_fake import ClienteR2Fake


def test_publicar_macos_cli_argumentos_padrao(tmp_path: Path) -> None:
    """Valida execução com argumentos padrão deduzidos a partir do diretório dist."""
    dist_dir = tmp_path / "dist_macos"
    dist_dir.mkdir()
    dmg = dist_dir / "EditorAresta-0.5.13.dmg"
    dmg.write_bytes(b"DMG_LEGADO")
    appcast = dist_dir / "appcast.xml"
    appcast.write_text("<xml/>", encoding="utf-8")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        codigo = main(
            [
                "--versao",
                "0.5.13",
                "--diretorio-dist",
                str(dist_dir),
            ],
            fabrica_publicador=lambda: PublicadorR2MacOS(
                cliente_s3=cliente_r2,
                zone_id="zona_mac",
                api_token="token_mac",
                url_api_cloudflare=servidor_cf.url_base,
            ),
        )

        assert codigo == 0
        assert sorted(cliente_r2.listar_chaves("aresta-serving")) == [
            "editor-macos/EditorAresta-0.5.13.dmg",
            "editor-macos/EditorAresta-latest.dmg",
            "editor-macos/appcast.xml",
        ]
        assert len(servidor_cf.requisicoes) == 1


def test_publicar_macos_cli_caminhos_explicitados(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida execução com caminhos explícitos para DMG e appcast."""
    monkeypatch.chdir(tmp_path)
    dmg = tmp_path / "custom.dmg"
    dmg.write_bytes(b"DMG_CUSTOM")
    appcast = tmp_path / "custom.xml"
    appcast.write_text("<xml/>", encoding="utf-8")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        codigo = main(
            [
                "--versao",
                "0.5.13",
                "--dmg",
                str(dmg),
                "--appcast",
                str(appcast),
            ],
            fabrica_publicador=lambda: PublicadorR2MacOS(
                cliente_s3=cliente_r2,
                zone_id="zona_mac",
                api_token="token_mac",
                url_api_cloudflare=servidor_cf.url_base,
            ),
        )

        assert codigo == 0
        assert (
            cliente_r2.obter_conteudo("aresta-serving", "editor-macos/EditorAresta-0.5.13.dmg")
            == b"DMG_CUSTOM"
        )
        assert cliente_r2.obter_conteudo("aresta-serving", "editor-macos/appcast.xml") == b"<xml/>"
        assert len(servidor_cf.requisicoes) == 1


def test_publicar_macos_cli_arm64_e_intel_explicitados(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida execução com opções explícitas --dmg-arm64 e --dmg-intel."""
    monkeypatch.chdir(tmp_path)
    dmg_arm = tmp_path / "meu_arm.dmg"
    dmg_arm.write_bytes(b"DMG_ARM")
    dmg_intel = tmp_path / "meu_intel.dmg"
    dmg_intel.write_bytes(b"DMG_INTEL")
    appcast = tmp_path / "appcast.xml"
    appcast.write_text("<xml/>", encoding="utf-8")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        codigo = main(
            [
                "--versao",
                "0.5.13",
                "--dmg-arm64",
                str(dmg_arm),
                "--dmg-intel",
                str(dmg_intel),
                "--appcast",
                str(appcast),
            ],
            fabrica_publicador=lambda: PublicadorR2MacOS(
                cliente_s3=cliente_r2,
                zone_id="zona_mac",
                api_token="token_mac",
                url_api_cloudflare=servidor_cf.url_base,
            ),
        )

        assert codigo == 0
        assert sorted(cliente_r2.listar_chaves("aresta-serving")) == [
            "editor-macos/EditorAresta-0.5.13-arm64.dmg",
            "editor-macos/EditorAresta-0.5.13-intel.dmg",
            "editor-macos/EditorAresta-arm64-latest.dmg",
            "editor-macos/EditorAresta-intel-latest.dmg",
            "editor-macos/EditorAresta-latest.dmg",
            "editor-macos/appcast.xml",
        ]
        assert len(servidor_cf.requisicoes) == 1


def test_publicar_macos_cli_sem_versao() -> None:
    """Valida erro quando --versao não é informada."""
    with pytest.raises(SystemExit):
        main([])


def test_publicar_macos_cli_bootstrap_sys_path() -> None:
    """Garante inserção da raiz do repositório no sys.path quando ausente e quando presente."""
    raiz_repo = str(Path(publicar_macos_cli.__file__).resolve().parents[2])
    sys_path_original = list(sys.path)
    try:
        sys.path[:] = [p for p in sys.path if p != raiz_repo]
        importlib.reload(publicar_macos_cli)
        assert sys.path[0] == raiz_repo
        importlib.reload(publicar_macos_cli)
        assert raiz_repo in sys.path
    finally:
        sys.path[:] = sys_path_original

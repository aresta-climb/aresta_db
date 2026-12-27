# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários para a CLI de geração do feed Sparkle (appcast.xml) macOS.
"""

import base64
import importlib
import re
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519

from editor.release_tools import gerar_feed_sparkle_cli
from editor.release_tools.gerar_feed_sparkle_cli import main


def _gerar_par_chaves_ed25519() -> tuple[str, ed25519.Ed25519PublicKey]:
    """Gera um par de chaves Ed25519 real em memória para testes de assinatura Sparkle."""
    chave_privada = ed25519.Ed25519PrivateKey.generate()
    chave_privada_b64 = base64.b64encode(chave_privada.private_bytes_raw()).decode("ascii")
    return chave_privada_b64, chave_privada.public_key()


def test_gerar_feed_sparkle_cli_multi_arquitetura_sucesso(tmp_path: Path) -> None:
    """Valida geração do appcast.xml a partir de diretório contendo artefatos arm64 e intel."""
    dist_dir = tmp_path / "dist_macos"
    dist_dir.mkdir()
    dmg_arm = dist_dir / "EditorAresta-0.5.14-arm64.dmg"
    dmg_arm.write_bytes(b"ARM64_DMG_CONTENT")
    dmg_intel = dist_dir / "EditorAresta-0.5.14-intel.dmg"
    dmg_intel.write_bytes(b"INTEL_DMG_CONTENT")

    saida_xml = dist_dir / "appcast.xml"

    codigo = main(
        [
            "--versao",
            "0.5.14",
            "--diretorio-dist",
            str(dist_dir),
        ]
    )

    assert codigo == 0
    assert saida_xml.exists()
    conteudo = saida_xml.read_text(encoding="utf-8")
    assert "EditorAresta-0.5.14-arm64.dmg" in conteudo
    assert "EditorAresta-0.5.14-intel.dmg" in conteudo
    assert "<sparkle:hardwareRequirements>arm64</sparkle:hardwareRequirements>" in conteudo
    assert "<sparkle:hardwareRequirements>x86_64</sparkle:hardwareRequirements>" in conteudo


def test_gerar_feed_sparkle_cli_com_chave_privada_e_forcar_atualizacao(
    tmp_path: Path,
) -> None:
    """Valida assinatura Ed25519 real com chave privada informada e inclusão de criticalUpdate."""
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    conteudo_dmg = b"ARM_DATA"
    (dist_dir / "EditorAresta-1.0.0-arm64.dmg").write_bytes(conteudo_dmg)

    chave_privada_b64, chave_publica = _gerar_par_chaves_ed25519()
    saida_xml = tmp_path / "custom_feed.xml"

    codigo = main(
        [
            "--versao",
            "1.0.0",
            "--diretorio-dist",
            str(dist_dir),
            "--saida",
            str(saida_xml),
            "--chave-privada",
            chave_privada_b64,
            "--forcar-atualizacao",
        ]
    )

    assert codigo == 0
    conteudo = saida_xml.read_text(encoding="utf-8")
    match_sig = re.search(r'sparkle:edSignature="([^"]+)"', conteudo)
    assert match_sig is not None
    chave_publica.verify(base64.b64decode(match_sig.group(1)), conteudo_dmg)
    assert "<sparkle:criticalUpdate" in conteudo


def test_gerar_feed_sparkle_cli_com_variaveis_de_ambiente(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida consumo de variáveis de ambiente para chave Ed25519 e flag de atualização."""
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    conteudo_dmg = b"INTEL_DATA"
    (dist_dir / "EditorAresta-1.0.0-intel.dmg").write_bytes(conteudo_dmg)

    chave_privada_b64, chave_publica = _gerar_par_chaves_ed25519()
    monkeypatch.setenv("SPARKLE_ED25519_PRIVATE_KEY", chave_privada_b64)
    monkeypatch.setenv("FORCAR_ATUALIZACAO", "false")

    codigo = main(
        [
            "--versao",
            "1.0.0",
            "--diretorio-dist",
            str(dist_dir),
        ]
    )

    assert codigo == 0
    xml = (dist_dir / "appcast.xml").read_text(encoding="utf-8")
    match_sig = re.search(r'sparkle:edSignature="([^"]+)"', xml)
    assert match_sig is not None
    chave_publica.verify(base64.b64decode(match_sig.group(1)), conteudo_dmg)
    assert "<sparkle:criticalUpdate" not in xml


def test_gerar_feed_sparkle_cli_fallback_dmg_legado(tmp_path: Path) -> None:
    """Valida geração quando apenas o arquivo DMG legado sem sufixo de arquitetura existe."""
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "EditorAresta-1.0.0.dmg").write_bytes(b"LEGADO_DATA")

    codigo = main(
        [
            "--versao",
            "1.0.0",
            "--diretorio-dist",
            str(dist_dir),
        ]
    )

    assert codigo == 0
    xml = (dist_dir / "appcast.xml").read_text(encoding="utf-8")
    assert "EditorAresta-1.0.0.dmg" in xml
    assert "<sparkle:hardwareRequirements>" not in xml


def test_gerar_feed_sparkle_cli_argumentos_caminhos_explicitos(tmp_path: Path) -> None:
    """Valida fornecimento explícito dos caminhos para os arquivos .dmg."""
    dmg_arm = tmp_path / "custom_arm.dmg"
    dmg_arm.write_bytes(b"ARM")
    dmg_intel = tmp_path / "custom_intel.dmg"
    dmg_intel.write_bytes(b"INTEL")
    saida = tmp_path / "feed.xml"

    codigo = main(
        [
            "--versao",
            "2.0.0",
            "--dmg-arm64",
            str(dmg_arm),
            "--dmg-intel",
            str(dmg_intel),
            "--saida",
            str(saida),
        ]
    )

    assert codigo == 0
    assert saida.exists()
    conteudo = saida.read_text(encoding="utf-8")
    assert "custom_arm.dmg" in conteudo
    assert "custom_intel.dmg" in conteudo


def test_gerar_feed_sparkle_cli_sem_nenhum_dmg_lanca_erro(tmp_path: Path) -> None:
    """Valida erro quando nenhum artefato DMG correspondente é localizado."""
    vazio = tmp_path / "vazio"
    vazio.mkdir()

    with pytest.raises(FileNotFoundError, match="Nenhum arquivo DMG encontrado"):
        main(
            [
                "--versao",
                "1.0.0",
                "--diretorio-dist",
                str(vazio),
            ]
        )


def test_gerar_feed_sparkle_cli_bootstrap_sys_path() -> None:
    """Garante inserção da raiz do repositório no sys.path ao importar com sys.path reduzido."""
    raiz_repo = str(Path(gerar_feed_sparkle_cli.__file__).resolve().parents[2])
    sys_path_original = list(sys.path)
    try:
        sys.path[:] = [p for p in sys.path if p != raiz_repo]
        importlib.reload(gerar_feed_sparkle_cli)
        assert sys.path[0] == raiz_repo
        importlib.reload(gerar_feed_sparkle_cli)
        assert raiz_repo in sys.path
    finally:
        sys.path[:] = sys_path_original

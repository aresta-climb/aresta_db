# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários para o publicador de artefatos do canal macOS no Cloudflare R2.
"""

from pathlib import Path
from typing import Any

import pytest

from editor.release_tools.publicador_r2_macos import PublicadorR2MacOS
from editor.release_tools.servidor_http_release_fake import ServidorHttpReleaseFake
from serving.cliente_r2_fake import ClienteR2Fake

_ENV_CLOUDFLARE_R2 = (
    "R2_ENDPOINT_URL",
    "CLOUDFLARE_S3_API_URL",
    "CLOUDFLARE_ACCOUNT_ID",
    "CLOUDFLARE_ACOUNT_ID",
    "AWS_ACCESS_KEY_ID",
    "CLOUDFLARE_S3_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "CLOUDFLARE_S3_SECRET_ACCESS_KEY",
    "CLOUDFLARE_ZONE_ID",
    "CLOUDFLARE_CACHE_PURGE_API_TOKEN",
    "CLOUDFLARE_API_TOKEN",
)


def _limpar_env_cloudflare(monkeypatch: pytest.MonkeyPatch) -> None:
    for nome in _ENV_CLOUDFLARE_R2:
        monkeypatch.delenv(nome, raising=False)


def test_publicador_r2_macos_inicializacao() -> None:
    """Valida a inicialização padrão e com parâmetros customizados."""
    pub_padrao = PublicadorR2MacOS()
    assert pub_padrao.bucket == "aresta-serving"
    assert pub_padrao.prefixo == "editor-macos"
    assert pub_padrao.uri_base == "https://serving.arestaclimb.com/editor-macos"

    pub_custom = PublicadorR2MacOS(
        bucket="meu-bucket",
        prefixo="meu-prefixo",
        uri_base="https://custom.com/mac/",
        zone_id="zona1",
        api_token="token1",
    )
    assert pub_custom.bucket == "meu-bucket"
    assert pub_custom.prefixo == "meu-prefixo"
    assert pub_custom.uri_base == "https://custom.com/mac"
    assert pub_custom.zone_id == "zona1"
    assert pub_custom.api_token == "token1"


def test_publicador_r2_macos_cliente_s3_property(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida inicialização preguiçosa de boto3 real no property cliente_s3."""
    _limpar_env_cloudflare(monkeypatch)
    monkeypatch.setenv("CLOUDFLARE_S3_API_URL", "https://r2.exemplo.com")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "ak_teste")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "sk_teste")

    pub = PublicadorR2MacOS()
    s3 = pub.cliente_s3

    assert s3.meta.endpoint_url == "https://r2.exemplo.com"
    assert s3.meta.region_name == "auto"


def test_publicador_r2_macos_cliente_s3_account_id_e_sem_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida montagem de endpoint URL com CLOUDFLARE_ACCOUNT_ID e ausência de endpoint."""
    _limpar_env_cloudflare(monkeypatch)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc123")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "ak")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "sk")

    chamadas: list[dict[str, Any]] = []

    def fabrica_captura(*args: Any, **kwargs: Any) -> ClienteR2Fake:
        chamadas.append({"args": args, "kwargs": kwargs})
        return ClienteR2Fake()

    pub = PublicadorR2MacOS(fabrica_cliente_s3=fabrica_captura)
    _ = pub.cliente_s3
    assert chamadas[0]["kwargs"] == {
        "endpoint_url": "https://acc123.r2.cloudflarestorage.com",
        "aws_access_key_id": "ak",
        "aws_secret_access_key": "sk",
        "region_name": "auto",
    }

    _limpar_env_cloudflare(monkeypatch)
    pub_sem_endpoint = PublicadorR2MacOS(fabrica_cliente_s3=fabrica_captura)
    _ = pub_sem_endpoint.cliente_s3
    assert chamadas[1]["kwargs"]["endpoint_url"] is None


def test_publicar_artefatos_sucesso(tmp_path: Path) -> None:
    """Valida upload de DMG versionado, DMG latest e appcast.xml no ClienteR2Fake."""
    dmg = tmp_path / "EditorAresta-0.5.13.dmg"
    dmg.write_bytes(b"CONTEUDO_DMG")

    appcast = tmp_path / "appcast.xml"
    appcast.write_text("<xml/>", encoding="utf-8")

    cliente_r2 = ClienteR2Fake()
    pub = PublicadorR2MacOS(cliente_s3=cliente_r2)

    chaves = pub.publicar_artefatos(
        versao="0.5.13",
        caminho_dmg=dmg,
        caminho_appcast=appcast,
    )

    assert len(chaves) == 3
    assert "editor-macos/EditorAresta-0.5.13.dmg" in chaves
    assert "editor-macos/EditorAresta-latest.dmg" in chaves
    assert "editor-macos/appcast.xml" in chaves

    assert len(cliente_r2.historico_uploads) == 3
    assert (
        cliente_r2.obter_conteudo("aresta-serving", "editor-macos/EditorAresta-0.5.13.dmg")
        == b"CONTEUDO_DMG"
    )
    assert (
        cliente_r2.obter_tipo_conteudo("aresta-serving", "editor-macos/appcast.xml")
        == "application/xml"
    )


def test_publicar_artefatos_multi_arquitetura_sucesso(tmp_path: Path) -> None:
    """Valida upload de DMGs separados para ARM64 e Intel, além de latest e appcast."""
    dmg_arm = tmp_path / "EditorAresta-0.5.13-arm64.dmg"
    dmg_arm.write_bytes(b"ARM_DMG")
    dmg_intel = tmp_path / "EditorAresta-0.5.13-intel.dmg"
    dmg_intel.write_bytes(b"INTEL_DMG")
    dmg_legado = tmp_path / "EditorAresta-0.5.13.dmg"
    dmg_legado.write_bytes(b"LEGACY_DMG")
    appcast = tmp_path / "appcast.xml"
    appcast.write_text("<xml/>", encoding="utf-8")

    cliente_r2 = ClienteR2Fake()
    pub = PublicadorR2MacOS(cliente_s3=cliente_r2)

    chaves = pub.publicar_artefatos(
        versao="0.5.13",
        caminho_dmg=dmg_legado,
        caminho_dmg_arm64=dmg_arm,
        caminho_dmg_intel=dmg_intel,
        caminho_appcast=appcast,
    )

    # 3 do ARM64 (versao, arm64-latest, latest) + 2 do Intel (versao, intel-latest) + 1 legado + 1 appcast = 7
    assert len(chaves) == 7
    assert "editor-macos/EditorAresta-0.5.13-arm64.dmg" in chaves
    assert "editor-macos/EditorAresta-arm64-latest.dmg" in chaves
    assert "editor-macos/EditorAresta-latest.dmg" in chaves
    assert "editor-macos/EditorAresta-0.5.13-intel.dmg" in chaves
    assert "editor-macos/EditorAresta-intel-latest.dmg" in chaves
    assert "editor-macos/EditorAresta-0.5.13.dmg" in chaves
    assert "editor-macos/appcast.xml" in chaves

    assert len(cliente_r2.historico_uploads) == 7


def test_publicar_artefatos_apenas_intel(tmp_path: Path) -> None:
    """Valida upload quando apenas artefato Intel é informado."""
    dmg_intel = tmp_path / "EditorAresta-0.5.13-intel.dmg"
    dmg_intel.write_bytes(b"INTEL_DMG")

    cliente_r2 = ClienteR2Fake()
    pub = PublicadorR2MacOS(cliente_s3=cliente_r2)

    chaves = pub.publicar_artefatos(
        versao="0.5.13",
        caminho_dmg_intel=dmg_intel,
    )

    assert len(chaves) == 2
    assert "editor-macos/EditorAresta-0.5.13-intel.dmg" in chaves
    assert "editor-macos/EditorAresta-intel-latest.dmg" in chaves
    assert len(cliente_r2.historico_uploads) == 2


def test_publicar_artefatos_arquivos_inexistentes(tmp_path: Path) -> None:
    """Valida que arquivos inexistentes são ignorados sem erro."""
    cliente_r2 = ClienteR2Fake()
    pub = PublicadorR2MacOS(cliente_s3=cliente_r2)

    chaves = pub.publicar_artefatos(
        versao="0.5.13",
        caminho_dmg=tmp_path / "inexistente.dmg",
        caminho_appcast=tmp_path / "inexistente.xml",
        caminho_dmg_arm64=tmp_path / "inexistente_arm.dmg",
        caminho_dmg_intel=tmp_path / "inexistente_intel.dmg",
    )

    assert chaves == []
    assert cliente_r2.historico_uploads == []


def test_purga_cache_cloudflare_sucesso() -> None:
    """Valida envio da requisição real de purgação de cache para todas as URLs do canal."""
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        pub = PublicadorR2MacOS(
            zone_id="zona_abc",
            api_token="token_xyz",
            url_api_cloudflare=servidor_cf.url_base,
        )

        sucesso = pub.purga_cache_cloudflare(versao="0.5.13")
        assert sucesso is True
        assert len(servidor_cf.requisicoes) == 1
        req = servidor_cf.requisicoes[0]
        assert req.caminho == "/zones/zona_abc/purge_cache"
        assert req.cabecalhos["authorization"] == "Bearer token_xyz"
        arquivos = req.corpo_json["files"]
        assert (
            "https://serving.arestaclimb.com/editor-macos/EditorAresta-0.5.13-arm64.dmg" in arquivos
        )
        assert (
            "https://serving.arestaclimb.com/editor-macos/EditorAresta-arm64-latest.dmg" in arquivos
        )
        assert "https://serving.arestaclimb.com/editor-macos/EditorAresta-latest.dmg" in arquivos
        assert (
            "https://serving.arestaclimb.com/editor-macos/EditorAresta-0.5.13-intel.dmg" in arquivos
        )
        assert (
            "https://serving.arestaclimb.com/editor-macos/EditorAresta-intel-latest.dmg" in arquivos
        )
        assert "https://serving.arestaclimb.com/editor-macos/EditorAresta-0.5.13.dmg" in arquivos
        assert "https://serving.arestaclimb.com/editor-macos/appcast.xml" in arquivos


def test_purga_cache_cloudflare_sem_credenciais(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida que ausência de zone_id ou api_token pula a purgação retornando False."""
    _limpar_env_cloudflare(monkeypatch)
    pub = PublicadorR2MacOS(zone_id=None, api_token=None)
    assert pub.purga_cache_cloudflare(versao="0.5.13") is False


def test_purga_cache_cloudflare_trata_erros() -> None:
    """Valida tratamento seguro de RequestException na purgação de cache."""
    with ServidorHttpReleaseFake(fechar_conexao_sem_resposta=True) as servidor_cf:
        pub = PublicadorR2MacOS(
            zone_id="zona",
            api_token="tok",
            url_api_cloudflare=servidor_cf.url_base,
        )
        assert pub.purga_cache_cloudflare(versao="0.5.13") is False


def test_purga_cache_cloudflare_status_diferente_200() -> None:
    """Valida quando a CDN Cloudflare retorna status diferente de 200 (ex: 202 ou 400)."""
    with ServidorHttpReleaseFake(status_resposta=202) as servidor_cf:
        pub = PublicadorR2MacOS(
            zone_id="zona",
            api_token="tok",
            url_api_cloudflare=servidor_cf.url_base,
        )
        assert pub.purga_cache_cloudflare(versao="0.5.13") is False


def test_publicar_e_purgar_fluxo_completo(tmp_path: Path) -> None:
    """Valida orquestração de upload e purgação com sucesso."""
    dmg = tmp_path / "EditorAresta-0.5.13.dmg"
    dmg.write_bytes(b"DMG")

    appcast = tmp_path / "appcast.xml"
    appcast.write_text("<xml/>", encoding="utf-8")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        pub = PublicadorR2MacOS(
            cliente_s3=cliente_r2,
            zone_id="zona",
            api_token="tok",
            url_api_cloudflare=servidor_cf.url_base,
        )

        sucesso = pub.publicar_e_purgar(
            versao="0.5.13",
            caminho_dmg=dmg,
            caminho_appcast=appcast,
        )
        assert sucesso is True
        assert len(cliente_r2.historico_uploads) == 3
        assert len(servidor_cf.requisicoes) == 1


def test_publicar_e_purgar_multi_arquitetura_fluxo_completo(tmp_path: Path) -> None:
    """Valida fluxo orquestrado de upload multi-arquitetura e purgação de CDN."""
    dmg_arm = tmp_path / "EditorAresta-0.5.13-arm64.dmg"
    dmg_arm.write_bytes(b"ARM_DMG")
    dmg_intel = tmp_path / "EditorAresta-0.5.13-intel.dmg"
    dmg_intel.write_bytes(b"INTEL_DMG")
    appcast = tmp_path / "appcast.xml"
    appcast.write_text("<xml/>", encoding="utf-8")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        pub = PublicadorR2MacOS(
            cliente_s3=cliente_r2,
            zone_id="zona",
            api_token="tok",
            url_api_cloudflare=servidor_cf.url_base,
        )

        sucesso = pub.publicar_e_purgar(
            versao="0.5.13",
            caminho_dmg_arm64=dmg_arm,
            caminho_dmg_intel=dmg_intel,
            caminho_appcast=appcast,
        )
        assert sucesso is True
        # 3 ARM64 (versao, arm64-latest, latest) + 2 Intel (versao, intel-latest) + 1 appcast = 6
        assert len(cliente_r2.historico_uploads) == 6
        assert len(servidor_cf.requisicoes) == 1

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path
from typing import Any

import pytest

from editor.release_tools.publicador_r2_beta import (
    PublicadorR2Beta,
    determinar_tipo_conteudo,
)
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


def test_determinar_tipo_conteudo() -> None:
    """Verifica se os tipos MIME corretos são atribuídos aos artefatos do canal Beta."""
    assert (
        determinar_tipo_conteudo(Path("EditorArestaBeta.appinstaller"))
        == "application/appinstaller"
    )
    assert determinar_tipo_conteudo(Path("EditorArestaBeta.msix")) == "application/msix"
    assert determinar_tipo_conteudo(Path("InstalarCertificado.bat")) == "application/x-bat"
    assert determinar_tipo_conteudo(Path("outro.bin")) == "application/octet-stream"


def test_publicador_r2_beta_sucesso(tmp_path: Path) -> None:
    """Valida o fluxo completo de upload no ClienteR2Fake e purgação HTTP real."""
    appinstaller = tmp_path / "EditorArestaBeta.appinstaller"
    appinstaller.write_text("<AppInstaller />", encoding="utf-8")

    msix = tmp_path / "EditorArestaBeta.msix"
    msix.write_bytes(b"MSIX_DADOS")

    bat = tmp_path / "InstalarCertificadoEditorArestaBeta.bat"
    bat.write_text("@echo off", encoding="utf-8")

    cliente_r2 = ClienteR2Fake()

    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        publicador = PublicadorR2Beta(
            cliente_s3=cliente_r2,
            bucket="aresta-serving",
            zone_id="zona_teste",
            api_token="token_teste",
            uri_base="https://serving.arestaclimb.com/editor-beta",
            url_api_cloudflare=servidor_cf.url_base,
        )

        sucesso = publicador.publicar_e_purgar(appinstaller, msix, bat)
        assert sucesso is True

        assert len(cliente_r2.historico_uploads) == 3
        assert (
            cliente_r2.obter_conteudo("aresta-serving", "editor-beta/EditorArestaBeta.msix")
            == b"MSIX_DADOS"
        )
        assert len(servidor_cf.requisicoes) == 1
        corpo = servidor_cf.requisicoes[0].corpo_json
        assert (
            "https://serving.arestaclimb.com/editor-beta/EditorArestaBeta.appinstaller"
            in corpo["files"]
        )
        assert "https://serving.arestaclimb.com/editor-beta/EditorArestaBeta.msix" in corpo["files"]
        assert (
            "https://serving.arestaclimb.com/editor-beta/InstalarCertificadoEditorArestaBeta.bat"
            in corpo["files"]
        )


def test_publicador_r2_beta_arquivo_inexistente(tmp_path: Path) -> None:
    """Garante que a tentativa de upload de arquivo inexistente levante FileNotFoundError."""
    publicador = PublicadorR2Beta(
        cliente_s3=ClienteR2Fake(),
        bucket="aresta-serving",
        zone_id="zona_teste",
        api_token="token_teste",
    )

    with pytest.raises(FileNotFoundError, match="Arquivo local não encontrado"):
        publicador.enviar_arquivo(tmp_path / "nao_existe.msix", "editor-beta/nao_existe.msix")


def test_publicador_r2_beta_falha_purge_lanca_excecao(tmp_path: Path) -> None:
    """Valida se erros HTTP da API Cloudflare levantam exceção descritiva."""
    appinstaller = tmp_path / "EditorArestaBeta.appinstaller"
    appinstaller.write_text("<AppInstaller />", encoding="utf-8")

    msix = tmp_path / "EditorArestaBeta.msix"
    msix.write_bytes(b"MSIX_DADOS")

    cliente_r2 = ClienteR2Fake()

    with ServidorHttpReleaseFake(status_resposta=403) as servidor_cf:
        publicador = PublicadorR2Beta(
            cliente_s3=cliente_r2,
            bucket="aresta-serving",
            zone_id="zona_teste",
            api_token="token_teste",
            url_api_cloudflare=servidor_cf.url_base,
        )

        with pytest.raises(RuntimeError, match="Falha ao purgar cache do Cloudflare.*403"):
            publicador.publicar_e_purgar(appinstaller, msix)


def test_publicador_r2_beta_inicializacao_preguicosa_s3_real(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante que a propriedade cliente_s3 instancia o cliente boto3 real com s3v4."""
    _limpar_env_cloudflare(monkeypatch)
    monkeypatch.setenv("R2_ENDPOINT_URL", "https://r2-real.teste.local")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "chave_teste")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "segredo_teste")

    publicador = PublicadorR2Beta(cliente_s3=None)
    cliente = publicador.cliente_s3

    assert cliente.meta.endpoint_url == "https://r2-real.teste.local"
    assert cliente.meta.region_name == "auto"
    assert cliente.meta.config.signature_version == "s3v4"


def test_publicador_r2_beta_purgar_sem_credenciais(monkeypatch: pytest.MonkeyPatch) -> None:
    """Garante que a tentativa de purgação sem zone_id ou api_token lance ValueError."""
    _limpar_env_cloudflare(monkeypatch)
    publicador = PublicadorR2Beta(cliente_s3=ClienteR2Fake(), zone_id=None, api_token=None)
    with pytest.raises(ValueError, match="Credenciais da Cloudflare ausentes"):
        publicador.purgar_cache(["https://serving.arestaclimb.com/teste"])


def test_publicador_r2_beta_inicializacao_com_variaveis_cloudflare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante que o cliente S3 reconheça as chaves específicas do Cloudflare."""
    _limpar_env_cloudflare(monkeypatch)
    monkeypatch.setenv("CLOUDFLARE_S3_API_URL", "https://api.r2.teste")
    monkeypatch.setenv("CLOUDFLARE_S3_ACCESS_KEY_ID", "cf_key")
    monkeypatch.setenv("CLOUDFLARE_S3_SECRET_ACCESS_KEY", "cf_secret")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cf_token")
    monkeypatch.setenv("CLOUDFLARE_ZONE_ID", "cf_zone")

    chamadas: list[dict[str, Any]] = []

    def fabrica_captura(*args: Any, **kwargs: Any) -> ClienteR2Fake:
        chamadas.append({"args": args, "kwargs": kwargs})
        return ClienteR2Fake()

    publicador = PublicadorR2Beta(cliente_s3=None, fabrica_cliente_s3=fabrica_captura)
    _ = publicador.cliente_s3

    assert publicador.api_token == "cf_token"
    assert publicador.zone_id == "cf_zone"
    assert len(chamadas) == 1
    assert chamadas[0]["kwargs"]["endpoint_url"] == "https://api.r2.teste"
    assert chamadas[0]["kwargs"]["aws_access_key_id"] == "cf_key"
    assert chamadas[0]["kwargs"]["aws_secret_access_key"] == "cf_secret"


def test_publicador_r2_beta_inicializacao_com_account_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante que o endpoint seja derivado do CLOUDFLARE_ACCOUNT_ID quando endpoint explícito ausente."""
    _limpar_env_cloudflare(monkeypatch)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "minha_conta_123")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")

    chamadas: list[dict[str, Any]] = []

    def fabrica_captura(*args: Any, **kwargs: Any) -> ClienteR2Fake:
        chamadas.append({"args": args, "kwargs": kwargs})
        return ClienteR2Fake()

    publicador = PublicadorR2Beta(cliente_s3=None, fabrica_cliente_s3=fabrica_captura)
    _ = publicador.cliente_s3

    assert len(chamadas) == 1
    assert (
        chamadas[0]["kwargs"]["endpoint_url"] == "https://minha_conta_123.r2.cloudflarestorage.com"
    )


def test_publicador_r2_beta_inicializacao_com_account_id_legado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante suporte ao CLOUDFLARE_ACOUNT_ID legado e caso sem nenhum endpoint configurado."""
    _limpar_env_cloudflare(monkeypatch)
    monkeypatch.setenv("CLOUDFLARE_ACOUNT_ID", "minha_conta_legada_456")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")

    chamadas: list[dict[str, Any]] = []

    def fabrica_captura(*args: Any, **kwargs: Any) -> ClienteR2Fake:
        chamadas.append({"args": args, "kwargs": kwargs})
        return ClienteR2Fake()

    publicador = PublicadorR2Beta(cliente_s3=None, fabrica_cliente_s3=fabrica_captura)
    _ = publicador.cliente_s3

    assert len(chamadas) == 1
    assert (
        chamadas[0]["kwargs"]["endpoint_url"]
        == "https://minha_conta_legada_456.r2.cloudflarestorage.com"
    )

    # Sem nenhuma variável de endpoint ou account_id -> endpoint_url=None
    _limpar_env_cloudflare(monkeypatch)
    publicador_sem_endpoint = PublicadorR2Beta(cliente_s3=None, fabrica_cliente_s3=fabrica_captura)
    _ = publicador_sem_endpoint.cliente_s3
    assert chamadas[1]["kwargs"]["endpoint_url"] is None

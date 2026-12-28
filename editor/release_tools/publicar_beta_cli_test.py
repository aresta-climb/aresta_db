# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

import pytest

from editor.release_tools.publicador_r2_beta import PublicadorR2Beta
from editor.release_tools.publicar_beta_cli import main as cli_main
from editor.release_tools.servidor_http_release_fake import ServidorHttpReleaseFake
from serving.cliente_r2_fake import ClienteR2Fake


def test_publicar_beta_cli_sucesso(tmp_path: Path) -> None:
    """Valida a execução do utilitário CLI de publicação do canal Beta."""
    msix = tmp_path / "EditorArestaBeta.msix"
    msix.write_bytes(b"MSIX_TESTE")

    cer = tmp_path / "teste.cer"
    cer.write_bytes(b"DADOS_CERT_DER_FALSOS")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        codigo_saida = cli_main(
            [
                "--versao",
                "0.2.1",
                "--msix",
                str(msix),
                "--cer",
                str(cer),
                "--diretorio-saida",
                str(tmp_path),
            ],
            fabrica_publicador=lambda: PublicadorR2Beta(
                cliente_s3=cliente_r2,
                zone_id="zona_cli",
                api_token="token_cli",
                url_api_cloudflare=servidor_cf.url_base,
            ),
        )

        assert codigo_saida == 0
        assert (tmp_path / "EditorArestaBeta.appinstaller").exists()
        assert (tmp_path / "InstalarCertificadoEditorArestaBeta.bat").exists()
        assert sorted(cliente_r2.listar_chaves("aresta-serving")) == [
            "editor-beta/EditorArestaBeta.appinstaller",
            "editor-beta/EditorArestaBeta.msix",
            "editor-beta/InstalarCertificadoEditorArestaBeta.bat",
        ]
        assert len(servidor_cf.requisicoes) == 1


def test_publicar_beta_cli_com_cer_pem_existente(tmp_path: Path) -> None:
    """Valida a extração quando o arquivo de certificado já está em formato PEM."""
    msix = tmp_path / "EditorArestaBeta.msix"
    msix.write_bytes(b"MSIX_TESTE")

    cer = tmp_path / "teste_pem.cer"
    cer.write_text(
        "-----BEGIN CERTIFICATE-----\nMIIB_DADOS\n-----END CERTIFICATE-----", encoding="utf-8"
    )

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        codigo = cli_main(
            [
                "--versao",
                "0.2.1",
                "--msix",
                str(msix),
                "--cer",
                str(cer),
                "--diretorio-saida",
                str(tmp_path),
            ],
            fabrica_publicador=lambda: PublicadorR2Beta(
                cliente_s3=cliente_r2,
                zone_id="zona_cli",
                api_token="token_cli",
                url_api_cloudflare=servidor_cf.url_base,
            ),
        )
        assert codigo == 0
        conteudo_bat = (tmp_path / "InstalarCertificadoEditorArestaBeta.bat").read_text(
            encoding="utf-8"
        )
        assert "MIIB_DADOS" in conteudo_bat


def test_publicar_beta_cli_com_bytes_der_nao_utf8(tmp_path: Path) -> None:
    """Valida a conversão de bytes binários DER não decodificáveis como UTF-8."""
    msix = tmp_path / "EditorArestaBeta.msix"
    msix.write_bytes(b"MSIX_TESTE")

    cer = tmp_path / "teste_bin.cer"
    cer.write_bytes(b"\xff\xfe\x00\x12\x34\x56\x78\x90")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        codigo = cli_main(
            [
                "--versao",
                "0.2.1",
                "--msix",
                str(msix),
                "--cer",
                str(cer),
                "--diretorio-saida",
                str(tmp_path),
            ],
            fabrica_publicador=lambda: PublicadorR2Beta(
                cliente_s3=cliente_r2,
                zone_id="zona_cli",
                api_token="token_cli",
                url_api_cloudflare=servidor_cf.url_base,
            ),
        )
        assert codigo == 0
        assert (tmp_path / "InstalarCertificadoEditorArestaBeta.bat").exists()


def test_publicar_beta_cli_com_cer_inexistente_ignora_bat(tmp_path: Path) -> None:
    """Quando --cer aponta para arquivo inexistente, publica apenas appinstaller e msix."""
    msix = tmp_path / "EditorArestaBeta.msix"
    msix.write_bytes(b"MSIX_TESTE")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        codigo = cli_main(
            [
                "--versao",
                "0.2.1",
                "--msix",
                str(msix),
                "--cer",
                str(tmp_path / "ausente.cer"),
                "--diretorio-saida",
                str(tmp_path),
            ],
            fabrica_publicador=lambda: PublicadorR2Beta(
                cliente_s3=cliente_r2,
                zone_id="zona_cli",
                api_token="token_cli",
                url_api_cloudflare=servidor_cf.url_base,
            ),
        )
        assert codigo == 0
        assert not (tmp_path / "InstalarCertificadoEditorArestaBeta.bat").exists()
        assert sorted(cliente_r2.listar_chaves("aresta-serving")) == [
            "editor-beta/EditorArestaBeta.appinstaller",
            "editor-beta/EditorArestaBeta.msix",
        ]


def test_publicar_beta_cli_falha_publicacao_retorna_um(tmp_path: Path) -> None:
    """Valida se retorno falso do publicador (ex.: HTTP 204 na purga) resulta em código de saída 1."""
    msix = tmp_path / "EditorArestaBeta.msix"
    msix.write_bytes(b"MSIX_TESTE")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=204) as servidor_cf:
        codigo = cli_main(
            [
                "--versao",
                "0.2.1",
                "--msix",
                str(msix),
                "--diretorio-saida",
                str(tmp_path),
            ],
            fabrica_publicador=lambda: PublicadorR2Beta(
                cliente_s3=cliente_r2,
                zone_id="zona_cli",
                api_token="token_cli",
                url_api_cloudflare=servidor_cf.url_base,
            ),
        )
        assert codigo == 1


def test_publicar_beta_cli_falha_sem_msix(tmp_path: Path) -> None:
    """Garante que a ausência do arquivo MSIX resulte em FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        cli_main(
            [
                "--versao",
                "0.2.1",
                "--msix",
                str(tmp_path / "inexistente.msix"),
            ]
        )

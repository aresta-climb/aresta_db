# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from editor.release_tools.gerador_appinstaller import gerar_conteudo_appinstaller
from editor.release_tools.gerador_instalador_bat import gerar_script_instalador_bat
from editor.release_tools.publicador_r2_beta import PublicadorR2Beta
from editor.release_tools.servidor_http_release_fake import ServidorHttpReleaseFake
from serving.cliente_r2_fake import ClienteR2Fake


def test_integracao_contrato_ponta_a_ponta_distribuicao_beta(tmp_path: Path) -> None:
    """
    Testa o contrato de integração de ponta a ponta do pipeline de distribuição:
    1. Geração do XML .appinstaller com parâmetros de versão e URI do R2.
    2. Geração do script .bat auto-contido com certificado X.509 embutido.
    3. Upload real dos artefatos estáticos para o ClienteR2Fake em memória.
    4. Purgação de cache real contra servidor HTTP loopback simulando a API Cloudflare.
    """
    versao = "1.2.0.0"
    uri_base = "https://serving.arestaclimb.com/editor-beta"
    url_sucesso = "https://arestaclimb.com/editor/beta/certificado-instalado"
    certificado_falso_pem = (
        "-----BEGIN CERTIFICATE-----\nMIIBtestecertificadofalsobase64==\n-----END CERTIFICATE-----"
    )

    # 1. Geração do .appinstaller
    conteudo_appinstaller = gerar_conteudo_appinstaller(versao, uri_base)
    assert f'Version="{versao}"' in conteudo_appinstaller
    assert f'Uri="{uri_base}/EditorArestaBeta.msix"' in conteudo_appinstaller
    assert 'HoursBetweenUpdateChecks="0"' in conteudo_appinstaller

    # 2. Geração do .bat auto-contido
    conteudo_bat = gerar_script_instalador_bat(certificado_falso_pem, url_sucesso)
    assert "-WindowStyle Hidden" in conteudo_bat
    assert 'certutil -decode "%~f0"' in conteudo_bat
    assert 'certutil -addstore -f "TrustedPeople"' in conteudo_bat
    assert (
        'start "" "https://arestaclimb.com/editor/beta/certificado-instalado?origem=instalador&thumbprint='
        in conteudo_bat
    )
    assert certificado_falso_pem in conteudo_bat

    # 3 & 4. Upload no ClienteR2Fake e purgação de cache via HTTP loopback real
    caminho_appinstaller = tmp_path / "EditorArestaBeta.appinstaller"
    caminho_appinstaller.write_text(conteudo_appinstaller, encoding="utf-8")

    caminho_msix = tmp_path / "EditorArestaBeta.msix"
    caminho_msix.write_bytes(b"PK\x03\x04conteudo_msix_falso")

    caminho_bat = tmp_path / "InstalarCertificadoEditorArestaBeta.bat"
    caminho_bat.write_text(conteudo_bat, encoding="utf-8")

    cliente_r2 = ClienteR2Fake()

    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        publicador = PublicadorR2Beta(
            cliente_s3=cliente_r2,
            bucket="aresta-serving",
            zone_id="zona_teste_123",
            api_token="token_teste_abc",
            uri_base=uri_base,
            url_api_cloudflare=servidor_cf.url_base,
        )

        resultado = publicador.publicar_e_purgar(
            caminho_appinstaller=caminho_appinstaller,
            caminho_msix=caminho_msix,
            caminho_bat=caminho_bat,
        )

        assert resultado is True

        # Verifica uploads no ClienteR2Fake
        chaves_remotas = cliente_r2.listar_chaves("aresta-serving")
        assert chaves_remotas == [
            "editor-beta/EditorArestaBeta.appinstaller",
            "editor-beta/EditorArestaBeta.msix",
            "editor-beta/InstalarCertificadoEditorArestaBeta.bat",
        ]
        assert (
            cliente_r2.obter_tipo_conteudo(
                "aresta-serving", "editor-beta/EditorArestaBeta.appinstaller"
            )
            == "application/appinstaller"
        )
        assert (
            cliente_r2.obter_tipo_conteudo("aresta-serving", "editor-beta/EditorArestaBeta.msix")
            == "application/msix"
        )
        assert (
            cliente_r2.obter_tipo_conteudo(
                "aresta-serving", "editor-beta/InstalarCertificadoEditorArestaBeta.bat"
            )
            == "application/x-bat"
        )

        # Verifica requisição HTTP real de purgação de cache na Cloudflare
        assert len(servidor_cf.requisicoes) == 1
        req = servidor_cf.requisicoes[0]
        assert req.metodo == "POST"
        assert req.caminho == "/zones/zona_teste_123/purge_cache"
        assert req.cabecalhos["authorization"] == "Bearer token_teste_abc"
        assert f"{uri_base}/EditorArestaBeta.appinstaller" in req.corpo_json["files"]
        assert f"{uri_base}/EditorArestaBeta.msix" in req.corpo_json["files"]
        assert f"{uri_base}/InstalarCertificadoEditorArestaBeta.bat" in req.corpo_json["files"]

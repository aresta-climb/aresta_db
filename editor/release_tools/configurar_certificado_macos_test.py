# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários para o módulo de configuração de certificados Apple Developer ID no macOS.
"""

import base64
import subprocess
from pathlib import Path

import pytest

from editor.executor_build_fake import ExecutorBuildFake
from editor.release_tools.configurar_certificado_macos import (
    configurar_keychain_e_certificado_macos,
    converter_pkcs12_para_formato_compativel_macos,
    decodificar_certificado_base64,
    importar_certificado_na_keychain,
    main,
)


def test_decodificar_certificado_base64_sucesso(tmp_path: Path) -> None:
    """Garante decodificação de base64 mesmo com quebras de linha e espaços."""
    conteudo_original = b"CONTEUDO_BINARIO_DO_CERTIFICADO_P12"
    b64_com_quebras = "\n  " + base64.b64encode(conteudo_original).decode("ascii") + "\n\n"

    destino = tmp_path / "cert.p12"
    resultado = decodificar_certificado_base64(b64_com_quebras, destino)

    assert resultado == destino
    assert destino.exists()
    assert destino.read_bytes() == conteudo_original


def test_decodificar_certificado_base64_invalido_lanca_excecao(tmp_path: Path) -> None:
    """Valida que base64 corrompido ou inválido lança ValueError informativo."""
    destino = tmp_path / "cert_invalido.p12"
    with pytest.raises(ValueError, match="Conteúdo Base64"):
        decodificar_certificado_base64("###_NAO_EH_BASE64_VALIDO_###", destino)


def test_converter_pkcs12_executa_openssl_com_flags_legacy_e_remove_pem_temp(
    tmp_path: Path,
) -> None:
    """Garante conversão via openssl com flags legacy e limpeza obrigatória do PEM temporário."""
    caminho_p12 = tmp_path / "original.p12"
    caminho_p12.write_bytes(b"p12_original")
    destino = tmp_path / "compat.p12"
    caminho_pem = tmp_path / "original_temp_unencrypted.pem"

    def manipulador(
        cmd: list[str],
        cwd: Path | None,
        capturar_saida: bool,
        verificar: bool,
    ) -> subprocess.CompletedProcess[str]:
        del cwd, capturar_saida, verificar
        if "-nodes" in cmd:
            caminho_pem.write_bytes(b"pem_temporario_sensivel")
        elif "-export" in cmd:
            destino.write_bytes(b"p12_compat")
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    fake = ExecutorBuildFake(manipulador_comando=manipulador)

    resultado = converter_pkcs12_para_formato_compativel_macos(
        caminho_p12=caminho_p12,
        senha="senha-segura-123",
        destino=destino,
        executor=fake,
    )

    assert resultado == destino
    assert not caminho_pem.exists()
    assert len(fake.comandos_executados) == 2

    args_extrair = fake.comandos_executados[0]
    assert "openssl" in args_extrair
    assert "pkcs12" in args_extrair
    assert "-nodes" in args_extrair
    assert "pass:senha-segura-123" in args_extrair

    args_exportar = fake.comandos_executados[1]
    assert "openssl" in args_exportar
    assert "-legacy" in args_exportar
    assert "pass:senha-segura-123" in args_exportar


def test_converter_pkcs12_fallback_se_openssl_falhar_com_legacy(tmp_path: Path) -> None:
    """Valida fallback caso a versão do OpenSSL (ex: LibreSSL) não suporte a flag -legacy."""
    caminho_p12 = tmp_path / "original.p12"
    caminho_p12.write_bytes(b"p12_original")
    destino = tmp_path / "compat.p12"

    fake = ExecutorBuildFake()
    fake.enfileirar_resposta_comando(returncode=0)
    fake.enfileirar_resposta_comando(returncode=1, stderr="unknown option -legacy")
    fake.enfileirar_resposta_comando(returncode=0)

    resultado = converter_pkcs12_para_formato_compativel_macos(
        caminho_p12=caminho_p12,
        senha="senha",
        destino=destino,
        executor=fake,
    )

    assert resultado == destino
    assert len(fake.comandos_executados) == 3
    assert "-legacy" not in fake.comandos_executados[2]


def test_converter_pkcs12_retorna_original_se_openssl_nao_encontrado(tmp_path: Path) -> None:
    """Garante que se o binário openssl não estiver presente, retorna o arquivo original."""
    caminho_p12 = tmp_path / "original.p12"
    caminho_p12.write_bytes(b"p12_original")

    def lancar_nao_encontrado(
        cmd: list[str],
        cwd: Path | None,
        capturar_saida: bool,
        verificar: bool,
    ) -> subprocess.CompletedProcess[str]:
        del cmd, cwd, capturar_saida, verificar
        raise FileNotFoundError("openssl não encontrado")

    fake = ExecutorBuildFake(manipulador_comando=lancar_nao_encontrado)

    resultado = converter_pkcs12_para_formato_compativel_macos(
        caminho_p12=caminho_p12,
        senha="senha",
        executor=fake,
    )
    assert resultado == caminho_p12


def test_converter_pkcs12_falha_de_senha_ou_corrupcao_lanca_runtime_error(tmp_path: Path) -> None:
    """Valida que erro de senha ou corrupção no OpenSSL lança RuntimeError detalhado."""
    caminho_p12 = tmp_path / "original.p12"
    caminho_p12.write_bytes(b"p12_original")

    fake = ExecutorBuildFake()
    fake.enfileirar_resposta_comando(returncode=1, stderr="mac verify failure: invalid password")

    with pytest.raises(RuntimeError, match="senha incorreta ou arquivo corrompido") as exc_info:
        converter_pkcs12_para_formato_compativel_macos(caminho_p12, "senha-errada", executor=fake)
    assert "mac verify failure" in str(exc_info.value)


def test_importar_certificado_na_keychain_executa_sequencia_security(tmp_path: Path) -> None:
    """Garante que a sequência exata de comandos security é executada com parâmetros seguros."""
    caminho_p12 = tmp_path / "cert.p12"
    caminho_p12.write_bytes(b"cert_bytes")

    fake = ExecutorBuildFake()
    importar_certificado_na_keychain(
        caminho_p12=caminho_p12,
        senha_certificado="senha-cert",
        nome_keychain="build.keychain",
        senha_keychain="actions",
        executor=fake,
    )

    comandos = fake.comandos_executados
    assert any(c[:2] == ["security", "create-keychain"] for c in comandos)
    assert any(c[:2] == ["security", "default-keychain"] for c in comandos)
    assert any(c[:2] == ["security", "unlock-keychain"] for c in comandos)
    assert any(c[:2] == ["security", "set-keychain-settings"] for c in comandos)

    import_cmd = next(c for c in comandos if c[:2] == ["security", "import"])
    assert "-k" in import_cmd
    assert "build.keychain" in import_cmd
    assert "-P" in import_cmd
    assert "senha-cert" in import_cmd
    assert "-A" in import_cmd
    assert "-T" in import_cmd
    assert "/usr/bin/codesign" in import_cmd

    part_cmd = next(c for c in comandos if c[:2] == ["security", "set-key-partition-list"])
    assert "apple-tool:,apple:,codesign:" in part_cmd


def test_configurar_keychain_e_certificado_macos_pula_se_sem_certificado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida que a função orquestradora retorna False graciosamente se APPLE_CERT_P12 estiver vazio."""
    monkeypatch.setenv("APPLE_CERT_P12", "")
    monkeypatch.setenv("APPLE_CERT_PASSWORD", "")

    fake = ExecutorBuildFake()
    resultado = configurar_keychain_e_certificado_macos(executor=fake)

    assert resultado is False
    assert fake.comandos_executados == []


def test_configurar_keychain_e_certificado_macos_fluxo_completo_sucesso(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida fluxo orquestrador completo decodificando, convertendo e importando."""
    conteudo_b64 = base64.b64encode(b"CONTEUDO_P12_TESTE").decode("ascii")
    monkeypatch.setenv("APPLE_CERT_P12", conteudo_b64)
    monkeypatch.setenv("APPLE_CERT_PASSWORD", "secret-pass")

    fake = ExecutorBuildFake()
    sucesso = configurar_keychain_e_certificado_macos(
        diretorio_trabalho=tmp_path,
        executor=fake,
    )

    assert sucesso is True
    assert any(c[0] == "openssl" for c in fake.comandos_executados)
    assert any(c[:2] == ["security", "import"] for c in fake.comandos_executados)


def test_main_executa_e_retorna_zero_quando_configurado(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida ponto de entrada main() quando o certificado é provido via ambiente."""
    conteudo_b64 = base64.b64encode(b"CERT_MAIN").decode("ascii")
    monkeypatch.setenv("APPLE_CERT_P12", conteudo_b64)
    monkeypatch.setenv("APPLE_CERT_PASSWORD", "senha-main")

    fake = ExecutorBuildFake()
    codigo = main(executor=fake)

    assert codigo == 0
    assert len(fake.comandos_executados) == 8


def test_main_retorna_zero_mesmo_quando_pulado(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida que main() retorna zero para não quebrar o pipeline se o certificado não for provido."""
    monkeypatch.setenv("APPLE_CERT_P12", "")
    monkeypatch.setenv("APPLE_CERT_PASSWORD", "")

    fake = ExecutorBuildFake()
    assert main(executor=fake) == 0


def test_main_captura_excecao_e_retorna_um(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Valida que main() captura exceções e retorna código 1 com mensagem em stderr."""
    monkeypatch.setenv("APPLE_CERT_P12", "###BASE64_INVALIDO###")
    monkeypatch.setenv("APPLE_CERT_PASSWORD", "senha")

    fake = ExecutorBuildFake()
    codigo = main(executor=fake)

    assert codigo == 1
    assert "Erro fatal ao configurar certificado Apple Developer ID" in capsys.readouterr().err

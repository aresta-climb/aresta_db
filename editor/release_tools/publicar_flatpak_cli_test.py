# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários para o utilitário de linha de comando de bootstrap e publicação
do repositório Flatpak no Cloudflare R2 (editor.release_tools.publicar_flatpak_cli).
"""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

from editor.executor_build_fake import ExecutorBuildFake
from editor.release_tools import publicar_flatpak_cli
from editor.release_tools.publicar_flatpak_cli import (
    executar_bootstrap,
    executar_publicacao,
    gerar_bundle_flatpak,
    main,
)
from editor.release_tools.publicar_flatpak_r2 import PublicadorFlatpakR2
from editor.release_tools.servidor_http_release_fake import ServidorHttpReleaseFake
from serving.cliente_r2_fake import ClienteR2Fake


def test_executar_bootstrap_repositorio_remoto_existente(tmp_path: Path) -> None:
    """Quando o repositório remoto existe e a pasta é nova, inicializa, configura remoto e puxa commit."""
    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()
    fake = ExecutorBuildFake()

    with ServidorHttpReleaseFake(status_resposta=200) as servidor_r2:
        executar_bootstrap(
            repo_dir=diretorio_repo,
            url_summary=f"{servidor_r2.url_base}/flatpak/repo/summary",
            executor=fake,
        )

    assert len(fake.comandos_executados) == 3
    chamada_init, chamada_remote, chamada_pull = fake.comandos_executados

    assert "init" in chamada_init and "--mode=archive-z2" in chamada_init
    assert (
        "remote" in chamada_remote
        and "add" in chamada_remote
        and "--no-gpg-verify" in chamada_remote
    )
    assert "pull" in chamada_pull and "--mirror" in chamada_pull
    assert "--depth=1" in chamada_pull
    assert "--http-trusted" in chamada_pull
    assert "--disable-fsync" in chamada_pull
    assert "--max-outstanding-fetcher-requests=32" in chamada_pull


def test_executar_bootstrap_com_repo_ja_inicializado(tmp_path: Path) -> None:
    """Quando repo/config já existe, não deve chamar init novamente."""
    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()
    (diretorio_repo / "config").write_text("[core]\n", encoding="utf-8")
    fake = ExecutorBuildFake()

    with ServidorHttpReleaseFake(status_resposta=200) as servidor_r2:
        executar_bootstrap(
            repo_dir=diretorio_repo,
            url_summary=f"{servidor_r2.url_base}/flatpak/repo/summary",
            executor=fake,
        )

    assert len(fake.comandos_executados) == 2
    assert "remote" in fake.comandos_executados[0]
    assert "pull" in fake.comandos_executados[1]


def test_executar_bootstrap_repositorio_remoto_novo(tmp_path: Path) -> None:
    """Quando o repositório remoto não existe (HTTP 404), inicializa repositório limpo."""
    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()
    fake = ExecutorBuildFake()

    with ServidorHttpReleaseFake(status_resposta=404) as servidor_r2:
        executar_bootstrap(
            repo_dir=diretorio_repo,
            url_summary=f"{servidor_r2.url_base}/flatpak/repo/summary",
            executor=fake,
        )

    assert len(fake.comandos_executados) == 1
    assert "init" in fake.comandos_executados[0]
    assert "--mode=archive-z2" in fake.comandos_executados[0]


def test_executar_bootstrap_falha_pull_continua_graciosamente(tmp_path: Path) -> None:
    """Se pull do commit anterior falhar (ex: ref inexistente no remoto), não quebra o bootstrap."""
    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()

    def manipulador(
        cmd: list[str],
        cwd: Path | None,
        capturar_saida: bool,
        verificar: bool,
    ) -> subprocess.CompletedProcess[str]:
        del cwd, capturar_saida, verificar
        codigo = 1 if "pull" in cmd else 0
        return subprocess.CompletedProcess(args=cmd, returncode=codigo, stdout="", stderr="")

    fake = ExecutorBuildFake(manipulador_comando=manipulador)

    with ServidorHttpReleaseFake(status_resposta=200) as servidor_r2:
        executar_bootstrap(
            repo_dir=diretorio_repo,
            url_summary=f"{servidor_r2.url_base}/flatpak/repo/summary",
            executor=fake,
        )

    assert len(fake.comandos_executados) == 3


def test_executar_publicacao_sucesso(tmp_path: Path) -> None:
    """Executa o ciclo completo de sincronização, metadados e purga de cache com sucesso."""
    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()
    (diretorio_repo / "summary").write_bytes(b"SUMMARY")
    diretorio_meta = tmp_path / "dist_flatpak_meta"
    icone = tmp_path / "icone.png"
    icone.write_bytes(b"\x89PNG\r\n\x1a\n")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        publicador = PublicadorFlatpakR2(
            cliente_s3=cliente_r2,
            zone_id="fake_zone",
            api_token="fake_token",
            url_api_cloudflare=servidor_cf.url_base,
        )

        executar_publicacao(
            versao="0.5.0",
            repo_dir=diretorio_repo,
            chave_gpg_base64="GPG_BASE64_VALIDA",
            diretorio_meta=diretorio_meta,
            caminho_icone=icone,
            publicador=publicador,
        )

        chaves = cliente_r2.listar_chaves("aresta-serving")
        assert "flatpak/repo/summary" in chaves
        assert "flatpak/version.json" in chaves
        assert "flatpak/com.arestaclimb.Editor.flatpakref" in chaves
        assert "flatpak/aresta.flatpakrepo" in chaves
        assert "flatpak/logo.png" in chaves
        assert len(servidor_cf.requisicoes) == 1
        assert (
            "https://serving.arestaclimb.com/flatpak/version.json"
            in servidor_cf.requisicoes[0].corpo_json["files"]
        )


def test_executar_publicacao_sem_chave_gpg_falha(tmp_path: Path) -> None:
    """Se a chave pública GPG estiver vazia, deve levantar ValueError impedindo publicação desprotegida."""
    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()

    with pytest.raises(ValueError, match="chave pública GPG"):
        executar_publicacao(
            versao="0.5.0",
            repo_dir=diretorio_repo,
            chave_gpg_base64="",
            publicador=PublicadorFlatpakR2(cliente_s3=ClienteR2Fake()),
        )


def test_executar_publicacao_sem_credenciais_cloudflare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Quando credenciais da Cloudflare não estiverem configuradas, não dispara purga HTTP."""
    monkeypatch.delenv("CLOUDFLARE_ZONE_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_CACHE_PURGE_API_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)

    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()
    (diretorio_repo / "summary").write_bytes(b"SUMMARY")
    diretorio_meta = tmp_path / "meta"
    icone = tmp_path / "logo.png"
    icone.write_bytes(b"\x89PNG")

    cliente_r2 = ClienteR2Fake()
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        publicador = PublicadorFlatpakR2(
            cliente_s3=cliente_r2,
            zone_id=None,
            api_token=None,
            url_api_cloudflare=servidor_cf.url_base,
        )

        executar_publicacao(
            versao="0.5.0",
            repo_dir=diretorio_repo,
            chave_gpg_base64="GPG_BASE64",
            diretorio_meta=diretorio_meta,
            caminho_icone=icone,
            publicador=publicador,
        )

        assert "flatpak/repo/summary" in cliente_r2.listar_chaves("aresta-serving")
        assert "flatpak/version.json" in cliente_r2.listar_chaves("aresta-serving")
        assert servidor_cf.requisicoes == []


def test_main_cli_bootstrap(tmp_path: Path) -> None:
    """Testa invocação do comando 'bootstrap' via linha de comando."""
    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()
    fake = ExecutorBuildFake()

    with ServidorHttpReleaseFake(status_resposta=404) as servidor_r2:
        codigo = main(
            [
                "bootstrap",
                "--repo-dir",
                str(diretorio_repo),
                "--url-summary",
                f"{servidor_r2.url_base}/summary",
            ],
            executor=fake,
        )

    assert codigo == 0
    assert len(fake.comandos_executados) == 1
    assert "init" in fake.comandos_executados[0]


def test_main_cli_publicar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Testa invocação do comando 'publicar' via linha de comando com metadados padrão."""
    monkeypatch.delenv("CLOUDFLARE_ZONE_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_CACHE_PURGE_API_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)

    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()
    (diretorio_repo / "summary").write_bytes(b"SUM")
    icone = tmp_path / "logo.png"
    icone.write_bytes(b"\x89PNG")

    cliente_r2 = ClienteR2Fake()
    publicador = PublicadorFlatpakR2(cliente_s3=cliente_r2, zone_id=None, api_token=None)

    monkeypatch.chdir(tmp_path)
    codigo = main(
        [
            "publicar",
            "--versao",
            "0.5.0",
            "--repo-dir",
            str(diretorio_repo),
            "--chave-gpg-b64",
            "GPG_VALIDA",
            "--caminho-icone",
            str(icone),
        ],
        publicador=publicador,
    )

    assert codigo == 0
    assert (tmp_path / "dist_flatpak_meta" / "version.json").exists()
    assert "flatpak/logo.png" in cliente_r2.listar_chaves("aresta-serving")


def test_main_cli_publicar_com_icone_customizado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Testa invocação do comando 'publicar' passando parâmetro --caminho-icone e --diretorio-meta."""
    monkeypatch.delenv("CLOUDFLARE_ZONE_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_CACHE_PURGE_API_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)

    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()
    diretorio_meta = tmp_path / "meta_custom"
    icone = tmp_path / "custom.png"
    icone.write_bytes(b"png_custom")

    cliente_r2 = ClienteR2Fake()
    publicador = PublicadorFlatpakR2(cliente_s3=cliente_r2, zone_id=None, api_token=None)

    codigo = main(
        [
            "publicar",
            "--versao",
            "0.5.0",
            "--repo-dir",
            str(diretorio_repo),
            "--chave-gpg-b64",
            "GPG_VALIDA",
            "--diretorio-meta",
            str(diretorio_meta),
            "--caminho-icone",
            str(icone),
        ],
        publicador=publicador,
    )

    assert codigo == 0
    assert (diretorio_meta / "logo.png").read_bytes() == b"png_custom"
    assert cliente_r2.obter_conteudo("aresta-serving", "flatpak/logo.png") == b"png_custom"


def test_main_cli_sem_subcomando() -> None:
    """Sem subcomando deve exibir ajuda e retornar código de erro."""
    codigo = main([])
    assert codigo != 0


def test_gerar_bundle_flatpak_comando(tmp_path: Path) -> None:
    """Verifica que gerar_bundle_flatpak invoca flatpak build-bundle com e sem flags opcionais."""
    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()
    saida_bundle = tmp_path / "dist" / "EditorAresta-0.5.0.flatpak"
    fake = ExecutorBuildFake()

    resultado = gerar_bundle_flatpak(
        repo_dir=diretorio_repo,
        caminho_saida_bundle=saida_bundle,
        app_id="com.arestaclimb.Editor",
        branch="stable",
        chave_gpg_id="CHAVE123",
        executor=fake,
    )

    assert resultado == saida_bundle.resolve()
    assert len(fake.comandos_executados) == 1
    cmd = fake.comandos_executados[0]
    assert cmd[0] == "flatpak"
    assert cmd[1] == "build-bundle"
    assert "--gpg-sign=CHAVE123" in cmd
    assert any("--runtime-repo=" in c for c in cmd)
    assert str(saida_bundle.resolve()) in cmd
    assert "com.arestaclimb.Editor" in cmd
    assert "stable" in cmd

    # Sem chave GPG e sem runtime_repo
    gerar_bundle_flatpak(
        repo_dir=diretorio_repo,
        caminho_saida_bundle=saida_bundle,
        chave_gpg_id=None,
        runtime_repo="",
        executor=fake,
    )
    cmd_minimo = fake.comandos_executados[1]
    assert not any("--gpg-sign=" in c for c in cmd_minimo)
    assert not any("--runtime-repo=" in c for c in cmd_minimo)


def test_main_cli_empacotar(tmp_path: Path) -> None:
    """Testa invocação do subcomando 'empacotar' via linha de comando."""
    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()
    saida_bundle = tmp_path / "EditorAresta.flatpak"
    fake = ExecutorBuildFake()

    codigo = main(
        [
            "empacotar",
            "--repo-dir",
            str(diretorio_repo),
            "--saida",
            str(saida_bundle),
            "--chave-gpg-id",
            "CHAVE123",
        ],
        executor=fake,
    )

    assert codigo == 0
    assert len(fake.comandos_executados) == 1
    assert "--gpg-sign=CHAVE123" in fake.comandos_executados[0]


def test_import_modulo_sem_raiz_no_sys_path() -> None:
    """Garante que a inserção da raiz no sys.path é exercitada quando ausente e quando presente."""
    raiz_repo = str(Path(publicar_flatpak_cli.__file__).resolve().parents[2])
    sys_path_original = list(sys.path)
    try:
        sys.path[:] = [p for p in sys.path if p != raiz_repo]
        importlib.reload(publicar_flatpak_cli)
        assert sys.path[0] == raiz_repo
        importlib.reload(publicar_flatpak_cli)
        assert raiz_repo in sys.path
    finally:
        sys.path[:] = sys_path_original

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

import pytest

from editor.ia.registro_acp_fake import (
    AmbienteSistemaAcpFake,
    RegistroAcpFake,
    criar_targz_bytes,
    criar_zip_bytes,
    sha256_bytes,
)


def test_registro_acp_fake_retorna_manifesto_e_registra_url() -> None:
    fake = RegistroAcpFake(manifesto={"version": "1.0.0", "agents": []})

    dados = fake.obter_json("https://cdn.example/registry.json", timeout=5.0)

    assert dados == {"version": "1.0.0", "agents": []}
    assert fake.urls_consultadas == ["https://cdn.example/registry.json"]


def test_registro_acp_fake_simula_erro_de_rede_no_manifesto() -> None:
    fake = RegistroAcpFake(erro_json=ConnectionError("sem internet"))

    with pytest.raises(ConnectionError, match="sem internet"):
        fake.obter_json("https://cdn.example/registry.json", timeout=5.0)


def test_registro_acp_fake_baixa_arquivo_com_progresso_e_falha_quando_ausente(
    tmp_path: Path,
) -> None:
    conteudo = b"binario-teste-acp"
    fake = RegistroAcpFake(arquivos_por_url={"https://cdn.example/agy.exe": conteudo})
    progresso: list[tuple[int, int]] = []
    destino = tmp_path / "baixado.exe"

    fake.baixar_arquivo(
        "https://cdn.example/agy.exe",
        destino,
        timeout=10.0,
        ao_progresso=lambda lidos, total: progresso.append((lidos, total)),
    )

    assert destino.read_bytes() == conteudo
    assert progresso == [(len(conteudo), len(conteudo))]
    assert fake.downloads_realizados == ["https://cdn.example/agy.exe"]

    with pytest.raises(FileNotFoundError, match="não registrado"):
        fake.baixar_arquivo("https://cdn.example/inexistente.exe", tmp_path / "x", timeout=5.0)


def test_registro_acp_fake_simula_erro_no_download(tmp_path: Path) -> None:
    fake = RegistroAcpFake(erro_download=TimeoutError("timeout download"))

    with pytest.raises(TimeoutError, match="timeout download"):
        fake.baixar_arquivo("https://cdn.example/a", tmp_path / "a", timeout=5.0)


def test_ambiente_sistema_acp_fake_resolve_path_e_diretorios(tmp_path: Path) -> None:
    binario = tmp_path / "agy.exe"
    binario.write_bytes(b"mz")
    env = AmbienteSistemaAcpFake(
        sistema="win32",
        arquitetura="x86_64",
        em_flatpak=False,
        executaveis_path={"agy": binario},
        diretorios_busca=[tmp_path],
    )

    assert env.encontrar_no_path("agy") == binario
    assert env.encontrar_no_path("desconhecido") is None
    assert env.diretorios_busca_local() == [tmp_path]


def test_helpers_empacotamento_fake_geram_zip_targz_e_sha256() -> None:
    z_bytes = criar_zip_bytes({"bin/agy": b"elf"})
    t_bytes = criar_targz_bytes({"agy": b"elf"})

    assert len(sha256_bytes(z_bytes)) == 64
    assert len(sha256_bytes(t_bytes)) == 64

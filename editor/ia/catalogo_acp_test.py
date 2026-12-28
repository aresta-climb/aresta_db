# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io
import json
import stat
import tarfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from editor.ia.catalogo_acp import (
    ID_AGENTE_RECOMENDADO,
    URL_ACP_REGISTRY_OFICIAL,
    AmbienteSistemaAcpPadrao,
    ClienteHttpRegistroHttpx,
    ErroCatalogoAcp,
    ErroIntegridadeAcp,
    GestorCatalogoAcp,
    chave_plataforma_registry,
    preparar_comando_subprocesso,
)
from editor.ia.preferencias_ia import PreferenciasIa
from editor.ia.registro_acp_fake import (
    AmbienteSistemaAcpFake,
    RegistroAcpFake,
    criar_targz_bytes,
    criar_zip_bytes,
    sha256_bytes,
)


def _criar_manifesto_basico(
    *,
    conteudo_exe: bytes = b"MZ-antigravity-exe",
    conteudo_targz: bytes | None = None,
    conteudo_zip: bytes | None = None,
) -> tuple[dict[str, object], dict[str, bytes]]:
    targz = (
        conteudo_targz if conteudo_targz is not None else criar_targz_bytes({"antigravity": b"ELF"})
    )
    zip_data = (
        conteudo_zip if conteudo_zip is not None else criar_zip_bytes({"opencode.exe": b"MZ-oc"})
    )
    url_win = "https://cdn.example/antigravity/windows-x64.exe"
    url_linux = "https://cdn.example/antigravity/linux-x64.tar.gz"
    url_oc = "https://cdn.example/opencode/windows-x64.zip"
    manifesto: dict[str, object] = {
        "version": "1.0.0",
        "agents": [
            {
                "id": "codex-acp",
                "name": "Codex",
                "version": "1.0.0",
                "description": "Agente Codex",
                "distribution": {"npx": {"package": "@zed-industries/codex-acp", "args": []}},
            },
            {
                "id": "opencode",
                "name": "OpenCode",
                "version": "2.6.4",
                "description": "Agente OpenCode",
                "distribution": {
                    "binary": {
                        "windows-x86_64": {
                            "archive": url_oc,
                            "cmd": "./opencode.exe",
                            "args": ["acp"],
                            "sha256": sha256_bytes(zip_data),
                        }
                    }
                },
            },
            {
                "id": ID_AGENTE_RECOMENDADO,
                "name": "Google Antigravity",
                "version": "1.6.1",
                "description": "Agente do Google",
                "distribution": {
                    "binary": {
                        "windows-x86_64": {
                            "archive": url_win,
                            "cmd": "./cli_windows_x64.exe",
                            "args": ["acp", "--process-per-session"],
                            "sha256": sha256_bytes(conteudo_exe),
                        },
                        "linux-x86_64": {
                            "archive": url_linux,
                            "cmd": "./antigravity",
                            "args": ["acp", "--process-per-session"],
                            "sha256": sha256_bytes(targz),
                        },
                    }
                },
            },
        ],
    }
    return manifesto, {url_win: conteudo_exe, url_linux: targz, url_oc: zip_data}


def test_chave_plataforma_registry_mapeia_arquiteturas_e_falha_em_desconhecida() -> None:
    assert chave_plataforma_registry("win32", "AMD64") == "windows-x86_64"
    assert chave_plataforma_registry("win32", "ARM64") == "windows-aarch64"
    assert chave_plataforma_registry("darwin", "arm64") == "darwin-aarch64"
    assert chave_plataforma_registry("darwin", "x86_64") == "darwin-x86_64"
    assert chave_plataforma_registry("linux", "x86_64") == "linux-x86_64"
    assert chave_plataforma_registry("linux", "aarch64") == "linux-aarch64"

    with pytest.raises(ErroCatalogoAcp, match="Plataforma não suportada"):
        chave_plataforma_registry("freebsd", "x86_64")
    with pytest.raises(ErroCatalogoAcp, match="Arquitetura não suportada"):
        chave_plataforma_registry("linux", "mips")


def test_preparar_comando_subprocesso_windows_envelopa_cmd_e_aplica_create_no_window() -> None:
    cmd_exe, args_exe, kwargs_exe = preparar_comando_subprocesso(
        r"C:\Users\u\AppData\Local\agy\bin\agy.exe",
        ["acp"],
        sistema="win32",
    )
    assert cmd_exe.endswith("agy.exe")
    assert args_exe == ["acp"]
    assert kwargs_exe["creationflags"] == 0x08000000

    cmd_shim, args_shim, kwargs_shim = preparar_comando_subprocesso(
        r"C:\Users\u\AppData\Roaming\npm\npx.cmd",
        ["-y", "@zed-industries/codex-acp"],
        sistema="win32",
    )
    assert cmd_shim == "cmd.exe"
    assert args_shim == [
        "/d",
        "/c",
        r"C:\Users\u\AppData\Roaming\npm\npx.cmd",
        "-y",
        "@zed-industries/codex-acp",
    ]
    assert kwargs_shim["creationflags"] == 0x08000000

    cmd_posix, args_posix, kwargs_posix = preparar_comando_subprocesso(
        "/usr/local/bin/agy", ["acp"], sistema="linux"
    )
    assert (cmd_posix, args_posix, kwargs_posix) == ("/usr/local/bin/agy", ["acp"], {})


def test_carregar_catalogo_ordena_antigravity_primeiro_salva_cache_e_detecta_cli_local(
    tmp_path: Path,
) -> None:
    manifesto, arquivos = _criar_manifesto_basico()
    agy_local = tmp_path / "local_bin" / "agy.exe"
    agy_local.parent.mkdir(parents=True)
    agy_local.write_bytes(b"MZ-local")

    fake_http = RegistroAcpFake(manifesto=manifesto, arquivos_por_url=arquivos)
    fake_env = AmbienteSistemaAcpFake(
        sistema="win32",
        arquitetura="AMD64",
        diretorios_busca=[agy_local.parent],
    )
    gestor = GestorCatalogoAcp(
        diretorio_base=tmp_path / "dados",
        cliente_http=fake_http,
        ambiente=fake_env,
    )

    agentes, aviso = gestor.carregar_catalogo()

    assert gestor.sistema_atual == "win32"
    assert aviso is None
    assert fake_http.urls_consultadas == [URL_ACP_REGISTRY_OFICIAL]
    assert agentes[0].id == ID_AGENTE_RECOMENDADO
    assert agentes[0].recomendado is True
    assert agentes[0].instalado is True
    assert agentes[0].origem_instalacao == "local"
    assert agentes[0].comando == str(agy_local)
    assert gestor.caminho_cache_registry.is_file()


def test_carregar_catalogo_usa_cache_quando_offline_e_reporta_aviso_explicito(
    tmp_path: Path,
) -> None:
    manifesto, arquivos = _criar_manifesto_basico()
    dados_dir = tmp_path / "dados"
    fake_env = AmbienteSistemaAcpFake(sistema="win32", arquitetura="AMD64")

    # Primeiro popula o cache
    GestorCatalogoAcp(
        diretorio_base=dados_dir,
        cliente_http=RegistroAcpFake(manifesto=manifesto, arquivos_por_url=arquivos),
        ambiente=fake_env,
    ).carregar_catalogo()

    # Agora fica offline
    gestor_offline = GestorCatalogoAcp(
        diretorio_base=dados_dir,
        cliente_http=RegistroAcpFake(erro_json=ConnectionError("sem internet")),
        ambiente=fake_env,
    )
    agentes, aviso = gestor_offline.carregar_catalogo(forcar_atualizacao=True)

    assert aviso is not None and "offline" in aviso.lower()
    assert any(a.id == ID_AGENTE_RECOMENDADO for a in agentes)


def test_carregar_catalogo_offline_sem_cache_retorna_apenas_agentes_locais_detectados(
    tmp_path: Path,
) -> None:
    agy_local = tmp_path / "agy.exe"
    agy_local.write_bytes(b"MZ")
    fake_env = AmbienteSistemaAcpFake(
        sistema="win32",
        arquitetura="AMD64",
        executaveis_path={"agy": agy_local},
    )
    gestor = GestorCatalogoAcp(
        diretorio_base=tmp_path / "dados",
        cliente_http=RegistroAcpFake(erro_json=ConnectionError("sem rede")),
        ambiente=fake_env,
    )

    agentes, aviso = gestor.carregar_catalogo()

    assert aviso is not None
    assert len(agentes) == 1
    assert agentes[0].id == ID_AGENTE_RECOMENDADO
    assert agentes[0].instalado is True


def test_instalar_agente_binario_exe_zip_e_targz_com_verificacao_sha256(tmp_path: Path) -> None:
    manifesto, arquivos = _criar_manifesto_basico()
    fake_http = RegistroAcpFake(manifesto=manifesto, arquivos_por_url=arquivos)

    # 1. Executável direto (.exe no Windows)
    gestor_win = GestorCatalogoAcp(
        diretorio_base=tmp_path / "win",
        cliente_http=fake_http,
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="AMD64"),
    )
    agentes_win, _ = gestor_win.carregar_catalogo()
    antigravity = next(a for a in agentes_win if a.id == ID_AGENTE_RECOMENDADO)
    opencode = next(a for a in agentes_win if a.id == "opencode")

    exe_instalado = gestor_win.instalar_agente_binario(antigravity)
    assert exe_instalado.is_file()
    assert exe_instalado.name == "cli_windows_x64.exe"

    # 2. Arquivo .zip (OpenCode no Windows)
    oc_instalado = gestor_win.instalar_agente_binario(opencode)
    assert oc_instalado.is_file()
    assert oc_instalado.name == "opencode.exe"

    # Releitura agora detecta como gerenciado
    agentes_recarregados, _ = gestor_win.carregar_catalogo()
    ag_pos = next(a for a in agentes_recarregados if a.id == ID_AGENTE_RECOMENDADO)
    assert ag_pos.instalado is True
    assert ag_pos.origem_instalacao == "gerenciado"

    # 3. Arquivo .tar.gz no Linux Flatpak (isolado dentro de diretorio_base)
    gestor_flatpak = GestorCatalogoAcp(
        diretorio_base=tmp_path / "flatpak_data",
        cliente_http=fake_http,
        ambiente=AmbienteSistemaAcpFake(
            sistema="linux",
            arquitetura="x86_64",
            em_flatpak=True,
            executaveis_path={"agy": tmp_path / "nao_deve_ser_usado"},
        ),
    )
    assert gestor_flatpak.detectar_agentes_locais() == {}
    agentes_fp, _ = gestor_flatpak.carregar_catalogo()
    ag_fp = next(a for a in agentes_fp if a.id == ID_AGENTE_RECOMENDADO)
    assert ag_fp.instalado is False
    bin_fp = gestor_flatpak.instalar_agente_binario(ag_fp)
    assert bin_fp.is_file()
    assert bin_fp.is_relative_to(tmp_path / "flatpak_data")


def test_instalar_agente_rejeita_divergencia_sha256_e_limpa_temporario(tmp_path: Path) -> None:
    manifesto, arquivos = _criar_manifesto_basico(conteudo_exe=b"conteudo-original")
    url_win = "https://cdn.example/antigravity/windows-x64.exe"
    arquivos[url_win] = b"conteudo-adulterado"
    gestor = GestorCatalogoAcp(
        diretorio_base=tmp_path / "dados",
        cliente_http=RegistroAcpFake(manifesto=manifesto, arquivos_por_url=arquivos),
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="AMD64"),
    )
    agentes, _ = gestor.carregar_catalogo()
    ag = next(a for a in agentes if a.id == ID_AGENTE_RECOMENDADO)

    with pytest.raises(ErroIntegridadeAcp, match="SHA-256"):
        gestor.instalar_agente_binario(ag)

    assert not (tmp_path / "dados" / "agentes" / ID_AGENTE_RECOMENDADO).exists()


def test_instalar_agente_bloqueia_path_traversal_e_symlink_em_zip_e_targz(tmp_path: Path) -> None:
    # ZIP com path traversal
    buf_traversal = io.BytesIO()
    with zipfile.ZipFile(buf_traversal, "w") as zf:
        zf.writestr("../escapou.exe", b"evil")
    zip_traversal = buf_traversal.getvalue()

    # ZIP com symlink
    buf_symlink = io.BytesIO()
    with zipfile.ZipFile(buf_symlink, "w") as zf:
        info = zipfile.ZipInfo("opencode.exe")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    zip_symlink = buf_symlink.getvalue()

    # TAR.GZ com path traversal
    buf_tar = io.BytesIO()
    with tarfile.open(fileobj=buf_tar, mode="w:gz") as tf:
        ti = tarfile.TarInfo(name="../fora.sh")
        payload = b"evil"
        ti.size = len(payload)
        tf.addfile(ti, io.BytesIO(payload))
    tar_traversal = buf_tar.getvalue()

    for idx, zip_bad in enumerate((zip_traversal, zip_symlink)):
        manifesto, arquivos = _criar_manifesto_basico(conteudo_zip=zip_bad)
        gestor = GestorCatalogoAcp(
            diretorio_base=tmp_path / f"z{idx}",
            cliente_http=RegistroAcpFake(manifesto=manifesto, arquivos_por_url=arquivos),
            ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="AMD64"),
        )
        agentes, _ = gestor.carregar_catalogo()
        oc = next(a for a in agentes if a.id == "opencode")
        with pytest.raises(ErroIntegridadeAcp):
            gestor.instalar_agente_binario(oc)

    manifesto_tar, arquivos_tar = _criar_manifesto_basico(conteudo_targz=tar_traversal)
    gestor_lin = GestorCatalogoAcp(
        diretorio_base=tmp_path / "tar_bad",
        cliente_http=RegistroAcpFake(manifesto=manifesto_tar, arquivos_por_url=arquivos_tar),
        ambiente=AmbienteSistemaAcpFake(sistema="linux", arquitetura="x86_64"),
    )
    agentes_lin, _ = gestor_lin.carregar_catalogo()
    ag_lin = next(a for a in agentes_lin if a.id == ID_AGENTE_RECOMENDADO)
    with pytest.raises(ErroIntegridadeAcp):
        gestor_lin.instalar_agente_binario(ag_lin)


def test_resolver_execucao_agente_cobre_customizado_local_npx_e_erro_nao_instalado(
    tmp_path: Path,
) -> None:
    manifesto, arquivos = _criar_manifesto_basico()
    npx_cmd = tmp_path / "npx.cmd"
    npx_cmd.write_text("@echo off\n", encoding="utf-8")
    gestor = GestorCatalogoAcp(
        diretorio_base=tmp_path / "dados",
        cliente_http=RegistroAcpFake(manifesto=manifesto, arquivos_por_url=arquivos),
        ambiente=AmbienteSistemaAcpFake(
            sistema="win32",
            arquitetura="AMD64",
            executaveis_path={"npx": npx_cmd},
        ),
    )
    agentes, _ = gestor.carregar_catalogo()

    # 1. Customizado
    res_custom = gestor.resolver_execucao_agente(
        PreferenciasIa(agente_comando_customizado="meu-bin", agente_args_customizados=["acp"]),
        agentes,
    )
    assert res_custom.comando == "meu-bin"
    assert res_custom.args == ["acp"]
    assert res_custom.transport_kwargs["creationflags"] == 0x08000000

    # 2. Via npx disponível no PATH
    res_npx = gestor.resolver_execucao_agente(
        PreferenciasIa(agente_selecionado_id="codex-acp"),
        agentes,
    )
    assert res_npx.comando == "cmd.exe"
    assert "@zed-industries/codex-acp" in res_npx.args

    # 3. Agente binary ainda não instalado -> ErroCatalogoAcp
    with pytest.raises(ErroCatalogoAcp, match="não está instalado"):
        gestor.resolver_execucao_agente(
            PreferenciasIa(agente_selecionado_id=ID_AGENTE_RECOMENDADO),
            agentes,
        )

    # 4. Nenhum agente configurado -> ErroCatalogoAcp
    with pytest.raises(ErroCatalogoAcp, match="Nenhum agente"):
        gestor.resolver_execucao_agente(PreferenciasIa(), agentes)

    # 5. Agente sem suporte a instalação binária -> ErroCatalogoAcp
    codex = next(a for a in agentes if a.id == "codex-acp")
    with pytest.raises(ErroCatalogoAcp, match="não oferece binário"):
        gestor.instalar_agente_binario(codex)


def test_ambiente_sistema_padrao_expoe_propriedades_basicas(tmp_path: Path) -> None:
    env = AmbienteSistemaAcpPadrao()
    assert isinstance(env.sistema, str) and env.sistema
    assert isinstance(env.arquitetura, str) and env.arquitetura
    assert isinstance(env.em_flatpak, bool)
    assert isinstance(env.diretorios_busca_local(), list)
    assert env.encontrar_no_path("comando_que_certamente_nao_existe_aresta_999") is None

    # Flatpak: retorna sempre lista vazia
    env_flatpak = AmbienteSistemaAcpPadrao(sistema="linux", em_flatpak=True)
    assert env_flatpak.diretorios_busca_local() == []

    # Windows com LOCALAPPDATA, APPDATA e .local/bin existentes
    home_win = tmp_path / "home_win"
    local_app = tmp_path / "local_app"
    app_data = tmp_path / "app_data"
    (local_app / "agy" / "bin").mkdir(parents=True)
    (local_app / "Programs").mkdir(parents=True)
    (home_win / ".local" / "bin").mkdir(parents=True)
    (app_data / "npm").mkdir(parents=True)
    env_win = AmbienteSistemaAcpPadrao(
        sistema="win32",
        arquitetura="AMD64",
        em_flatpak=False,
        home=home_win,
        ambiente={"LOCALAPPDATA": str(local_app), "APPDATA": str(app_data)},
    )
    assert env_win.diretorios_busca_local() == [
        local_app / "agy" / "bin",
        local_app / "Programs",
        home_win / ".local" / "bin",
        app_data / "npm",
    ]

    # Windows sem variáveis de ambiente
    env_win_vazio = AmbienteSistemaAcpPadrao(
        sistema="win32",
        em_flatpak=False,
        home=home_win,
        ambiente={},
    )
    assert env_win_vazio.diretorios_busca_local() == [home_win / ".local" / "bin"]

    # macOS e Linux
    home_posix = tmp_path / "home_posix"
    (home_posix / ".local" / "bin").mkdir(parents=True)
    env_mac = AmbienteSistemaAcpPadrao(sistema="darwin", em_flatpak=False, home=home_posix)
    assert home_posix / ".local" / "bin" in env_mac.diretorios_busca_local()

    env_linux = AmbienteSistemaAcpPadrao(sistema="linux", em_flatpak=False, home=home_posix)
    assert home_posix / ".local" / "bin" in env_linux.diretorios_busca_local()


def test_cliente_http_registro_httpx_consulta_json_e_baixa_arquivo_em_loopback(
    tmp_path: Path,
) -> None:
    """Valida ClienteHttpRegistroHttpx contra servidor HTTP real em 127.0.0.1."""
    conteudo_binario = b"A" * 1024 + b"B" * 512

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/registry.json":
                corpo = json.dumps({"version": "1.0.0", "agents": []}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
            elif self.path == "/lista.json":
                corpo = json.dumps(["nao", "eh", "dict"]).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
            elif self.path == "/artefato.bin":
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(conteudo_binario)))
                self.end_headers()
                self.wfile.write(conteudo_binario)
            else:
                self.send_response(500)
                self.end_headers()

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{servidor.server_address[1]}"
        cliente = ClienteHttpRegistroHttpx()

        assert cliente.obter_json(f"{base}/registry.json") == {"version": "1.0.0", "agents": []}
        with pytest.raises(ErroCatalogoAcp, match="não é um objeto JSON"):
            cliente.obter_json(f"{base}/lista.json")
        with pytest.raises(httpx.HTTPStatusError):
            cliente.obter_json(f"{base}/erro")

        eventos_progresso: list[tuple[int, int]] = []
        destino1 = tmp_path / "dl" / "artefato1.bin"
        cliente.baixar_arquivo(
            f"{base}/artefato.bin",
            destino1,
            ao_progresso=lambda lidos, total: eventos_progresso.append((lidos, total)),
        )
        assert destino1.read_bytes() == conteudo_binario
        assert eventos_progresso and eventos_progresso[-1] == (
            len(conteudo_binario),
            len(conteudo_binario),
        )

        destino2 = tmp_path / "dl" / "artefato2.bin"
        cliente.baixar_arquivo(f"{base}/artefato.bin", destino2)
        assert destino2.read_bytes() == conteudo_binario
    finally:
        servidor.shutdown()
        servidor.server_close()
        thread.join(timeout=3.0)


def test_catalogo_cobre_cache_corrompido_entradas_invalidas_reinstalacao_uvx_e_erros(
    tmp_path: Path,
) -> None:
    # ZIP com subdiretório explícito e binário + entrada inválida ignorada no manifesto
    buf_zip_dir = io.BytesIO()
    with zipfile.ZipFile(buf_zip_dir, "w") as zf:
        zf.writestr("sub/", b"")
        zf.writestr("opencode.exe", b"MZ-v2")
    zip_com_dir = buf_zip_dir.getvalue()

    manifesto, arquivos = _criar_manifesto_basico(conteudo_zip=zip_com_dir)
    agentes_raw = list(manifesto["agents"])  # type: ignore[arg-type]
    agentes_raw.append({"id": ""})
    agentes_raw.append(
        {
            "id": "fast-agent",
            "name": "Fast Agent",
            "version": "1.0.0",
            "distribution": {"uvx": {"package": "fast-agent-acp", "args": ["--acp"]}},
        }
    )
    manifesto["agents"] = agentes_raw

    dados = tmp_path / "dados"
    cache_arq = dados / "agentes" / "registry_cache.json"
    cache_arq.parent.mkdir(parents=True)
    cache_arq.write_text("{json corrompido", encoding="utf-8")

    uvx_bin = tmp_path / "uvx"
    uvx_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    gestor = GestorCatalogoAcp(
        diretorio_base=dados,
        cliente_http=RegistroAcpFake(manifesto=manifesto, arquivos_por_url=arquivos),
        ambiente=AmbienteSistemaAcpFake(
            sistema="win32",
            arquitetura="AMD64",
            executaveis_path={"uvx": uvx_bin},
        ),
    )
    agentes, aviso = gestor.carregar_catalogo()
    assert aviso is None

    # Instala OpenCode duas vezes (cobre extração com diretório + substituição de versão existente)
    oc = next(a for a in agentes if a.id == "opencode")
    assert gestor.instalar_agente_binario(oc).is_file()
    assert gestor.instalar_agente_binario(oc).is_file()

    # Resolve agente gerenciado instalado e agente uvx
    agentes2, _ = gestor.carregar_catalogo()
    res_ger = gestor.resolver_execucao_agente(
        PreferenciasIa(agente_selecionado_id="opencode"), agentes2
    )
    assert res_ger.agente_id == "opencode"

    res_uvx = gestor.resolver_execucao_agente(
        PreferenciasIa(agente_selecionado_id="fast-agent"), agentes2
    )
    assert res_uvx.agente_id == "fast-agent"
    assert "fast-agent-acp" in res_uvx.args

    # Agente desconhecido e npx/uvx ausentes em Flatpak
    with pytest.raises(ErroCatalogoAcp, match="não encontrado"):
        gestor.resolver_execucao_agente(
            PreferenciasIa(agente_selecionado_id="nao-existe"), agentes2
        )

    gestor_fp = GestorCatalogoAcp(
        diretorio_base=tmp_path / "fp",
        cliente_http=RegistroAcpFake(manifesto=manifesto, arquivos_por_url=arquivos),
        ambiente=AmbienteSistemaAcpFake(sistema="linux", arquitetura="x86_64", em_flatpak=True),
    )
    agentes_fp, _ = gestor_fp.carregar_catalogo()
    with pytest.raises(ErroCatalogoAcp, match="não está instalado"):
        gestor_fp.resolver_execucao_agente(
            PreferenciasIa(agente_selecionado_id="codex-acp"), agentes_fp
        )
    with pytest.raises(ErroCatalogoAcp, match="não está instalado"):
        gestor_fp.resolver_execucao_agente(
            PreferenciasIa(agente_selecionado_id="fast-agent"), agentes_fp
        )

    # Erro de download -> ErroCatalogoAcp + limpeza de _tmp
    gestor_erro_dl = GestorCatalogoAcp(
        diretorio_base=tmp_path / "dl_err",
        cliente_http=RegistroAcpFake(manifesto=manifesto, erro_download=TimeoutError("rede caiu")),
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="AMD64"),
    )
    with pytest.raises(ErroCatalogoAcp, match="Não foi possível instalar"):
        gestor_erro_dl.instalar_agente_binario(oc)

    # ZIP sem o executável declarado -> ErroIntegridadeAcp
    zip_vazio = criar_zip_bytes({"outro.txt": b"oi"})
    m_sem_exe, a_sem_exe = _criar_manifesto_basico(conteudo_zip=zip_vazio)
    gestor_sem_exe = GestorCatalogoAcp(
        diretorio_base=tmp_path / "sem_exe",
        cliente_http=RegistroAcpFake(manifesto=m_sem_exe, arquivos_por_url=a_sem_exe),
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="AMD64"),
    )
    ags_se, _ = gestor_sem_exe.carregar_catalogo()
    oc_se = next(a for a in ags_se if a.id == "opencode")
    with pytest.raises(ErroIntegridadeAcp, match="não encontrado após extração"):
        gestor_sem_exe.instalar_agente_binario(oc_se)

    # TAR.GZ com symlink -> ErroIntegridadeAcp
    buf_tar_sym = io.BytesIO()
    with tarfile.open(fileobj=buf_tar_sym, mode="w:gz") as tf:
        ti = tarfile.TarInfo(name="antigravity")
        ti.type = tarfile.SYMTYPE
        ti.linkname = "/bin/sh"
        tf.addfile(ti)
    m_sym, a_sym = _criar_manifesto_basico(conteudo_targz=buf_tar_sym.getvalue())
    gestor_sym = GestorCatalogoAcp(
        diretorio_base=tmp_path / "tar_sym",
        cliente_http=RegistroAcpFake(manifesto=m_sym, arquivos_por_url=a_sym),
        ambiente=AmbienteSistemaAcpFake(sistema="linux", arquitetura="x86_64"),
    )
    ags_sym, _ = gestor_sym.carregar_catalogo()
    ag_sym = next(a for a in ags_sym if a.id == ID_AGENTE_RECOMENDADO)
    with pytest.raises(ErroIntegridadeAcp, match="Link bloqueado"):
        gestor_sym.instalar_agente_binario(ag_sym)

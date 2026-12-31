# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Orquestrador de Smoke Test Pós-Build Offline para os binários distribuídos do Editor Aresta
(Windows PyInstaller/MSIX, macOS .app ARM64 e Intel sob Rosetta 2, e Linux Flatpak).

Executa o pacote empacotado real sem qualquer acesso à internet externa:
1. Sobe um servidor HTTP local (127.0.0.1) emulando as rotas REST de OTP do Supabase Auth;
2. Inicializa um repositório Git upstream real em disco (pygit2) com um croqui oficial e um PDF de teste;
3. Opcionalmente valida a arquitetura binária Mach-O (arm64 vs x86_64) no macOS;
4. Conduz login OTP na TelaDeAbertura -> clone Git -> ServidorMCP HTTP na TelaDeCarregamento ->
   importação de croqui na JanelaPrincipal -> particionamento de PDF (pymupdf + WebP) ->
   traduções MCP (en/ar RTL) + captura da aba Traduções -> salvamento/compilação Protobuf
   (incluindo `traducoes/{en,ar}.binarypb`) -> validação de ddgs/lxml e encerramento limpo com código 0.
"""

import argparse
import base64
import json
import os
import platform
import struct
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pygit2
import pymupdf as _pymupdf
from PIL import Image


def garantir_raiz_no_sys_path(raiz: str, caminhos: list[str] | None = None) -> bool:
    """Garante que a raiz do repositório esteja no início de `caminhos` (ou `sys.path`)."""
    alvo = sys.path if caminhos is None else caminhos
    if raiz not in alvo:
        alvo.insert(0, raiz)
        return True
    return False


_raiz_repo = str(Path(__file__).resolve().parents[2])
garantir_raiz_no_sys_path(_raiz_repo)

from aresta_api.openapi.generated.python.perfil import (
    ROTA_ATUALIZAR_USUARIO_AUTH,
    ROTA_CONSULTAR_PERFIS,
    ROTA_OBTER_USUARIO_AUTH,
    ROTA_SOLICITAR_OTP_AUTH,
    ROTA_UPSERT_PERFIL,
    ROTA_VERIFICAR_OTP_AUTH,
)
from scripts.gerenciar_uids_lib import gerar_uid
from scripts.migrador import obter_ultima_versao_migracao

pymupdf: Any = _pymupdf


def configurar_streams_utf8_cli(streams: tuple[object, ...] | None = None) -> None:
    """Reconfigura stdout/stderr para UTF-8 evitando falha cp1252 ao imprimir emojis no Windows CI."""
    alvos = streams if streams is not None else (sys.stdout, sys.stderr)
    for stream in alvos:
        reconfigurar = getattr(stream, "reconfigure", None)
        if callable(reconfigurar):
            reconfigurar(encoding="utf-8", errors="replace")


def _croqui_ativo_nas_sessoes_mcp(diretorio_dados: Path, id_croqui_esperado: str) -> bool:
    """
    Lê mcp_sessoes.json diretamente em JSON puro sem importar PySide6 no processo orquestrador
    (permitindo executar smoke_test_pacote.py em hosts Linux sem libEGL instalada fora do Flatpak).
    """
    caminho = diretorio_dados / "mcp_sessoes.json"
    if not caminho.is_file():
        return False
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    sessoes = dados.get("sessoes", []) if isinstance(dados, dict) else []
    return any(
        isinstance(item, dict) and item.get("id_croqui") == id_croqui_esperado for item in sessoes
    )


EMAIL_SMOKE = "smoke@arestaclimb.com"
CODIGO_OTP_SMOKE = "123456"
ID_CROQUI_SMOKE_PADRAO = "br_mg_smoke_oficial"

_CPU_TYPE_X86_64 = 0x01000007
_CPU_TYPE_ARM64 = 0x0100000C
_MAPA_CPU_MACHO: dict[int, str] = {
    _CPU_TYPE_X86_64: "x86_64",
    _CPU_TYPE_ARM64: "arm64",
}


class ErroSmokeTestPacote(RuntimeError):
    """Exceção lançada quando qualquer etapa da verificação pós-build do pacote falha."""


def _gerar_jwt_smoke(email: str) -> str:
    cabecalho = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    exp = int(time.time()) + 7200
    corpo = (
        base64.urlsafe_b64encode(
            json.dumps({"sub": "usr-smoke-001", "email": email, "exp": exp}).encode("utf-8")
        )
        .rstrip(b"=")
        .decode()
    )
    return f"{cabecalho}.{corpo}.assinatura_smoke_local"


class ServidorAuthSupabaseLocal:
    """Servidor HTTP efêmero em loopback (127.0.0.1) implementando as rotas OTP do Supabase Auth."""

    def __init__(self) -> None:
        self.contagem_otp: int = 0
        self.contagem_verify: int = 0
        self.ultimo_payload_otp: dict[str, Any] = {}
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), self._criar_handler())
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def _criar_handler(self) -> type[BaseHTTPRequestHandler]:
        servidor_pai = self

        class _HandlerAuth(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def _responder_json(self, status: int, corpo: Any) -> None:
                dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

            def _ler_json(self) -> dict[str, Any]:
                tam = int(self.headers.get("Content-Length", "0") or "0")
                bruto = self.rfile.read(tam) if tam > 0 else b"{}"
                try:
                    lido = json.loads(bruto.decode("utf-8"))
                    return lido if isinstance(lido, dict) else {}
                except Exception:
                    return {}

            def do_POST(self) -> None:
                caminho = self.path.split("?", 1)[0]
                corpo = self._ler_json()
                if caminho == ROTA_SOLICITAR_OTP_AUTH:
                    servidor_pai.contagem_otp += 1
                    servidor_pai.ultimo_payload_otp = corpo
                    self._responder_json(200, {"ok": True})
                    return

                if caminho == ROTA_VERIFICAR_OTP_AUTH:
                    token = str(corpo.get("token") or "").strip()
                    email = str(corpo.get("email") or EMAIL_SMOKE).strip()
                    if token != CODIGO_OTP_SMOKE:
                        self._responder_json(400, {"msg": "Token has expired or is invalid"})
                        return
                    servidor_pai.contagem_verify += 1
                    self._responder_json(
                        200,
                        {
                            "access_token": _gerar_jwt_smoke(email),
                            "refresh_token": "refresh_smoke_local",
                            "user": {
                                "id": "usr-smoke-001",
                                "email": email,
                                "user_metadata": {
                                    "autor_id_publico": "smkEditor00001",
                                    "autor_nome_publico": "Escalador Smoke Test",
                                },
                            },
                        },
                    )
                    return

                if caminho == ROTA_UPSERT_PERFIL:
                    self._responder_json(201, [])
                    return

                self._responder_json(404, {"msg": "Rota não encontrada"})

            def do_PUT(self) -> None:
                caminho = self.path.split("?", 1)[0]
                self._ler_json()
                if caminho == ROTA_ATUALIZAR_USUARIO_AUTH:
                    self._responder_json(200, {"id": "usr-smoke-001"})
                    return
                self._responder_json(404, {"msg": "Rota não encontrada"})

            def do_GET(self) -> None:
                caminho = self.path.split("?", 1)[0]
                if caminho == ROTA_OBTER_USUARIO_AUTH:
                    self._responder_json(
                        200,
                        {
                            "id": "usr-smoke-001",
                            "email": EMAIL_SMOKE,
                            "user_metadata": {
                                "autor_id_publico": "smkEditor00001",
                                "autor_nome_publico": "Escalador Smoke Test",
                            },
                        },
                    )
                    return
                if caminho == ROTA_CONSULTAR_PERFIS:
                    self._responder_json(
                        200,
                        [
                            {
                                "user_id": "usr-smoke-001",
                                "autor_id_publico": "smkEditor00001",
                                "autor_nome_publico": "Escalador Smoke Test",
                                "avatar_url": None,
                                "clube_associacao": None,
                            }
                        ],
                    )
                    return
                self._responder_json(404, {"msg": "Rota não encontrada"})

        return _HandlerAuth

    @property
    def porta(self) -> int:
        return int(self._httpd.server_address[1])

    @property
    def url_base(self) -> str:
        return f"http://127.0.0.1:{self.porta}"

    def __enter__(self) -> "ServidorAuthSupabaseLocal":
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=3.0)


def ler_arquiteturas_macho(caminho_binario: Path) -> set[str]:
    """Lê os cabeçalhos binários Mach-O (64-bit ou Universal Fat) e retorna as arquiteturas presentes."""
    if not caminho_binario.is_file():
        raise ErroSmokeTestPacote(
            f"Binário não encontrado para verificação Mach-O: {caminho_binario}"
        )

    dados = caminho_binario.read_bytes()
    if len(dados) < 8:
        raise ErroSmokeTestPacote(f"Arquivo '{caminho_binario}' não é um binário Mach-O válido.")

    magica = dados[:4]
    if magica == b"\xcf\xfa\xed\xfe":
        (cputype,) = struct.unpack("<I", dados[4:8])
        arq = _MAPA_CPU_MACHO.get(cputype)
        return {arq} if arq else set()

    if magica == b"\xca\xfe\xba\xbe":
        (nfat_arch,) = struct.unpack(">I", dados[4:8])
        arquiteturas: set[str] = set()
        offset = 8
        for _ in range(nfat_arch):
            if offset + 20 <= len(dados):
                (cputype,) = struct.unpack(">I", dados[offset : offset + 4])
                arq = _MAPA_CPU_MACHO.get(cputype)
                if arq:
                    arquiteturas.add(arq)
            offset += 20
        return arquiteturas

    raise ErroSmokeTestPacote(f"Arquivo '{caminho_binario}' não é um binário Mach-O válido.")


def verificar_arquitetura_macho(caminho_binario: Path, arquitetura_esperada: str) -> None:
    """Garante que o binário Mach-O contém a arquitetura alvo ('arm64' ou 'x86_64')."""
    encontradas = ler_arquiteturas_macho(caminho_binario)
    esperada_norm = arquitetura_esperada.strip().lower()
    if esperada_norm not in encontradas:
        raise ErroSmokeTestPacote(
            f"Arquitetura Mach-O divergente em '{caminho_binario}': "
            f"esperada '{esperada_norm}', encontradas {sorted(encontradas)}."
        )


def montar_comando_submodo_smoke(
    comando_base: list[str],
    subflags: list[str],
    *,
    arquitetura_esperada: str | None = None,
    plataforma_host: str | None = None,
    maquina_host: str | None = None,
    variaveis_sandbox: dict[str, str] | None = None,
) -> list[str]:
    """
    Monta linha de comando para submodos do executável empacotado (`--smoke-test`,
    `--mcp-bridge`, `--smoke-test --habilitar-acp`), aplicando prefixo Rosetta 2
    (`arch -x86_64`) no macOS e `--env=CHAVE=VALOR` em invocações `flatpak run`.
    """
    plat = plataforma_host or sys.platform
    maq = (maquina_host or platform.machine()).lower()
    prefixo: list[str] = []
    if (
        plat == "darwin"
        and arquitetura_esperada == "x86_64"
        and maq == "arm64"
        and comando_base[:2] != ["arch", "-x86_64"]
    ):
        prefixo = ["arch", "-x86_64"]

    cmd_ajustado = list(comando_base)
    if variaveis_sandbox and len(cmd_ajustado) >= 3 and cmd_ajustado[:2] == ["flatpak", "run"]:
        flags_env = [f"--env={k}={v}" for k, v in variaveis_sandbox.items()]
        cmd_ajustado = ["flatpak", "run", *flags_env, *cmd_ajustado[2:]]

    sufixo = [flag for flag in subflags if flag not in cmd_ajustado]
    return [*prefixo, *cmd_ajustado, *sufixo]


def montar_comando_execucao_smoke(
    comando_base: list[str],
    *,
    arquitetura_esperada: str | None = None,
    plataforma_host: str | None = None,
    maquina_host: str | None = None,
    variaveis_sandbox: dict[str, str] | None = None,
) -> list[str]:
    """
    Monta a linha de comando final com '--smoke-test', prefixando 'arch -x86_64'
    automaticamente ao executar um binário Intel x86_64 sob Rosetta 2 em host Apple Silicon
    e injetando '--env=CHAVE=VALOR' quando o comando alvo for 'flatpak run'.
    """
    return montar_comando_submodo_smoke(
        comando_base,
        ["--smoke-test"],
        arquitetura_esperada=arquitetura_esperada,
        plataforma_host=plataforma_host,
        maquina_host=maquina_host,
        variaveis_sandbox=variaveis_sandbox,
    )


def montar_ambiente_smoke(
    env_base: dict[str, str] | os._Environ[str],
    vars_smoke: dict[str, str],
    *,
    processo_destacado: bool,
) -> dict[str, str]:
    """
    Monta o dicionário de variáveis de ambiente do subprocesso de smoke test.
    Em processos GUI destacados no Windows (DETACHED_PROCESS, sem console/stderr),
    remove PYTHONFAULTHANDLER para evitar aborto precoce do CPython (pythonw.exe) na inicialização.
    """
    env = dict(env_base)
    env.update(vars_smoke)
    if processo_destacado:
        env.pop("PYTHONFAULTHANDLER", None)
    return env


def montar_kwargs_popen_smoke(
    comando_final: list[str],
    plataforma: str | None = None,
) -> dict[str, Any]:
    """
    Monta os kwargs de subprocess.Popen para o smoke test.
    No Windows (win32), executáveis GUI sem console (EditorAresta.exe / pythonw.exe) são iniciados
    com DETACHED_PROCESS sem pipes de stdout/stderr para reproduzir fielmente a abertura pelo
    Menu Iniciar / MSIX (onde sys.stdout e sys.stderr nascem como None).
    """
    plat = plataforma or sys.platform
    nome_executavel = comando_final[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
    eh_gui_win = plat.startswith("win") and nome_executavel in {
        "editoraresta.exe",
        "pythonw.exe",
    }
    if eh_gui_win:
        return {"creationflags": getattr(subprocess, "DETACHED_PROCESS", 0x00000008)}
    return {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }


@dataclass(frozen=True)
class AmbienteSmokeTest:
    """Caminhos temporários isolados preparados para uma execução de smoke test."""

    diretorio_raiz: Path
    diretorio_dados: Path
    caminho_repo_upstream: Path
    caminho_pdf_teste: Path
    id_croqui_oficial: str


def preparar_ambiente_smoke_test(diretorio_base: Path) -> AmbienteSmokeTest:
    """
    Inicializa um diretório de dados vazio, um repositório Git upstream real na branch 'main'
    com um croqui oficial válido e um arquivo PDF de 1 página contendo imagem e texto vetorial.
    """
    diretorio_base.mkdir(parents=True, exist_ok=True)
    diretorio_dados = diretorio_base / "dados_app"
    diretorio_dados.mkdir(parents=True, exist_ok=True)

    caminho_repo_upstream = diretorio_base / "upstream_repo"
    repo = pygit2.init_repository(str(caminho_repo_upstream), initial_head="main")
    pasta_croqui = caminho_repo_upstream / "database" / ID_CROQUI_SMOKE_PADRAO
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    (pasta_croqui / "croqui.yaml").write_text(
        f"id: {ID_CROQUI_SMOKE_PADRAO}\n"
        f"uid: {gerar_uid()}\n"
        f"nome: Serra do Smoke Test\n"
        f"estado: MG\n"
        f"idioma_original: pt-BR\n"
        f"resumo: Falésia clássica para validação do pacote.\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    indice = repo.index
    indice.add_all()
    indice.write()
    arvore_oid = indice.write_tree()
    autor = pygit2.Signature("Aresta Smoke", EMAIL_SMOKE)
    repo.create_commit(
        "refs/heads/main", autor, autor, "chore: croqui inicial smoke test", arvore_oid, []
    )

    # Gera PDF real de 1 página com imagem RGB embutida e texto para exercitar pymupdf + Pillow WebP
    caminho_img_tmp = diretorio_base / "amostra_parede.png"
    Image.new("RGB", (320, 220), (48, 110, 72)).save(str(caminho_img_tmp), format="PNG")
    caminho_pdf_teste = diretorio_base / "croqui_smoke.pdf"
    doc = pymupdf.open()
    pagina = doc.new_page(width=595, height=842)
    pagina.insert_text((50, 40), "Setor Smoke Principal")
    pagina.insert_image(pymupdf.Rect(50, 60, 370, 280), filename=str(caminho_img_tmp))
    doc.save(str(caminho_pdf_teste))
    doc.close()

    return AmbienteSmokeTest(
        diretorio_raiz=diretorio_base,
        diretorio_dados=diretorio_dados,
        caminho_repo_upstream=caminho_repo_upstream,
        caminho_pdf_teste=caminho_pdf_teste,
        id_croqui_oficial=ID_CROQUI_SMOKE_PADRAO,
    )


def _interpretar_resposta_mcp_jsonrpc(
    corpo: dict[str, Any],
    nome_ferramenta: str,
) -> dict[str, Any]:
    if "error" in corpo:
        raise ErroSmokeTestPacote(f"Erro na ferramenta MCP '{nome_ferramenta}': {corpo['error']}")
    resultado = corpo.get("result", {})
    blocos = resultado.get("content", [])
    bloco_texto = next(
        (b for b in blocos if isinstance(b, dict) and b.get("type") == "text"),
        blocos[0] if blocos and isinstance(blocos[0], dict) else {},
    )
    texto = bloco_texto.get("text", "{}")
    dados: dict[str, Any] = json.loads(texto)
    bloco_img = next((b for b in blocos if isinstance(b, dict) and b.get("type") == "image"), None)
    if bloco_img is not None:
        dados["_imagem_b64_tamanho"] = len(str(bloco_img.get("data") or ""))
    if resultado.get("isError"):
        raise ErroSmokeTestPacote(f"Erro na ferramenta MCP '{nome_ferramenta}': {dados}")
    return dados


def _chamar_ferramenta_mcp_http(
    client: httpx.Client,
    url_mcp: str,
    req_id: int,
    nome_ferramenta: str,
    argumentos: dict[str, Any],
) -> dict[str, Any]:
    resp = client.post(
        url_mcp,
        json={
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": nome_ferramenta, "arguments": argumentos},
        },
    )
    resp.raise_for_status()
    return _interpretar_resposta_mcp_jsonrpc(resp.json(), nome_ferramenta)


def _chamar_ferramenta_mcp_bridge(
    comando_base: list[str],
    *,
    env: dict[str, str],
    req_id: int,
    nome_ferramenta: str,
    argumentos: dict[str, Any],
    arquitetura_esperada: str | None = None,
    variaveis_sandbox: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Exercita o submodo real `--mcp-bridge` (stdio JSON-RPC -> HTTP) do binário empacotado."""
    cmd_bridge = montar_comando_submodo_smoke(
        comando_base,
        ["--mcp-bridge"],
        arquitetura_esperada=arquitetura_esperada,
        variaveis_sandbox=variaveis_sandbox,
    )
    pacote = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": nome_ferramenta, "arguments": argumentos},
        },
        ensure_ascii=False,
    )
    res = subprocess.run(
        cmd_bridge,
        input=pacote + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=20.0,
        check=False,
    )
    if res.returncode != 0:
        raise ErroSmokeTestPacote(
            f"Falha na ponte --mcp-bridge (código={res.returncode}): {res.stderr}"
        )
    linha = next((ln for ln in res.stdout.splitlines() if ln.strip()), "")
    if not linha:
        raise ErroSmokeTestPacote(
            f"Resposta vazia da ponte --mcp-bridge para '{nome_ferramenta}'. STDERR:\n{res.stderr}"
        )
    return _interpretar_resposta_mcp_jsonrpc(json.loads(linha), nome_ferramenta)


def executar_smoke_test_acp_pacote(
    comando_base: list[str],
    *,
    diretorio_trabalho: Path | None = None,
    arquitetura_esperada: str | None = None,
    timeout_segundos: float = 60.0,
) -> dict[str, Any]:
    """
    Executa passagem dedicada `--smoke-test --habilitar-acp` contra o pacote empacotado,
    conectando-o ao próprio submodo `--acp-smoke-agent` atravessando `TelaDeCarregamento`,
    handoff contínuo e `JanelaPrincipal` (edição MCP + Undo por turno + bloqueio de terminal).
    """
    ctx_temp = (
        tempfile.TemporaryDirectory(prefix="aresta_smoke_acp_")
        if diretorio_trabalho is None
        else None
    )
    try:
        pasta_raiz = (
            Path(ctx_temp.name).resolve() if ctx_temp is not None else diretorio_trabalho.resolve()  # type: ignore[union-attr]
        )
        amb = preparar_ambiente_smoke_test(pasta_raiz)
        (amb.diretorio_dados / ".smoke_acp_comando.json").write_text(
            json.dumps(
                {
                    "usar_proprio_executavel": True,
                    "id_croqui": amb.id_croqui_oficial,
                    "nome_original": "Serra do Smoke Test",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        with ServidorAuthSupabaseLocal() as srv_auth:
            vars_smoke = {
                "QT_QPA_PLATFORM": "offscreen",
                "ARESTA_DESATIVAR_TELEMETRIA": "1",
                "ARESTA_DIRETORIO_DADOS": str(amb.diretorio_dados),
                "ARESTA_SUPABASE_URL": srv_auth.url_base,
                "ARESTA_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_smoke_local",
                "ARESTA_GIT_UPSTREAM_URL": amb.caminho_repo_upstream.as_uri(),
                "PYTHONUTF8": "1",
                "PYTHONIOENCODING": "utf-8",
                "PYTHONDONTWRITEBYTECODE": "1",
            }
            cmd_acp = montar_comando_submodo_smoke(
                comando_base,
                ["--smoke-test", "--habilitar-acp"],
                arquitetura_esperada=arquitetura_esperada,
                variaveis_sandbox=vars_smoke,
            )
            kwargs_popen = montar_kwargs_popen_smoke(cmd_acp)
            env = montar_ambiente_smoke(
                os.environ,
                vars_smoke,
                processo_destacado="creationflags" in kwargs_popen,
            )
            proc = subprocess.Popen(cmd_acp, env=env, **kwargs_popen)
            arq_erro = amb.diretorio_dados / ".smoke_test_erro.log"
            try:
                out, err = proc.communicate(timeout=timeout_segundos)
            except subprocess.TimeoutExpired as exc_to:
                proc.kill()
                out_k, err_k = proc.communicate(timeout=5.0)
                raise ErroSmokeTestPacote(
                    f"Tempo limite excedido no smoke test ACP.\nSTDOUT:\n{out_k}\nSTDERR:\n{err_k}"
                ) from exc_to

            if proc.returncode != 0:
                log_arq = (
                    arq_erro.read_text(encoding="utf-8", errors="replace")
                    if arq_erro.is_file()
                    else ""
                )
                raise ErroSmokeTestPacote(
                    f"Falha no smoke test ACP (código={proc.returncode}).\n"
                    f"STDOUT:\n{out}\nSTDERR:\n{err}\nLOG:\n{log_arq}"
                )

            arq_rel = amb.diretorio_dados / ".smoke_test_acp_concluido.json"
            if not arq_rel.is_file():
                raise ErroSmokeTestPacote(
                    f"Relatório ACP ausente após encerramento limpo.\nSTDOUT:\n{out}\nSTDERR:\n{err}"
                )
            relatorio: dict[str, Any] = json.loads(arq_rel.read_text(encoding="utf-8"))
            assert (
                relatorio.get("status") == "ok"
                and relatorio.get("handoff_preservado") is True
                and relatorio.get("edicao_mcp_e_undo") is True
                and relatorio.get("terminal_bloqueado") is True
            ), f"Relatório ACP inválido: {relatorio}"
            return relatorio
    finally:
        if ctx_temp is not None:
            ctx_temp.cleanup()


def executar_smoke_test_pacote(
    comando_base: list[str],
    *,
    diretorio_trabalho: Path | None = None,
    arquitetura_esperada: str | None = None,
    caminho_binario_macho: Path | None = None,
    timeout_segundos: float = 60.0,
) -> dict[str, Any]:
    """
    Executa o smoke test ponta a ponta offline contra o comando/binário informado.
    Lança ErroSmokeTestPacote caso qualquer etapa falhe ou o processo retorne código != 0.
    """
    if arquitetura_esperada and caminho_binario_macho is not None:
        verificar_arquitetura_macho(caminho_binario_macho, arquitetura_esperada)

    ctx_temp = (
        tempfile.TemporaryDirectory(prefix="aresta_smoke_") if diretorio_trabalho is None else None
    )
    try:
        pasta_raiz = (
            Path(ctx_temp.name).resolve() if ctx_temp is not None else diretorio_trabalho.resolve()  # type: ignore[union-attr]
        )
        amb = preparar_ambiente_smoke_test(pasta_raiz)

        with ServidorAuthSupabaseLocal() as srv_auth:
            vars_smoke = {
                "QT_QPA_PLATFORM": "offscreen",
                "ARESTA_DESATIVAR_TELEMETRIA": "1",
                "ARESTA_DIRETORIO_DADOS": str(amb.diretorio_dados),
                "ARESTA_SUPABASE_URL": srv_auth.url_base,
                "ARESTA_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_smoke_local",
                "ARESTA_GIT_UPSTREAM_URL": amb.caminho_repo_upstream.as_uri(),
                "PYTHONUTF8": "1",
                "PYTHONIOENCODING": "utf-8",
                "PYTHONDONTWRITEBYTECODE": "1",
            }
            cmd_final = montar_comando_execucao_smoke(
                comando_base,
                arquitetura_esperada=arquitetura_esperada,
                variaveis_sandbox=vars_smoke,
            )
            kwargs_popen = montar_kwargs_popen_smoke(cmd_final)
            env = montar_ambiente_smoke(
                os.environ,
                vars_smoke,
                processo_destacado="creationflags" in kwargs_popen,
            )

            proc = subprocess.Popen(
                cmd_final,
                env=env,
                **kwargs_popen,
            )

            prazo = time.monotonic() + timeout_segundos
            arq_sessao_mcp = amb.diretorio_dados / "mcp_sessao.json"
            arq_erro_smoke = amb.diretorio_dados / ".smoke_test_erro.log"

            try:
                while not arq_sessao_mcp.is_file():
                    if proc.poll() is not None or time.monotonic() > prazo:
                        if proc.poll() is None:
                            proc.kill()
                        out, err = proc.communicate(timeout=5.0)
                        log_arq = (
                            arq_erro_smoke.read_text(encoding="utf-8", errors="replace")
                            if arq_erro_smoke.is_file()
                            else ""
                        )
                        raise ErroSmokeTestPacote(
                            f"Falha aguardando ServidorMCP (código={proc.returncode}).\nSTDOUT:\n{out}\nSTDERR:\n{err}\nLOG:\n{log_arq}"
                        )
                    time.sleep(0.05)

                sessao_mcp = json.loads(arq_sessao_mcp.read_text(encoding="utf-8"))
                url_mcp = f"http://127.0.0.1:{sessao_mcp['porta']}/mcp"

                with httpx.Client(timeout=20.0) as client:
                    env_bridge = montar_ambiente_smoke(
                        os.environ,
                        vars_smoke,
                        processo_destacado=False,
                    )
                    # 1. Confirma que o clone Git trouxe o croqui oficial na TelaDeCarregamento (HTTP + --mcp-bridge)
                    listagem = _chamar_ferramenta_mcp_http(
                        client, url_mcp, 1, "aresta_listar_croquis", {}
                    )
                    ids_oficiais = [
                        (c.get("id_croqui") or c.get("id")) if isinstance(c, dict) else str(c)
                        for c in listagem.get("oficiais", [])
                    ]
                    assert amb.id_croqui_oficial in ids_oficiais, (
                        f"Croqui oficial '{amb.id_croqui_oficial}' ausente após sync Git: {listagem}"
                    )
                    listagem_bridge = _chamar_ferramenta_mcp_bridge(
                        comando_base,
                        env=env_bridge,
                        req_id=101,
                        nome_ferramenta="aresta_listar_croquis",
                        argumentos={},
                        arquitetura_esperada=arquitetura_esperada,
                        variaveis_sandbox=vars_smoke,
                    )
                    ids_oficiais_bridge = [
                        (c.get("id_croqui") or c.get("id")) if isinstance(c, dict) else str(c)
                        for c in listagem_bridge.get("oficiais", [])
                    ]
                    assert amb.id_croqui_oficial in ids_oficiais_bridge, (
                        f"Croqui oficial ausente via --mcp-bridge na TelaDeCarregamento: {listagem_bridge}"
                    )

                    # 2. Importa o croqui oficial e transiciona para a JanelaPrincipal
                    _chamar_ferramenta_mcp_http(
                        client,
                        url_mcp,
                        2,
                        "aresta_importar_croqui_oficial",
                        {"id_oficial": amb.id_croqui_oficial},
                    )

                    # 3. Aguarda a JanelaPrincipal ativar o croqui nas sessões MCP e valida --mcp-bridge com croqui aberto
                    croqui_pronto = False
                    while not croqui_pronto and time.monotonic() <= prazo:
                        croqui_pronto = _croqui_ativo_nas_sessoes_mcp(
                            amb.diretorio_dados, amb.id_croqui_oficial
                        )
                        if not croqui_pronto:
                            time.sleep(0.05)

                    arvore_bridge = _chamar_ferramenta_mcp_bridge(
                        comando_base,
                        env=env_bridge,
                        req_id=102,
                        nome_ferramenta="aresta_obter_arvore",
                        argumentos={},
                        arquitetura_esperada=arquitetura_esperada,
                        variaveis_sandbox=vars_smoke,
                    )
                    assert amb.id_croqui_oficial in json.dumps(arvore_bridge, ensure_ascii=False), (
                        f"Croqui aberto ausente via --mcp-bridge na JanelaPrincipal: {arvore_bridge}"
                    )

                    # 4. Particiona o PDF real exercitando pymupdf + conversão WebP
                    res_pdf = _chamar_ferramenta_mcp_http(
                        client,
                        url_mcp,
                        4,
                        "aresta_particionar_pdf_croqui",
                        {
                            "caminho_pdf": str(amb.caminho_pdf_teste),
                            "partes": {"01_setor_smoke": [0]},
                            "incluir_paginas": True,
                        },
                    )
                    imagens = (
                        res_pdf.get("partes_processadas", {})
                        .get("01_setor_smoke", {})
                        .get("imagens_extraidas", [])
                    )
                    assert len(imagens) > 0, (
                        f"Nenhuma imagem WebP extraída pelo pymupdf no smoke test: {res_pdf}"
                    )

                    # 4b. Exercita Traduções (ativas por padrão sem flags): skill traduzir_croqui + filtro uid/campo + MCP en/ar RTL -> aba Traduções
                    res_skill_trad = _chamar_ferramenta_mcp_http(
                        client,
                        url_mcp,
                        40,
                        "aresta_ler_skill",
                        {"nome_skill": "traduzir_croqui"},
                    )
                    assert "aresta_salvar_traducoes_croqui" in str(
                        res_skill_trad.get("conteudo_markdown", "")
                    ), f"Skill 'traduzir_croqui' ausente ou incompleta no pacote: {res_skill_trad}"

                    pendentes_en = _chamar_ferramenta_mcp_http(
                        client,
                        url_mcp,
                        41,
                        "aresta_listar_traducoes_pendentes",
                        {"idioma": "en", "status": "pendentes"},
                    )
                    assert pendentes_en.get("idioma_original") == "pt-BR", (
                        f"idioma_original inesperado no smoke test: {pendentes_en}"
                    )
                    item_resumo = next(
                        (
                            item
                            for item in pendentes_en.get("itens", [])
                            if item.get("campo") == "resumo"
                        ),
                        None,
                    )
                    assert item_resumo is not None, (
                        f"Campo traduzível 'resumo' ausente em aresta_listar_traducoes_pendentes: {pendentes_en}"
                    )
                    uid_croqui = str(item_resumo["uid"])

                    pendentes_campo = _chamar_ferramenta_mcp_http(
                        client,
                        url_mcp,
                        415,
                        "aresta_listar_traducoes_pendentes",
                        {"uid": uid_croqui, "campo": "resumo", "status": "pendentes"},
                    )
                    itens_campo = pendentes_campo.get("itens", [])
                    assert len(itens_campo) == 8 and all(
                        it.get("uid") == uid_croqui and it.get("campo") == "resumo"
                        for it in itens_campo
                    ), (
                        f"Filtro uid/campo inválido em aresta_listar_traducoes_pendentes: {pendentes_campo}"
                    )

                    for req_id_trad, idioma_trad, texto_trad in (
                        (42, "en", "Classic crag for package validation."),
                        (43, "ar", "منحدر كلاسيكي للتحقق من الحزمة."),
                    ):
                        res_trad = _chamar_ferramenta_mcp_http(
                            client,
                            url_mcp,
                            req_id_trad,
                            "aresta_salvar_traducoes_croqui",
                            {
                                "idioma": idioma_trad,
                                "traducoes": [
                                    {
                                        "uid": uid_croqui,
                                        "campo": "resumo",
                                        "texto": texto_trad,
                                        "origem": "ia",
                                    }
                                ],
                            },
                        )
                        assert res_trad.get("total_salvas") == 1, (
                            f"Falha ao salvar tradução '{idioma_trad}': {res_trad}"
                        )

                    res_foco_trad = _chamar_ferramenta_mcp_http(
                        client,
                        url_mcp,
                        44,
                        "aresta_focar_elemento",
                        {"pagina": "traducoes"},
                    )
                    assert res_foco_trad.get("pagina") == "traducoes", (
                        f"Falha ao focar aba de traduções: {res_foco_trad}"
                    )
                    res_captura_trad = _chamar_ferramenta_mcp_http(
                        client,
                        url_mcp,
                        45,
                        "aresta_capturar_canvas",
                        {"alvo_viewport": "traducoes"},
                    )
                    assert (
                        res_captura_trad.get("viewport") == "traducoes"
                        and int(res_captura_trad.get("_imagem_b64_tamanho", 0)) > 100
                    ), f"Captura da aba de traduções inválida no smoke test: {res_captura_trad}"

                    # 5. Salva e compila o croqui exercitando Protobuf, LibYAML, zstd, brotli e traduções binárias
                    res_salvar = _chamar_ferramenta_mcp_http(
                        client, url_mcp, 5, "aresta_salvar", {}
                    )
                    assert res_salvar.get("status") == "ok", (
                        f"Falha ao salvar/compilar croqui: {res_salvar}"
                    )

                    traducoes_compiladas = sorted(
                        arq.stem
                        for arq in (amb.diretorio_dados / "croquis").glob(
                            "*/compilado/traducoes/*.binarypb"
                        )
                        if arq.stat().st_size > 0
                    )
                    assert traducoes_compiladas == ["ar", "en"], (
                        f"Pacotes binários de tradução ausentes após aresta_salvar: {traducoes_compiladas}"
                    )

                # 6. Sinaliza encerramento para validar ddgs/lxml internos e fechar limpo
                (amb.diretorio_dados / ".encerrar_smoke_test").write_text("ok", encoding="utf-8")
                restante = max(2.0, prazo - time.monotonic())
                out_final, err_final = proc.communicate(timeout=restante)
                assert proc.returncode == 0, (
                    f"Processo encerrou com código {proc.returncode}.\nSTDOUT:\n{out_final}\nSTDERR:\n{err_final}"
                )

                arq_concluido = amb.diretorio_dados / ".smoke_test_concluido.json"
                assert arq_concluido.is_file() and srv_auth.contagem_verify >= 1
                assert srv_auth.ultimo_payload_otp.get("data") == {"idioma_preferido": "pt-BR"}, (
                    f"Payload OTP sem data.idioma_preferido='pt-BR': {srv_auth.ultimo_payload_otp}"
                )

                relatorio_interno: dict[str, Any] = json.loads(
                    arq_concluido.read_text(encoding="utf-8")
                )
                resultado_final: dict[str, Any] = {
                    "status": "ok",
                    "otp_verificados": srv_auth.contagem_verify,
                    "imagens_extraidas": imagens,
                    "traducoes_compiladas": traducoes_compiladas,
                    "skill_traduzir_croqui_ok": True,
                    "mcp_bridge_tela_carregamento": True,
                    "mcp_bridge_janela_principal": True,
                    "relatorio_interno": relatorio_interno,
                    "acp_smoke": executar_smoke_test_acp_pacote(
                        comando_base,
                        diretorio_trabalho=pasta_raiz / "acp",
                        arquitetura_esperada=arquitetura_esperada,
                        timeout_segundos=timeout_segundos,
                    ),
                }
                return resultado_final
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=3.0)
    finally:
        if ctx_temp is not None:
            ctx_temp.cleanup()


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada CLI para execução nos workflows de CI/CD de Windows, macOS e Linux."""
    configurar_streams_utf8_cli()
    lista_args = list(sys.argv[1:] if argv is None else argv)
    extras: list[str] = []
    if "--" in lista_args:
        idx_sep = lista_args.index("--")
        extras = lista_args[idx_sep + 1 :]
        lista_args = lista_args[:idx_sep]

    parser = argparse.ArgumentParser(
        description="Executa smoke test pós-build offline contra o pacote compilado do Editor Aresta."
    )
    parser.add_argument(
        "--executavel",
        type=Path,
        default=None,
        help="Caminho direto para o binário empacotado (ex: EditorAresta.exe ou EditorAresta.app/Contents/MacOS/EditorAresta).",
    )
    parser.add_argument(
        "--diretorio-trabalho",
        type=Path,
        default=None,
        help="Diretório temporário explícito (necessário no Flatpak para compartilhamento via --filesystem).",
    )
    parser.add_argument(
        "--arquitetura-esperada",
        choices=["arm64", "x86_64"],
        default=None,
        help="Valida cabeçalho Mach-O no macOS e aciona Rosetta 2 automaticamente quando necessário.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Tempo máximo em segundos para conclusão do smoke test.",
    )
    args = parser.parse_args(lista_args)

    comando_base: list[str] = []
    if args.executavel is not None:
        comando_base.append(str(args.executavel.resolve()))
    comando_base.extend(extras)

    if not comando_base:
        parser.error("Informe --executavel <caminho> ou argumentos após '--'.")

    try:
        resultado = executar_smoke_test_pacote(
            comando_base,
            diretorio_trabalho=args.diretorio_trabalho,
            arquitetura_esperada=args.arquitetura_esperada,
            caminho_binario_macho=args.executavel if args.arquitetura_esperada else None,
            timeout_segundos=args.timeout,
        )
        print(
            f"✅ Smoke test pós-build concluído com sucesso: {json.dumps(resultado, ensure_ascii=False)}"
        )
        return 0
    except Exception as erro:
        print(f"❌ Falha no smoke test pós-build: {erro}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

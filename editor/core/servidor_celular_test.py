# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import asyncio
import base64
import json
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
import requests
import websockets

from editor.core.gerenciador_sessao import GerenciadorSessao, SessaoUsuario
from editor.core.servidor_celular import ServidorCelular

pytestmark = pytest.mark.filterwarnings(
    "ignore::DeprecationWarning:websockets.*", "ignore::DeprecationWarning:uvicorn.*"
)


class _SocketUdpFake:
    """Dublê mínimo de socket UDP para testar detecção determinística de IP local e fallback offline."""

    def __init__(self, ip: str = "192.168.1.105", erro_conexao: Exception | None = None) -> None:
        self._ip = ip
        self._erro_conexao = erro_conexao
        self.fechado = False

    def settimeout(self, timeout: float) -> None:
        _ = timeout

    def connect(self, endereco: tuple[str, int]) -> None:
        _ = endereco
        if self._erro_conexao is not None:
            raise self._erro_conexao

    def getsockname(self) -> tuple[str, int]:
        return (self._ip, 12345)

    def close(self) -> None:
        self.fechado = True


def esperar_porta(servidor: ServidorCelular, timeout: float = 5.0) -> None:
    """Aguarda o servidor estar pronto e aceitando conexões na porta em background."""
    inicio = time.time()
    while (time.time() - inicio) < timeout:
        if servidor.porta is not None:
            try:
                with socket.create_connection(("127.0.0.1", servidor.porta), timeout=0.1):
                    return
            except OSError:
                pass
        time.sleep(0.05)
    pytest.fail("Timeout esperando o servidor iniciar e aceitar conexões")


def test_deve_encontrar_porta_livre_automaticamente(tmp_path: Path) -> None:
    servidor = ServidorCelular(tmp_path)
    porta = servidor.obter_porta_disponivel()

    assert 1024 <= porta <= 65535

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        resultado = s.connect_ex(("127.0.0.1", porta))
        assert resultado != 0, f"Porta {porta} deveria estar livre"


def test_deve_iniciar_servidor_http_e_servir_arquivos(tmp_path: Path) -> None:
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()
    (pasta_compilado / "index.json").write_text('{"status": "ok"}', encoding="utf-8")
    (pasta_compilado / "catalogo.db").write_bytes(b"SQLite format 3\x00dados")

    servidor = ServidorCelular(pasta_compilado)
    servidor.iniciar()
    esperar_porta(servidor)

    try:
        resposta = requests.get(f"http://127.0.0.1:{servidor.porta}/index.json", timeout=3.0)
        assert resposta.status_code == 200
        assert resposta.json() == {"status": "ok"}

        resposta_db = requests.get(f"http://127.0.0.1:{servidor.porta}/catalogo.db", timeout=3.0)
        assert resposta_db.status_code == 200
        assert resposta_db.content == b"SQLite format 3\x00dados"
        assert "application/octet-stream" in resposta_db.headers.get("content-type", "")
    finally:
        servidor.parar()
        if servidor._thread_servidor and servidor._thread_servidor.is_alive():
            servidor._thread_servidor.join(timeout=3.0)


def test_deve_emitir_sinal_quando_receber_conexao(tmp_path: Path, qtbot: Any) -> None:
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()

    servidor = ServidorCelular(pasta_compilado)
    servidor.iniciar()
    esperar_porta(servidor)

    try:
        with qtbot.waitSignal(servidor.dispositivo_conectado, timeout=2000):
            (pasta_compilado / "index.json").write_text('{"status": "ok"}', encoding="utf-8")
            requests.get(f"http://127.0.0.1:{servidor.porta}/index.json", timeout=3.0)
    finally:
        servidor.parar()
        if servidor._thread_servidor and servidor._thread_servidor.is_alive():
            servidor._thread_servidor.join(timeout=3.0)


def test_deve_gerar_qr_code_em_memoria(qapp: Any) -> None:
    _ = qapp
    from PySide6.QtGui import QPixmap

    servidor = ServidorCelular(Path())
    buffer = servidor.gerar_qr_code("http://192.168.1.10:8080")

    assert isinstance(buffer, bytes)
    pixmap = QPixmap()
    assert pixmap.loadFromData(buffer) is True
    assert not pixmap.isNull()


def test_deve_obter_ip_local() -> None:
    sock_fake = _SocketUdpFake(ip="192.168.1.105")
    servidor = ServidorCelular(Path(), fabrica_socket_udp=lambda: sock_fake)
    assert servidor.obter_ip_local() == "192.168.1.105"
    assert sock_fake.fechado is True

    # Exercita também o caminho real padrão de socket UDP
    ip_real = ServidorCelular(Path()).obter_ip_local()
    assert isinstance(ip_real, str) and len(ip_real) > 0


def test_deve_obter_ip_local_fallback_offline() -> None:
    sock_fake = _SocketUdpFake(erro_conexao=OSError("Rede inalcançável"))
    servidor = ServidorCelular(Path(), fabrica_socket_udp=lambda: sock_fake)
    assert servidor.obter_ip_local() == "127.0.0.1"
    assert sock_fake.fechado is True


def test_deve_suportar_http1_1_e_keep_alive(tmp_path: Path) -> None:
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()

    servidor = ServidorCelular(pasta_compilado)
    servidor.iniciar()
    esperar_porta(servidor)

    url = f"http://127.0.0.1:{servidor.porta}/handshake"
    try:
        with requests.Session() as s:
            resposta = s.get(url, timeout=3.0)
            assert resposta.status_code == 200
            assert resposta.json() == {"status": "conectado"}
            assert int(resposta.headers["Content-Length"]) > 0

            resposta_2 = s.get(url, timeout=3.0)
            assert resposta_2.status_code == 200
    finally:
        servidor.parar()
        if servidor._thread_servidor and servidor._thread_servidor.is_alive():
            servidor._thread_servidor.join(timeout=3.0)


def test_deve_retornar_304_se_etag_sha256_bater(tmp_path: Path) -> None:
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()
    (pasta_compilado / "dados.bin").write_bytes(b"dados super pesados do croqui")

    servidor = ServidorCelular(pasta_compilado)
    servidor.iniciar()
    esperar_porta(servidor)

    url = f"http://127.0.0.1:{servidor.porta}/dados.bin"
    try:
        with requests.Session() as s:
            resp1 = s.get(url, timeout=3.0)
            assert resp1.status_code == 200
            etag = resp1.headers["ETag"]

            resp2 = s.get(url, headers={"If-None-Match": etag}, timeout=3.0)
            assert resp2.status_code == 304
            assert not resp2.content
            assert resp2.headers.get("ETag") == etag

            resp3 = s.get(url, headers={"If-None-Match": '"fake-hash"'}, timeout=3.0)
            assert resp3.status_code == 200
    finally:
        servidor.parar()
        if servidor._thread_servidor and servidor._thread_servidor.is_alive():
            servidor._thread_servidor.join(timeout=3.0)


def test_deve_construir_url_previa_canonica_conectar_tunel_e_notificar_conexao_remota(
    tmp_path: Path, qtbot: Any
) -> None:
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()
    (pasta_compilado / "indice.binarypb").write_bytes(b"pb")

    mensagens_recebidas: list[dict[str, Any]] = []
    sinais_emitidos: list[bool] = []

    async def ws_server_handler(websocket: Any) -> None:
        try:
            async for msg in websocket:
                dados = json.loads(msg)
                mensagens_recebidas.append(dados)
                if dados.get("tipo") == "registro":
                    # Duas requisições proxy validam que dispositivo_conectado emite uma única vez
                    for req_id in ("r1", "r2"):
                        await websocket.send(
                            json.dumps(
                                {
                                    "tipo": "requisicao_proxy",
                                    "dados": {
                                        "id": req_id,
                                        "metodo": "GET",
                                        "caminho": "/indice.binarypb",
                                        "cabecalhos": {},
                                    },
                                }
                            )
                        )
        except websockets.exceptions.ConnectionClosed:
            pass

    async def run_test() -> None:
        async with websockets.serve(ws_server_handler, "127.0.0.1", 0) as server:
            porta_ws = server.sockets[0].getsockname()[1]
            url_ws = f"ws://127.0.0.1:{porta_ws}/ws?sessao=k9x2p83a"

            servidor = ServidorCelular(
                pasta_compilado=pasta_compilado,
                codigo_sessao="k9x2p83a",
                url_retransmissor_ws=url_ws,
            )
            servidor.dispositivo_conectado.connect(lambda: sinais_emitidos.append(True))

            assert (
                servidor.obter_url_previa_canonica() == "https://previa.arestaclimb.com/k9x2-p83a"
            )

            servidor.iniciar()
            esperar_porta(servidor)

            for _ in range(50):
                if sum(1 for m in mensagens_recebidas if m.get("tipo") == "resposta_proxy") >= 2:
                    break
                await asyncio.sleep(0.05)

            servidor.emitir_recarregamento("br_mg_ferros_setor1")

            for _ in range(40):
                if any(m.get("tipo") == "evento" for m in mensagens_recebidas):
                    break
                await asyncio.sleep(0.05)

            servidor.parar()
            if servidor._thread_servidor and servidor._thread_servidor.is_alive():
                servidor._thread_servidor.join(timeout=3.0)
            if servidor._thread_tunel and servidor._thread_tunel.is_alive():
                servidor._thread_tunel.join(timeout=3.0)

            assert any(m.get("tipo") == "registro" for m in mensagens_recebidas)
            msg_evento = next(m for m in mensagens_recebidas if m.get("tipo") == "evento")
            assert msg_evento["dados"]["setor"] == "br_mg_ferros_setor1"
            assert servidor.conectado is False

    asyncio.run(run_test())
    qtbot.waitUntil(lambda: len(sinais_emitidos) == 1, timeout=2000)


def test_deve_solicitar_sessao_ao_servidor_remoto_via_http_real(tmp_path: Path) -> None:
    """ServidorCelular deve atualizar codigo_sessao e url_previa via POST /sessoes real."""
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()

    class _HandlerSessao(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            tamanho = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(tamanho)
            corpo = json.dumps(
                {
                    "codigo": "x7m4n2q1",
                    "codigo_formatado": "x7m4-n2q1",
                    "url_previa": "https://previa.arestaclimb.com/x7m4-n2q1",
                    "ws_url": "wss://previa.arestaclimb.com/ws?sessao=x7m4n2q1&ticket=ticket_unico_mock",
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    srv_http = ThreadingHTTPServer(("127.0.0.1", 0), _HandlerSessao)
    porta = srv_http.server_address[1]
    thread = threading.Thread(target=srv_http.serve_forever, daemon=True)
    thread.start()
    try:
        servidor = ServidorCelular(
            pasta_compilado=pasta_compilado,
            jwt_token="jwt_valido_mock",
        )
        sucesso = servidor.solicitar_sessao_servidor(url_base=f"http://127.0.0.1:{porta}")
        assert sucesso is True
        assert servidor.codigo_sessao == "x7m4n2q1"
        assert servidor.obter_url_previa_canonica() == "https://previa.arestaclimb.com/x7m4-n2q1"
        assert (
            servidor.url_retransmissor_ws
            == "wss://previa.arestaclimb.com/ws?sessao=x7m4n2q1&ticket=ticket_unico_mock"
        )
    finally:
        srv_http.shutdown()
        srv_http.server_close()
        thread.join(timeout=2.0)


def test_deve_recuperar_jwt_automaticamente_do_gerenciador_sessao(tmp_path: Path) -> None:
    """Quando jwt_token for None, deve buscar automaticamente no GerenciadorSessao."""
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()

    agora = int(time.time())
    header = base64.urlsafe_b64encode(b'{"alg":"HS256"}').decode().rstrip("=")
    payload = (
        base64.urlsafe_b64encode(json.dumps({"exp": agora + 3600}).encode()).decode().rstrip("=")
    )
    jwt_valido = f"{header}.{payload}.sig"

    gerenciador = GerenciadorSessao()
    gerenciador.salvar_sessao(
        SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Autor Teste",
            jwt_supabase=jwt_valido,
            token_atualizacao="refresh_123",
        )
    )

    servidor = ServidorCelular(pasta_compilado=pasta_compilado)
    assert servidor.jwt_token == jwt_valido

    gerenciador_mem = GerenciadorSessao(usar_memoria=True)
    gerenciador_mem.salvar_sessao(
        SessaoUsuario(
            email="mem@arestaclimb.com",
            nome_completo="Mem",
            jwt_supabase=jwt_valido,
            token_atualizacao="refresh_mem",
        )
    )
    servidor_inj = ServidorCelular(
        pasta_compilado=pasta_compilado,
        gerenciador_sessao=gerenciador_mem,
    )
    assert servidor_inj.jwt_token == jwt_valido


def test_servidor_celular_inicia_tunel_com_jwt_e_callback(tmp_path: Path) -> None:
    """Verifica se o túnel retransmissor recebe jwt_token e obter_jwt_atualizado ao iniciar."""
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()

    instancias_criadas: list[dict[str, Any]] = []

    class _ClienteTunelFake:
        def __init__(self, **kwargs: Any) -> None:
            instancias_criadas.append(kwargs)

        async def executar(self) -> None:
            pass

        async def parar(self) -> None:
            pass

    servidor = ServidorCelular(
        pasta_compilado=pasta_compilado,
        codigo_sessao="tstjwt12",
        url_retransmissor_ws="ws://127.0.0.1:8080/ws?sessao=tstjwt12",
        jwt_token="jwt_passado_teste",
        fabrica_cliente_tunel=_ClienteTunelFake,
    )
    servidor.iniciar()
    esperar_porta(servidor)

    try:
        for _ in range(30):
            if len(instancias_criadas) > 0:
                break
            time.sleep(0.05)
    finally:
        servidor.parar()
        if servidor._thread_servidor and servidor._thread_servidor.is_alive():
            servidor._thread_servidor.join(timeout=3.0)
        if servidor._thread_tunel and servidor._thread_tunel.is_alive():
            servidor._thread_tunel.join(timeout=3.0)

    assert len(instancias_criadas) == 1
    assert instancias_criadas[0]["jwt_token"] == "jwt_passado_teste"
    assert callable(instancias_criadas[0]["obter_jwt_atualizado"])


def test_deve_servir_arquivos_compactos_mesmo_com_prefixo_croqui_id(tmp_path: Path) -> None:
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()

    (pasta_compilado / "compilado.binarypb").write_bytes(b"dados_pb")
    pasta_imagens = pasta_compilado / "imagens"
    pasta_imagens.mkdir()
    (pasta_imagens / "parede.webp").write_bytes(b"imagem_bytes")

    servidor = ServidorCelular(pasta_compilado)
    servidor.iniciar()
    esperar_porta(servidor)

    try:
        url_pb = f"http://127.0.0.1:{servidor.porta}/br_mg_itambe/compilado.binarypb"
        resp_pb = requests.get(url_pb, timeout=3.0)
        assert resp_pb.status_code == 200
        assert resp_pb.content == b"dados_pb"

        url_img = f"http://127.0.0.1:{servidor.porta}/br_mg_itambe/imagens/parede.webp"
        resp_img = requests.get(url_img, timeout=3.0)
        assert resp_img.status_code == 200
        assert resp_img.content == b"imagem_bytes"

        url_direta = f"http://127.0.0.1:{servidor.porta}/compilado.binarypb"
        resp_direta = requests.get(url_direta, timeout=3.0)
        assert resp_direta.status_code == 200
        assert resp_direta.content == b"dados_pb"

        (pasta_compilado / "br_mg_itambe").mkdir(exist_ok=True)
        resp_pb_sub = requests.get(url_pb, timeout=3.0)
        assert resp_pb_sub.status_code == 200
        assert resp_pb_sub.content == b"dados_pb"

        resp_img_sub = requests.get(url_img, timeout=3.0)
        assert resp_img_sub.status_code == 200
        assert resp_img_sub.content == b"imagem_bytes"
    finally:
        servidor.parar()
        if servidor._thread_servidor and servidor._thread_servidor.is_alive():
            servidor._thread_servidor.join(timeout=3.0)


def test_obter_url_previa_canonica_lanca_erro_quando_sem_sessao_e_sem_jwt(tmp_path: Path) -> None:
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()

    servidor = ServidorCelular(pasta_compilado=pasta_compilado)
    assert servidor.jwt_token is None

    with pytest.raises(RuntimeError, match="sessão de prévia"):
        servidor.obter_url_previa_canonica()


def test_obter_url_previa_canonica_solicita_sessao_sob_demanda(tmp_path: Path) -> None:
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()
    chamadas: list[tuple[str, str]] = []

    def _solicitar_fake(
        url_base: str,
        jwt_token: str,
        ip_local: str | None = None,
        porta_local: int | None = None,
    ) -> dict[str, Any]:
        _ = (ip_local, porta_local)
        chamadas.append((url_base, jwt_token))
        return {
            "codigo": "m2n4p6q8",
            "url_previa": "https://previa.arestaclimb.com/m2n4-p6q8",
            "ws_url": "wss://previa.arestaclimb.com/ws?sessao=m2n4p6q8",
        }

    servidor = ServidorCelular(
        pasta_compilado=pasta_compilado,
        jwt_token="jwt_sob_demanda",
        solicitador_sessao=_solicitar_fake,
    )

    url = servidor.obter_url_previa_canonica()
    assert url == "https://previa.arestaclimb.com/m2n4-p6q8"
    assert len(chamadas) == 1

    assert servidor.solicitar_sessao_servidor() is True
    assert len(chamadas) == 1


def test_solicitar_sessao_servidor_retorna_false_quando_api_falha(tmp_path: Path) -> None:
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()

    def _falhar_sessao(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("Falha de conexão com Cloudflare")

    servidor = ServidorCelular(
        pasta_compilado=pasta_compilado,
        jwt_token="jwt_teste",
        solicitador_sessao=_falhar_sessao,
    )

    assert servidor.solicitar_sessao_servidor() is False
    with pytest.raises(RuntimeError, match="sessão de prévia"):
        servidor.obter_url_previa_canonica()


def test_obter_porta_disponivel_retorna_zero_quando_intervalo_ocupado(tmp_path: Path) -> None:
    servidor = ServidorCelular(tmp_path)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock_ocupado:
        sock_ocupado.bind(("127.0.0.1", 0))
        sock_ocupado.listen(5)
        porta_ocupada = sock_ocupado.getsockname()[1]

        porta_obtida = servidor.obter_porta_disponivel(
            inicio=porta_ocupada, fim=porta_ocupada, max_tentativas=1
        )
        assert porta_obtida == 0


def test_iniciar_parar_idempotentes_e_recarregamento_sem_tunel(tmp_path: Path) -> None:
    pasta_compilado = tmp_path / "compilado"
    pasta_compilado.mkdir()

    servidor = ServidorCelular(pasta_compilado=pasta_compilado)
    servidor.parar()
    servidor.emitir_recarregamento("setor_inativo")

    servidor.iniciar()
    esperar_porta(servidor)
    try:
        thread_original = servidor._thread_servidor
        servidor.iniciar()
        assert servidor._thread_servidor is thread_original
    finally:
        servidor.parar()
        if servidor._thread_servidor and servidor._thread_servidor.is_alive():
            servidor._thread_servidor.join(timeout=3.0)


def test_servidor_celular_inicia_e_serve_arquivos_quando_stdout_e_stderr_sao_none(
    tmp_path: Path,
) -> None:
    """
    Regressão Issue #101: em subprocesso real com sys.stdout=None e sys.stderr=None
    (simulando GUI console=False no Windows), ServidorCelular serve arquivos sem falhar.
    """
    pasta_compilado = tmp_path / "compilado_gui"
    pasta_compilado.mkdir()
    (pasta_compilado / "index.json").write_text('{"gui": true}', encoding="utf-8")
    arquivo_resultado = tmp_path / "resultado_gui.json"

    script = (
        "import json, socket, sys, time, urllib.request\n"
        "from pathlib import Path\n"
        "from PySide6.QtCore import QCoreApplication\n"
        "from editor.core.servidor_celular import ServidorCelular\n"
        "sys.stdout = None\n"
        "sys.stderr = None\n"
        "app = QCoreApplication([])\n"
        f"srv = ServidorCelular(Path({str(pasta_compilado)!r}))\n"
        "srv.iniciar()\n"
        "try:\n"
        "    fim = time.time() + 5.0\n"
        "    while time.time() < fim:\n"
        "        if srv.porta is not None:\n"
        "            try:\n"
        "                with socket.create_connection(('127.0.0.1', srv.porta), timeout=0.1):\n"
        "                    break\n"
        "            except OSError:\n"
        "                pass\n"
        "        time.sleep(0.05)\n"
        "    with urllib.request.urlopen(f'http://127.0.0.1:{srv.porta}/index.json', timeout=3.0) as r:\n"
        "        dados = {'status': r.status, 'corpo': json.loads(r.read().decode('utf-8'))}\n"
        f"    Path({str(arquivo_resultado)!r}).write_text(json.dumps(dados), encoding='utf-8')\n"
        "finally:\n"
        "    srv.parar()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(arquivo_resultado.read_text(encoding="utf-8")) == {
        "status": 200,
        "corpo": {"gui": True},
    }

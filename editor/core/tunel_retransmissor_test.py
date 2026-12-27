# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Contributors

import asyncio
import base64
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
import websockets

from editor.core.tunel_retransmissor import ClienteTunelRetransmissor, solicitar_sessao_servidor


@pytest.fixture
def pasta_temporaria(tmp_path: Path) -> Path:
    """Cria uma pasta com arquivos de teste compilados."""
    (tmp_path / "indice.binarypb").write_bytes(b"\x08\x01\x12\x04test")
    (tmp_path / "foto.webp").write_bytes(b"fake_webp_bytes")
    (tmp_path / "custom.desconhecido").write_bytes(b"dados_desconhecidos")

    subpasta = tmp_path / "setores"
    subpasta.mkdir()
    (subpasta / "br_mg_ferros.binarypb").write_bytes(b"conteudo_do_setor")

    return tmp_path


def test_deve_registrar_sessao_e_responder_requisicoes_de_arquivo(pasta_temporaria: Path) -> None:
    """O cliente do túnel deve conectar ao retransmissor, anunciar IP/porta e responder proxy de arquivos."""

    async def run() -> None:
        mensagens_recebidas: list[dict[str, Any]] = []

        async def servidor_ws_handler(websocket: Any) -> None:
            try:
                async for mensagem in websocket:
                    dados = json.loads(mensagem)
                    mensagens_recebidas.append(dados)

                    if dados.get("tipo") == "registro":
                        await websocket.send(
                            json.dumps({"tipo": "confirmacao_registro", "status": "ok"})
                        )
                        await websocket.send(
                            json.dumps(
                                {
                                    "tipo": "requisicao_proxy",
                                    "dados": {
                                        "id": "req-1",
                                        "metodo": "GET",
                                        "caminho": "/indice.binarypb",
                                        "cabecalhos": {},
                                    },
                                }
                            )
                        )
                        await websocket.send(
                            json.dumps(
                                {
                                    "tipo": "requisicao_proxy",
                                    "dados": {
                                        "id": "req-custom",
                                        "metodo": "GET",
                                        "caminho": "/custom.desconhecido",
                                        "cabecalhos": {},
                                    },
                                }
                            )
                        )
                        await websocket.send(json.dumps({"tipo": "ping"}))
            except websockets.exceptions.ConnectionClosed:
                pass

        async with websockets.serve(servidor_ws_handler, "127.0.0.1", 0) as server:
            porta = server.sockets[0].getsockname()[1]
            url_ws = f"ws://127.0.0.1:{porta}/ws?sessao=k9x2p83a"

            cliente = ClienteTunelRetransmissor(
                codigo_sessao="k9x2p83a",
                pasta_compilado=pasta_temporaria,
                url_retransmissor_ws=url_ws,
                ip_local="192.168.1.50",
                porta_local=8421,
            )

            tarefa_cliente = asyncio.create_task(cliente.executar())

            for _ in range(40):
                if any(m.get("tipo") == "pong" for m in mensagens_recebidas):
                    break
                await asyncio.sleep(0.05)

            await cliente.parar()
            await tarefa_cliente

            msg_registro = next(m for m in mensagens_recebidas if m.get("tipo") == "registro")
            assert msg_registro["dados"]["ipLocal"] == "192.168.1.50"
            assert msg_registro["dados"]["portaLocal"] == 8421
            assert msg_registro["dados"]["urlLocal"] == "http://192.168.1.50:8421"

            msg_resposta = next(
                m
                for m in mensagens_recebidas
                if m.get("tipo") == "resposta_proxy" and m["dados"]["id"] == "req-1"
            )
            assert msg_resposta["dados"]["status"] == 200
            assert base64.b64decode(msg_resposta["dados"]["corpoBase64"]) == b"\x08\x01\x12\x04test"

            msg_custom = next(
                m
                for m in mensagens_recebidas
                if m.get("tipo") == "resposta_proxy" and m["dados"]["id"] == "req-custom"
            )
            assert msg_custom["dados"]["status"] == 200
            assert msg_custom["dados"]["cabecalhos"]["content-type"] == "text/plain"
            assert any(m.get("tipo") == "pong" for m in mensagens_recebidas)

    asyncio.run(run())


def test_deve_retornar_404_para_arquivo_inexistente(pasta_temporaria: Path) -> None:
    async def run() -> None:
        mensagens_recebidas: list[dict[str, Any]] = []

        async def servidor_ws_handler(websocket: Any) -> None:
            try:
                async for mensagem in websocket:
                    dados = json.loads(mensagem)
                    mensagens_recebidas.append(dados)
                    if dados.get("tipo") == "registro":
                        await websocket.send(
                            json.dumps(
                                {
                                    "tipo": "requisicao_proxy",
                                    "dados": {
                                        "id": "req-404",
                                        "metodo": "GET",
                                        "caminho": "/nao_existe.json",
                                        "cabecalhos": {},
                                    },
                                }
                            )
                        )
            except websockets.exceptions.ConnectionClosed:
                pass

        async with websockets.serve(servidor_ws_handler, "127.0.0.1", 0) as server:
            porta = server.sockets[0].getsockname()[1]
            url_ws = f"ws://127.0.0.1:{porta}/ws?sessao=k9x2p83a"

            cliente = ClienteTunelRetransmissor(
                codigo_sessao="k9x2p83a",
                pasta_compilado=pasta_temporaria,
                url_retransmissor_ws=url_ws,
            )

            tarefa_cliente = asyncio.create_task(cliente.executar())
            for _ in range(40):
                if any(m.get("tipo") == "resposta_proxy" for m in mensagens_recebidas):
                    break
                await asyncio.sleep(0.05)

            await cliente.parar()
            await tarefa_cliente

            msg_resposta = next(m for m in mensagens_recebidas if m.get("tipo") == "resposta_proxy")
            assert msg_resposta["dados"]["id"] == "req-404"
            assert msg_resposta["dados"]["status"] == 404

    asyncio.run(run())


def test_deve_bloquear_path_traversal(pasta_temporaria: Path) -> None:
    async def run() -> None:
        mensagens_recebidas: list[dict[str, Any]] = []

        async def servidor_ws_handler(websocket: Any) -> None:
            try:
                async for mensagem in websocket:
                    dados = json.loads(mensagem)
                    mensagens_recebidas.append(dados)
                    if dados.get("tipo") == "registro":
                        await websocket.send(
                            json.dumps(
                                {
                                    "tipo": "requisicao_proxy",
                                    "dados": {
                                        "id": "req-traversal",
                                        "metodo": "GET",
                                        "caminho": "/../../../etc/passwd",
                                        "cabecalhos": {},
                                    },
                                }
                            )
                        )
            except websockets.exceptions.ConnectionClosed:
                pass

        async with websockets.serve(servidor_ws_handler, "127.0.0.1", 0) as server:
            porta = server.sockets[0].getsockname()[1]
            url_ws = f"ws://127.0.0.1:{porta}/ws?sessao=k9x2p83a"

            cliente = ClienteTunelRetransmissor(
                codigo_sessao="k9x2p83a",
                pasta_compilado=pasta_temporaria,
                url_retransmissor_ws=url_ws,
            )

            tarefa_cliente = asyncio.create_task(cliente.executar())
            for _ in range(40):
                if any(m.get("tipo") == "resposta_proxy" for m in mensagens_recebidas):
                    break
                await asyncio.sleep(0.05)

            await cliente.parar()
            await tarefa_cliente

            msg_resposta = next(m for m in mensagens_recebidas if m.get("tipo") == "resposta_proxy")
            assert msg_resposta["dados"]["status"] in (403, 404)

    asyncio.run(run())


def test_deve_emitir_evento_de_recarregamento(pasta_temporaria: Path) -> None:
    async def run() -> None:
        mensagens_recebidas: list[dict[str, Any]] = []

        async def servidor_ws_handler(websocket: Any) -> None:
            try:
                async for mensagem in websocket:
                    mensagens_recebidas.append(json.loads(mensagem))
            except websockets.exceptions.ConnectionClosed:
                pass

        async with websockets.serve(servidor_ws_handler, "127.0.0.1", 0) as server:
            porta = server.sockets[0].getsockname()[1]
            url_ws = f"ws://127.0.0.1:{porta}/ws?sessao=k9x2p83a"

            cliente = ClienteTunelRetransmissor(
                codigo_sessao="k9x2p83a",
                pasta_compilado=pasta_temporaria,
                url_retransmissor_ws=url_ws,
            )

            await cliente.emitir_recarregamento("teste_offline")

            tarefa_cliente = asyncio.create_task(cliente.executar())
            for _ in range(40):
                if any(m.get("tipo") == "registro" for m in mensagens_recebidas):
                    break
                await asyncio.sleep(0.05)

            await cliente.emitir_recarregamento("br_mg_ferros_setor1")
            for _ in range(40):
                if any(m.get("tipo") == "evento" for m in mensagens_recebidas):
                    break
                await asyncio.sleep(0.05)

            await cliente.parar()
            await tarefa_cliente

            msg_evento = next(m for m in mensagens_recebidas if m.get("tipo") == "evento")
            assert msg_evento["dados"]["tipo"] == "recarregar"
            assert msg_evento["dados"]["setor"] == "br_mg_ferros_setor1"

    asyncio.run(run())


def test_deve_tratar_erro_ao_ler_arquivo_proxy(pasta_temporaria: Path) -> None:
    """Retorna status 500 caso ocorra erro inesperado de I/O na leitura do arquivo."""

    def _falhar_leitura(_caminho: Path) -> bytes:
        raise OSError("Erro simulado de I/O")

    cliente = ClienteTunelRetransmissor(
        codigo_sessao="k9x2p83a",
        pasta_compilado=pasta_temporaria,
        leitor_bytes=_falhar_leitura,
    )
    res = cliente.ler_arquivo_proxy("req-erro", "indice.binarypb")
    assert res["status"] == 500
    assert "Erro simulado" in base64.b64decode(res["corpoBase64"]).decode()


def test_deve_solicitar_sessao_ao_servidor_com_sucesso() -> None:
    """Deve enviar POST /sessoes com JWT e payload de rede para servidor HTTP real."""
    requisicoes: list[tuple[str, str, str | None, dict[str, Any]]] = []

    class _HandlerSessoes(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            tamanho = int(self.headers.get("Content-Length", "0"))
            corpo_req = json.loads(self.rfile.read(tamanho).decode("utf-8"))
            requisicoes.append(
                (self.command, self.path, self.headers.get("Authorization"), corpo_req)
            )
            corpo_resp = json.dumps(
                {
                    "codigo": "k9x2p83a",
                    "codigo_formatado": "k9x2-p83a",
                    "url_previa": "https://previa.arestaclimb.com/k9x2-p83a",
                    "ws_url": "wss://previa.arestaclimb.com/ws?sessao=k9x2p83a&ticket=ticket_uso_unico",
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo_resp)))
            self.end_headers()
            self.wfile.write(corpo_resp)

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _HandlerSessoes)
    porta = servidor.server_address[1]
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    try:
        resultado = solicitar_sessao_servidor(
            url_base=f"http://127.0.0.1:{porta}",
            jwt_token="fake_jwt_123",
            ip_local="192.168.1.10",
            porta_local=8888,
        )

        assert resultado["codigo"] == "k9x2p83a"
        assert resultado["codigo_formatado"] == "k9x2-p83a"
        assert resultado["url_previa"] == "https://previa.arestaclimb.com/k9x2-p83a"
        assert "ws_url" in resultado
        assert requisicoes == [
            (
                "POST",
                "/sessoes",
                "Bearer fake_jwt_123",
                {"ipLocal": "192.168.1.10", "portaLocal": 8888},
            )
        ]
    finally:
        servidor.shutdown()
        servidor.server_close()
        thread.join(timeout=2.0)


def test_deve_lancar_erro_ao_solicitar_sessao_sem_jwt() -> None:
    with pytest.raises(ValueError, match="Token JWT obrigatório"):
        solicitar_sessao_servidor("https://previa.arestaclimb.com", "")


def test_deve_rejeitar_tentativas_de_directory_traversal(pasta_temporaria: Path) -> None:
    pasta_fora = pasta_temporaria.parent / "pasta_secreta_fora"
    pasta_fora.mkdir(exist_ok=True)
    arquivo_secreto = pasta_fora / "segredo.txt"
    arquivo_secreto.write_text("DADOS_CONFIDENCIAIS_NAO_ACESSIVEIS")

    cliente = ClienteTunelRetransmissor(
        codigo_sessao="k9x2p83a",
        pasta_compilado=pasta_temporaria,
    )

    res_relativo = cliente.ler_arquivo_proxy("req-1", "../pasta_secreta_fora/segredo.txt")
    assert res_relativo["status"] == 403
    assert "Acesso negado" in base64.b64decode(res_relativo["corpoBase64"]).decode()

    res_profundo = cliente.ler_arquivo_proxy("req-2", "../../../../../Windows/win.ini")
    assert res_profundo["status"] == 403

    res_abs = cliente.ler_arquivo_proxy("req-3", str(arquivo_secreto.resolve()))
    assert res_abs["status"] == 403

    res_legitimo = cliente.ler_arquivo_proxy("req-4", "setores/br_mg_ferros.binarypb")
    assert res_legitimo["status"] == 200
    assert base64.b64decode(res_legitimo["corpoBase64"]) == b"conteudo_do_setor"


def test_cliente_tunel_reconecta_automaticamente_apos_queda(pasta_temporaria: Path) -> None:
    async def run() -> None:
        conexoes = 0

        async def servidor_ws_handler(websocket: Any) -> None:
            nonlocal conexoes
            conexoes += 1
            if conexoes == 1:
                await websocket.recv()
                await websocket.close(1001, "Reinicio de servidor")
            else:
                async for mensagem in websocket:
                    dados = json.loads(mensagem)
                    if dados.get("tipo") == "registro":
                        await websocket.send(json.dumps({"tipo": "pong"}))

        async with websockets.serve(servidor_ws_handler, "127.0.0.1", 0) as server:
            porta = server.sockets[0].getsockname()[1]
            url_ws = f"ws://127.0.0.1:{porta}/ws?sessao=recon123"

            cliente = ClienteTunelRetransmissor(
                codigo_sessao="recon123",
                pasta_compilado=pasta_temporaria,
                url_retransmissor_ws=url_ws,
            )

            tarefa = asyncio.create_task(cliente.executar(intervalo_heartbeat=0.1))
            for _ in range(50):
                if conexoes >= 2:
                    break
                await asyncio.sleep(0.05)

            await cliente.parar()
            await tarefa
            assert conexoes >= 2

    asyncio.run(run())


def test_cliente_tunel_envia_ping_keepalive_quando_ocioso(pasta_temporaria: Path) -> None:
    async def run() -> None:
        pings_recebidos = 0

        async def servidor_ws_handler(websocket: Any) -> None:
            nonlocal pings_recebidos
            async for mensagem in websocket:
                dados = json.loads(mensagem)
                if dados.get("tipo") == "ping":
                    pings_recebidos += 1
                    await websocket.send(json.dumps({"tipo": "pong"}))

        async with websockets.serve(servidor_ws_handler, "127.0.0.1", 0) as server:
            porta = server.sockets[0].getsockname()[1]
            url_ws = f"ws://127.0.0.1:{porta}/ws?sessao=ping123"

            cliente = ClienteTunelRetransmissor(
                codigo_sessao="ping123",
                pasta_compilado=pasta_temporaria,
                url_retransmissor_ws=url_ws,
            )

            tarefa = asyncio.create_task(cliente.executar(intervalo_heartbeat=0.08))
            for _ in range(40):
                if pings_recebidos >= 2:
                    break
                await asyncio.sleep(0.05)

            await cliente.parar()
            await tarefa
            assert pings_recebidos >= 1

    asyncio.run(run())


def test_heartbeat_dedicado_nao_interrompe_recepcao_de_mensagens(pasta_temporaria: Path) -> None:
    async def run() -> None:
        mensagens_servidor: list[dict[str, Any]] = []
        pings_recebidos = 0

        async def servidor_ws_handler(websocket: Any) -> None:
            nonlocal pings_recebidos
            async for mensagem in websocket:
                dados = json.loads(mensagem)
                mensagens_servidor.append(dados)
                if dados.get("tipo") == "registro":
                    await asyncio.sleep(0.15)
                    await websocket.send(
                        json.dumps(
                            {
                                "tipo": "requisicao_proxy",
                                "dados": {
                                    "id": "req-lenta",
                                    "metodo": "GET",
                                    "caminho": "/indice.binarypb",
                                    "cabecalhos": {},
                                },
                            }
                        )
                    )
                elif dados.get("tipo") == "ping":
                    pings_recebidos += 1
                    await websocket.send(json.dumps({"tipo": "pong"}))

        async with websockets.serve(servidor_ws_handler, "127.0.0.1", 0) as server:
            porta = server.sockets[0].getsockname()[1]
            url_ws = f"ws://127.0.0.1:{porta}/ws?sessao=hb123"

            cliente = ClienteTunelRetransmissor(
                codigo_sessao="hb123",
                pasta_compilado=pasta_temporaria,
                url_retransmissor_ws=url_ws,
            )

            tarefa = asyncio.create_task(cliente.executar(intervalo_heartbeat=0.05))
            for _ in range(50):
                if any(
                    m.get("tipo") == "resposta_proxy" and m["dados"]["id"] == "req-lenta"
                    for m in mensagens_servidor
                ):
                    break
                await asyncio.sleep(0.05)

            await cliente.parar()
            await tarefa

            assert pings_recebidos >= 1
            assert any(
                m.get("tipo") == "resposta_proxy" and m["dados"]["id"] == "req-lenta"
                for m in mensagens_servidor
            )

    asyncio.run(run())


def test_cliente_tunel_envia_jwt_no_cabecalho_authorization_e_remove_ticket_ao_reconectar(
    pasta_temporaria: Path,
) -> None:
    async def run() -> None:
        tokens_solicitados: list[str] = []
        handshakes_recebidos: list[tuple[str, str | None]] = []

        def obter_jwt() -> str:
            novo_token = f"jwt_dinamico_{len(tokens_solicitados) + 1}"
            tokens_solicitados.append(novo_token)
            return novo_token

        async def servidor_ws_handler(websocket: Any) -> None:
            req = websocket.request
            handshakes_recebidos.append((req.path, req.headers.get("Authorization")))
            if len(handshakes_recebidos) == 1:
                await websocket.recv()
                await websocket.close(1001, "Forcar reconexao")
            else:
                async for mensagem in websocket:
                    dados = json.loads(mensagem)
                    if dados.get("tipo") == "registro":
                        await websocket.send(json.dumps({"tipo": "pong"}))

        async with websockets.serve(servidor_ws_handler, "127.0.0.1", 0) as server:
            porta = server.sockets[0].getsockname()[1]
            url_ws = (
                f"ws://127.0.0.1:{porta}/ws"
                "?sessao=dinamico1&ticket=ticket_inicial_unico&token=legado_jamais_enviar"
            )

            cliente = ClienteTunelRetransmissor(
                codigo_sessao="dinamico1",
                pasta_compilado=pasta_temporaria,
                url_retransmissor_ws=url_ws,
                obter_jwt_atualizado=obter_jwt,
            )

            tarefa = asyncio.create_task(cliente.executar(intervalo_heartbeat=0.1))
            for _ in range(50):
                if len(handshakes_recebidos) >= 2:
                    break
                await asyncio.sleep(0.05)

            await cliente.parar()
            await tarefa

        assert len(handshakes_recebidos) >= 2
        caminho_1, auth_1 = handshakes_recebidos[0]
        caminho_2, auth_2 = handshakes_recebidos[1]

        assert "token=" not in caminho_1
        assert "ticket=ticket_inicial_unico" in caminho_1
        assert auth_1 == "Bearer jwt_dinamico_1"

        assert "token=" not in caminho_2
        assert "ticket=" not in caminho_2
        assert "sessao=dinamico1" in caminho_2
        assert auth_2 == "Bearer jwt_dinamico_2"

    asyncio.run(run())


def test_cliente_tunel_casos_de_borda_e_cobertura(pasta_temporaria: Path) -> None:
    """Testa branches de exceção e propriedades sem mocks ou patches globais."""
    cliente = ClienteTunelRetransmissor(
        codigo_sessao="teste_prop",
        pasta_compilado=pasta_temporaria,
        jwt_token="token_fixo",
    )
    assert "token=" not in cliente.url_retransmissor_ws
    assert cliente.obter_cabecalhos_conexao() == {"Authorization": "Bearer token_fixo"}
    cliente.url_retransmissor_ws = "wss://custom.url/ws?sessao=teste_prop&token=vazado"
    assert "token=" not in cliente.url_retransmissor_ws
    assert "sessao=teste_prop" in cliente.url_retransmissor_ws
    assert cliente.obter_cabecalhos_conexao() == {"Authorization": "Bearer token_fixo"}

    def callback_com_erro() -> str:
        raise RuntimeError("Erro ao renovar token")

    cliente_err = ClienteTunelRetransmissor(
        codigo_sessao="teste_err_jwt",
        pasta_compilado=pasta_temporaria,
        obter_jwt_atualizado=callback_com_erro,
    )
    assert cliente_err.url_retransmissor_ws.startswith("wss://")
    assert cliente_err.obter_cabecalhos_conexao() == {}

    chamou_dispositivo = False

    def cb_disp_com_erro() -> None:
        nonlocal chamou_dispositivo
        chamou_dispositivo = True
        raise ValueError("Erro no callback")

    cliente_disp = ClienteTunelRetransmissor(
        codigo_sessao="teste_cb",
        pasta_compilado=pasta_temporaria,
        ao_conectar_dispositivo=cb_disp_com_erro,
    )

    async def run_cb() -> None:
        async def handler(ws: Any) -> None:
            async for msg in ws:
                dados = json.loads(msg)
                if dados.get("tipo") == "registro":
                    await ws.send(
                        json.dumps(
                            {
                                "tipo": "requisicao_proxy",
                                "dados": {"id": "req-cb", "caminho": "/indice.binarypb"},
                            }
                        )
                    )
                    await ws.send("JSON_INVALIDO_NAO_PARSEAVEL")

        async with websockets.serve(handler, "127.0.0.1", 0) as srv:
            porta = srv.sockets[0].getsockname()[1]
            cliente_disp.url_retransmissor_ws = f"ws://127.0.0.1:{porta}/ws?sessao=teste_cb"
            tarefa = asyncio.create_task(cliente_disp.executar())
            for _ in range(30):
                if chamou_dispositivo:
                    break
                await asyncio.sleep(0.05)
            await cliente_disp.parar()
            await tarefa
            assert chamou_dispositivo is True

    asyncio.run(run_cb())

    # Retry na conexão inicial, erro no envio de evento/ping e erro no close via conector_ws injetado
    async def run_falhas_ws() -> None:
        chamadas = 0
        pings_falhados = 0

        class _WsFakeComFalhas:
            async def send(self, data: str) -> None:
                nonlocal pings_falhados
                dados = json.loads(data)
                if dados.get("tipo") == "ping":
                    pings_falhados += 1
                    raise RuntimeError("Falha no ping")
                if dados.get("tipo") == "evento":
                    raise RuntimeError("Erro socket send")

            async def recv(self) -> str:
                await asyncio.sleep(0.05)
                return json.dumps({"tipo": "pong"})

            async def close(self, code: int = 1000, reason: str = "") -> None:
                _ = (code, reason)
                raise RuntimeError("Erro close")

            async def __aenter__(self) -> "_WsFakeComFalhas":
                nonlocal chamadas
                chamadas += 1
                if chamadas == 1:
                    raise websockets.exceptions.ConnectionClosed(None, None)
                return self

            async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
                _ = (exc_type, exc_val, exc_tb)

        cliente_fail = ClienteTunelRetransmissor(
            codigo_sessao="retry_teste",
            pasta_compilado=pasta_temporaria,
            url_retransmissor_ws="ws://127.0.0.1:8888/ws",
            conector_ws=lambda *_a, **_kw: _WsFakeComFalhas(),
        )

        tarefa_retry = asyncio.create_task(cliente_fail.executar(intervalo_heartbeat=0.01))
        for _ in range(40):
            if chamadas >= 2 and pings_falhados >= 1:
                break
            await asyncio.sleep(0.05)

        await cliente_fail.emitir_recarregamento("setor1")
        await cliente_fail.parar()
        await tarefa_retry
        assert chamadas >= 2
        assert pings_falhados >= 1

    asyncio.run(run_falhas_ws())


def test_deve_retornar_etag_sha256_em_requisicao_proxy_com_sucesso(pasta_temporaria: Path) -> None:
    cliente = ClienteTunelRetransmissor(
        codigo_sessao="etag_teste",
        pasta_compilado=pasta_temporaria,
    )
    conteudo = (pasta_temporaria / "indice.binarypb").read_bytes()
    etag_esperado = f'"{hashlib.sha256(conteudo).hexdigest()}"'

    resposta = cliente.ler_arquivo_proxy("req-etag-1", "indice.binarypb")
    assert resposta["status"] == 200
    assert resposta["cabecalhos"]["etag"] == etag_esperado
    assert resposta["corpoBase64"] != ""


def test_deve_retornar_304_not_modified_quando_if_none_match_corresponder(
    pasta_temporaria: Path,
) -> None:
    cliente = ClienteTunelRetransmissor(
        codigo_sessao="etag_teste",
        pasta_compilado=pasta_temporaria,
    )
    conteudo = (pasta_temporaria / "indice.binarypb").read_bytes()
    etag_hash = hashlib.sha256(conteudo).hexdigest()
    etag_com_aspas = f'"{etag_hash}"'

    resposta = cliente.ler_arquivo_proxy(
        "req-304-1",
        "indice.binarypb",
        cabecalhos={"if-none-match": etag_com_aspas},
    )
    assert resposta["status"] == 304
    assert resposta["cabecalhos"]["etag"] == etag_com_aspas
    assert resposta["corpoBase64"] == ""

    resposta2 = cliente.ler_arquivo_proxy(
        "req-304-2",
        "indice.binarypb",
        cabecalhos={"If-None-Match": etag_hash},
    )
    assert resposta2["status"] == 304
    assert resposta2["cabecalhos"]["etag"] == etag_com_aspas
    assert resposta2["corpoBase64"] == ""


def test_deve_retornar_200_quando_if_none_match_for_diferente(pasta_temporaria: Path) -> None:
    cliente = ClienteTunelRetransmissor(
        codigo_sessao="etag_teste",
        pasta_compilado=pasta_temporaria,
    )
    resposta = cliente.ler_arquivo_proxy(
        "req-200-modificado",
        "indice.binarypb",
        cabecalhos={"if-none-match": '"hash_antigo_obsoleto"'},
    )
    assert resposta["status"] == 200
    assert resposta["corpoBase64"] != ""
    assert resposta["cabecalhos"]["etag"] != '"hash_antigo_obsoleto"'


def test_deve_servir_catalogo_db_com_mime_octet_stream(pasta_temporaria: Path) -> None:
    (pasta_temporaria / "catalogo.db").write_bytes(b"SQLite format 3\x00dados")
    cliente = ClienteTunelRetransmissor(
        codigo_sessao="db_teste",
        pasta_compilado=pasta_temporaria,
    )
    resposta = cliente.ler_arquivo_proxy("req-db", "catalogo.db")
    assert resposta["status"] == 200
    assert resposta["cabecalhos"]["content-type"] == "application/octet-stream"


def test_deve_reescrever_rota_compacta_e_sanitizar_query_string(pasta_temporaria: Path) -> None:
    (pasta_temporaria / "compilado.binarypb").write_bytes(b"croqui_compactado_bytes")
    pasta_imagens = pasta_temporaria / "imagens"
    pasta_imagens.mkdir(exist_ok=True)
    (pasta_imagens / "setor1.webp").write_bytes(b"webp_compactado")
    (pasta_temporaria / "catalogo.db").write_bytes(b"SQLite format 3\x00catalogo")

    cliente = ClienteTunelRetransmissor(
        codigo_sessao="compacto_teste",
        pasta_compilado=pasta_temporaria,
    )

    res_pb = cliente.ler_arquivo_proxy("req-pb", "br_mg_ferros_pico/compilado.binarypb")
    assert res_pb["status"] == 200
    assert base64.b64decode(res_pb["corpoBase64"]) == b"croqui_compactado_bytes"

    res_img = cliente.ler_arquivo_proxy(
        "req-img", "br_mg_ferros_pico/imagens/setor1.webp?v=1760000000"
    )
    assert res_img["status"] == 200
    assert base64.b64decode(res_img["corpoBase64"]) == b"webp_compactado"

    res_cat = cliente.ler_arquivo_proxy("req-cat", "catalogo.db?v=abc123")
    assert res_cat["status"] == 200
    assert base64.b64decode(res_cat["corpoBase64"]) == b"SQLite format 3\x00catalogo"

    (pasta_temporaria / "br_mg_ferros_pico").mkdir(exist_ok=True)
    res_pb_sub = cliente.ler_arquivo_proxy("req-pb-sub", "br_mg_ferros_pico/compilado.binarypb")
    assert res_pb_sub["status"] == 200
    assert base64.b64decode(res_pb_sub["corpoBase64"]) == b"croqui_compactado_bytes"

    res_img_sub = cliente.ler_arquivo_proxy(
        "req-img-sub", "br_mg_ferros_pico/imagens/setor1.webp?v=1760000000"
    )
    assert res_img_sub["status"] == 200
    assert base64.b64decode(res_img_sub["corpoBase64"]) == b"webp_compactado"

    res_vazio = cliente.ler_arquivo_proxy("req-vazio", "?v=123")
    assert res_vazio["status"] == 404

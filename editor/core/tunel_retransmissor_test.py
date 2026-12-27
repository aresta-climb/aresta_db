# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Contributors

import asyncio
import base64
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import websockets

from editor.core.tunel_retransmissor import ClienteTunelRetransmissor


@pytest.fixture
def pasta_temporaria(tmp_path):
    """Cria uma pasta com arquivos de teste compilados."""
    arquivo_indice = tmp_path / "indice.binarypb"
    arquivo_indice.write_bytes(b"\x08\x01\x12\x04test")

    arquivo_imagem = tmp_path / "foto.webp"
    arquivo_imagem.write_bytes(b"fake_webp_bytes")

    arquivo_custom = tmp_path / "custom.desconhecido"
    arquivo_custom.write_bytes(b"dados_desconhecidos")

    subpasta = tmp_path / "setores"
    subpasta.mkdir()
    arquivo_setor = subpasta / "br_mg_ferros.binarypb"
    arquivo_setor.write_bytes(b"conteudo_do_setor")

    return tmp_path


def test_deve_registrar_sessao_e_responder_requisicoes_de_arquivo(pasta_temporaria):
    """O cliente do túnel deve conectar ao retransmissor, anunciar IP/porta e responder proxy de arquivos."""

    async def run():
        mensagens_recebidas = []

        async def servidor_mock_handler(websocket):
            try:
                async for mensagem in websocket:
                    dados = json.loads(mensagem)
                    mensagens_recebidas.append(dados)

                    if dados.get("tipo") == "registro":
                        # Envia confirmação e logo em seguida solicita um arquivo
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
                        # Solicita arquivo com extensão genérica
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
                        # Envia ping
                        await websocket.send(json.dumps({"tipo": "ping"}))
            except websockets.exceptions.ConnectionClosed:
                pass

        async with websockets.serve(servidor_mock_handler, "127.0.0.1", 0) as server:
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

            # Aguarda a resposta do proxy e do pong chegarem ao servidor mock
            for _ in range(40):
                if any(m.get("tipo") == "pong" for m in mensagens_recebidas):
                    break
                await asyncio.sleep(0.05)

            await cliente.parar()
            await tarefa_cliente

            # 1. Verifica mensagem de registro
            msg_registro = next(m for m in mensagens_recebidas if m.get("tipo") == "registro")
            assert msg_registro["dados"]["ipLocal"] == "192.168.1.50"
            assert msg_registro["dados"]["portaLocal"] == 8421
            assert msg_registro["dados"]["urlLocal"] == "http://192.168.1.50:8421"

            # 2. Verifica resposta do arquivo proxy
            msg_resposta = next(
                m
                for m in mensagens_recebidas
                if m.get("tipo") == "resposta_proxy" and m["dados"]["id"] == "req-1"
            )
            assert msg_resposta["dados"]["status"] == 200
            corpo = base64.b64decode(msg_resposta["dados"]["corpoBase64"])
            assert corpo == b"\x08\x01\x12\x04test"

            # 3. Verifica resposta do arquivo com mime fallback
            msg_custom = next(
                m
                for m in mensagens_recebidas
                if m.get("tipo") == "resposta_proxy" and m["dados"]["id"] == "req-custom"
            )
            assert msg_custom["dados"]["status"] == 200
            assert msg_custom["dados"]["cabecalhos"]["content-type"] == "text/plain"

            # 4. Verifica resposta de pong
            assert any(m.get("tipo") == "pong" for m in mensagens_recebidas)

    asyncio.run(run())


def test_deve_retornar_404_para_arquivo_inexistente(pasta_temporaria):
    """O cliente do túnel deve responder 404 caso o arquivo solicitado não exista."""

    async def run():
        mensagens_recebidas = []

        async def servidor_mock_handler(websocket):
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

        async with websockets.serve(servidor_mock_handler, "127.0.0.1", 0) as server:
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


def test_deve_bloquear_path_traversal(pasta_temporaria):
    """O cliente do túnel deve bloquear tentativas de acessar caminhos fora da pasta compilada."""

    async def run():
        mensagens_recebidas = []

        async def servidor_mock_handler(websocket):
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

        async with websockets.serve(servidor_mock_handler, "127.0.0.1", 0) as server:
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


def test_deve_emitir_evento_de_recarregamento(pasta_temporaria):
    """O cliente do túnel deve ser capaz de emitir eventos de recarregamento (Live Reload)."""

    async def run():
        mensagens_recebidas = []

        async def servidor_mock_handler(websocket):
            try:
                async for mensagem in websocket:
                    dados = json.loads(mensagem)
                    mensagens_recebidas.append(dados)
            except websockets.exceptions.ConnectionClosed:
                pass

        async with websockets.serve(servidor_mock_handler, "127.0.0.1", 0) as server:
            porta = server.sockets[0].getsockname()[1]
            url_ws = f"ws://127.0.0.1:{porta}/ws?sessao=k9x2p83a"

            cliente = ClienteTunelRetransmissor(
                codigo_sessao="k9x2p83a",
                pasta_compilado=pasta_temporaria,
                url_retransmissor_ws=url_ws,
            )

            # Teste emitir antes de conectar não deve quebrar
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


def test_deve_tratar_erro_ao_ler_arquivo_proxy(pasta_temporaria):
    """Retorna status 500 caso ocorra erro inesperado de I/O."""
    cliente = ClienteTunelRetransmissor(
        codigo_sessao="k9x2p83a",
        pasta_compilado=pasta_temporaria,
    )
    with patch.object(Path, "resolve", side_effect=Exception("Erro simulado de I/O")):
        res = cliente._ler_arquivo_proxy("req-erro", "indice.binarypb")
        assert res["status"] == 500
        assert "Erro simulado" in base64.b64decode(res["corpoBase64"]).decode()


def test_deve_solicitar_sessao_ao_servidor_com_sucesso():
    """Deve enviar POST /sessoes com JWT e retornar o dicionário de sessão."""
    import urllib.request
    from unittest.mock import MagicMock

    from editor.core.tunel_retransmissor import solicitar_sessao_servidor

    resposta_mock = MagicMock()
    resposta_mock.read.return_value = json.dumps(
        {
            "codigo": "k9x2p83a",
            "codigo_formatado": "k9x2-p83a",
            "url_previa": "https://previa.arestaclimb.com/k9x2-p83a",
            "ws_url": "wss://previa.arestaclimb.com/ws?sessao=k9x2p83a&ticket=ticket_uso_unico",
        }
    ).encode("utf-8")
    resposta_mock.__enter__.return_value = resposta_mock

    with patch.object(urllib.request, "urlopen", return_value=resposta_mock) as mock_urlopen:
        resultado = solicitar_sessao_servidor(
            url_base="https://previa.arestaclimb.com",
            jwt_token="fake_jwt_123",
            ip_local="192.168.1.10",
            porta_local=8888,
        )

        assert resultado["codigo"] == "k9x2p83a"
        assert resultado["codigo_formatado"] == "k9x2-p83a"
        assert resultado["url_previa"] == "https://previa.arestaclimb.com/k9x2-p83a"
        assert "ws_url" in resultado
        mock_urlopen.assert_called_once()


def test_deve_lancar_erro_ao_solicitar_sessao_sem_jwt():
    """Deve lançar ValueError caso jwt_token esteja vazio."""
    from editor.core.tunel_retransmissor import solicitar_sessao_servidor

    with pytest.raises(ValueError, match="Token JWT obrigatório"):
        solicitar_sessao_servidor("https://previa.arestaclimb.com", "")


def test_deve_rejeitar_tentativas_de_directory_traversal(pasta_temporaria):
    """Garante que qualquer tentativa de leitura fora da pasta compilada seja bloqueada com status 403."""
    # Cria arquivo secreto fora da pasta compilada
    pasta_fora = pasta_temporaria.parent / "pasta_secreta_fora"
    pasta_fora.mkdir(exist_ok=True)
    arquivo_secreto = pasta_fora / "segredo.txt"
    arquivo_secreto.write_text("DADOS_CONFIDENCIAIS_NAO_ACESSIVEIS")

    cliente = ClienteTunelRetransmissor(
        codigo_sessao="k9x2p83a",
        pasta_compilado=pasta_temporaria,
    )

    # 1. Tentativa de traversal relativo com ../
    res_relativo = cliente._ler_arquivo_proxy("req-1", "../pasta_secreta_fora/segredo.txt")
    assert res_relativo["status"] == 403
    assert "Acesso negado" in base64.b64decode(res_relativo["corpoBase64"]).decode()

    # 2. Tentativa com múltiplas subidas de diretório
    res_profundo = cliente._ler_arquivo_proxy("req-2", "../../../../../Windows/win.ini")
    assert res_profundo["status"] == 403

    # 3. Tentativa com caminho absoluto do sistema
    caminho_abs = str(arquivo_secreto.resolve())
    res_abs = cliente._ler_arquivo_proxy("req-3", caminho_abs)
    assert res_abs["status"] == 403

    # 4. Leitura autorizada de subpasta permitida deve funcionar normalmente com 200
    res_legitimo = cliente._ler_arquivo_proxy("req-4", "setores/br_mg_ferros.binarypb")
    assert res_legitimo["status"] == 200
    assert base64.b64decode(res_legitimo["corpoBase64"]) == b"conteudo_do_setor"


def test_cliente_tunel_reconecta_automaticamente_apos_queda(pasta_temporaria):
    """Cliente do túnel deve restabelecer conexão automaticamente quando o servidor fecha a conexão."""

    async def run():
        conexoes = 0

        async def servidor_mock_handler(websocket):
            nonlocal conexoes
            conexoes += 1
            if conexoes == 1:
                # Na primeira conexão, fecha abruptamente logo após o registro
                await websocket.recv()
                await websocket.close(1001, "Reinicio de servidor")
            else:
                # Na segunda conexão, processa normalmente
                async for mensagem in websocket:
                    dados = json.loads(mensagem)
                    if dados.get("tipo") == "registro":
                        await websocket.send(json.dumps({"tipo": "pong"}))

        async with websockets.serve(servidor_mock_handler, "127.0.0.1", 0) as server:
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


def test_cliente_tunel_envia_ping_keepalive_quando_ocioso(pasta_temporaria):
    """Cliente do túnel deve enviar ping de heartbeat quando o canal permanece ocioso."""

    async def run():
        pings_recebidos = 0

        async def servidor_mock_handler(websocket):
            nonlocal pings_recebidos
            async for mensagem in websocket:
                dados = json.loads(mensagem)
                if dados.get("tipo") == "ping":
                    pings_recebidos += 1
                    await websocket.send(json.dumps({"tipo": "pong"}))

        async with websockets.serve(servidor_mock_handler, "127.0.0.1", 0) as server:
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


def test_heartbeat_dedicado_nao_interrompe_recepcao_de_mensagens(pasta_temporaria):
    """Garante que o heartbeat assíncrono rode em background sem cancelar a escuta de mensagens ws.recv()."""

    async def run():
        mensagens_servidor = []
        pings_recebidos = 0

        async def servidor_mock_handler(websocket):
            nonlocal pings_recebidos
            async for mensagem in websocket:
                dados = json.loads(mensagem)
                mensagens_servidor.append(dados)
                if dados.get("tipo") == "registro":
                    # Simula um intervalo de silêncio e depois envia a resposta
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

        async with websockets.serve(servidor_mock_handler, "127.0.0.1", 0) as server:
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
    pasta_temporaria,
):
    """Garante que o JWT é enviado exclusivamente no cabeçalho Authorization e nunca na query string, e que ticket de uso único é removido ao reconectar."""

    async def run():
        tokens_solicitados: list[str] = []
        handshakes_recebidos: list[tuple[str, str | None]] = []

        def obter_jwt() -> str:
            novo_token = f"jwt_dinamico_{len(tokens_solicitados) + 1}"
            tokens_solicitados.append(novo_token)
            return novo_token

        async def servidor_mock_handler(websocket):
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

        async with websockets.serve(servidor_mock_handler, "127.0.0.1", 0) as server:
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


def test_cliente_tunel_casos_de_borda_e_cobertura(pasta_temporaria):
    """Testa branches de exceção e propriedades para garantir 100% de cobertura."""
    # 1. Setter e getter de url_retransmissor_ws nunca expõem token na URL e usam Authorization
    cliente = ClienteTunelRetransmissor(
        codigo_sessao="teste_prop",
        pasta_compilado=pasta_temporaria,
        jwt_token="token_fixo",
    )
    assert "token=" not in cliente.url_retransmissor_ws
    assert cliente._obter_cabecalhos_conexao() == {"Authorization": "Bearer token_fixo"}
    cliente.url_retransmissor_ws = "wss://custom.url/ws?sessao=teste_prop&token=vazado"
    assert "token=" not in cliente.url_retransmissor_ws
    assert "sessao=teste_prop" in cliente.url_retransmissor_ws
    assert cliente._obter_cabecalhos_conexao() == {"Authorization": "Bearer token_fixo"}

    # 2. Callback com erro ao obter JWT
    def callback_com_erro():
        raise RuntimeError("Erro ao renovar token")

    cliente_err = ClienteTunelRetransmissor(
        codigo_sessao="teste_err_jwt",
        pasta_compilado=pasta_temporaria,
        obter_jwt_atualizado=callback_com_erro,
    )
    assert cliente_err.url_retransmissor_ws.startswith("wss://")
    assert cliente_err._obter_cabecalhos_conexao() == {}

    # 3. Callback de dispositivo conectado disparando e tratando exceção
    chamou_dispositivo = False

    def cb_disp_com_erro():
        nonlocal chamou_dispositivo
        chamou_dispositivo = True
        raise ValueError("Erro no callback")

    cliente_disp = ClienteTunelRetransmissor(
        codigo_sessao="teste_cb",
        pasta_compilado=pasta_temporaria,
        ao_conectar_dispositivo=cb_disp_com_erro,
    )

    async def run_cb():
        async def mock_handler(ws):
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
                    # Envia json inválido para exercitar branch de erro de parse
                    await ws.send("JSON_INVALIDO_NAO_PARSEAVEL")

        async with websockets.serve(mock_handler, "127.0.0.1", 0) as srv:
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

    # 4. Falha ao enviar emitir_recarregamento com websocket com send quebrado
    async def run_emit_fail():
        mock_ws = MagicMock()
        mock_ws.send.side_effect = Exception("Erro socket send")
        cliente._websocket = mock_ws
        cliente._rodando = True
        await cliente.emitir_recarregamento("setor1")
        mock_ws.close.side_effect = Exception("Erro close")
        await cliente.parar()

    asyncio.run(run_emit_fail())

    # 5. Heartbeat send com exceção
    async def run_hb_fail():
        mock_ws_hb = MagicMock()
        mock_ws_hb.send.side_effect = RuntimeError("Falha no ping")
        cliente_hb = ClienteTunelRetransmissor(
            codigo_sessao="hb_fail",
            pasta_compilado=pasta_temporaria,
        )
        cliente_hb._evento_parada.clear()
        await cliente_hb._loop_heartbeat(mock_ws_hb, 0.001)

    asyncio.run(run_hb_fail())

    # 6. Falha na conexão inicial disparando retry com sleep e parada
    async def run_retry():
        chamadas = 0

        class MockWs:
            async def send(self, data):
                pass

            async def recv(self):
                await asyncio.sleep(0.05)
                return json.dumps({"tipo": "pong"})

            async def close(self, code=1000, reason=""):
                pass

            async def __aenter__(self):
                nonlocal chamadas
                chamadas += 1
                if chamadas == 1:
                    raise websockets.exceptions.ConnectionClosed(None, None)
                return self

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

        cliente_fail = ClienteTunelRetransmissor(
            codigo_sessao="retry_teste",
            pasta_compilado=pasta_temporaria,
            url_retransmissor_ws="ws://127.0.0.1:8888/ws",
        )

        with patch("websockets.connect", return_value=MockWs()):
            tarefa_retry = asyncio.create_task(cliente_fail.executar())
            for _ in range(20):
                if chamadas >= 2:
                    break
                await asyncio.sleep(0.05)
            await cliente_fail.parar()
            await tarefa_retry

    asyncio.run(run_retry())


def test_deve_retornar_etag_sha256_em_requisicao_proxy_com_sucesso(pasta_temporaria):
    """A resposta proxy de arquivo existente deve incluir o cabeçalho etag com o hash SHA-256."""
    import hashlib

    cliente = ClienteTunelRetransmissor(
        codigo_sessao="etag_teste",
        pasta_compilado=pasta_temporaria,
    )
    conteudo = (pasta_temporaria / "indice.binarypb").read_bytes()
    etag_esperado = f'"{hashlib.sha256(conteudo).hexdigest()}"'

    resposta = cliente._ler_arquivo_proxy("req-etag-1", "indice.binarypb")
    assert resposta["status"] == 200
    assert "etag" in resposta["cabecalhos"]
    assert resposta["cabecalhos"]["etag"] == etag_esperado
    assert resposta["corpoBase64"] != ""


def test_deve_retornar_304_not_modified_quando_if_none_match_corresponder(pasta_temporaria):
    """Quando o cabeçalho If-None-Match coincidir com o hash SHA-256, deve responder 304 com corpo vazio."""
    import hashlib

    cliente = ClienteTunelRetransmissor(
        codigo_sessao="etag_teste",
        pasta_compilado=pasta_temporaria,
    )
    conteudo = (pasta_temporaria / "indice.binarypb").read_bytes()
    etag_hash = hashlib.sha256(conteudo).hexdigest()
    etag_com_aspas = f'"{etag_hash}"'

    # Teste com aspas
    resposta = cliente._ler_arquivo_proxy(
        "req-304-1",
        "indice.binarypb",
        cabecalhos={"if-none-match": etag_com_aspas},
    )
    assert resposta["status"] == 304
    assert resposta["cabecalhos"]["etag"] == etag_com_aspas
    assert resposta["corpoBase64"] == ""

    # Teste sem aspas no cabeçalho enviado pelo cliente
    resposta2 = cliente._ler_arquivo_proxy(
        "req-304-2",
        "indice.binarypb",
        cabecalhos={"If-None-Match": etag_hash},
    )
    assert resposta2["status"] == 304
    assert resposta2["cabecalhos"]["etag"] == etag_com_aspas
    assert resposta2["corpoBase64"] == ""


def test_deve_retornar_200_quando_if_none_match_for_diferente(pasta_temporaria):
    """Quando o cabeçalho If-None-Match não coincidir, deve responder 200 com novo payload e novo ETag."""
    cliente = ClienteTunelRetransmissor(
        codigo_sessao="etag_teste",
        pasta_compilado=pasta_temporaria,
    )
    resposta = cliente._ler_arquivo_proxy(
        "req-200-modificado",
        "indice.binarypb",
        cabecalhos={"if-none-match": '"hash_antigo_obsoleto"'},
    )
    assert resposta["status"] == 200
    assert resposta["corpoBase64"] != ""
    assert "etag" in resposta["cabecalhos"]
    assert resposta["cabecalhos"]["etag"] != '"hash_antigo_obsoleto"'


def test_deve_servir_catalogo_db_com_mime_octet_stream(pasta_temporaria):
    """Arquivos SQLite como catalogo.db devem ser servidos com content-type application/octet-stream."""
    (pasta_temporaria / "catalogo.db").write_bytes(b"SQLite format 3\x00dados")
    cliente = ClienteTunelRetransmissor(
        codigo_sessao="db_teste",
        pasta_compilado=pasta_temporaria,
    )
    resposta = cliente._ler_arquivo_proxy("req-db", "catalogo.db")
    assert resposta["status"] == 200
    assert resposta["cabecalhos"]["content-type"] == "application/octet-stream"


def test_deve_reescrever_rota_compacta_e_sanitizar_query_string(pasta_temporaria):
    """Deve resolver <id>/<resto> para <resto> quando a pasta foi compactada e ignorar query strings (?v=...)."""
    (pasta_temporaria / "compilado.binarypb").write_bytes(b"croqui_compactado_bytes")
    pasta_imagens = pasta_temporaria / "imagens"
    pasta_imagens.mkdir(exist_ok=True)
    (pasta_imagens / "setor1.webp").write_bytes(b"webp_compactado")
    (pasta_temporaria / "catalogo.db").write_bytes(b"SQLite format 3\x00catalogo")

    cliente = ClienteTunelRetransmissor(
        codigo_sessao="compacto_teste",
        pasta_compilado=pasta_temporaria,
    )

    # 1. Rota compacta para compilado.binarypb
    res_pb = cliente._ler_arquivo_proxy("req-pb", "br_mg_ferros_pico/compilado.binarypb")
    assert res_pb["status"] == 200
    assert base64.b64decode(res_pb["corpoBase64"]) == b"croqui_compactado_bytes"

    # 2. Rota compacta para subpasta imagens/ com query string de cache-busting
    res_img = cliente._ler_arquivo_proxy(
        "req-img", "br_mg_ferros_pico/imagens/setor1.webp?v=1760000000"
    )
    assert res_img["status"] == 200
    assert base64.b64decode(res_img["corpoBase64"]) == b"webp_compactado"

    # 3. Rota direta na raiz com query string (?v=...)
    res_cat = cliente._ler_arquivo_proxy("req-cat", "catalogo.db?v=abc123")
    assert res_cat["status"] == 200
    assert base64.b64decode(res_cat["corpoBase64"]) == b"SQLite format 3\x00catalogo"

    # 4. Mesmo se a subpasta <id_croqui>/ existir vazia ou em transição durante recompilação,
    # deve fazer fallback para os artefatos na raiz de compilado/
    (pasta_temporaria / "br_mg_ferros_pico").mkdir(exist_ok=True)
    res_pb_sub = cliente._ler_arquivo_proxy("req-pb-sub", "br_mg_ferros_pico/compilado.binarypb")
    assert res_pb_sub["status"] == 200
    assert base64.b64decode(res_pb_sub["corpoBase64"]) == b"croqui_compactado_bytes"

    res_img_sub = cliente._ler_arquivo_proxy(
        "req-img-sub", "br_mg_ferros_pico/imagens/setor1.webp?v=1760000000"
    )
    assert res_img_sub["status"] == 200
    assert base64.b64decode(res_img_sub["corpoBase64"]) == b"webp_compactado"

    # 5. Caminho vazio (ou apenas query string) retorna 404
    res_vazio = cliente._ler_arquivo_proxy("req-vazio", "?v=123")
    assert res_vazio["status"] == 404

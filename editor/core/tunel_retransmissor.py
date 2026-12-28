# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Contributors

"""Biblioteca modular para o cliente WebSocket de saída do túnel de retransmissão."""

import asyncio
import base64
import hashlib
import json
import mimetypes
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import websockets
from websockets.exceptions import ConnectionClosed

from aresta_api.openapi.generated.python.previa import (
    ROTA_CONECTAR_WEBSOCKET_PREVIA,
    ROTA_CRIAR_SESSAO_PREVIA,
    RequisicaoCriarSessaoPrevia,
)
from aresta_api.openapi.generated.python.previa import (
    URL_SERVIDOR_PADRAO as URL_HTTP_PREVIA_PADRAO,
)

URL_RETRANSMISSOR_PADRAO = (
    f"{URL_HTTP_PREVIA_PADRAO.replace('https://', 'wss://')}{ROTA_CONECTAR_WEBSOCKET_PREVIA}"
)


def solicitar_sessao_servidor(
    url_base: str,
    jwt_token: str,
    ip_local: str | None = None,
    porta_local: int | None = None,
    timeout_segundos: float = 10.0,
) -> dict[str, Any]:
    """
    Solicita ao Cloudflare Worker (POST /sessoes) a criação de uma sessão autenticada.
    Retorna o dicionário contendo codigo, codigo_formatado, url_previa e ws_url.
    """
    if not jwt_token:
        raise ValueError("Token JWT obrigatório para autenticar no Cloudflare Worker.")

    url = f"{url_base.rstrip('/')}{ROTA_CRIAR_SESSAO_PREVIA}"
    payload_dict: RequisicaoCriarSessaoPrevia = {}
    if ip_local:
        payload_dict["ipLocal"] = ip_local
    if porta_local:
        payload_dict["portaLocal"] = porta_local

    dados_bytes = json.dumps(payload_dict).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=dados_bytes,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {jwt_token.strip()}",
            "User-Agent": "ArestaEditorDesktop/1.0",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=timeout_segundos) as resposta:
        corpo = resposta.read().decode("utf-8")
        return cast(dict[str, Any], json.loads(corpo))


class ClienteTunelRetransmissor:
    """Gerencia a conexão WebSocket de saída com o retransmissor na nuvem e o streaming de arquivos."""

    def __init__(
        self,
        codigo_sessao: str,
        pasta_compilado: Path,
        url_retransmissor_ws: str | None = None,
        ip_local: str | None = None,
        porta_local: int | None = None,
        ao_conectar_dispositivo: Callable[[], None] | None = None,
        jwt_token: str | None = None,
        obter_jwt_atualizado: Callable[[], str | None] | None = None,
        *,
        conector_ws: Callable[..., Any] = websockets.connect,
        leitor_bytes: Callable[[Path], bytes] | None = None,
    ) -> None:
        self.codigo_sessao = codigo_sessao
        self.pasta_compilado = Path(pasta_compilado).resolve()
        self._url_retransmissor_ws_configurada = url_retransmissor_ws
        self.ip_local = ip_local
        self.porta_local = porta_local
        self.ao_conectar_dispositivo = ao_conectar_dispositivo
        self.jwt_token = jwt_token
        self.obter_jwt_atualizado = obter_jwt_atualizado
        self._conector_ws: Callable[..., Any] = conector_ws
        self._leitor_bytes: Callable[[Path], bytes] = leitor_bytes or (
            lambda caminho: caminho.read_bytes()
        )
        self._rodando = False
        self._websocket: Any | None = None
        self._evento_parada = asyncio.Event()

    def _obter_jwt_atual(self) -> str | None:
        """Obtém o token JWT mais recente via callback dinâmico ou fallback estático."""
        token_atual: str | None = None
        if self.obter_jwt_atualizado:
            try:
                token_atual = self.obter_jwt_atualizado()
            except Exception as exc_jwt:
                from editor.core.registro_log import obter_logger

                obter_logger("tunel_retransmissor").warning(
                    "Falha ao atualizar JWT para túnel retransmissor: %s", exc_jwt
                )
        if not token_atual and self.jwt_token:
            token_atual = self.jwt_token

        if token_atual and token_atual.strip():
            return token_atual.strip()
        return None

    def obter_cabecalhos_conexao(self) -> dict[str, str]:
        """Gera cabeçalhos de autenticação HTTP para o handshake WebSocket sem expor JWT na URL."""
        token_atual = self._obter_jwt_atual()
        if token_atual:
            return {"Authorization": f"Bearer {token_atual}"}
        return {}

    def _obter_url_conexao(self, incluir_ticket_inicial: bool = True) -> str:
        """Gera a URL de conexão WebSocket sanitizada sem jamais incluir `token` na query string."""
        if self._url_retransmissor_ws_configurada:
            url = self._url_retransmissor_ws_configurada
        else:
            url = f"{URL_RETRANSMISSOR_PADRAO}?sessao={self.codigo_sessao}"

        partes = urlsplit(url)
        parametros = [
            (chave, valor)
            for chave, valor in parse_qsl(partes.query, keep_blank_values=True)
            if chave.lower() != "token" and (incluir_ticket_inicial or chave.lower() != "ticket")
        ]
        return urlunsplit(
            (
                partes.scheme,
                partes.netloc,
                partes.path,
                urlencode(parametros),
                partes.fragment,
            )
        )

    @property
    def url_retransmissor_ws(self) -> str:
        return self._obter_url_conexao()

    @url_retransmissor_ws.setter
    def url_retransmissor_ws(self, valor: str | None) -> None:
        self._url_retransmissor_ws_configurada = valor

    async def _loop_heartbeat(self, ws: Any, intervalo: float) -> None:
        """Envia pings periódicos de heartbeat em segundo plano sem interromper a escuta de mensagens."""
        while not self._evento_parada.is_set():
            try:
                await asyncio.sleep(intervalo)
                await ws.send(json.dumps({"tipo": "ping"}))
            except asyncio.CancelledError:
                break
            except Exception as exc_hb:
                from editor.core.registro_log import obter_logger

                obter_logger("tunel_retransmissor").warning(
                    "Heartbeat do túnel interrompido: %s", exc_hb
                )
                break

    async def executar(self, intervalo_heartbeat: float = 30.0) -> None:
        """Inicia e mantém o loop de conexão WebSocket com o retransmissor e reconexão automática."""
        self._rodando = True
        self._evento_parada.clear()
        tentativas_falhas = 0
        primeira_tentativa = True

        while not self._evento_parada.is_set():
            try:
                url_ws = self._obter_url_conexao(incluir_ticket_inicial=primeira_tentativa)
                primeira_tentativa = False
                cabecalhos_ws = self.obter_cabecalhos_conexao()
                async with self._conector_ws(
                    url_ws,
                    additional_headers=cabecalhos_ws or None,
                    ping_interval=intervalo_heartbeat,
                    ping_timeout=intervalo_heartbeat,
                    close_timeout=5,
                ) as ws:
                    self._websocket = ws
                    tentativas_falhas = 0

                    # 1. Envia mensagem inicial de registro com metadados de rede
                    payload_registro: dict[str, Any] = {
                        "tipo": "registro",
                        "dados": {
                            "codigo": self.codigo_sessao,
                            "ipLocal": self.ip_local,
                            "portaLocal": self.porta_local,
                            "urlLocal": (
                                f"http://{self.ip_local}:{self.porta_local}"
                                if self.ip_local and self.porta_local
                                else None
                            ),
                        },
                    }
                    await ws.send(json.dumps(payload_registro))

                    # 2. Inicia corrotina dedicada de heartbeat em segundo plano
                    tarefa_heartbeat = asyncio.create_task(
                        self._loop_heartbeat(ws, intervalo_heartbeat)
                    )

                    try:
                        # 3. Loop de escuta de mensagens contínuo
                        while not self._evento_parada.is_set():
                            tarefa_receber = asyncio.create_task(ws.recv())
                            tarefa_parada = asyncio.create_task(self._evento_parada.wait())

                            concluidas, pendentes = await asyncio.wait(
                                [tarefa_receber, tarefa_parada],
                                return_when=asyncio.FIRST_COMPLETED,
                            )

                            for p in pendentes:
                                p.cancel()

                            if self._evento_parada.is_set():
                                break

                            if tarefa_receber in concluidas:
                                erro = tarefa_receber.exception()
                                if erro is not None:
                                    break
                                mensagem = tarefa_receber.result()
                                try:
                                    dados = json.loads(mensagem)
                                    await self._tratar_mensagem(dados, ws)
                                except Exception as exc_msg:
                                    from editor.core.telemetria import reportar_erro

                                    reportar_erro(
                                        exc_msg,
                                        etapa="tunel_retransmissor_mensagem",
                                        mensagem="Falha ao processar mensagem do túnel retransmissor",
                                    )
                    finally:
                        tarefa_heartbeat.cancel()
                        await tarefa_heartbeat
            except asyncio.CancelledError:
                break
            except (ConnectionClosed, Exception) as exc_ws:
                from editor.core.telemetria import registrar_falha_externa

                registrar_falha_externa(
                    etapa="tunel_retransmissor_conexao",
                    categoria="offline_rede",
                    erro=exc_ws,
                )
                tentativas_falhas += 1
                tempo_espera = min(5.0, 0.2 * (2 ** min(tentativas_falhas, 4)))
                if not self._evento_parada.is_set():
                    await asyncio.sleep(tempo_espera)
            finally:
                self._websocket = None

        self._rodando = False

    async def emitir_recarregamento(self, setor_id: str) -> None:
        """Envia uma notificação push de recarregamento em tempo real para os clientes conectados."""
        from editor.core.registro_log import obter_logger

        logger_tunel = obter_logger("tunel_retransmissor")
        logger_tunel.info(
            "emitir_recarregamento('%s') | ws=%s, rodando=%s",
            setor_id,
            self._websocket is not None,
            self._rodando,
        )
        if self._websocket and self._rodando:
            try:
                payload = {
                    "tipo": "evento",
                    "dados": {
                        "tipo": "recarregar",
                        "setor": setor_id,
                    },
                }
                await self._websocket.send(json.dumps(payload))
                logger_tunel.info(
                    "Push de recarga enviado para o Cloudflare com sucesso: %s", payload
                )
            except Exception as e:
                from editor.core.telemetria import reportar_erro

                reportar_erro(
                    e,
                    etapa="tunel_retransmissor_push",
                    mensagem="Falha ao enviar payload de recarga pelo túnel",
                )
        else:
            logger_tunel.warning(
                "WebSocket não conectado ou túnel inativo (ws=%s, rodando=%s)",
                self._websocket,
                self._rodando,
            )

    async def _tratar_mensagem(self, dados: dict[str, Any], ws: Any) -> None:
        """Processa mensagens recebidas do retransmissor."""
        tipo = dados.get("tipo")

        if tipo == "requisicao_proxy":
            if self.ao_conectar_dispositivo:
                try:
                    self.ao_conectar_dispositivo()
                except Exception as exc_cb:
                    from editor.core.telemetria import reportar_erro

                    reportar_erro(
                        exc_cb,
                        etapa="tunel_retransmissor_callback_conexao",
                        mensagem="Erro no callback ao conectar dispositivo no túnel",
                    )

            req = dados.get("dados", {})
            req_id = req.get("id")
            caminho = req.get("caminho", "").lstrip("/")
            cabecalhos = req.get("cabecalhos", {})

            resposta = self.ler_arquivo_proxy(req_id, caminho, cabecalhos=cabecalhos)
            await ws.send(
                json.dumps(
                    {
                        "tipo": "resposta_proxy",
                        "dados": resposta,
                    }
                )
            )
        elif tipo == "ping":
            await ws.send(json.dumps({"tipo": "pong"}))

    def ler_arquivo_proxy(
        self,
        req_id: str,
        caminho_relativo: str,
        cabecalhos: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Lê um arquivo da pasta compilada e formata a resposta base64 com suporte a ETag e isolamento total de diretório."""
        try:
            pasta_base = self.pasta_compilado.resolve()

            # Sanitiza caracteres nulos, query strings e rejeita tentativas de caminho absoluto (segurança contra path traversal)
            caminho_str = str(caminho_relativo).replace("\x00", "").split("?", 1)[0].strip()
            if not caminho_str:
                return {
                    "id": req_id,
                    "status": 404,
                    "cabecalhos": {"content-type": "application/json"},
                    "corpoBase64": base64.b64encode(
                        json.dumps({"erro": "Caminho não especificado."}).encode()
                    ).decode(),
                }

            caminho_p = Path(caminho_str)
            if (
                caminho_p.is_absolute()
                or caminho_str.startswith("/")
                or caminho_str.startswith("\\")
                or bool(re.match(r"^[a-zA-Z]:", caminho_str))
            ):
                return {
                    "id": req_id,
                    "status": 403,
                    "cabecalhos": {"content-type": "application/json"},
                    "corpoBase64": base64.b64encode(
                        json.dumps(
                            {"erro": "Acesso negado: caminho fora do escopo permitido."}
                        ).encode()
                    ).decode(),
                }

            caminho_alvo = (pasta_base / caminho_str).resolve()

            # Prevenção rigorosa contra Directory Traversal e Path Escaping
            if not caminho_alvo.is_relative_to(pasta_base):
                return {
                    "id": req_id,
                    "status": 403,
                    "cabecalhos": {"content-type": "application/json"},
                    "corpoBase64": base64.b64encode(
                        json.dumps(
                            {"erro": "Acesso negado: caminho fora do escopo permitido."}
                        ).encode()
                    ).decode(),
                }

            if not caminho_alvo.is_file():
                partes = caminho_str.replace("\\", "/").split("/", 1)
                if len(partes) == 2:
                    _, resto = partes
                    caminho_direto = (pasta_base / resto).resolve()
                    if caminho_direto.is_relative_to(pasta_base) and caminho_direto.is_file():
                        caminho_alvo = caminho_direto

            if not caminho_alvo.is_file():
                return {
                    "id": req_id,
                    "status": 404,
                    "cabecalhos": {"content-type": "application/json"},
                    "corpoBase64": base64.b64encode(
                        json.dumps({"erro": "Arquivo não encontrado"}).encode()
                    ).decode(),
                }

            conteudo_bytes = self._leitor_bytes(caminho_alvo)
            hash_sha256 = hashlib.sha256(conteudo_bytes).hexdigest()
            etag = f'"{hash_sha256}"'

            # Avalia cabeçalho If-None-Match para retorno HTTP 304 Not Modified
            if cabecalhos:
                cabecalhos_normalizados = {k.lower(): v for k, v in cabecalhos.items()}
                if_none_match = cabecalhos_normalizados.get("if-none-match")
                if if_none_match:
                    tokens = [t.strip().strip('"') for t in if_none_match.split(",")]
                    if hash_sha256 in tokens or "*" in tokens:
                        return {
                            "id": req_id,
                            "status": 304,
                            "cabecalhos": {
                                "etag": etag,
                                "access-control-allow-origin": "*",
                            },
                            "corpoBase64": "",
                        }

            tipo_mime, _ = mimetypes.guess_type(str(caminho_alvo))
            if not tipo_mime:
                if caminho_alvo.suffix in (".binarypb", ".bin", ".db", ".sqlite", ".sqlite3"):
                    tipo_mime = "application/octet-stream"
                else:
                    tipo_mime = "text/plain"

            return {
                "id": req_id,
                "status": 200,
                "cabecalhos": {
                    "content-type": tipo_mime,
                    "content-length": str(len(conteudo_bytes)),
                    "etag": etag,
                    "access-control-allow-origin": "*",
                },
                "corpoBase64": base64.b64encode(conteudo_bytes).decode(),
            }
        except Exception as e:
            from editor.core.telemetria import reportar_erro

            reportar_erro(
                e,
                etapa="tunel_retransmissor_proxy_http",
                mensagem="Falha ao atender requisição HTTP via túnel retransmissor",
            )
            return {
                "id": req_id,
                "status": 500,
                "cabecalhos": {"content-type": "application/json"},
                "corpoBase64": base64.b64encode(json.dumps({"erro": str(e)}).encode()).decode(),
            }

    async def parar(self) -> None:
        """Solicita o encerramento gracioso do túnel."""
        self._rodando = False
        self._evento_parada.set()
        if self._websocket:
            try:
                await self._websocket.close(1000, "Editor desconectado")
            except Exception as exc_fechar:
                from editor.core.registro_log import obter_logger

                obter_logger("tunel_retransmissor").warning(
                    "Erro ao encerrar WebSocket do túnel: %s", exc_fechar
                )

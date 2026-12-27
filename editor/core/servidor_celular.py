# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import asyncio
import mimetypes
import random
import socket
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from PySide6.QtCore import QObject, Signal

from editor.core.codigo_sessao import DOMINIO_PREVIA_CANONICO, obter_url_previa
from editor.core.tunel_retransmissor import ClienteTunelRetransmissor

# Mapeamento customizado de extensões para garantir exibição correta no navegador (usado pelo StaticFiles nativamente)
mimetypes.add_type("text/plain", ".yaml")
mimetypes.add_type("text/plain", ".yml")
mimetypes.add_type("text/plain", ".md")
mimetypes.add_type("application/octet-stream", ".binarypb")
mimetypes.add_type("application/octet-stream", ".db")
mimetypes.add_type("application/octet-stream", ".sqlite")
mimetypes.add_type("application/octet-stream", ".sqlite3")


class ServidorCelular(QObject):
    """Gerencia um servidor HTTP local para conexão com o aplicativo móvel e túnel de retransmissão."""

    dispositivo_conectado = Signal()

    def __init__(
        self,
        pasta_compilado: Path | str,
        codigo_sessao: str | None = None,
        url_retransmissor_ws: str | None = None,
        jwt_token: str | None = None,
        parent: QObject | None = None,
        *,
        solicitador_sessao: Callable[..., dict[str, Any]] | None = None,
        fabrica_cliente_tunel: Callable[..., Any] = ClienteTunelRetransmissor,
        fabrica_socket_udp: Callable[[], Any] | None = None,
        gerenciador_sessao: Any | None = None,
    ) -> None:
        super().__init__(parent)
        self.pasta_compilado: Path = Path(pasta_compilado)
        self.codigo_sessao: str | None = codigo_sessao
        self.url_retransmissor_ws: str | None = url_retransmissor_ws
        self.url_previa_canonica: str | None = None
        self._solicitador_sessao: Callable[..., dict[str, Any]] | None = solicitador_sessao
        self._fabrica_cliente_tunel: Callable[..., Any] = fabrica_cliente_tunel
        self._fabrica_socket_udp: Callable[[], Any] = fabrica_socket_udp or (
            lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        )
        self._gerenciador_sessao: Any | None = gerenciador_sessao
        self.jwt_token: str | None = jwt_token
        if not self.jwt_token:
            self.jwt_token = self._recuperar_jwt()
        self.porta: int | None = None
        self.server: Any = None
        self._thread_servidor: threading.Thread | None = None
        self._thread_tunel: threading.Thread | None = None
        self._loop_tunel: asyncio.AbstractEventLoop | None = None
        self.cliente_tunel: Any | None = None
        self._servindo: bool = False
        self.conectado: bool = False
        self._trava_sessao = threading.Lock()

    def _recuperar_jwt(self) -> str | None:
        """Tenta obter ou renovar o token JWT do usuário a partir do GerenciadorSessao."""
        if self._gerenciador_sessao is not None:
            token = self._gerenciador_sessao.recuperar_token(auto_renovar=True)
            return str(token) if token is not None else None
        from editor.core.gerenciador_sessao import GerenciadorSessao

        return GerenciadorSessao().recuperar_token(auto_renovar=True)

    def solicitar_sessao_servidor(self, url_base: str = DOMINIO_PREVIA_CANONICO) -> bool:
        """Solicita ao Cloudflare Worker (POST /sessoes) a criação da sessão e armazena os dados oficiais."""
        with self._trava_sessao:
            if self.codigo_sessao and self.url_previa_canonica and self.url_retransmissor_ws:
                return True

            if not self.jwt_token:
                self.jwt_token = self._recuperar_jwt()

            if not self.jwt_token:
                from editor.core.registro_log import obter_logger

                obter_logger("servidor_celular").warning(
                    "Nenhum token JWT de autenticação disponível para o Cloudflare Relay."
                )
                return False

            if self._solicitador_sessao is not None:
                api_solicitar = self._solicitador_sessao
            else:
                from editor.core.tunel_retransmissor import (
                    solicitar_sessao_servidor as api_solicitar,
                )

            try:
                ip = self.obter_ip_local()
                porta = self.porta or 0
                dados = api_solicitar(url_base, self.jwt_token, ip_local=ip, porta_local=porta)
                if "codigo" in dados:
                    self.codigo_sessao = dados["codigo"]
                    self.url_previa_canonica = dados.get("url_previa")
                    self.url_retransmissor_ws = dados.get("ws_url")
                    return True
            except Exception as e:
                from editor.core.telemetria import reportar_erro

                reportar_erro(
                    e,
                    etapa="servidor_celular_sessao",
                    mensagem="Falha ao solicitar sessão ao Cloudflare Worker",
                )
            return False

    def obter_url_previa_canonica(self) -> str:
        """Retorna a URL pública canônica em previa.arestaclimb.com para o código desta sessão."""
        if self.url_previa_canonica:
            return self.url_previa_canonica
        if self.codigo_sessao:
            return obter_url_previa(self.codigo_sessao)
        if self.solicitar_sessao_servidor() and self.url_previa_canonica:
            return self.url_previa_canonica
        raise RuntimeError(
            "Não foi possível iniciar sessão de prévia no servidor de retransmissão. "
            "Verifique sua autenticação e conexão com a internet."
        )

    def obter_porta_disponivel(
        self, inicio: int = 8000, fim: int = 9000, max_tentativas: int = 10
    ) -> int:
        """Busca uma porta disponível no intervalo especificado."""
        for _ in range(max_tentativas):
            porta = random.randint(inicio, fim)
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                if s.connect_ex(("127.0.0.1", porta)) != 0:
                    return porta
        return 0

    def obter_ip_local(self) -> str:
        """Retorna o endereço IP da máquina na rede local."""
        s = self._fabrica_socket_udp()
        s.settimeout(3.0)
        try:
            s.connect(("8.8.8.8", 80))
            ip = str(s.getsockname()[0])
        except Exception as exc:
            from editor.core.registro_log import obter_logger

            obter_logger("servidor_celular").warning(
                "Não foi possível detectar o IP local (%s); usando 127.0.0.1.", exc
            )
            ip = "127.0.0.1"
        finally:
            s.close()
        return ip

    def gerar_qr_code(self, conteudo: str) -> bytes:
        """Gera um QR Code em memória e retorna o buffer de bytes da imagem PNG."""
        from io import BytesIO

        import qrcode

        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=2,
        )
        qr.add_data(conteudo)
        qr.make(fit=True)

        img = qr.make_image(fill_color="black", back_color="white")
        buffer = BytesIO()
        img.save(buffer, "PNG")
        return bytes(buffer.getvalue())

    def iniciar(self) -> None:
        """Inicia o servidor HTTP ASGI local e o túnel de retransmissão remoto em threads separadas."""
        if self._servindo:
            return

        self._servindo = True

        def run_server() -> None:
            try:
                self.porta = self.obter_porta_disponivel()

                app = FastAPI(title="Servidor Celular Aresta", docs_url=None, redoc_url=None)

                @app.get("/handshake")
                def handshake() -> JSONResponse:
                    self.conectado = True
                    self.dispositivo_conectado.emit()
                    return JSONResponse(content={"status": "conectado"})

                @app.middleware("http")
                async def notify_connection(request: Request, call_next: Any) -> Any:
                    response = await call_next(request)
                    if (
                        response.status_code in (200, 206, 304)
                        and request.url.path != "/favicon.ico"
                    ):
                        self.conectado = True
                        self.dispositivo_conectado.emit()
                    return response

                @app.middleware("http")
                async def reescrever_rotas_compactas(request: Request, call_next: Any) -> Any:
                    caminho_solicitado = request.url.path.lstrip("/")
                    caminho_original = self.pasta_compilado / caminho_solicitado
                    partes = caminho_solicitado.split("/", 1)
                    if not caminho_original.is_file() and len(partes) == 2:
                        _, resto = partes
                        caminho_direto = self.pasta_compilado / resto
                        if caminho_direto.is_file():
                            request.scope["path"] = f"/{resto}"
                    return await call_next(request)

                app.mount("/", StaticFiles(directory=str(self.pasta_compilado)), name="static")

                config = uvicorn.Config(
                    app=app,
                    host="0.0.0.0",
                    port=self.porta,
                    log_level="warning",
                    log_config=None,
                    ws="none",
                )

                self.server = uvicorn.Server(config)

                from editor.core.registro_log import obter_logger

                logger_srv = obter_logger("servidor_celular")
                logger_srv.info("Servidor Celular rodando em http://0.0.0.0:%s", self.porta)
                self.server.run()
                logger_srv.info("Loop ASGI do servidor celular encerrado com sucesso.")
            finally:
                self._servindo = False
                self.server = None
                from editor.core.registro_log import obter_logger

                obter_logger("servidor_celular").debug("Thread do servidor celular finalizada.")

        self._thread_servidor = threading.Thread(target=run_server, daemon=True)
        self._thread_servidor.start()

        self._iniciar_tunel()

    def _iniciar_tunel(self) -> None:
        """Inicia o cliente do túnel de retransmissão em background."""

        def run_tunel() -> None:
            import time

            tentativas = 0
            while self.porta is None and tentativas < 60:
                time.sleep(0.05)
                tentativas += 1

            self._loop_tunel = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop_tunel)

            ip_local = self.obter_ip_local()

            # Se ainda não tiver código de sessão, requisita ao Cloudflare
            if not self.codigo_sessao:
                self.solicitar_sessao_servidor()

            if self.codigo_sessao and not self.url_previa_canonica:
                self.url_previa_canonica = obter_url_previa(self.codigo_sessao)

            if not self.codigo_sessao:
                from editor.core.registro_log import obter_logger

                obter_logger("servidor_celular").warning(
                    "Túnel retransmissor não iniciado: código de sessão ausente."
                )
                return

            from editor.core.registro_log import obter_logger

            obter_logger("servidor_celular").debug(
                "Conectando túnel WebSocket para sessão %s em %s",
                self.codigo_sessao,
                (self.url_retransmissor_ws or "").split("?", 1)[0],
            )
            self.cliente_tunel = self._fabrica_cliente_tunel(
                codigo_sessao=self.codigo_sessao,
                pasta_compilado=self.pasta_compilado,
                url_retransmissor_ws=self.url_retransmissor_ws,
                ip_local=ip_local,
                porta_local=self.porta,
                ao_conectar_dispositivo=self._ao_notificar_conexao_remota,
                jwt_token=self.jwt_token,
                obter_jwt_atualizado=self._recuperar_jwt,
            )

            try:
                self._loop_tunel.run_until_complete(self.cliente_tunel.executar())
            finally:
                if self._loop_tunel and not self._loop_tunel.is_closed():
                    self._loop_tunel.close()
                self._loop_tunel = None
                self.cliente_tunel = None

        self._thread_tunel = threading.Thread(target=run_tunel, daemon=True)
        self._thread_tunel.start()

    def _ao_notificar_conexao_remota(self) -> None:
        """Chamado quando um dispositivo remoto efetua requisição através do túnel Cloudflare."""
        if not self.conectado:
            self.conectado = True
            self.dispositivo_conectado.emit()

    def emitir_recarregamento(self, setor_id: str) -> None:
        """Dispara evento de recarregamento em tempo real para os clientes conectados."""
        from editor.core.registro_log import obter_logger

        logger_srv = obter_logger("servidor_celular")
        logger_srv.info(
            "emitir_recarregamento(setor_id=%r) | cliente_tunel=%s | loop_running=%s",
            setor_id,
            self.cliente_tunel is not None,
            self._loop_tunel.is_running() if self._loop_tunel else False,
        )
        if self.cliente_tunel and self._loop_tunel and self._loop_tunel.is_running():
            asyncio.run_coroutine_threadsafe(
                self.cliente_tunel.emitir_recarregamento(setor_id),
                self._loop_tunel,
            )
        else:
            logger_srv.warning(
                "Não foi possível despachar live reload: cliente_tunel=%s, loop=%s",
                self.cliente_tunel,
                self._loop_tunel,
            )

    def parar(self) -> None:
        """Encerra o servidor HTTP e o túnel sem bloquear a UI."""
        if not self._servindo:
            return

        from editor.core.registro_log import obter_logger

        logger_srv = obter_logger("servidor_celular")
        logger_srv.debug("Solicitando encerramento do servidor celular...")
        self._servindo = False
        self.conectado = False

        if self.server:
            logger_srv.debug("Setando should_exit = True no Uvicorn...")
            self.server.should_exit = True

        if self.cliente_tunel and self._loop_tunel and self._loop_tunel.is_running():
            asyncio.run_coroutine_threadsafe(
                self.cliente_tunel.parar(),
                self._loop_tunel,
            )

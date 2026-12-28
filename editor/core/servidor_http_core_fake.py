# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de servidor HTTP loopback real (`127.0.0.1:0`) para testes
comportamentais e de integração em `editor/core/` sem interceptadores nem mocks de rede.
"""

from __future__ import annotations

import json
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import TracebackType
from typing import Any
from urllib.parse import urlsplit

_SEM_CORPO: Any = object()


@dataclass(frozen=True)
class RequisicaoHttpCore:
    """Registro imutável de uma requisição HTTP real recebida pelo servidor loopback."""

    metodo: str
    caminho_completo: str
    caminho: str
    query: str
    cabecalhos: dict[str, str]
    corpo_bytes: bytes

    @property
    def corpo_texto(self) -> str:
        """Decodifica o corpo bruto recebido como UTF-8."""
        return self.corpo_bytes.decode("utf-8")

    @property
    def corpo_json(self) -> Any:
        """Decodifica o corpo bruto como JSON, ou retorna None quando vazio."""
        if not self.corpo_bytes:
            return None
        return json.loads(self.corpo_bytes.decode("utf-8"))


@dataclass(frozen=True)
class RespostaHttpCore:
    """Especificação determinística de resposta HTTP ou falha de transporte."""

    status: int = 200
    corpo: bytes | None = None
    content_type: str | None = None
    cabecalhos: dict[str, str] = field(default_factory=dict)
    fechar_conexao: bool = False
    atraso_segundos: float = 0.0

    @classmethod
    def de_json(
        cls,
        payload: Any,
        *,
        status: int = 200,
        cabecalhos: dict[str, str] | None = None,
        atraso_segundos: float = 0.0,
    ) -> RespostaHttpCore:
        """Cria uma resposta JSON codificada em UTF-8."""
        return cls(
            status=status,
            corpo=json.dumps(payload).encode("utf-8"),
            content_type="application/json",
            cabecalhos=dict(cabecalhos or {}),
            atraso_segundos=atraso_segundos,
        )

    @classmethod
    def de_texto(
        cls,
        texto: str,
        *,
        status: int = 200,
        content_type: str = "text/plain; charset=utf-8",
        cabecalhos: dict[str, str] | None = None,
        atraso_segundos: float = 0.0,
    ) -> RespostaHttpCore:
        """Cria uma resposta textual codificada em UTF-8."""
        return cls(
            status=status,
            corpo=texto.encode("utf-8"),
            content_type=content_type,
            cabecalhos=dict(cabecalhos or {}),
            atraso_segundos=atraso_segundos,
        )

    @classmethod
    def de_bytes(
        cls,
        dados: bytes,
        *,
        status: int = 200,
        content_type: str = "application/octet-stream",
        cabecalhos: dict[str, str] | None = None,
        atraso_segundos: float = 0.0,
    ) -> RespostaHttpCore:
        """Cria uma resposta binária com tipo MIME explícito."""
        return cls(
            status=status,
            corpo=dados,
            content_type=content_type,
            cabecalhos=dict(cabecalhos or {}),
            atraso_segundos=atraso_segundos,
        )

    @classmethod
    def desconectar(cls) -> RespostaHttpCore:
        """Instrução para encerrar o socket abruptamente sem enviar resposta HTTP."""
        return cls(fechar_conexao=True)


ManipuladorHttpCore = Callable[[RequisicaoHttpCore], RespostaHttpCore]


def _combina_rota(
    metodo_regra: str,
    caminho_regra: str,
    por_prefixo: bool,
    requisicao: RequisicaoHttpCore,
) -> bool:
    if metodo_regra != "*" and metodo_regra != requisicao.metodo:
        return False
    if por_prefixo:
        return requisicao.caminho_completo.startswith(caminho_regra)
    if "?" in caminho_regra:
        return requisicao.caminho_completo == caminho_regra
    return requisicao.caminho == caminho_regra


class _ServidorLoopbackHttp(ThreadingHTTPServer):
    """Subclasse de ThreadingHTTPServer com threads daemon para encerramento imediato."""

    daemon_threads = True
    allow_reuse_address = True


class ServidorHttpCoreFake:
    """
    Servidor HTTP loopback real (`127.0.0.1:0`) com filas FIFO por rota, matching exato
    (com ou sem query string), matching por prefixo, manipuladores dinâmicos, simulação
    de queda abrupta de conexão (`ConnectionError`) e atraso configurável (`Timeout`).
    """

    def __init__(self) -> None:
        self.requisicoes: list[RequisicaoHttpCore] = []
        self._lock = threading.Lock()
        self._evento_encerramento = threading.Event()
        self._filas_por_rota: dict[tuple[str, str, bool], deque[RespostaHttpCore]] = {}
        self._manipuladores: list[tuple[str, str, bool, ManipuladorHttpCore]] = []

        servidor_pai = self

        class _Manipulador(BaseHTTPRequestHandler):
            def _despachar(self, metodo: str) -> None:
                tamanho = int(self.headers.get("Content-Length", "0"))
                corpo_bytes = self.rfile.read(tamanho) if tamanho > 0 else b""
                partes = urlsplit(self.path)
                cabecalhos = {chave.lower(): valor for chave, valor in self.headers.items()}
                requisicao = RequisicaoHttpCore(
                    metodo=metodo,
                    caminho_completo=self.path,
                    caminho=partes.path,
                    query=partes.query,
                    cabecalhos=cabecalhos,
                    corpo_bytes=corpo_bytes,
                )
                with servidor_pai._lock:
                    servidor_pai.requisicoes.append(requisicao)

                resposta = servidor_pai._resolver_resposta(requisicao)

                if resposta.atraso_segundos > 0 and servidor_pai._evento_encerramento.wait(
                    timeout=resposta.atraso_segundos
                ):
                    self.close_connection = True
                    return

                if resposta.fechar_conexao:
                    self.close_connection = True
                    self.connection.close()
                    return

                self.send_response(resposta.status)
                if resposta.content_type is not None:
                    self.send_header("Content-Type", resposta.content_type)
                for chave_hdr, valor_hdr in resposta.cabecalhos.items():
                    self.send_header(chave_hdr, valor_hdr)
                if resposta.corpo is not None:
                    self.send_header("Content-Length", str(len(resposta.corpo)))
                self.end_headers()
                if metodo != "HEAD" and resposta.corpo is not None:
                    self.wfile.write(resposta.corpo)

            def do_GET(self) -> None:
                self._despachar("GET")

            def do_POST(self) -> None:
                self._despachar("POST")

            def do_PUT(self) -> None:
                self._despachar("PUT")

            def do_DELETE(self) -> None:
                self._despachar("DELETE")

            def do_PATCH(self) -> None:
                self._despachar("PATCH")

            def do_HEAD(self) -> None:
                self._despachar("HEAD")

            def log_message(self, format: str, *args: Any) -> None:
                del format, args

        self._servidor = _ServidorLoopbackHttp(("127.0.0.1", 0), _Manipulador)
        self._porta = int(self._servidor.server_address[1])
        self._thread = threading.Thread(target=self._servidor.serve_forever, daemon=True)
        self._thread.start()

    @property
    def url_base(self) -> str:
        """Retorna a URL base (`http://127.0.0.1:<porta>`) do servidor loopback ativo."""
        return f"http://127.0.0.1:{self._porta}"

    def adicionar_resposta(
        self,
        metodo: str,
        caminho: str,
        *,
        status: int = 200,
        corpo_json: Any = _SEM_CORPO,
        corpo_texto: str | None = None,
        corpo_bytes: bytes | None = None,
        content_type: str | None = None,
        cabecalhos: dict[str, str] | None = None,
        fechar_conexao: bool = False,
        atraso_segundos: float = 0.0,
        por_prefixo: bool = False,
    ) -> None:
        """Enfileira (FIFO) uma resposta determinística ou falha de transporte para a rota."""
        if fechar_conexao:
            resposta = RespostaHttpCore.desconectar()
        elif corpo_json is not _SEM_CORPO:
            resposta = RespostaHttpCore.de_json(
                corpo_json,
                status=status,
                cabecalhos=cabecalhos,
                atraso_segundos=atraso_segundos,
            )
        elif corpo_texto is not None:
            resposta = RespostaHttpCore.de_texto(
                corpo_texto,
                status=status,
                content_type=content_type or "text/plain; charset=utf-8",
                cabecalhos=cabecalhos,
                atraso_segundos=atraso_segundos,
            )
        elif corpo_bytes is not None:
            resposta = RespostaHttpCore.de_bytes(
                corpo_bytes,
                status=status,
                content_type=content_type or "application/octet-stream",
                cabecalhos=cabecalhos,
                atraso_segundos=atraso_segundos,
            )
        else:
            resposta = RespostaHttpCore(
                status=status,
                corpo=None,
                content_type=content_type,
                cabecalhos=dict(cabecalhos or {}),
                atraso_segundos=atraso_segundos,
            )

        chave = (metodo.upper(), caminho, por_prefixo)
        with self._lock:
            self._filas_por_rota.setdefault(chave, deque()).append(resposta)

    def registrar_manipulador(
        self,
        metodo: str,
        caminho: str,
        manipulador: ManipuladorHttpCore,
        *,
        por_prefixo: bool = False,
    ) -> None:
        """Registra um callback dinâmico executado para cada requisição compatível."""
        with self._lock:
            self._manipuladores.append((metodo.upper(), caminho, por_prefixo, manipulador))

    def limpar_requisicoes(self) -> None:
        """Limpa o histórico acumulado de requisições recebidas."""
        with self._lock:
            self.requisicoes.clear()

    def _resolver_resposta(self, requisicao: RequisicaoHttpCore) -> RespostaHttpCore:
        manipulador_encontrado: ManipuladorHttpCore | None = None
        with self._lock:
            for (metodo_regra, caminho_regra, por_prefixo), fila in self._filas_por_rota.items():
                if fila and _combina_rota(metodo_regra, caminho_regra, por_prefixo, requisicao):
                    return fila.popleft()
            for metodo_regra, caminho_regra, por_prefixo, manipulador in self._manipuladores:
                if _combina_rota(metodo_regra, caminho_regra, por_prefixo, requisicao):
                    manipulador_encontrado = manipulador
                    break

        if manipulador_encontrado is not None:
            return manipulador_encontrado(requisicao)

        return RespostaHttpCore.de_json(
            {"erro": f"Rota não registrada: {requisicao.metodo} {requisicao.caminho_completo}"},
            status=404,
        )

    def encerrar(self) -> None:
        """Encerra ordenadamente o servidor HTTP loopback e libera a porta."""
        self._evento_encerramento.set()
        self._servidor.shutdown()
        self._servidor.server_close()
        self._thread.join(timeout=2.0)

    def __enter__(self) -> ServidorHttpCoreFake:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        del exc_type, exc_val, exc_tb
        self.encerrar()

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de servidor HTTP loopback (127.0.0.1:0) para validar
requisições HTTP reais (urllib e requests) nas ferramentas de release sem mocks.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import TracebackType
from typing import Any


@dataclass(frozen=True)
class RequisicaoHttpRecebida:
    """Representa uma requisição HTTP real recebida pelo servidor loopback de testes."""

    metodo: str
    caminho: str
    cabecalhos: dict[str, str]
    corpo_json: Any


class ServidorHttpReleaseFake:
    """
    Servidor HTTP real em loopback (127.0.0.1:0) para testes de purgação de cache
    Cloudflare (POST) e checagem de estado de repositório Flatpak (HEAD).
    """

    def __init__(
        self,
        *,
        status_resposta: int = 200,
        corpo_resposta: bytes = b'{"success": true}',
        fechar_conexao_sem_resposta: bool = False,
    ) -> None:
        self.status_resposta = status_resposta
        self.corpo_resposta = corpo_resposta
        self.fechar_conexao_sem_resposta = fechar_conexao_sem_resposta
        self.requisicoes: list[RequisicaoHttpRecebida] = []
        self._lock = threading.Lock()

        servidor_pai = self

        class _Manipulador(BaseHTTPRequestHandler):
            def _registrar_e_responder(self, metodo: str) -> None:
                tamanho = int(self.headers.get("Content-Length", "0"))
                corpo_bruto = self.rfile.read(tamanho) if tamanho > 0 else b""
                corpo_json = json.loads(corpo_bruto.decode("utf-8")) if corpo_bruto else None
                cabecalhos = {k.lower(): v for k, v in self.headers.items()}
                with servidor_pai._lock:
                    servidor_pai.requisicoes.append(
                        RequisicaoHttpRecebida(
                            metodo=metodo,
                            caminho=self.path,
                            cabecalhos=cabecalhos,
                            corpo_json=corpo_json,
                        )
                    )

                if servidor_pai.fechar_conexao_sem_resposta:
                    self.connection.close()
                    return

                self.send_response(servidor_pai.status_resposta)
                self.send_header("Content-Type", "application/json")
                if metodo != "HEAD":
                    self.send_header("Content-Length", str(len(servidor_pai.corpo_resposta)))
                self.end_headers()
                if metodo != "HEAD" and servidor_pai.status_resposta != 204:
                    self.wfile.write(servidor_pai.corpo_resposta)

            def do_HEAD(self) -> None:
                self._registrar_e_responder("HEAD")

            def do_POST(self) -> None:
                self._registrar_e_responder("POST")

            def log_message(self, format: str, *args: Any) -> None:
                del format, args

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Manipulador)
        self._porta = int(self._servidor.server_address[1])
        self._thread = threading.Thread(target=self._servidor.serve_forever, daemon=True)
        self._thread.start()

    @property
    def url_base(self) -> str:
        """Retorna a URL base (http://127.0.0.1:<porta>) do servidor ativo."""
        return f"http://127.0.0.1:{self._porta}"

    def encerrar(self) -> None:
        """Encerra ordenadamente o servidor HTTP loopback e sua thread auxiliar."""
        self._servidor.shutdown()
        self._servidor.server_close()
        self._thread.join(timeout=2)

    def __enter__(self) -> ServidorHttpReleaseFake:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        del exc_type, exc_val, exc_tb
        self.encerrar()

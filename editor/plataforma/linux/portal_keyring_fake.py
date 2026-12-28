# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de Fakes determinísticos para a fronteira D-Bus e descritores
de pipe utilizados por `editor.plataforma.linux.portal_keyring`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from jeepney.low_level import MessageType


@dataclass
class CabecalhoMensagemDbusFake:
    """Espelho mínimo de `jeepney.low_level.Header` com o campo `message_type`."""

    message_type: Any = MessageType.method_return


@dataclass
class MensagemDbusFake:
    """Espelho determinístico de uma mensagem ou sinal D-Bus do `jeepney`."""

    header: CabecalhoMensagemDbusFake = field(default_factory=CabecalhoMensagemDbusFake)
    body: tuple[Any, ...] = ()


@dataclass
class FiltroDbusFake:
    """Gerenciador de contexto espelhando `DBusConnection.filter(rule)` do `jeepney`."""

    regra: Any
    ativo: bool = False

    def __enter__(self) -> FiltroDbusFake:
        self.ativo = True
        return self

    def __exit__(self, tipo_exc: Any, valor_exc: Any, tb: Any) -> None:
        self.ativo = False


class ConexaoDbusPortalFake:
    """
    Dublê determinístico em memória de `jeepney.io.blocking.DBusConnection` para
    os fluxos `Ping` e `org.freedesktop.portal.Secret.RetrieveSecret`.
    """

    def __init__(
        self,
        *,
        unique_name: str = ":1.100",
        tipo_resposta_ping: Any = MessageType.method_return,
        tipo_resposta_retrieve: Any = MessageType.method_return,
        corpo_resposta_retrieve: tuple[Any, ...] = (),
        corpo_sinal_response: tuple[Any, ...] = (0, {}),
        segredo: bytes | None = b"01234567890123456789012345678901",
        escrever_no_pipe: bool = True,
        erro_send: Exception | None = None,
        erro_recv: Exception | None = None,
    ) -> None:
        self.unique_name: str = unique_name
        self._tipo_resposta_ping: Any = tipo_resposta_ping
        self._tipo_resposta_retrieve: Any = tipo_resposta_retrieve
        self._corpo_resposta_retrieve: tuple[Any, ...] = corpo_resposta_retrieve
        self._corpo_sinal_response: tuple[Any, ...] = corpo_sinal_response
        self._segredo: bytes | None = segredo
        self._escrever_no_pipe: bool = escrever_no_pipe
        self._erro_send: Exception | None = erro_send
        self._erro_recv: Exception | None = erro_recv

        self.aberta: bool = False
        self.mensagens_enviadas: list[tuple[Any, float | None]] = []
        self.regras_filtradas: list[Any] = []
        self.chamadas_recv: list[tuple[Any, float | None]] = []

    def __enter__(self) -> ConexaoDbusPortalFake:
        self.aberta = True
        return self

    def __exit__(self, tipo_exc: Any, valor_exc: Any, tb: Any) -> None:
        self.aberta = False

    def filter(self, regra: Any) -> FiltroDbusFake:
        self.regras_filtradas.append(regra)
        return FiltroDbusFake(regra=regra)

    def send_and_get_reply(self, mensagem: Any, timeout: float | None = None) -> MensagemDbusFake:
        self.mensagens_enviadas.append((mensagem, timeout))
        if self._erro_send is not None:
            raise self._erro_send

        membro = mensagem.header.fields.get(3) if hasattr(mensagem, "header") else None
        if membro == "Ping":
            return MensagemDbusFake(
                header=CabecalhoMensagemDbusFake(message_type=self._tipo_resposta_ping),
                body=(),
            )

        tipo_valor = getattr(self._tipo_resposta_retrieve, "value", self._tipo_resposta_retrieve)
        if tipo_valor == 2 and self._escrever_no_pipe and self._segredo is not None:
            corpo_msg = getattr(mensagem, "body", ())
            if corpo_msg and isinstance(corpo_msg[0], int):
                os.write(corpo_msg[0], self._segredo)

        return MensagemDbusFake(
            header=CabecalhoMensagemDbusFake(message_type=self._tipo_resposta_retrieve),
            body=self._corpo_resposta_retrieve,
        )

    def recv_until_filtered(self, matches: Any, timeout: float | None = None) -> MensagemDbusFake:
        self.chamadas_recv.append((matches, timeout))
        if self._erro_recv is not None:
            raise self._erro_recv
        return MensagemDbusFake(
            header=CabecalhoMensagemDbusFake(message_type=MessageType.signal),
            body=self._corpo_sinal_response,
        )


@dataclass
class ProvedorDbusPortalFake:
    """Dublê determinístico da fábrica de conexões D-Bus de sessão usada por `PortalKeyring`."""

    unique_name: str = ":1.100"
    tipo_resposta_ping: Any = MessageType.method_return
    tipo_resposta_retrieve: Any = MessageType.method_return
    corpo_resposta_retrieve: tuple[Any, ...] = ()
    corpo_sinal_response: tuple[Any, ...] = (0, {})
    segredo: bytes | None = b"01234567890123456789012345678901"
    escrever_no_pipe: bool = True
    erro_conexao: Exception | None = None
    erro_send: Exception | None = None
    erro_recv: Exception | None = None
    conexoes_abertas: int = 0
    ultima_conexao: ConexaoDbusPortalFake | None = None

    def abrir_conexao_sessao(self) -> ConexaoDbusPortalFake:
        self.conexoes_abertas += 1
        if self.erro_conexao is not None:
            raise self.erro_conexao
        conexao = ConexaoDbusPortalFake(
            unique_name=self.unique_name,
            tipo_resposta_ping=self.tipo_resposta_ping,
            tipo_resposta_retrieve=self.tipo_resposta_retrieve,
            corpo_resposta_retrieve=self.corpo_resposta_retrieve,
            corpo_sinal_response=self.corpo_sinal_response,
            segredo=self.segredo,
            escrever_no_pipe=self.escrever_no_pipe,
            erro_send=self.erro_send,
            erro_recv=self.erro_recv,
        )
        self.ultima_conexao = conexao
        return conexao


@dataclass
class ProvedorPipePortalFake:
    """Dublê determinístico em memória das operações de pipe (`os.pipe`, `os.read`, `os.close`)."""

    dados_leitura: bytes = b"01234567890123456789012345678901"
    erro_leitura: Exception | None = None
    erro_fechamento: Exception | None = None
    par_fds: tuple[int, int] = (101, 102)
    pipes_criados: int = 0
    leituras_realizadas: list[tuple[int, int]] = field(default_factory=list)
    fds_fechados: list[int] = field(default_factory=list)

    def criar_pipe(self) -> tuple[int, int]:
        self.pipes_criados += 1
        return self.par_fds

    def ler_fd(self, fd: int, tamanho: int) -> bytes:
        self.leituras_realizadas.append((fd, tamanho))
        if self.erro_leitura is not None:
            raise self.erro_leitura
        return self.dados_leitura[:tamanho]

    def fechar_fd(self, fd: int) -> None:
        self.fds_fechados.append(fd)
        if self.erro_fechamento is not None:
            raise self.erro_fechamento

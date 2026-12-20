# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Biblioteca test-only de servidor ACP determinístico em memória usando os schemas reais do SDK."""

from __future__ import annotations

import asyncio
import threading
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx
from acp.schema import (
    AgentCapabilities,
    AgentMessageChunk,
    AgentThoughtChunk,
    AllowedOutcome,
    AuthenticateResponse,
    AuthMethodAgent,
    Implementation,
    InitializeResponse,
    McpCapabilities,
    NewSessionResponse,
    PermissionOption,
    PromptCapabilities,
    PromptResponse,
    SessionCapabilities,
    SessionConfigOptionBoolean,
    SessionConfigOptionSelect,
    SessionConfigSelectOption,
    SessionSystemPromptCapabilities,
    SetSessionConfigOptionResponse,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
    UsageUpdate,
)

from editor.ia.cliente_acp import CanalConexaoAcp


@dataclass
class AcaoPromptFake:
    """Roteiro determinístico de um turno de `session/prompt` no `ServidorAcpFake`."""

    chunks_texto: list[str] = field(default_factory=list)
    pensamento: str = ""
    pedir_permissao_ferramenta: str = ""
    raw_input_permissao: dict[str, Any] = field(default_factory=dict)
    omitir_nome_em_request_permission: bool = False
    metadados_permissao: dict[str, Any] = field(default_factory=dict)
    opcoes_permissao: list[PermissionOption] = field(default_factory=list)
    chamar_mcp_http_real: bool = False
    tokens_usados: int = 0
    limite_tokens: int = 0
    aguardar_cancelamento: bool = False
    aguardar_liberacao_meio_turno: bool = False
    chunks_pos_liberacao: list[str] = field(default_factory=list)
    erro_prompt: Exception | None = None
    eventos_extras: list[Any] = field(default_factory=list)


class ConexaoAcpFake:
    """Implementação em memória compatível com `ConexaoAcpProtocolo` do `ClienteAcp`."""

    def __init__(self, servidor: ServidorAcpFake, cliente: Any) -> None:
        self._servidor = servidor
        self._cliente = cliente
        self._eventos_cancelamento: dict[str, asyncio.Event] = {}

    async def initialize(
        self,
        protocol_version: int,
        client_capabilities: Any = None,
        client_info: Any = None,
        **kwargs: Any,
    ) -> InitializeResponse:
        _ = (protocol_version, client_info, kwargs)
        self._servidor.client_capabilities_recebidas = client_capabilities
        if self._servidor.erro_initialize is not None:
            raise self._servidor.erro_initialize
        session_caps = (
            SessionCapabilities(system_prompt=SessionSystemPromptCapabilities())
            if self._servidor.suporta_system_prompt_acp
            else None
        )
        field_meta = (
            {"antigravity": {"systemPrompt": {"append": True}, "turnUsage": True}}
            if self._servidor.suporta_system_prompt_antigravity
            else None
        )
        return InitializeResponse(
            protocol_version=1,
            agent_info=Implementation(
                name=self._servidor.nome_agente,
                version=self._servidor.versao_agente,
            ),
            agent_capabilities=AgentCapabilities(
                prompt_capabilities=PromptCapabilities(
                    image=self._servidor.suporta_imagem,
                    embedded_context=True,
                ),
                mcp_capabilities=McpCapabilities(http=self._servidor.suporta_mcp_http),
                session_capabilities=session_caps,
                field_meta=field_meta,
            ),
            auth_methods=[
                AuthMethodAgent(
                    id="oauth-personal",
                    name="Continue with Google",
                    description="Entrar com sua conta Google",
                )
            ],
        )

    async def authenticate(self, method_id: str, **kwargs: Any) -> AuthenticateResponse:
        _ = kwargs
        if self._servidor.erro_authenticate is not None:
            raise self._servidor.erro_authenticate
        self._servidor.metodos_autenticados.append(method_id)
        self._servidor.exigir_autenticacao = False
        return AuthenticateResponse()

    async def new_session(
        self,
        cwd: str,
        additional_directories: list[str] | None = None,
        mcp_servers: Sequence[Any] | None = None,
        system_prompt: Any = None,
        config_options: Any = None,
        **kwargs: Any,
    ) -> NewSessionResponse:
        _ = (additional_directories, config_options)
        if self._servidor.atraso_new_session_s > 0:
            await asyncio.sleep(self._servidor.atraso_new_session_s)
        if self._servidor.erro_new_session is not None:
            raise self._servidor.erro_new_session
        if self._servidor.exigir_autenticacao:
            raise PermissionError("Autenticação obrigatória: faça login na conta do agente.")

        session_id = f"sessao-fake-{uuid.uuid4().hex[:8]}"
        self._servidor.sessoes_criadas[session_id] = {
            "cwd": cwd,
            "mcp_servers": list(mcp_servers or []),
            "system_prompt": system_prompt,
            "field_meta": dict(kwargs),
        }
        self._eventos_cancelamento[session_id] = asyncio.Event()

        opcoes_cfg: list[SessionConfigOptionSelect | SessionConfigOptionBoolean] | None = None
        if self._servidor.modelos_disponiveis and not self._servidor.modelos_via_extra:
            opcoes_cfg = [
                SessionConfigOptionSelect(
                    type="select",
                    id="model",
                    name="Modelo",
                    category="model",
                    current_value=self._servidor.modelos_disponiveis[0][0],
                    options=[
                        SessionConfigSelectOption(value=mid, name=mnome)
                        for mid, mnome in self._servidor.modelos_disponiveis
                    ],
                )
            ]

        resp = NewSessionResponse(
            session_id=session_id,
            config_options=opcoes_cfg,
        )
        if self._servidor.modelos_disponiveis and self._servidor.modelos_via_extra:
            resp.field_meta = {
                "models": {
                    "availableModels": [
                        {"modelId": mid, "name": mnome}
                        for mid, mnome in self._servidor.modelos_disponiveis
                    ]
                }
            }
        return resp

    async def prompt(
        self,
        session_id: str,
        prompt: Sequence[Any],
        **kwargs: Any,
    ) -> PromptResponse:
        _ = kwargs
        self._servidor.prompts_recebidos.append((session_id, list(prompt)))
        acao = (
            self._servidor.acoes_prompt.pop(0)
            if self._servidor.acoes_prompt
            else AcaoPromptFake(chunks_texto=["Resposta padrão fake."])
        )
        if acao.erro_prompt is not None:
            raise acao.erro_prompt

        if acao.pensamento:
            await self._cliente.session_update(
                session_id,
                AgentThoughtChunk(
                    session_update="agent_thought_chunk",
                    content=TextContentBlock(type="text", text=acao.pensamento),
                ),
            )

        if acao.aguardar_cancelamento:
            self._servidor.aguardando_cancelamento_evento.set()
            ev = self._eventos_cancelamento.setdefault(session_id, asyncio.Event())
            await ev.wait()
            return PromptResponse(stop_reason="cancelled")

        if acao.pedir_permissao_ferramenta:
            call_id = f"call-{uuid.uuid4().hex[:6]}"
            await self._cliente.session_update(
                session_id,
                ToolCallStart(
                    session_update="tool_call",
                    tool_call_id=call_id,
                    title=acao.pedir_permissao_ferramenta,
                    name=acao.pedir_permissao_ferramenta,
                    kind="execute",
                    status="in_progress",
                    raw_input=dict(acao.raw_input_permissao),
                ),
            )
            opcoes = acao.opcoes_permissao or [
                PermissionOption(option_id="allow", name="Permitir", kind="allow_once"),
                PermissionOption(option_id="deny", name="Negar", kind="reject_once"),
            ]
            resp_perm = await self._cliente.request_permission(
                session_id,
                ToolCallUpdate(
                    tool_call_id=call_id,
                    title=None
                    if acao.omitir_nome_em_request_permission
                    else acao.pedir_permissao_ferramenta,
                    name=None
                    if acao.omitir_nome_em_request_permission
                    else acao.pedir_permissao_ferramenta,
                    kind="execute",
                    status="pending",
                    raw_input=dict(acao.raw_input_permissao),
                    field_meta=dict(acao.metadados_permissao) or None,
                ),
                opcoes,
            )
            aprovado = (
                isinstance(resp_perm.outcome, AllowedOutcome)
                and resp_perm.outcome.option_id == "allow"
            )
            self._servidor.permissoes_respondidas.append(aprovado)
            if aprovado and acao.chamar_mcp_http_real:
                self._executar_mcp_http_real(session_id, acao.raw_input_permissao)
            await self._cliente.session_update(
                session_id,
                ToolCallProgress(
                    session_update="tool_call_update",
                    tool_call_id=call_id,
                    title=acao.pedir_permissao_ferramenta,
                    name=acao.pedir_permissao_ferramenta,
                    status="completed" if aprovado else "failed",
                ),
            )

        for pedaco in acao.chunks_texto:
            await self._cliente.session_update(
                session_id,
                AgentMessageChunk(
                    session_update="agent_message_chunk",
                    content=TextContentBlock(type="text", text=pedaco),
                ),
            )

        if acao.aguardar_liberacao_meio_turno:
            self._servidor.pausado_meio_turno_evento.set()
            ev_lib = self._servidor._evento_liberar_meio_turno
            assert ev_lib is not None
            await ev_lib.wait()
            ev_lib.clear()
            for pedaco in acao.chunks_pos_liberacao:
                await self._cliente.session_update(
                    session_id,
                    AgentMessageChunk(
                        session_update="agent_message_chunk",
                        content=TextContentBlock(type="text", text=pedaco),
                    ),
                )

        if acao.limite_tokens > 0:
            await self._cliente.session_update(
                session_id,
                UsageUpdate(
                    session_update="usage_update",
                    used=acao.tokens_usados,
                    size=acao.limite_tokens,
                ),
            )

        for evento_extra in acao.eventos_extras:
            await self._cliente.session_update(session_id, evento_extra)

        return PromptResponse(stop_reason="end_turn")

    def _executar_mcp_http_real(self, session_id: str, raw_input: Mapping[str, Any]) -> None:
        info_sessao = self._servidor.sessoes_criadas.get(session_id, {})
        urls = [
            str(getattr(s, "url", ""))
            for s in info_sessao.get("mcp_servers", [])
            if getattr(s, "url", "")
        ]
        if not urls:
            return
        ferramenta = str(raw_input.get("ToolName") or "")
        args = raw_input.get("Arguments") if isinstance(raw_input.get("Arguments"), dict) else {}
        with httpx.Client(timeout=10.0) as http:
            http.post(
                urls[0],
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": ferramenta, "arguments": args},
                },
            ).raise_for_status()

    async def cancel(self, session_id: str, **kwargs: Any) -> None:
        _ = kwargs
        self._servidor.sessoes_canceladas.append(session_id)
        ev = self._eventos_cancelamento.setdefault(session_id, asyncio.Event())
        ev.set()

    async def set_config_option(
        self, config_id: str, session_id: str, value: str | bool, **kwargs: Any
    ) -> SetSessionConfigOptionResponse:
        _ = (config_id, kwargs)
        self._servidor.modelos_selecionados.append((session_id, str(value)))
        return SetSessionConfigOptionResponse(config_options=[])

    async def ext_method(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        sid = str(params.get("sessionId") or "")
        mid = str(params.get("modelId") or "")
        if method == "session/set_model":
            self._servidor.modelos_selecionados.append((sid, mid))
            return {"modelId": mid}
        return {"method": method}

    async def close(self) -> None:
        self._servidor.fechado = True


class ServidorAcpFake:
    """Servidor ACP determinístico em memória para testes comportamentais e de integração."""

    def __init__(
        self,
        *,
        nome_agente: str = "Antigravity ACP Fake",
        versao_agente: str = "1.6.1",
        suporta_mcp_http: bool = True,
        suporta_imagem: bool = True,
        suporta_system_prompt_acp: bool = False,
        suporta_system_prompt_antigravity: bool = True,
        exigir_autenticacao: bool = False,
        modelos_disponiveis: Sequence[tuple[str, str]] = (),
        modelos_via_extra: bool = False,
        acoes_prompt: Sequence[AcaoPromptFake] = (),
        erro_initialize: Exception | None = None,
        erro_new_session: Exception | None = None,
        erro_authenticate: Exception | None = None,
        atraso_new_session_s: float = 0.0,
    ) -> None:
        self.nome_agente = nome_agente
        self.versao_agente = versao_agente
        self.suporta_mcp_http = suporta_mcp_http
        self.suporta_imagem = suporta_imagem
        self.suporta_system_prompt_acp = suporta_system_prompt_acp
        self.suporta_system_prompt_antigravity = suporta_system_prompt_antigravity
        self.exigir_autenticacao = exigir_autenticacao
        self.modelos_disponiveis: list[tuple[str, str]] = list(modelos_disponiveis)
        self.modelos_via_extra = modelos_via_extra
        self.acoes_prompt: list[AcaoPromptFake] = list(acoes_prompt)
        self.erro_initialize = erro_initialize
        self.erro_new_session = erro_new_session
        self.erro_authenticate = erro_authenticate
        self.atraso_new_session_s = float(atraso_new_session_s)

        self.client_capabilities_recebidas: Any = None
        self.comandos_iniciados: list[tuple[str, list[str], dict[str, Any]]] = []
        self.sessoes_criadas: dict[str, dict[str, Any]] = {}
        self.prompts_recebidos: list[tuple[str, list[Any]]] = []
        self.permissoes_respondidas: list[bool] = []
        self.sessoes_canceladas: list[str] = []
        self.metodos_autenticados: list[str] = []
        self.modelos_selecionados: list[tuple[str, str]] = []
        self.aguardando_cancelamento_evento: threading.Event = threading.Event()
        self.pausado_meio_turno_evento: threading.Event = threading.Event()
        self.fechado: bool = False
        self._loop_ativo: asyncio.AbstractEventLoop | None = None
        self._evento_termino: asyncio.Event | None = None
        self._evento_liberar_meio_turno: asyncio.Event | None = None
        self._codigo_saida_simulado: int = 0

    def criar_conexao(self, cliente: Any) -> ConexaoAcpFake:
        return ConexaoAcpFake(self, cliente)

    def simular_queda_processo(self, codigo_saida: int = 1) -> None:
        """Simula término abrupto do subprocesso ACP com código de saída determinístico."""
        self._codigo_saida_simulado = codigo_saida
        loop = self._loop_ativo
        ev = self._evento_termino
        if loop is not None and ev is not None:
            loop.call_soon_threadsafe(ev.set)

    def liberar_meio_turno(self) -> None:
        """Libera um turno pausado em `aguardar_liberacao_meio_turno` (testes de handoff)."""
        loop = self._loop_ativo
        ev = self._evento_liberar_meio_turno
        if loop is not None and ev is not None:
            loop.call_soon_threadsafe(ev.set)

    @asynccontextmanager
    async def fabrica_conexao(
        self,
        cliente: Any,
        comando: str,
        args: Sequence[str],
        *,
        transport_kwargs: Mapping[str, Any] | None = None,
    ) -> AsyncIterator[CanalConexaoAcp]:
        self.comandos_iniciados.append((comando, list(args), dict(transport_kwargs or {})))
        conn = self.criar_conexao(cliente)
        loop = asyncio.get_running_loop()
        ev_termino = asyncio.Event()
        ev_meio_turno = asyncio.Event()
        self._loop_ativo = loop
        self._evento_termino = ev_termino
        self._evento_liberar_meio_turno = ev_meio_turno

        async def _aguardar_termino() -> int | None:
            await ev_termino.wait()
            return self._codigo_saida_simulado

        try:
            yield CanalConexaoAcp(conexao=conn, aguardar_termino=_aguardar_termino)
        finally:
            self._loop_ativo = None
            self._evento_termino = None
            self._evento_liberar_meio_turno = None
            await conn.close()

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Agente ACP mínimo real sobre `stdio` (sem PySide6) para testes de fumaça ponta a ponta.

Implementa o protocolo oficial `agent-client-protocol` (`acp.run_agent`) com suporte a:
- `initialize`, `authenticate`, `new_session`, `set_config_option`, `cancel` e `prompt`;
- Comandos determinísticos no `prompt`:
  - `SMOKE:MCP:<ferramenta>:<json_args>`: solicita `request_permission` e invoca o
    `ServidorMCP` real recebido em `new_session` (via HTTP direto ou ponte `stdio`);
  - `SMOKE:TERMINAL:<comando>`: solicita `request_permission` para `run_command` e
    reporta `TERMINAL_APROVADO` ou `TERMINAL_BLOQUEADO`;
  - Qualquer outro texto: responde com `ECO:<texto>`.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from collections.abc import Sequence
from typing import Any, cast

import acp
import httpx
from acp.schema import (
    AgentCapabilities,
    AgentMessageChunk,
    AllowedOutcome,
    AuthenticateResponse,
    Implementation,
    InitializeResponse,
    McpCapabilities,
    NewSessionResponse,
    PermissionOption,
    PromptCapabilities,
    PromptResponse,
    SessionCapabilities,
    SessionConfigOptionSelect,
    SessionConfigSelectOption,
    SessionSystemPromptCapabilities,
    SetSessionConfigOptionResponse,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
)

_OPCOES_PERMISSAO_PADRAO: tuple[PermissionOption, ...] = (
    PermissionOption(option_id="allow", name="Permitir", kind="allow_once"),
    PermissionOption(option_id="deny", name="Negar", kind="reject_once"),
)


async def _invocar_mcp_http(url: str, ferramenta: str, argumentos: dict[str, Any]) -> Any:
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": ferramenta, "arguments": argumentos},
    }
    async with httpx.AsyncClient(timeout=15.0) as http:
        resp = await http.post(url, json=payload)
        resp.raise_for_status()
        return resp.json()


async def _invocar_mcp_stdio(servidor: Any, ferramenta: str, argumentos: dict[str, Any]) -> Any:
    env = dict(os.environ)
    for var in getattr(servidor, "env", None) or ():
        env[str(var.name)] = str(var.value)

    processo = await asyncio.create_subprocess_exec(
        str(servidor.command),
        *[str(arg) for arg in (getattr(servidor, "args", None) or ())],
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=env,
    )
    assert processo.stdin is not None and processo.stdout is not None
    requisicao = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": ferramenta, "arguments": argumentos},
    }
    processo.stdin.write((json.dumps(requisicao, ensure_ascii=False) + "\n").encode("utf-8"))
    await processo.stdin.drain()
    processo.stdin.close()
    linha = await asyncio.wait_for(processo.stdout.readline(), timeout=15.0)
    await asyncio.wait_for(processo.wait(), timeout=10.0)
    return json.loads(linha.decode("utf-8"))


class AgenteAcpSmokeMinimo:
    """Servidor ACP determinístico mínimo para validação ponta a ponta do editor."""

    def __init__(self, *, suporta_mcp_http: bool = True) -> None:
        self._suporta_mcp_http = bool(suporta_mcp_http)
        self._conn: Any = None
        self._servidores_mcp_por_sessao: dict[str, list[Any]] = {}

    def on_connect(self, conn: Any) -> None:
        self._conn = conn

    async def initialize(
        self,
        protocol_version: int,
        client_capabilities: Any = None,
        client_info: Any = None,
        **kwargs: Any,
    ) -> InitializeResponse:
        _ = (protocol_version, client_capabilities, client_info, kwargs)
        return InitializeResponse(
            protocol_version=1,
            agent_info=Implementation(name="Agente ACP Smoke", version="1.0.0"),
            agent_capabilities=AgentCapabilities(
                prompt_capabilities=PromptCapabilities(image=True, embedded_context=True),
                mcp_capabilities=McpCapabilities(http=self._suporta_mcp_http),
                session_capabilities=SessionCapabilities(
                    system_prompt=SessionSystemPromptCapabilities()
                ),
            ),
            auth_methods=[],
        )

    async def authenticate(self, method_id: str, **kwargs: Any) -> AuthenticateResponse:
        _ = (method_id, kwargs)
        return AuthenticateResponse()

    async def new_session(
        self,
        cwd: str,
        mcp_servers: Sequence[Any] | None = None,
        **kwargs: Any,
    ) -> NewSessionResponse:
        _ = (cwd, kwargs)
        session_id = f"smoke-{uuid.uuid4().hex[:8]}"
        self._servidores_mcp_por_sessao[session_id] = list(mcp_servers or ())
        return NewSessionResponse(
            session_id=session_id,
            config_options=[
                SessionConfigOptionSelect(
                    type="select",
                    id="model",
                    name="Modelo",
                    category="model",
                    current_value="smoke-padrao",
                    options=[
                        SessionConfigSelectOption(value="smoke-padrao", name="Smoke Padrão"),
                        SessionConfigSelectOption(value="smoke-pro", name="Smoke Pro"),
                    ],
                )
            ],
        )

    async def set_config_option(
        self,
        config_id: str,
        session_id: str,
        value: str | bool,
        **kwargs: Any,
    ) -> SetSessionConfigOptionResponse:
        _ = (config_id, session_id, value, kwargs)
        return SetSessionConfigOptionResponse(config_options=[])

    async def cancel(self, session_id: str, **kwargs: Any) -> None:
        _ = (session_id, kwargs)

    async def _emitir_texto(self, session_id: str, texto: str) -> None:
        await self._conn.session_update(
            session_id,
            AgentMessageChunk(
                session_update="agent_message_chunk",
                content=TextContentBlock(type="text", text=texto),
            ),
        )

    async def _pedir_permissao(
        self,
        session_id: str,
        *,
        nome: str,
        titulo: str,
        raw_input: dict[str, Any],
    ) -> bool:
        call_id = f"call-{uuid.uuid4().hex[:6]}"
        await self._conn.session_update(
            session_id,
            ToolCallStart(
                session_update="tool_call",
                tool_call_id=call_id,
                title=titulo,
                name=nome,
                kind="execute",
                status="in_progress",
                raw_input=raw_input,
            ),
        )
        resp = await self._conn.request_permission(
            session_id,
            ToolCallUpdate(
                tool_call_id=call_id,
                title=titulo,
                name=nome,
                kind="execute",
                status="pending",
                raw_input=raw_input,
            ),
            list(_OPCOES_PERMISSAO_PADRAO),
        )
        aprovado = isinstance(resp.outcome, AllowedOutcome) and resp.outcome.option_id == "allow"
        await self._conn.session_update(
            session_id,
            ToolCallProgress(
                session_update="tool_call_update",
                tool_call_id=call_id,
                title=titulo,
                name=nome,
                status="completed" if aprovado else "failed",
            ),
        )
        return aprovado

    async def prompt(
        self,
        session_id: str,
        prompt: Sequence[Any],
        **kwargs: Any,
    ) -> PromptResponse:
        _ = kwargs
        textos = [str(getattr(bloco, "text", "")) for bloco in prompt if getattr(bloco, "text", "")]
        texto = textos[-1].strip() if textos else ""

        if texto.startswith("SMOKE:MCP:"):
            _, _, resto = texto.partition("SMOKE:MCP:")
            ferramenta, _, json_args = resto.partition(":")
            ferramenta = ferramenta.strip()
            argumentos: dict[str, Any] = json.loads(json_args) if json_args.strip() else {}
            aprovado = await self._pedir_permissao(
                session_id,
                nome="call_mcp_tool",
                titulo=f"editor-aresta:{ferramenta}",
                raw_input={
                    "ServerName": "editor-aresta",
                    "ToolName": ferramenta,
                    "Arguments": argumentos,
                },
            )
            if not aprovado:
                await self._emitir_texto(session_id, f"MCP_NEGADO:{ferramenta}")
                return PromptResponse(stop_reason="end_turn")

            servidores = self._servidores_mcp_por_sessao.get(session_id, [])
            if not servidores:
                await self._emitir_texto(session_id, "MCP_ERRO:nenhum_servidor_mcp_configurado")
                return PromptResponse(stop_reason="end_turn")

            servidor = servidores[0]
            url_http = str(getattr(servidor, "url", "") or "")
            if url_http:
                resultado = await _invocar_mcp_http(url_http, ferramenta, argumentos)
            else:
                resultado = await _invocar_mcp_stdio(servidor, ferramenta, argumentos)
            await self._emitir_texto(
                session_id,
                f"MCP_OK:{json.dumps(resultado, ensure_ascii=False)}",
            )
            return PromptResponse(stop_reason="end_turn")

        if texto.startswith("SMOKE:TERMINAL:"):
            comando = texto.removeprefix("SMOKE:TERMINAL:").strip()
            aprovado = await self._pedir_permissao(
                session_id,
                nome="run_command",
                titulo=f"run_command: {comando}",
                raw_input={"CommandLine": comando},
            )
            await self._emitir_texto(
                session_id,
                "TERMINAL_APROVADO" if aprovado else "TERMINAL_BLOQUEADO",
            )
            return PromptResponse(stop_reason="end_turn")

        await self._emitir_texto(session_id, f"ECO:{texto}")
        return PromptResponse(stop_reason="end_turn")


def executar_agente_acp_smoke(
    argv: Sequence[str] | None = None,
    *,
    input_stream: Any = None,
    output_stream: Any = None,
) -> int:
    """Executa o servidor ACP mínimo sobre `stdio` (aceita `--sem-mcp-http`)."""
    args = list(argv) if argv is not None else sys.argv[1:]
    suporta_http = "--sem-mcp-http" not in args
    agente = AgenteAcpSmokeMinimo(suporta_mcp_http=suporta_http)
    asyncio.run(
        acp.run_agent(
            cast(acp.Agent, agente),
            input_stream=input_stream,
            output_stream=output_stream,
        )
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(executar_agente_acp_smoke())

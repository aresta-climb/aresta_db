# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais do agente ACP mínimo real (`agente_acp_smoke.py`)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

from acp.schema import (
    AllowedOutcome,
    DeniedOutcome,
    EnvVariable,
    HttpMcpServer,
    McpServerStdio,
    PermissionOption,
    RequestPermissionResponse,
    TextContentBlock,
    ToolCallUpdate,
)

from editor.ia.agente_acp_smoke import (
    AgenteAcpSmokeMinimo,
    executar_agente_acp_smoke,
)
from editor.mcp.servidor import ServidorMCP


class _ClienteObservadorLocal:
    """Cliente ACP em memória mínimo para inspecionar notificações e aprovar/negar permissões."""

    def __init__(self, *, aprovar_mcp: bool = True, aprovar_terminal: bool = False) -> None:
        self.aprovar_mcp = aprovar_mcp
        self.aprovar_terminal = aprovar_terminal
        self.updates: list[tuple[str, Any]] = []
        self.permissoes_pedidas: list[ToolCallUpdate] = []

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        _ = kwargs
        self.updates.append((session_id, update))

    async def request_permission(
        self,
        session_id: str,
        tool_call: ToolCallUpdate,
        options: list[PermissionOption],
        **kwargs: Any,
    ) -> RequestPermissionResponse:
        _ = (session_id, kwargs)
        self.permissoes_pedidas.append(tool_call)
        eh_terminal = tool_call.name == "run_command"
        aprovar = self.aprovar_terminal if eh_terminal else self.aprovar_mcp
        alvo_kind = "allow_once" if aprovar else "reject_once"
        opt = next((o for o in options if o.kind == alvo_kind), None)
        if opt is None:
            return RequestPermissionResponse(outcome=DeniedOutcome(outcome="cancelled"))
        return RequestPermissionResponse(
            outcome=AllowedOutcome(outcome="selected", option_id=opt.option_id)
        )


def test_agente_acp_smoke_executa_handshake_mcp_http_terminal_e_eco(tmp_path: Path) -> None:
    servidor_mcp = ServidorMCP(porta_preferencial=0, diretorio_sessao=tmp_path / "sess")
    chamadas: list[dict[str, Any]] = []

    def _eco_mcp(args: dict[str, Any]) -> dict[str, Any]:
        chamadas.append(dict(args))
        return {"ok": True, "eco": args.get("valor", "")}

    servidor_mcp.registrar_ferramenta(
        nome="aresta_eco_smoke",
        descricao="Ferramenta de eco para smoke test",
        esquema_entrada={"type": "object", "properties": {"valor": {"type": "string"}}},
        manipulador=_eco_mcp,
        requer_croqui=False,
        executar_na_thread_qt=False,
    )
    sessao_mcp = servidor_mcp.iniciar()
    try:

        async def _rodar() -> None:
            cliente = _ClienteObservadorLocal(aprovar_mcp=True, aprovar_terminal=False)
            agente = AgenteAcpSmokeMinimo(suporta_mcp_http=True)
            agente.on_connect(cliente)

            init_resp = await agente.initialize(protocol_version=1)
            assert init_resp.agent_info is not None
            assert init_resp.agent_info.name == "Agente ACP Smoke"
            assert init_resp.agent_capabilities is not None
            assert init_resp.agent_capabilities.mcp_capabilities is not None
            assert init_resp.agent_capabilities.mcp_capabilities.http is True

            await agente.authenticate(method_id="oauth-personal")
            nova = await agente.new_session(
                cwd=str(tmp_path),
                mcp_servers=[
                    HttpMcpServer(
                        type="http",
                        name="editor-aresta",
                        url=f"http://127.0.0.1:{sessao_mcp.porta}/mcp",
                        headers=[],
                    )
                ],
            )
            sid = nova.session_id
            assert nova.config_options is not None and len(nova.config_options) == 1
            await agente.set_config_option(config_id="model", session_id=sid, value="smoke-pro")
            await agente.cancel(session_id=sid)

            # 1. Chamada MCP HTTP aprovada -> invoca ServidorMCP real
            resp_mcp = await agente.prompt(
                session_id=sid,
                prompt=[
                    TextContentBlock(
                        type="text",
                        text='SMOKE:MCP:aresta_eco_smoke:{"valor": "cipo"}',
                    )
                ],
            )
            assert resp_mcp.stop_reason == "end_turn"
            assert chamadas == [{"valor": "cipo"}]
            textos_1 = [
                getattr(u.content, "text", "") for _, u in cliente.updates if hasattr(u, "content")
            ]
            assert any("MCP_OK:" in t and '"cipo"' in t for t in textos_1)

            # 2. Chamada MCP negada pela política
            cliente.aprovar_mcp = False
            cliente.updates.clear()
            await agente.prompt(
                session_id=sid,
                prompt=[TextContentBlock(type="text", text="SMOKE:MCP:aresta_eco_smoke:{}")],
            )
            textos_2 = [
                getattr(u.content, "text", "") for _, u in cliente.updates if hasattr(u, "content")
            ]
            assert any("MCP_NEGADO:aresta_eco_smoke" in t for t in textos_2)

            # 3. Terminal negado e depois aprovado
            cliente.updates.clear()
            await agente.prompt(
                session_id=sid,
                prompt=[TextContentBlock(type="text", text="SMOKE:TERMINAL:whoami")],
            )
            assert any(
                "TERMINAL_BLOQUEADO" in getattr(u.content, "text", "")
                for _, u in cliente.updates
                if hasattr(u, "content")
            )

            cliente.aprovar_terminal = True
            cliente.updates.clear()
            await agente.prompt(
                session_id=sid,
                prompt=[TextContentBlock(type="text", text="SMOKE:TERMINAL:echo ok")],
            )
            assert any(
                "TERMINAL_APROVADO" in getattr(u.content, "text", "")
                for _, u in cliente.updates
                if hasattr(u, "content")
            )

            # 4. Prompt comum (eco)
            cliente.updates.clear()
            await agente.prompt(
                session_id=sid,
                prompt=[TextContentBlock(type="text", text="Olá escalada")],
            )
            assert any(
                "ECO:Olá escalada" in getattr(u.content, "text", "")
                for _, u in cliente.updates
                if hasattr(u, "content")
            )

        asyncio.run(_rodar())
    finally:
        servidor_mcp.parar()


def test_agente_acp_smoke_suporta_ponte_mcp_stdio_e_cli_subprocesso_real(tmp_path: Path) -> None:
    servidor_mcp = ServidorMCP(porta_preferencial=0, diretorio_sessao=tmp_path / "sess_stdio")
    servidor_mcp.registrar_ferramenta(
        nome="aresta_ping_stdio",
        descricao="Ping via ponte stdio",
        esquema_entrada={"type": "object", "properties": {}},
        manipulador=lambda _args: {"ok": True, "transporte": "stdio"},
        requer_croqui=False,
        executar_na_thread_qt=False,
    )
    sessao_mcp = servidor_mcp.iniciar()
    try:

        async def _rodar_stdio() -> None:
            cliente = _ClienteObservadorLocal(aprovar_mcp=True)
            agente = AgenteAcpSmokeMinimo(suporta_mcp_http=False)
            agente.on_connect(cliente)
            init_resp = await agente.initialize(protocol_version=1)
            assert init_resp.agent_capabilities is not None
            assert init_resp.agent_capabilities.mcp_capabilities is not None
            assert init_resp.agent_capabilities.mcp_capabilities.http is False

            nova = await agente.new_session(
                cwd=str(tmp_path),
                mcp_servers=[
                    McpServerStdio(
                        name="editor-aresta",
                        command=sys.executable,
                        args=["-m", "editor.mcp.bridge"],
                        env=[EnvVariable(name="ARESTA_MCP_PORTA", value=str(sessao_mcp.porta))],
                    )
                ],
            )
            await agente.prompt(
                session_id=nova.session_id,
                prompt=[TextContentBlock(type="text", text="SMOKE:MCP:aresta_ping_stdio:{}")],
            )
            textos = [
                getattr(u.content, "text", "") for _, u in cliente.updates if hasattr(u, "content")
            ]
            assert any("MCP_OK:" in t and '"stdio"' in t for t in textos)

            # Sessão sem servidores MCP configurados retorna erro explícito no chunk
            nova_vazia = await agente.new_session(cwd=str(tmp_path), mcp_servers=[])
            cliente.updates.clear()
            await agente.prompt(
                session_id=nova_vazia.session_id,
                prompt=[TextContentBlock(type="text", text="SMOKE:MCP:aresta_ping_stdio:{}")],
            )
            textos_vazio = [
                getattr(u.content, "text", "") for _, u in cliente.updates if hasattr(u, "content")
            ]
            assert any("MCP_ERRO:" in t for t in textos_vazio)

        asyncio.run(_rodar_stdio())
    finally:
        servidor_mcp.parar()

    # Garante que o módulo não importa PySide6 e que o entrypoint CLI executa sem GUI
    import ast

    arvore = ast.parse(Path("editor/ia/agente_acp_smoke.py").read_text(encoding="utf-8"))
    modulos_importados = {
        *(alias.name for n in ast.walk(arvore) if isinstance(n, ast.Import) for alias in n.names),
        *(n.module or "" for n in ast.walk(arvore) if isinstance(n, ast.ImportFrom)),
    }
    assert not any(m.startswith("PySide6") for m in modulos_importados)

    class _TransporteEof:
        async def send(self, _message: dict[str, Any]) -> None:
            pass

        async def receive(self) -> dict[str, Any] | None:
            return None

        async def close(self) -> None:
            pass

    assert executar_agente_acp_smoke(["--sem-mcp-http"], input_stream=_TransporteEof()) == 0

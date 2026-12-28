# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import asyncio
from pathlib import Path
from typing import Any

import pytest
from acp.schema import (
    AllowedOutcome,
    ClientCapabilities,
    CurrentModeUpdate,
    FileSystemCapabilities,
    HttpMcpServer,
    Implementation,
    McpServerStdio,
    PermissionOption,
    RequestPermissionResponse,
    TextContentBlock,
)

from editor.ia.servidor_acp_fake import AcaoPromptFake, ServidorAcpFake
from editor.mcp.servidor import ServidorMCP


class _ClienteTesteMinimo:
    def __init__(self, aprovar: bool = True) -> None:
        self.aprovar = aprovar
        self.updates: list[object] = []
        self.pedidos_permissao: list[object] = []

    async def request_permission(self, session_id, tool_call, options, **kwargs):
        _ = (session_id, kwargs)
        self.pedidos_permissao.append(tool_call)
        kind = "allow_once" if self.aprovar else "reject_once"
        opt_id = next(o.option_id for o in options if o.kind == kind)
        return RequestPermissionResponse(
            outcome=AllowedOutcome(outcome="selected", option_id=opt_id)
        )

    async def session_update(self, session_id, update, **kwargs):
        _ = (session_id, kwargs)
        self.updates.append(update)


def test_servidor_acp_fake_cobre_initialize_sessao_prompt_permissao_e_cancelamento() -> None:
    async def _executar() -> None:
        cliente = _ClienteTesteMinimo(aprovar=True)
        fake = ServidorAcpFake(
            suporta_mcp_http=True,
            modelos_disponiveis=[("gemini-4-carbon-high", "Gemini Carbon (High)")],
            acoes_prompt=[
                AcaoPromptFake(
                    pensamento="Analisando...",
                    pedir_permissao_ferramenta="call_mcp_tool",
                    raw_input_permissao={
                        "ServerName": "editor-aresta",
                        "ToolName": "aresta_obter_arvore",
                        "Arguments": {},
                    },
                    chunks_texto=["Olá, ", "escalador!"],
                    tokens_usados=120,
                    limite_tokens=1048576,
                )
            ],
        )
        conn = fake.criar_conexao(cliente)
        init = await conn.initialize(
            protocol_version=1,
            client_capabilities=ClientCapabilities(
                fs=FileSystemCapabilities(read_text_file=False, write_text_file=False),
                terminal=False,
            ),
            client_info=Implementation(name="editor-aresta", version="0.1.0"),
        )
        assert init.agent_capabilities is not None
        assert init.agent_capabilities.mcp_capabilities is not None
        assert init.agent_capabilities.mcp_capabilities.http is True

        sessao = await conn.new_session(cwd="/tmp/isolado", mcp_servers=[])
        assert sessao.session_id in fake.sessoes_criadas

        resp = await conn.prompt(
            session_id=sessao.session_id,
            prompt=[TextContentBlock(type="text", text="Oi")],
        )
        assert resp.stop_reason == "end_turn"
        assert len(cliente.pedidos_permissao) == 1
        assert len(cliente.updates) >= 4

        await conn.cancel(session_id=sessao.session_id)
        assert sessao.session_id in fake.sessoes_canceladas

        await conn.authenticate(method_id="oauth-personal")
        assert fake.metodos_autenticados == ["oauth-personal"]

        resp_ext = await conn.ext_method(
            "session/set_model", {"sessionId": sessao.session_id, "modelId": "gemini-4-carbon-high"}
        )
        assert resp_ext["modelId"] == "gemini-4-carbon-high"
        assert fake.modelos_selecionados == [(sessao.session_id, "gemini-4-carbon-high")]
        assert await conn.ext_method("custom/ping", {}) == {"method": "custom/ping"}

        # Prompt sem URL MCP (não dispara HTTP) e prompt com erro
        fake.acoes_prompt.append(
            AcaoPromptFake(
                pedir_permissao_ferramenta="call_mcp_tool",
                raw_input_permissao={"ServerName": "editor-aresta", "ToolName": "aresta_x"},
                chamar_mcp_http_real=True,
                chunks_texto=["ok"],
            )
        )
        await conn.prompt(
            session_id=sessao.session_id, prompt=[TextContentBlock(type="text", text="x")]
        )

        fake.acoes_prompt.append(AcaoPromptFake(erro_prompt=RuntimeError("erro prompt fake")))
        with pytest.raises(RuntimeError, match="erro prompt fake"):
            await conn.prompt(
                session_id=sessao.session_id, prompt=[TextContentBlock(type="text", text="y")]
            )

        # Prompt padrão (fila vazia) retorna resposta padrão sem erros
        resp_padrao = await conn.prompt(
            session_id=sessao.session_id, prompt=[TextContentBlock(type="text", text="z")]
        )
        assert resp_padrao.stop_reason == "end_turn"

        await conn.close()
        assert fake.fechado is True

    asyncio.run(_executar())


def test_servidor_acp_fake_simula_erro_auth_e_erro_initialize() -> None:
    async def _executar() -> None:
        cliente = _ClienteTesteMinimo()
        fake_err = ServidorAcpFake(erro_initialize=RuntimeError("falha handshake"))
        conn_err = fake_err.criar_conexao(cliente)
        with pytest.raises(RuntimeError, match="falha handshake"):
            await conn_err.initialize(protocol_version=1)

        fake_auth = ServidorAcpFake(exigir_autenticacao=True)
        conn_auth = fake_auth.criar_conexao(cliente)
        await conn_auth.initialize(protocol_version=1)
        with pytest.raises(PermissionError, match="Autenticação"):
            await conn_auth.new_session(cwd="/tmp/x", mcp_servers=[])
        await conn_auth.authenticate(method_id="oauth-personal")
        sessao = await conn_auth.new_session(cwd="/tmp/x", mcp_servers=[])
        assert sessao.session_id

        # Opção padrão de permissão criada pelo helper
        assert isinstance(
            PermissionOption(option_id="allow", name="Allow", kind="allow_once"), PermissionOption
        )

        # Valida controle de queda de processo e pausa no meio do turno
        fake_ctrl = ServidorAcpFake(
            suporta_system_prompt_acp=True,
            suporta_system_prompt_antigravity=False,
            atraso_new_session_s=0.005,
            acoes_prompt=[
                AcaoPromptFake(
                    chunks_texto=["Parte 1 "],
                    aguardar_liberacao_meio_turno=True,
                    chunks_pos_liberacao=["Parte 2"],
                )
            ],
        )
        # Antes de abrir a fábrica, chamadas são seguras (no-op)
        fake_ctrl.simular_queda_processo(1)
        fake_ctrl.liberar_meio_turno()

        async with fake_ctrl.fabrica_conexao(cliente, "agy", ["acp"]) as canal:
            init_acp = await canal.conexao.initialize(protocol_version=1)
            assert init_acp.agent_capabilities is not None
            assert init_acp.agent_capabilities.session_capabilities is not None
            assert init_acp.agent_capabilities.session_capabilities.system_prompt is not None
            assert init_acp.agent_capabilities.field_meta is None

            sessao_ctrl = await canal.conexao.new_session(cwd="/tmp/c", mcp_servers=[])
            tarefa_prompt = asyncio.create_task(
                canal.conexao.prompt(
                    session_id=sessao_ctrl.session_id,
                    prompt=[TextContentBlock(type="text", text="meio turno")],
                )
            )
            while not fake_ctrl.pausado_meio_turno_evento.is_set():
                await asyncio.sleep(0.01)
            fake_ctrl.liberar_meio_turno()
            resp_ctrl = await tarefa_prompt
            assert resp_ctrl.stop_reason == "end_turn"

            fake_ctrl.simular_queda_processo(42)
            assert await canal.aguardar_termino() == 42

    asyncio.run(_executar())


def test_servidor_acp_fake_simula_erros_sessao_autenticacao_modelos_meta_e_config_option() -> None:
    async def _executar() -> None:
        cliente = _ClienteTesteMinimo()
        fake = ServidorAcpFake(
            modelos_disponiveis=[("gemini-4-neon-high", "Gemini Neon (High)")],
            modelos_via_extra=True,
            erro_authenticate=RuntimeError("falha autenticacao fake"),
            erro_new_session=RuntimeError("falha sessao fake"),
        )
        conn = fake.criar_conexao(cliente)
        await conn.initialize(protocol_version=1)

        with pytest.raises(RuntimeError, match="falha autenticacao fake"):
            await conn.authenticate(method_id="oauth-personal")

        with pytest.raises(RuntimeError, match="falha sessao fake"):
            await conn.new_session(cwd="/tmp/erro", mcp_servers=[])

        fake.erro_new_session = None
        sessao = await conn.new_session(cwd="/tmp/meta", mcp_servers=[])
        assert sessao.config_options is None
        assert sessao.field_meta == {
            "models": {
                "availableModels": [{"modelId": "gemini-4-neon-high", "name": "Gemini Neon (High)"}]
            }
        }

        resp_cfg = await conn.set_config_option(
            config_id="model",
            session_id=sessao.session_id,
            value="gemini-4-neon-high",
        )
        assert resp_cfg.config_options == []
        assert fake.modelos_selecionados == [(sessao.session_id, "gemini-4-neon-high")]

    asyncio.run(_executar())


def test_servidor_acp_fake_cobre_cancelamento_eventos_extras_e_mcp_http_real(
    tmp_path: Path,
) -> None:
    servidor_mcp = ServidorMCP(porta_preferencial=0, diretorio_sessao=tmp_path / "sess_fake")
    chamadas_mcp: list[dict[str, Any]] = []

    def _eco(args: dict[str, Any]) -> dict[str, Any]:
        chamadas_mcp.append(dict(args))
        return {"ok": True}

    servidor_mcp.registrar_ferramenta(
        nome="aresta_eco_fake",
        descricao="Eco para validar invocação HTTP real do ServidorAcpFake",
        esquema_entrada={"type": "object", "properties": {"valor": {"type": "string"}}},
        manipulador=_eco,
        requer_croqui=False,
        executar_na_thread_qt=False,
    )
    sessao_mcp = servidor_mcp.iniciar()
    try:

        async def _executar() -> None:
            cliente_ok = _ClienteTesteMinimo(aprovar=True)
            evento_modo = CurrentModeUpdate(
                session_update="current_mode_update",
                current_mode_id="default",
            )
            fake = ServidorAcpFake(
                acoes_prompt=[
                    AcaoPromptFake(aguardar_cancelamento=True),
                    AcaoPromptFake(
                        pedir_permissao_ferramenta="call_mcp_tool",
                        raw_input_permissao={
                            "ServerName": "editor-aresta",
                            "ToolName": "aresta_eco_fake",
                            "Arguments": {"valor": "pedra_bau"},
                        },
                        chamar_mcp_http_real=True,
                        chunks_texto=["MCP chamado."],
                        eventos_extras=[evento_modo],
                    ),
                ],
            )
            conn = fake.criar_conexao(cliente_ok)
            await conn.initialize(protocol_version=1)
            sessao = await conn.new_session(
                cwd=str(tmp_path),
                mcp_servers=[
                    McpServerStdio(name="bridge", command="python", args=[], env=[]),
                    HttpMcpServer(
                        type="http",
                        name="editor-aresta",
                        url=f"http://127.0.0.1:{sessao_mcp.porta}/mcp",
                        headers=[],
                    ),
                ],
            )

            # 1. Cancelamento cooperativo de turno aguardando cancel()
            tarefa_cancel = asyncio.create_task(
                conn.prompt(
                    session_id=sessao.session_id,
                    prompt=[TextContentBlock(type="text", text="cancelar")],
                )
            )
            while not fake.aguardando_cancelamento_evento.is_set():
                await asyncio.sleep(0.01)
            await conn.cancel(session_id=sessao.session_id)
            resp_cancel = await tarefa_cancel
            assert resp_cancel.stop_reason == "cancelled"

            # 2. Chamada MCP HTTP real (com servidor stdio misturado) + eventos_extras
            resp_mcp = await conn.prompt(
                session_id=sessao.session_id,
                prompt=[TextContentBlock(type="text", text="chamar mcp")],
            )
            assert resp_mcp.stop_reason == "end_turn"
            assert chamadas_mcp == [{"valor": "pedra_bau"}]
            assert evento_modo in cliente_ok.updates

            # 3. Permissão negada não dispara chamada MCP HTTP real
            cliente_nega = _ClienteTesteMinimo(aprovar=False)
            fake.acoes_prompt.append(
                AcaoPromptFake(
                    pedir_permissao_ferramenta="call_mcp_tool",
                    raw_input_permissao={
                        "ServerName": "editor-aresta",
                        "ToolName": "aresta_eco_fake",
                        "Arguments": {"valor": "nao_chamar"},
                    },
                    chamar_mcp_http_real=True,
                    chunks_texto=["Negado."],
                )
            )
            conn_nega = fake.criar_conexao(cliente_nega)
            sessao_nega = await conn_nega.new_session(
                cwd=str(tmp_path),
                mcp_servers=[
                    HttpMcpServer(
                        type="http",
                        name="editor-aresta",
                        url=f"http://127.0.0.1:{sessao_mcp.porta}/mcp",
                        headers=[],
                    ),
                ],
            )
            await conn_nega.prompt(
                session_id=sessao_nega.session_id,
                prompt=[TextContentBlock(type="text", text="negado")],
            )
            assert chamadas_mcp == [{"valor": "pedra_bau"}]
            assert fake.permissoes_respondidas[-1] is False

        asyncio.run(_executar())
    finally:
        servidor_mcp.parar()

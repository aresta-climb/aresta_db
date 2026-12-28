# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path
from typing import Any

from editor.ia.catalogo_acp import ComandoAgenteResolvido
from editor.ia.cliente_acp import (
    ClienteAcp,
    EventoFerramentaAcp,
    PedidoConfirmacaoAcp,
    ThreadEventLoopAcp,
    montar_blocos_prompt,
    montar_mcp_servers_sessao,
)
from editor.ia.politica_permissoes_acp import PastaIsoladaSessaoAcp, PoliticaPermissoesAcp
from editor.ia.servidor_acp_fake import AcaoPromptFake, ServidorAcpFake
from editor.mcp.servidor import ServidorMCP


def _comando_fake() -> ComandoAgenteResolvido:
    return ComandoAgenteResolvido(
        agente_id="antigravity-acp",
        nome_exibicao="Google Antigravity",
        comando="agy",
        args=["acp"],
    )


def test_montar_mcp_servers_negocia_http_ou_stdio_bridge_com_env_de_porta(tmp_path: Path) -> None:
    http_srvs = montar_mcp_servers_sessao(
        porta_mcp=27390,
        suporta_mcp_http=True,
        diretorio_dados=tmp_path,
    )
    assert len(http_srvs) == 1
    assert getattr(http_srvs[0], "url", "") == "http://127.0.0.1:27390/mcp"

    stdio_srvs = montar_mcp_servers_sessao(
        porta_mcp=27391,
        suporta_mcp_http=False,
        diretorio_dados=tmp_path,
        congelado=True,
        executavel_atual="C:/App/EditorAresta.exe",
    )
    assert len(stdio_srvs) == 1
    srv = stdio_srvs[0]
    assert getattr(srv, "command", "") == "C:/App/EditorAresta.exe"
    assert getattr(srv, "args", []) == ["--mcp-bridge"]
    env_dict = {e.name: e.value for e in getattr(srv, "env", [])}
    assert env_dict["ARESTA_MCP_PORTA"] == "27391"
    assert env_dict["ARESTA_DIRETORIO_DADOS"] == str(tmp_path)

    stdio_dev = montar_mcp_servers_sessao(
        porta_mcp=27392,
        suporta_mcp_http=False,
        congelado=False,
        executavel_atual="/usr/bin/python3",
    )
    assert getattr(stdio_dev[0], "args", []) == ["-m", "editor.main", "--mcp-bridge"]

    stdio_padrao = montar_mcp_servers_sessao(
        porta_mcp=27393,
        suporta_mcp_http=False,
    )
    env_padrao = {e.name: e.value for e in getattr(stdio_padrao[0], "env", [])}
    assert env_padrao == {"ARESTA_MCP_PORTA": "27393"}


def test_montar_blocos_prompt_trata_texto_imagem_e_pdf(tmp_path: Path) -> None:
    img = tmp_path / "parede.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    pdf = tmp_path / "croqui.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    desconhecido = tmp_path / "dados.aresta_desconhecido"
    desconhecido.write_bytes(b"\x00\x01")

    blocos_multimodal = montar_blocos_prompt(
        "Converta este croqui",
        anexos=[img, pdf],
        suporta_imagem=True,
    )
    tipos = [b.type for b in blocos_multimodal]
    assert "text" in tipos
    assert "image" in tipos
    assert "resource_link" in tipos

    blocos_sem_img = montar_blocos_prompt(
        "Sem suporte a imagem",
        anexos=[img],
        suporta_imagem=False,
    )
    assert all(b.type != "image" for b in blocos_sem_img)

    blocos_so_texto = montar_blocos_prompt("   Apenas texto   ")
    assert len(blocos_so_texto) == 1
    assert blocos_so_texto[0].type == "text"
    assert getattr(blocos_so_texto[0], "text", "") == "Apenas texto"

    blocos_so_anexo = montar_blocos_prompt("   ", anexos=[desconhecido], suporta_imagem=True)
    assert blocos_so_anexo[0].type == "text"
    assert "application/octet-stream" in getattr(blocos_so_anexo[0], "text", "")
    assert blocos_so_anexo[1].type == "resource_link"


def test_cliente_acp_integra_ponta_a_ponta_com_servidor_mcp_real_e_politica_permissoes(
    qtbot: Any, tmp_path: Path
) -> None:
    servidor_mcp = ServidorMCP(porta_preferencial=0, diretorio_sessao=tmp_path / "sess")
    chamadas_mcp: list[dict[str, Any]] = []

    def _ping(args: dict[str, Any]) -> dict[str, Any]:
        chamadas_mcp.append(dict(args))
        return {"ok": True, "croqui": "Serra do Cipó"}

    servidor_mcp.registrar_ferramenta(
        nome="aresta_ping_integracao",
        descricao="Ping de integração ACP -> MCP",
        esquema_entrada={"type": "object", "properties": {"id_croqui": {"type": "string"}}},
        manipulador=_ping,
        requer_croqui=False,
    )
    sessao_mcp = servidor_mcp.iniciar()
    try:
        fake = ServidorAcpFake(
            suporta_mcp_http=True,
            modelos_disponiveis=[("gemini-4-carbon-high", "Gemini Carbon (High)")],
            acoes_prompt=[
                AcaoPromptFake(
                    pensamento="Verificando croqui...",
                    pedir_permissao_ferramenta="call_mcp_tool",
                    raw_input_permissao={
                        "ServerName": "editor-aresta",
                        "ToolName": "aresta_ping_integracao",
                        "Arguments": {"id_croqui": "serra_cipo"},
                    },
                    chamar_mcp_http_real=True,
                    chunks_texto=["Croqui ", "Serra do Cipó pronto!"],
                    tokens_usados=420,
                    limite_tokens=1048576,
                ),
                AcaoPromptFake(
                    pedir_permissao_ferramenta="run_command",
                    raw_input_permissao={"CommandLine": "whoami"},
                    chunks_texto=["Bloqueado conforme política."],
                ),
            ],
        )

        cliente = ClienteAcp(fabrica_conexao=fake.fabrica_conexao)
        conectados: list[Any] = []
        sessoes: list[tuple[str, list[Any]]] = []
        textos: list[str] = []
        pensamentos: list[str] = []
        ferramentas: list[EventoFerramentaAcp] = []
        usos: list[tuple[int, int]] = []
        concluidos: list[str] = []

        cliente.conectado.connect(conectados.append)
        cliente.sessao_criada.connect(lambda sid, mods: sessoes.append((sid, mods)))
        cliente.texto_recebido.connect(lambda _sid, txt: textos.append(txt))
        cliente.pensamento_recebido.connect(lambda _sid, txt: pensamentos.append(txt))
        cliente.ferramenta_atualizada.connect(lambda _sid, ev: ferramentas.append(ev))
        cliente.uso_contexto_atualizado.connect(lambda _sid, u, lim: usos.append((u, lim)))
        cliente.turno_concluido.connect(lambda _sid, razao: concluidos.append(razao))

        pasta = PastaIsoladaSessaoAcp(base_temp=tmp_path / "cwd", id_sessao="t1")
        try:
            cliente.iniciar_conexao(_comando_fake())
            qtbot.waitUntil(lambda: len(conectados) == 1, timeout=3000)
            assert conectados[0].suporta_mcp_http is True

            politica = PoliticaPermissoesAcp(id_croqui_sessao="serra_cipo")
            cliente.criar_sessao(
                cwd=pasta.caminho,
                porta_mcp=sessao_mcp.porta,
                politica=politica,
                instrucoes_sistema="Atue apenas no croqui serra_cipo.",
            )
            qtbot.waitUntil(lambda: len(sessoes) == 1, timeout=3000)
            session_id = sessoes[0][0]

            cliente.enviar_prompt(session_id=session_id, texto="Teste MCP real")
            qtbot.waitUntil(lambda: len(concluidos) == 1, timeout=3000)

            assert "".join(textos) == "Croqui Serra do Cipó pronto!"
            assert pensamentos == ["Verificando croqui..."]
            assert usos == [(420, 1048576)]
            assert len(ferramentas) >= 1
            assert chamadas_mcp == [{"id_croqui": "serra_cipo"}]
            assert fake.permissoes_respondidas[0] is True

            # Segundo turno: run_command deve ser negado automaticamente
            cliente.enviar_prompt(session_id=session_id, texto="Rode terminal")
            qtbot.waitUntil(lambda: len(concluidos) == 2, timeout=3000)
            assert fake.permissoes_respondidas[1] is False

            # Seleção de modelo
            cliente.selecionar_modelo(session_id=session_id, model_id="gemini-4-carbon-high")
            qtbot.waitUntil(lambda: len(fake.modelos_selecionados) == 1, timeout=3000)
            assert fake.modelos_selecionados == [(session_id, "gemini-4-carbon-high")]
        finally:
            cliente.encerrar()
            pasta.limpar()
    finally:
        servidor_mcp.parar()


def test_cliente_acp_solicita_confirmacao_usuario_para_criar_pull_request_e_suporta_cancelamento(
    qtbot: Any, tmp_path: Path
) -> None:
    fake = ServidorAcpFake(
        suporta_mcp_http=False,
        acoes_prompt=[
            AcaoPromptFake(
                pedir_permissao_ferramenta="call_mcp_tool",
                raw_input_permissao={
                    "ServerName": "editor-aresta",
                    "ToolName": "aresta_criar_pull_request",
                    "Arguments": {"titulo": "Atualiza croqui"},
                },
                chunks_texto=["PR confirmado!"],
            ),
            AcaoPromptFake(
                aguardar_cancelamento=True,
                chunks_texto=["Cancelado."],
            ),
        ],
    )
    cliente = ClienteAcp(fabrica_conexao=fake.fabrica_conexao)
    sessoes: list[str] = []
    confirmacoes: list[PedidoConfirmacaoAcp] = []
    concluidos: list[str] = []

    cliente.sessao_criada.connect(lambda sid, _m: sessoes.append(sid))
    cliente.confirmacao_requerida.connect(lambda _sid, ped: confirmacoes.append(ped))
    cliente.turno_concluido.connect(lambda _sid, r: concluidos.append(r))

    pasta = PastaIsoladaSessaoAcp(base_temp=tmp_path / "cwd2", id_sessao="t2")
    try:
        cliente.iniciar_conexao(_comando_fake())
        qtbot.waitUntil(lambda: cliente.esta_conectado, timeout=3000)
        cliente.criar_sessao(
            cwd=pasta.caminho,
            porta_mcp=27378,
            politica=PoliticaPermissoesAcp(id_croqui_sessao=""),
        )
        qtbot.waitUntil(lambda: len(sessoes) == 1, timeout=3000)
        sid = sessoes[0]

        cliente.enviar_prompt(session_id=sid, texto="Envie o PR")
        qtbot.waitUntil(lambda: len(confirmacoes) == 1, timeout=3000)
        assert confirmacoes[0].ferramenta == "aresta_criar_pull_request"

        cliente.responder_confirmacao(confirmacoes[0].id_pedido, aprovado=True)
        qtbot.waitUntil(lambda: len(concluidos) == 1, timeout=3000)
        assert fake.permissoes_respondidas == [True]

        # Segundo turno aguarda cancelamento cooperativo
        cliente.enviar_prompt(session_id=sid, texto="Converta PDF longo")
        qtbot.waitUntil(lambda: fake.aguardando_cancelamento_evento.is_set(), timeout=3000)
        cliente.cancelar_turno(session_id=sid)
        qtbot.waitUntil(lambda: len(concluidos) == 2, timeout=3000)
        assert concluidos[1] == "cancelled"
    finally:
        cliente.encerrar()
        pasta.limpar()


def test_cliente_acp_trata_autenticacao_expirada_e_falha_handshake(
    qtbot: Any, tmp_path: Path
) -> None:
    # 1. Autenticação expirada -> sinal autenticacao_necessaria + login via autenticar()
    fake_auth = ServidorAcpFake(exigir_autenticacao=True)
    cliente_auth = ClienteAcp(fabrica_conexao=fake_auth.fabrica_conexao)
    auth_pedidos: list[list[Any]] = []
    sessoes: list[str] = []
    cliente_auth.autenticacao_necessaria.connect(auth_pedidos.append)
    cliente_auth.sessao_criada.connect(lambda sid, _m: sessoes.append(sid))

    pasta = PastaIsoladaSessaoAcp(base_temp=tmp_path / "cwd3", id_sessao="t3")
    try:
        cliente_auth.iniciar_conexao(_comando_fake())
        qtbot.waitUntil(lambda: cliente_auth.esta_conectado, timeout=3000)
        cliente_auth.criar_sessao(
            cwd=pasta.caminho,
            porta_mcp=27378,
            politica=PoliticaPermissoesAcp(),
        )
        qtbot.waitUntil(lambda: len(auth_pedidos) == 1, timeout=3000)
        assert auth_pedidos[0][0].id == "oauth-personal"

        cliente_auth.autenticar("oauth-personal")
        qtbot.waitUntil(lambda: "oauth-personal" in fake_auth.metodos_autenticados, timeout=3000)
        cliente_auth.criar_sessao(
            cwd=pasta.caminho,
            porta_mcp=27378,
            politica=PoliticaPermissoesAcp(),
        )
        qtbot.waitUntil(lambda: len(sessoes) == 1, timeout=3000)
    finally:
        cliente_auth.encerrar()
        pasta.limpar()

    # 2. Falha no handshake -> sinal erro_ocorrido (e reporte sanitizado ao Sentry)
    fake_err = ServidorAcpFake(erro_initialize=RuntimeError("crash no boot"))
    cliente_err = ClienteAcp(fabrica_conexao=fake_err.fabrica_conexao)
    erros: list[tuple[str, str, str]] = []
    cliente_err.erro_ocorrido.connect(lambda cat, msg, sid: erros.append((cat, msg, sid)))
    try:
        cliente_err.iniciar_conexao(_comando_fake())
        qtbot.waitUntil(lambda: len(erros) == 1, timeout=3000)
        assert erros[0][0] == "handshake"
        assert erros[0][2] == ""
    finally:
        cliente_err.encerrar()


def test_cliente_acp_cobre_modelos_via_meta_erros_sessao_prompt_auth_desconectado_e_denied(
    qtbot: Any, tmp_path: Path
) -> None:
    from acp.schema import PermissionOption

    # Chamadas desconectadas não lançam exceção e emitem erro quando apropriado
    cliente_desc = ClienteAcp(fabrica_conexao=ServidorAcpFake().fabrica_conexao)
    erros_desc: list[tuple[str, str, str]] = []
    cliente_desc.erro_ocorrido.connect(lambda c, m, s: erros_desc.append((c, m, s)))
    cliente_desc.criar_sessao(cwd=tmp_path, porta_mcp=1, politica=PoliticaPermissoesAcp())
    cliente_desc.enviar_prompt(session_id="s", texto="oi")
    cliente_desc.autenticar("oauth-personal")
    cliente_desc.cancelar_turno(session_id="s")
    cliente_desc.selecionar_modelo(session_id="s", model_id="m")
    cliente_desc.responder_confirmacao("p", aprovado=True)
    cliente_desc.encerrar()
    assert len(erros_desc) == 2
    assert erros_desc[1][2] == "s"

    # Modelos via field_meta + ext_method + erro_new_session + erro_authenticate + erro_prompt + DeniedOutcome
    fake = ServidorAcpFake(
        modelos_disponiveis=[("gemini-4-neon-high", "Gemini Neon (High)")],
        modelos_via_extra=True,
        erro_authenticate=RuntimeError("falha login"),
        acoes_prompt=[
            AcaoPromptFake(
                pedir_permissao_ferramenta="run_command",
                opcoes_permissao=[
                    PermissionOption(option_id="allow", name="Allow", kind="allow_once")
                ],
                chunks_texto=["Negado sem reject_once."],
            ),
            AcaoPromptFake(erro_prompt=RuntimeError("unauthorized 401")),
            AcaoPromptFake(erro_prompt=RuntimeError("falha interna")),
        ],
    )
    cliente = ClienteAcp(fabrica_conexao=fake.fabrica_conexao)
    sessoes: list[tuple[str, list[Any]]] = []
    erros: list[tuple[str, str, str]] = []
    auths: list[list[Any]] = []
    concluidos: list[str] = []

    cliente.sessao_criada.connect(lambda sid, mods: sessoes.append((sid, mods)))
    cliente.erro_ocorrido.connect(lambda c, m, s: erros.append((c, m, s)))
    cliente.autenticacao_necessaria.connect(auths.append)
    cliente.turno_concluido.connect(lambda _s, r: concluidos.append(r))

    pasta = PastaIsoladaSessaoAcp(base_temp=tmp_path / "cwd4", id_sessao="t4")
    try:
        cliente.iniciar_conexao(_comando_fake())
        qtbot.waitUntil(lambda: cliente.esta_conectado, timeout=3000)
        assert cliente.estado_conexao is not None

        # Reconexão sobre o mesmo ClienteAcp reutiliza o loop
        cliente.iniciar_conexao(_comando_fake())
        qtbot.waitUntil(
            lambda: len(fake.comandos_iniciados) == 2 and cliente.esta_conectado, timeout=3000
        )

        # Erro em new_session
        fake.erro_new_session = RuntimeError("falha protocolo sessao")
        cliente.criar_sessao(cwd=pasta.caminho, porta_mcp=27378, politica=PoliticaPermissoesAcp())
        qtbot.waitUntil(lambda: any(c == "sessao" for c, _, _ in erros), timeout=3000)

        # Erro em authenticate
        cliente.autenticar("oauth-personal")
        qtbot.waitUntil(lambda: any(c == "autenticacao" for c, _, _ in erros), timeout=3000)

        # Sessão bem-sucedida com modelos via field_meta
        fake.erro_new_session = None
        cliente.criar_sessao(cwd=pasta.caminho, porta_mcp=27378, politica=PoliticaPermissoesAcp())
        qtbot.waitUntil(lambda: len(sessoes) == 1, timeout=3000)
        sid, mods = sessoes[0]
        assert mods[0].id == "gemini-4-neon-high" and mods[0].config_id == ""

        cliente.selecionar_modelo(session_id=sid, model_id="gemini-4-neon-high")
        qtbot.waitUntil(lambda: len(fake.modelos_selecionados) == 1, timeout=3000)

        # 1. DeniedOutcome (run_command sem reject_once)
        cliente.enviar_prompt(session_id=sid, texto="Sem reject")
        qtbot.waitUntil(lambda: len(concluidos) == 1, timeout=3000)
        assert fake.permissoes_respondidas[-1] is False

        # 2. Erro 401 durante prompt -> autenticacao_necessaria
        cliente.enviar_prompt(session_id=sid, texto="Token expirou")
        qtbot.waitUntil(lambda: len(auths) == 1, timeout=3000)

        # 3. Erro genérico durante prompt -> erro_ocorrido("prompt", ..., sid)
        cliente.enviar_prompt(session_id=sid, texto="Crash")
        qtbot.waitUntil(lambda: any(c == "prompt" and s == sid for c, _, s in erros), timeout=3000)

        # 4. Prompt padrão com evento extra ignorado + responder_confirmacao para id inexistente
        from acp.schema import CurrentModeUpdate

        fake.acoes_prompt.append(
            AcaoPromptFake(
                chunks_texto=["Resposta simples"],
                eventos_extras=[
                    CurrentModeUpdate(
                        session_update="current_mode_update",
                        current_mode_id="default",
                    )
                ],
            )
        )
        cliente.responder_confirmacao("id-inexistente", aprovado=True)
        cliente.enviar_prompt(session_id=sid, texto="Resposta simples")
        qtbot.waitUntil(lambda: len(concluidos) == 2, timeout=3000)

        # 5. Encerrar com confirmação pendente resolve futuro como False sem travar
        fake.acoes_prompt.append(
            AcaoPromptFake(
                pedir_permissao_ferramenta="call_mcp_tool",
                raw_input_permissao={
                    "ServerName": "editor-aresta",
                    "ToolName": "aresta_criar_pull_request",
                    "Arguments": {},
                },
                chunks_texto=["ok"],
            )
        )
        confirmacoes: list[PedidoConfirmacaoAcp] = []
        cliente.confirmacao_requerida.connect(lambda _s, p: confirmacoes.append(p))
        cliente.enviar_prompt(session_id=sid, texto="PR pendente")
        qtbot.waitUntil(lambda: len(confirmacoes) == 1, timeout=3000)
        cliente.cancelar_turno(session_id=sid)
        qtbot.waitUntil(lambda: len(concluidos) == 3, timeout=3000)
        assert fake.permissoes_respondidas[-1] is False
    finally:
        cliente.encerrar()
        pasta.limpar()


def test_cliente_acp_negocia_tres_vias_system_prompt_cache_tool_call_sem_mcp_e_queda_processo(
    qtbot: Any, tmp_path: Path
) -> None:
    import os

    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake

    # Via A: agente ACP v1 com sessionCapabilities.systemPrompt -> envia SystemPrompt(mode="append")
    fake_acp_v1 = ServidorAcpFake(
        suporta_system_prompt_acp=True,
        suporta_system_prompt_antigravity=False,
        acoes_prompt=[
            AcaoPromptFake(
                pedir_permissao_ferramenta="mcp__editor-aresta__aresta_obter_arvore",
                omitir_nome_em_request_permission=True,
                chunks_texto=["Recuperado via cache de ToolCallStart!"],
            )
        ],
    )
    cli_v1 = ClienteAcp(fabrica_conexao=fake_acp_v1.fabrica_conexao)
    sessoes_v1: list[str] = []
    concluidos_v1: list[str] = []
    cli_v1.sessao_criada.connect(lambda sid, _m: sessoes_v1.append(sid))
    cli_v1.turno_concluido.connect(lambda _sid, r: concluidos_v1.append(r))
    pasta1 = PastaIsoladaSessaoAcp(base_temp=tmp_path / "c1", id_sessao="v1")
    try:
        cli_v1.iniciar_conexao(_comando_fake())
        qtbot.waitUntil(lambda: cli_v1.esta_conectado, timeout=3000)
        cli_v1.criar_sessao(
            cwd=pasta1.caminho,
            porta_mcp=None,
            politica=PoliticaPermissoesAcp(id_croqui_sessao="c1"),
            instrucoes_sistema="Instrução ACP v1.",
        )
        qtbot.waitUntil(lambda: len(sessoes_v1) == 1, timeout=3000)
        dados_v1 = fake_acp_v1.sessoes_criadas[sessoes_v1[0]]
        assert dados_v1["mcp_servers"] == []
        assert dados_v1["system_prompt"] is not None
        assert dados_v1["field_meta"] == {}

        # ToolCallUpdate sem name/title recupera nome do ToolCallStart em cache e aprova
        cli_v1.enviar_prompt(session_id=sessoes_v1[0], texto="Teste cache")
        qtbot.waitUntil(lambda: len(concluidos_v1) == 1, timeout=3000)
        assert fake_acp_v1.permissoes_respondidas == [True]
    finally:
        cli_v1.encerrar()
        pasta1.limpar()

    # Via B: Antigravity (_meta.antigravity.systemPrompt.append) -> envia via _meta, sem systemPrompt top-level
    fake_agy = ServidorAcpFake(
        suporta_system_prompt_acp=False,
        suporta_system_prompt_antigravity=True,
    )
    cli_agy = ClienteAcp(fabrica_conexao=fake_agy.fabrica_conexao)
    sessoes_agy: list[str] = []
    cli_agy.sessao_criada.connect(lambda sid, _m: sessoes_agy.append(sid))
    pasta2 = PastaIsoladaSessaoAcp(base_temp=tmp_path / "c2", id_sessao="v2")
    try:
        cli_agy.iniciar_conexao(_comando_fake())
        qtbot.waitUntil(lambda: cli_agy.esta_conectado, timeout=3000)
        cli_agy.criar_sessao(
            cwd=pasta2.caminho,
            porta_mcp=27378,
            politica=PoliticaPermissoesAcp(id_croqui_sessao="c2"),
            instrucoes_sistema="Instrução Antigravity.",
        )
        qtbot.waitUntil(lambda: len(sessoes_agy) == 1, timeout=3000)
        dados_agy = fake_agy.sessoes_criadas[sessoes_agy[0]]
        assert dados_agy["system_prompt"] is None
        assert dados_agy["field_meta"] == {
            "antigravity": {"systemPrompt": {"append": "Instrução Antigravity."}}
        }
    finally:
        cli_agy.encerrar()
        pasta2.limpar()

    # Via C: agente genérico sem suporte a systemPrompt -> injeta apenas no 1º prompt + monitora crash com codigo_saida
    anterior_desativar = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    transporte = TransporteSentryFake()
    assert inicializar_telemetria(
        dsn="https://public@example.com/1",
        ambiente="development",
        transporte=transporte,
    )
    fake_gen = ServidorAcpFake(
        suporta_system_prompt_acp=False,
        suporta_system_prompt_antigravity=False,
        acoes_prompt=[
            AcaoPromptFake(chunks_texto=["Ok 1"]),
            AcaoPromptFake(chunks_texto=["Ok 2"]),
        ],
    )
    cli_gen = ClienteAcp(fabrica_conexao=fake_gen.fabrica_conexao)
    sessoes_gen: list[str] = []
    concluidos_gen: list[str] = []
    erros_gen: list[tuple[str, str, str]] = []
    desconectados_gen: list[str] = []
    cli_gen.sessao_criada.connect(lambda sid, _m: sessoes_gen.append(sid))
    cli_gen.turno_concluido.connect(lambda _sid, r: concluidos_gen.append(r))
    cli_gen.erro_ocorrido.connect(lambda c, m, s: erros_gen.append((c, m, s)))
    cli_gen.desconectado.connect(desconectados_gen.append)
    pasta3 = PastaIsoladaSessaoAcp(base_temp=tmp_path / "c3", id_sessao="v3")
    try:
        cli_gen.iniciar_conexao(_comando_fake())
        qtbot.waitUntil(lambda: cli_gen.esta_conectado, timeout=3000)
        cli_gen.criar_sessao(
            cwd=pasta3.caminho,
            porta_mcp=27378,
            politica=PoliticaPermissoesAcp(id_croqui_sessao="c3"),
            instrucoes_sistema="Atue apenas no croqui c3.",
        )
        qtbot.waitUntil(lambda: len(sessoes_gen) == 1, timeout=3000)
        dados_gen = fake_gen.sessoes_criadas[sessoes_gen[0]]
        assert dados_gen["system_prompt"] is None
        assert dados_gen["field_meta"] == {}

        cli_gen.enviar_prompt(session_id=sessoes_gen[0], texto="Primeiro pedido")
        qtbot.waitUntil(lambda: len(concluidos_gen) == 1, timeout=3000)
        blocos_p1 = fake_gen.prompts_recebidos[0][1]
        assert len(blocos_p1) == 2
        assert "croqui c3" in blocos_p1[0].text
        assert blocos_p1[1].text == "Primeiro pedido"

        cli_gen.enviar_prompt(session_id=sessoes_gen[0], texto="Segundo pedido")
        qtbot.waitUntil(lambda: len(concluidos_gen) == 2, timeout=3000)
        blocos_p2 = fake_gen.prompts_recebidos[1][1]
        assert len(blocos_p2) == 1
        assert blocos_p2[0].text == "Segundo pedido"

        # Queda abrupta do processo ACP após handshake -> erro "processo", desconectado "crash:137" e Sentry codigo_saida=137
        fake_gen.simular_queda_processo(codigo_saida=137)
        qtbot.waitUntil(lambda: any(c == "processo" for c, _, _ in erros_gen), timeout=3000)
        qtbot.waitUntil(lambda: "crash:137" in desconectados_gen, timeout=3000)
        assert any(
            ev.get("contexts", {}).get("detalhes_erro", {}).get("codigo_saida") == 137
            for ev in transporte.eventos
        )
    finally:
        cli_gen.encerrar()
        pasta3.limpar()
        encerrar_telemetria(timeout=0.5)
        if anterior_desativar is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior_desativar


def test_fabrica_conexao_acp_sdk_real_aceita_creationflags_e_encerra_subprocesso_teimoso(
    qtbot: Any, tmp_path: Path
) -> None:
    """
    Regressão da Issue #159: garante que `fabrica_conexao_acp_sdk` aceita `transport_kwargs`
    com `creationflags` no Windows sem `TypeError`, completa handshake real com subprocesso
    `agente_acp_smoke_fake` e encerra subprocessos que ignoram EOF em stdin.
    """
    import asyncio
    import sys

    from editor.ia.catalogo_acp import preparar_comando_subprocesso
    from editor.ia.cliente_acp import fabrica_conexao_acp_sdk
    from editor.plataforma import obter_identificador_plataforma

    cmd_exe, cmd_args, t_kwargs = preparar_comando_subprocesso(
        sys.executable,
        ["-m", "editor.ia.agente_acp_smoke"],
        sistema=obter_identificador_plataforma(),
    )
    cliente = ClienteAcp()  # Usa fabrica_conexao_acp_sdk real de produção!
    conectados: list[Any] = []
    sessoes: list[str] = []
    textos: list[str] = []
    concluidos: list[str] = []

    cliente.conectado.connect(conectados.append)
    cliente.sessao_criada.connect(lambda sid, _m: sessoes.append(sid))
    cliente.texto_recebido.connect(lambda _sid, txt: textos.append(txt))
    cliente.turno_concluido.connect(lambda _sid, r: concluidos.append(r))

    pasta = PastaIsoladaSessaoAcp(base_temp=tmp_path / "cwd_sdk", id_sessao="sdk")
    try:
        cliente.iniciar_conexao(
            ComandoAgenteResolvido(
                agente_id="smoke-real",
                nome_exibicao="Agente ACP Smoke",
                comando=cmd_exe,
                args=cmd_args,
                transport_kwargs=t_kwargs,
            )
        )
        qtbot.waitUntil(lambda: len(conectados) == 1, timeout=10000)
        assert conectados[0].nome_agente == "Agente ACP Smoke"
        assert conectados[0].suporta_mcp_http is True

        cliente.criar_sessao(
            cwd=pasta.caminho,
            porta_mcp=None,
            politica=PoliticaPermissoesAcp(id_croqui_sessao="c_sdk"),
        )
        qtbot.waitUntil(lambda: len(sessoes) == 1, timeout=10000)
        cliente.enviar_prompt(session_id=sessoes[0], texto="Handshake real ok")
        qtbot.waitUntil(lambda: len(concluidos) == 1, timeout=10000)
        assert "ECO:Handshake real ok" in "".join(textos)
    finally:
        cliente.encerrar()
        pasta.limpar()

    # Valida também o encerramento forçado (kill) quando um subprocesso ignora fechamento de stdin
    class _ClienteMinimoSdk:
        async def request_permission(self, *args: Any, **kwargs: Any) -> Any:
            _ = (args, kwargs)
            raise AssertionError("request_permission não esperado neste teste")

        async def session_update(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

    adaptador_minimo = _ClienteMinimoSdk()

    async def _testar_encerramento_forcado() -> None:
        async with fabrica_conexao_acp_sdk(
            adaptador_minimo,
            sys.executable,
            ["-c", "import time; time.sleep(30)"],
            transport_kwargs=None,
            timeout_encerramento=0.05,
        ) as canal_teimoso:
            assert canal_teimoso.conexao is not None

        # Também garante cobertura de transport_kwargs explícito (cwd + limit) em todos os SOs
        async with fabrica_conexao_acp_sdk(
            adaptador_minimo,
            sys.executable,
            ["-m", "editor.ia.agente_acp_smoke"],
            transport_kwargs={"limit": 2 * 1024 * 1024, "cwd": str(tmp_path)},
        ) as canal:
            assert canal.conexao is not None

    asyncio.run(_testar_encerramento_forcado())


def test_cliente_acp_transporte_real_stdio_mcp_permissao_e_queda_subprocesso(
    qtbot: Any, tmp_path: Path
) -> None:
    """
    Valida `ClienteAcp` com transporte real stdin/stdout JSON-RPC (`fabrica_conexao_acp_sdk`):
    1) Aprovação de ferramenta MCP real, negação de terminal e troca de modelo com `agente_acp_smoke`;
    2) Detecção de queda abrupta de subprocesso real após `initialize` emitindo `crash:42`.
    """
    import sys

    from editor.ia.catalogo_acp import preparar_comando_subprocesso
    from editor.plataforma import obter_identificador_plataforma

    servidor_mcp = ServidorMCP(porta_preferencial=0, diretorio_sessao=tmp_path / "sess_real")
    chamadas_mcp: list[dict[str, Any]] = []

    def _ping_real(args: dict[str, Any]) -> dict[str, Any]:
        chamadas_mcp.append(dict(args))
        return {"ok": True, "origem": "stdio_real"}

    servidor_mcp.registrar_ferramenta(
        nome="aresta_ping_real",
        descricao="Ping real via transporte ACP stdin/stdout",
        esquema_entrada={"type": "object", "properties": {"id_croqui": {"type": "string"}}},
        manipulador=_ping_real,
        requer_croqui=False,
    )
    sessao_mcp = servidor_mcp.iniciar()
    pasta = PastaIsoladaSessaoAcp(base_temp=tmp_path / "cwd_real", id_sessao="real")
    cliente = ClienteAcp()
    try:
        cmd_exe, cmd_args, t_kwargs = preparar_comando_subprocesso(
            sys.executable,
            ["-m", "editor.ia.agente_acp_smoke"],
            sistema=obter_identificador_plataforma(),
        )
        sessoes: list[tuple[str, list[Any]]] = []
        textos: list[str] = []
        ferramentas: list[EventoFerramentaAcp] = []
        concluidos: list[str] = []

        cliente.sessao_criada.connect(lambda sid, mods: sessoes.append((sid, mods)))
        cliente.texto_recebido.connect(lambda _sid, txt: textos.append(txt))
        cliente.ferramenta_atualizada.connect(lambda _sid, ev: ferramentas.append(ev))
        cliente.turno_concluido.connect(lambda _sid, razao: concluidos.append(razao))

        cliente.iniciar_conexao(
            ComandoAgenteResolvido(
                agente_id="smoke-stdio-real",
                nome_exibicao="Agente ACP Smoke",
                comando=cmd_exe,
                args=cmd_args,
                transport_kwargs=t_kwargs,
            )
        )
        qtbot.waitUntil(lambda: cliente.esta_conectado, timeout=10000)

        cliente.criar_sessao(
            cwd=pasta.caminho,
            porta_mcp=sessao_mcp.porta,
            politica=PoliticaPermissoesAcp(id_croqui_sessao="cipo"),
        )
        qtbot.waitUntil(lambda: len(sessoes) == 1, timeout=10000)
        sid, modelos = sessoes[0]
        assert any(m.id == "smoke-pro" for m in modelos)

        cliente.selecionar_modelo(session_id=sid, model_id="smoke-pro")
        cliente.enviar_prompt(
            session_id=sid,
            texto='SMOKE:MCP:aresta_ping_real:{"id_croqui":"cipo"}',
        )
        qtbot.waitUntil(lambda: len(concluidos) == 1, timeout=10000)
        assert chamadas_mcp == [{"id_croqui": "cipo"}]
        assert any("MCP_OK:" in t for t in textos)
        assert any(ev.status == "completed" for ev in ferramentas)

        cliente.enviar_prompt(session_id=sid, texto="SMOKE:TERMINAL:whoami")
        qtbot.waitUntil(lambda: len(concluidos) == 2, timeout=10000)
        assert any("TERMINAL_BLOQUEADO" in t for t in textos)
        assert any(ev.status == "failed" for ev in ferramentas)
    finally:
        cliente.encerrar()
        pasta.limpar()
        servidor_mcp.parar()

    # Subprocesso real em Python que responde `initialize` JSON-RPC e encerra abruptamente com código 42
    script_crash = tmp_path / "agente_crash_real.py"
    script_crash.write_text(
        (
            "import json, sys, time\n"
            "linha = sys.stdin.readline()\n"
            "req = json.loads(linha)\n"
            "resp = {\n"
            "    'jsonrpc': '2.0',\n"
            "    'id': req['id'],\n"
            "    'result': {\n"
            "        'protocolVersion': 1,\n"
            "        'agentInfo': {'name': 'CrashReal', 'version': '0.1'},\n"
            "        'agentCapabilities': {},\n"
            "        'authMethods': [],\n"
            "    },\n"
            "}\n"
            "sys.stdout.write(json.dumps(resp) + '\\n')\n"
            "sys.stdout.flush()\n"
            "time.sleep(0.05)\n"
            "raise SystemExit(42)\n"
        ),
        encoding="utf-8",
    )
    cli_crash = ClienteAcp()
    erros_crash: list[tuple[str, str, str]] = []
    desconectados_crash: list[str] = []
    cli_crash.erro_ocorrido.connect(lambda cat, msg, s: erros_crash.append((cat, msg, s)))
    cli_crash.desconectado.connect(desconectados_crash.append)
    try:
        cli_crash.iniciar_conexao(
            ComandoAgenteResolvido(
                agente_id="crash-real",
                nome_exibicao="CrashReal",
                comando=sys.executable,
                args=[str(script_crash)],
            )
        )
        qtbot.waitUntil(lambda: any(c == "processo" for c, _, _ in erros_crash), timeout=10000)
        qtbot.waitUntil(lambda: "crash:42" in desconectados_crash, timeout=10000)
    finally:
        cli_crash.encerrar()


def test_cliente_acp_recusa_confirmacao_usuario_e_encerra_com_tarefa_em_voo(
    qtbot: Any, tmp_path: Path
) -> None:
    """
    Valida recusa explícita pelo usuário em confirmação irreversível (`aprovado=False`)
    e cancelamento limpo de tarefas em voo durante `encerrar()`.
    """
    fake = ServidorAcpFake(
        acoes_prompt=[
            AcaoPromptFake(
                pedir_permissao_ferramenta="call_mcp_tool",
                raw_input_permissao={
                    "ServerName": "editor-aresta",
                    "ToolName": "aresta_criar_pull_request",
                    "Arguments": {"titulo": "PR recusado"},
                },
                chunks_texto=["PR não enviado."],
            ),
            AcaoPromptFake(
                chunks_texto=["Em andamento..."],
                aguardar_liberacao_meio_turno=True,
                chunks_pos_liberacao=["Nunca deve completar após encerrar."],
            ),
        ],
    )
    cliente = ClienteAcp(fabrica_conexao=fake.fabrica_conexao)
    sessoes: list[str] = []
    confirmacoes: list[PedidoConfirmacaoAcp] = []
    concluidos: list[str] = []
    desconectados: list[str] = []

    cliente.sessao_criada.connect(lambda sid, _m: sessoes.append(sid))
    cliente.confirmacao_requerida.connect(lambda _sid, ped: confirmacoes.append(ped))
    cliente.turno_concluido.connect(lambda _sid, razao: concluidos.append(razao))
    cliente.desconectado.connect(desconectados.append)

    pasta = PastaIsoladaSessaoAcp(base_temp=tmp_path / "cwd_voo", id_sessao="voo")
    try:
        cliente.iniciar_conexao(_comando_fake())
        qtbot.waitUntil(lambda: cliente.esta_conectado, timeout=3000)
        cliente.criar_sessao(
            cwd=pasta.caminho,
            porta_mcp=27378,
            politica=PoliticaPermissoesAcp(id_croqui_sessao=""),
        )
        qtbot.waitUntil(lambda: len(sessoes) == 1, timeout=3000)
        sid = sessoes[0]

        # 1. Recusa explícita pelo usuário (`aprovado=False`)
        cliente.enviar_prompt(session_id=sid, texto="Criar PR")
        qtbot.waitUntil(lambda: len(confirmacoes) == 1, timeout=3000)
        cliente.responder_confirmacao(confirmacoes[0].id_pedido, aprovado=False)
        qtbot.waitUntil(lambda: len(concluidos) == 1, timeout=3000)
        assert fake.permissoes_respondidas == [False]

        # 2. Encerramento cooperativo com tarefa de prompt ainda suspensa em voo
        cliente.enviar_prompt(session_id=sid, texto="Turno longo em voo")
        qtbot.waitUntil(lambda: fake.pausado_meio_turno_evento.is_set(), timeout=3000)
        cliente.encerrar()
        qtbot.waitUntil(lambda: "encerrado" in desconectados, timeout=3000)
        assert not cliente.esta_conectado
    finally:
        cliente.encerrar()
        pasta.limpar()


def test_thread_event_loop_acp_executa_loop_sinaliza_pronto_e_fecha_limpamente() -> None:
    """Valida o contrato público de `ThreadEventLoopAcp`: nome, prontidão, execução e fechamento."""
    import asyncio
    import threading

    loop = asyncio.new_event_loop()
    evento_pronto = threading.Event()
    executado: list[bool] = []

    def _executar_e_parar() -> None:
        executado.append(evento_pronto.is_set())
        loop.stop()

    loop.call_soon(_executar_e_parar)
    thread = ThreadEventLoopAcp(loop, evento_pronto)
    assert thread.objectName() == "aresta-cliente-acp"

    thread.run()

    assert evento_pronto.is_set()
    assert executado == [True]
    assert loop.is_closed()


def test_cliente_acp_usa_qthread_e_libera_sem_ciclos_apos_encerrar(
    qtbot: Any, tmp_path: Path
) -> None:
    """Garante uso exclusivo de QThread (sem threading.Thread) e coleta imediata sem ciclos após encerrar()."""
    import threading
    import weakref

    def _executar() -> weakref.ref[ClienteAcp]:
        fake = ServidorAcpFake()
        cli = ClienteAcp(fabrica_conexao=fake.fabrica_conexao)
        ref = weakref.ref(cli)
        try:
            cli.iniciar_conexao(_comando_fake())
            qtbot.waitUntil(lambda: cli.esta_conectado, timeout=3000)
            assert not any(t.name == "aresta-cliente-acp" for t in threading.enumerate())
        finally:
            cli.encerrar()
        return ref

    ref_cli = _executar()
    assert ref_cli() is None

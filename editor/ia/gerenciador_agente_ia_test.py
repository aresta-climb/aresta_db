# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtGui import QUndoCommand

from editor.core.historico import GerenciadorHistorico, StatusDesfazerTurnoIa, contexto_execucao_mcp
from editor.ia.catalogo_acp import ComandoAgenteResolvido, GestorCatalogoAcp
from editor.ia.gerenciador_agente_ia import (
    GerenciadorAgenteIa,
    coletar_diff_textual_croqui,
    montar_instrucoes_sistema_croqui,
    parsear_sugestao_pr_ia,
)
from editor.ia.preferencias_ia import PreferenciasIa, RepositorioPreferenciasIa
from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake, RegistroAcpFake
from editor.ia.servidor_acp_fake import AcaoPromptFake, ServidorAcpFake


class _CmdSimples(QUndoCommand):
    def __init__(self, estado: dict[str, int], antigo: int, novo: int) -> None:
        super().__init__()
        self._estado = estado
        self._antigo = antigo
        self._novo = novo

    def undo(self) -> None:
        self._estado["v"] = self._antigo

    def redo(self) -> None:
        self._estado["v"] = self._novo


def test_coletar_diff_textual_croqui_exclui_binarios_e_caches_e_trunca(tmp_path: Path) -> None:
    base = tmp_path / "base"
    atual = tmp_path / "atual"
    (base / "imagens").mkdir(parents=True)
    (atual / "imagens").mkdir(parents=True)

    (base / "croqui.yaml").write_text("id: cipo\nnome: Antigo\n", encoding="utf-8")
    (atual / "croqui.yaml").write_text("id: cipo\nnome: Novo Cipó\n", encoding="utf-8")
    (atual / "novo.md").write_text("Linha nova " * 50, encoding="utf-8")
    (base / "removido.md").write_text("Texto antigo removido\n", encoding="utf-8")
    (atual / "imagens" / "foto.webp").write_bytes(b"\x00\xffBINARIO")
    (atual / "base_navegacao.yaml").write_text("cache: " + ("x" * 5000), encoding="utf-8")
    (atual / "curadoria_betas.yaml").write_text("cache_betas: true\n", encoding="utf-8")

    diff = coletar_diff_textual_croqui(
        caminho_db_atual=atual,
        caminho_db_base=base,
        arquivos_modificados=[
            "croqui.yaml",
            "novo.md",
            "removido.md",
            "imagens/foto.webp",
            "base_navegacao.yaml",
            "curadoria_betas.yaml",
        ],
        limite_caracteres=500,
    )
    assert "Novo Cipó" in diff
    assert "imagens/foto.webp" in diff
    assert "BINARIO" not in diff
    assert "base_navegacao.yaml" in diff
    assert "curadoria_betas.yaml" in diff
    assert "xxxxx" not in diff
    assert "[diff truncado]" in diff

    # Sem diretório base (croqui inédito), arquivo ausente e sem truncamento
    diff_novo = coletar_diff_textual_croqui(
        caminho_db_atual=atual,
        caminho_db_base=None,
        arquivos_modificados=["croqui.yaml", "inexistente.md"],
        limite_caracteres=4000,
    )
    assert "Novo Cipó" in diff_novo
    assert "[diff truncado]" not in diff_novo

    # Arquivo inalterado gera resumo mínimo
    assert (
        coletar_diff_textual_croqui(
            caminho_db_atual=base,
            caminho_db_base=base,
            arquivos_modificados=["croqui.yaml"],
        )
        == "Sem diferenças textuais detalhadas."
    )


def test_parsear_sugestao_pr_ia_e_instrucoes_sistema() -> None:
    titulo, desc = parsear_sugestao_pr_ia(
        '```json\n{"titulo": "Croqui: Serra do Cipó — novas vias", "descricao": "Adiciona 3 vias."}\n```'
    )
    assert titulo == "Croqui: Serra do Cipó — novas vias"
    assert desc == "Adiciona 3 vias."

    t_json_invalido, d_json_invalido = parsear_sugestao_pr_ia(
        "```json\n{invalido}\n```", titulo_padrao="Base"
    )
    assert t_json_invalido == "Base"
    assert "{invalido}" in d_json_invalido

    t_plain, d_plain = parsear_sugestao_pr_ia("Título em linha única\nDetalhes da mudança.")
    assert t_plain == "Título em linha única"
    assert d_plain == "Detalhes da mudança."

    t_so_uma, d_so_uma = parsear_sugestao_pr_ia("Apenas título", titulo_padrao="Fallback")
    assert t_so_uma == "Apenas título"
    assert d_so_uma == ""

    with pytest.raises(ValueError, match="vazia"):
        parsear_sugestao_pr_ia("   ")

    instr_com_id = montar_instrucoes_sistema_croqui(
        id_croqui="br_mg_cipo", nome_croqui="Serra do Cipó"
    )
    assert "br_mg_cipo" in instr_com_id
    assert "Serra do Cipó" in instr_com_id

    instr_sem_id = montar_instrucoes_sistema_croqui()
    assert "aresta_listar_skills" in instr_sem_id


def test_gerenciador_agente_ia_fluxo_aquecimento_sessao_anexo_undo_e_handoff(
    qtbot: Any, tmp_path: Path
) -> None:
    dir_dados = tmp_path / "appdata"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe_agy = bin_dir / "agy.exe"
    exe_agy.write_text("stub", encoding="utf-8")

    repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_dados)
    repo_pref.salvar(
        PreferenciasIa(
            painel_agente_visivel=True,
            agente_selecionado_id="antigravity-acp",
            modelo_preferido="gemini-4-carbon-high",
        )
    )

    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados,
        cliente_http=RegistroAcpFake(
            manifesto={
                "version": "1.0.0",
                "agents": [
                    {
                        "id": "antigravity-acp",
                        "name": "Google Antigravity",
                        "version": "1.6.1",
                        "description": "Agente oficial",
                        "distribution": {},
                    }
                ],
            }
        ),
        ambiente=AmbienteSistemaAcpFake(
            sistema="win32",
            arquitetura="amd64",
            diretorios_busca=[bin_dir],
        ),
    )
    fake_acp = ServidorAcpFake(
        modelos_disponiveis=[("gemini-4-carbon-high", "Gemini Carbon (High)")],
        acoes_prompt=[
            AcaoPromptFake(
                pensamento="Lendo PDF...",
                chunks_texto=["Croqui criado a partir do PDF!"],
                tokens_usados=300,
                limite_tokens=100000,
            ),
            AcaoPromptFake(
                pedir_permissao_ferramenta="call_mcp_tool",
                raw_input_permissao={
                    "ServerName": "editor-aresta",
                    "ToolName": "aresta_criar_pull_request",
                    "Arguments": {"titulo": "Atualiza"},
                },
                chunks_texto=["Via adicionada com sucesso!"],
            ),
        ],
    )
    gerenciador = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
        fabrica_conexao=fake_acp.fabrica_conexao,
    )

    conectados: list[tuple[bool, str]] = []
    sessoes_prontas: list[tuple[str, str, list[Any]]] = []
    textos: list[tuple[str, str]] = []
    pensamentos: list[tuple[str, str]] = []
    ferramentas: list[tuple[str, Any]] = []
    confirmacoes: list[tuple[str, Any]] = []
    usos: list[tuple[str, int, int]] = []
    concluidos: list[tuple[str, str, Any]] = []

    gerenciador.estado_conexao_alterado.connect(lambda ok, nome: conectados.append((ok, nome)))
    gerenciador.sessao_pronta.connect(lambda ch, sid, mods: sessoes_prontas.append((ch, sid, mods)))
    gerenciador.texto_recebido.connect(lambda ch, txt: textos.append((ch, txt)))
    gerenciador.pensamento_recebido.connect(lambda ch, txt: pensamentos.append((ch, txt)))
    gerenciador.ferramenta_atualizada.connect(lambda ch, ev: ferramentas.append((ch, ev)))
    gerenciador.confirmacao_requerida.connect(lambda ch, ped: confirmacoes.append((ch, ped)))
    gerenciador.uso_contexto_atualizado.connect(lambda ch, u, lim: usos.append((ch, u, lim)))
    gerenciador.turno_concluido.connect(lambda ch, r, rast: concluidos.append((ch, r, rast)))

    try:
        assert gerenciador.aquecer_se_configurado() is True
        qtbot.waitUntil(lambda: gerenciador.esta_conectado, timeout=3000)
        assert conectados[-1][0] is True

        # 1. Inicia sessão na TelaDeCarregamento (sem id_croqui ainda), anexa PDF e conversa
        gerenciador.iniciar_sessao_janela(
            chave_janela="tela_carregamento",
            porta_mcp=27378,
            id_croqui="",
        )
        qtbot.waitUntil(lambda: len(sessoes_prontas) == 1, timeout=3000)
        sid_tela = sessoes_prontas[0][1]

        pdf_origem = tmp_path / "guia_cipo.pdf"
        pdf_origem.write_bytes(b"%PDF-1.4")
        anexo_copiado = gerenciador.anexar_arquivo("tela_carregamento", pdf_origem)
        assert anexo_copiado.is_file()
        assert anexo_copiado.parent != tmp_path

        gerenciador.enviar_mensagem("tela_carregamento", "Crie o croqui deste PDF")
        qtbot.waitUntil(lambda: len(concluidos) == 1, timeout=3000)
        assert ("tela_carregamento", "Croqui criado a partir do PDF!") in textos
        assert ("tela_carregamento", "Lendo PDF...") in pensamentos
        assert ("tela_carregamento", 300, 100000) in usos

        # 2. Handoff contínuo da TelaDeCarregamento para JanelaPrincipal
        assert gerenciador.preparar_handoff("tela_carregamento") is True
        assert gerenciador.preparar_handoff("inexistente") is False

        historico = GerenciadorHistorico()
        estado = {"v": 0}
        sessao_janela = gerenciador.consumir_handoff(
            chave_destino="janela_1",
            id_croqui="br_mg_cipo",
            nome_croqui="Serra do Cipó",
            porta_mcp=27378,
            historico=historico,
        )
        assert sessao_janela is not None
        assert sessao_janela.session_id == sid_tela
        assert sessao_janela.politica.id_croqui_sessao == "br_mg_cipo"
        assert len(sessao_janela.transcript) == 2
        assert gerenciador.consumir_handoff(chave_destino="outra", id_croqui="x") is None

        # 3. Novo turno na janela com confirmação inline de PR + mutação MCP rastreada no histórico
        gerenciador.enviar_mensagem("janela_1", "Adicione a via Clássica")
        with contexto_execucao_mcp():
            historico.executar(_CmdSimples(estado, 0, 42))
        qtbot.waitUntil(lambda: len(confirmacoes) == 1, timeout=3000)
        gerenciador.responder_confirmacao(confirmacoes[0][1].id_pedido, aprovado=True)
        qtbot.waitUntil(lambda: len(concluidos) == 2, timeout=3000)
        assert len(ferramentas) >= 1
        rastreador = concluidos[1][2]
        assert rastreador is not None
        assert rastreador.tem_alteracoes_mcp is True
        res_undo = rastreador.desfazer_turno()
        assert res_undo.status == StatusDesfazerTurnoIa.DESFEITO
        assert estado["v"] == 0

        # 4. Selecionar modelo e reiniciar conversa (limpa cwd antigo e cria nova sessão)
        cwd_antigo = sessao_janela.pasta_isolada.caminho
        gerenciador.selecionar_modelo("janela_1", "gemini-4-carbon-high")
        qtbot.waitUntil(lambda: len(fake_acp.modelos_selecionados) == 1, timeout=3000)
        assert gerenciador.preferencias.modelo_preferido == "gemini-4-carbon-high"

        gerenciador.reiniciar_conversa("janela_1")
        qtbot.waitUntil(lambda: len(sessoes_prontas) == 2, timeout=3000)
        assert not cwd_antigo.exists()
        assert sessoes_prontas[1][1] != sid_tela

        # 5. Encerrar sessão da janela limpa cwd isolado
        sessao_nova = gerenciador.obter_sessao_janela("janela_1")
        assert sessao_nova is not None
        cwd_novo = sessao_nova.pasta_isolada.caminho
        gerenciador.encerrar_sessao_janela("janela_1")
        assert not cwd_novo.exists()
        assert gerenciador.obter_sessao_janela("janela_1") is None
    finally:
        gerenciador.encerrar()


def test_gerenciador_agente_ia_resumo_pr_background_cancelamento_auth_e_erros(
    qtbot: Any, tmp_path: Path
) -> None:
    dir_dados = tmp_path / "appdata_pr"
    repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_dados)
    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados,
        cliente_http=RegistroAcpFake(),
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
    )
    fake_acp = ServidorAcpFake(
        acoes_prompt=[
            AcaoPromptFake(
                pensamento="Resumindo diff do PR...",
                chunks_texto=[
                    '{"titulo": "Croqui: Pedra Riscada — setor norte", '
                    '"descricao": "Adiciona 2 vias no setor norte e atualiza resumo."}'
                ],
            ),
            AcaoPromptFake(aguardar_cancelamento=True, chunks_texto=["cancelado"]),
            AcaoPromptFake(erro_prompt=RuntimeError("falha modelo pr")),
            AcaoPromptFake(aguardar_cancelamento=True, chunks_texto=["parado"]),
        ]
    )
    gerenciador = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
        fabrica_conexao=fake_acp.fabrica_conexao,
    )

    try:
        # Sem agente configurado -> aquecer retorna False
        assert gerenciador.aquecer_se_configurado() is False
        # Agente configurado mas inexistente no catálogo -> aquecer dispara resolução em background e não conecta
        repo_pref.salvar(PreferenciasIa(agente_selecionado_id="agente-inexistente"))
        assert gerenciador.aquecer_se_configurado() is True
        qtbot.wait(60)
        assert gerenciador.esta_conectado is False

        # Gerador de PR sem agente conectado emite erro imediato
        db_atual = tmp_path / "db_atual"
        db_atual.mkdir()
        (db_atual / "croqui.yaml").write_text(
            "id: riscada\nnome: Pedra Riscada\n", encoding="utf-8"
        )
        erros_offline: list[str] = []
        worker_off = gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=db_atual,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml"],
            titulo_padrao="Pedra Riscada",
        )
        worker_off.erro.connect(erros_offline.append)
        worker_off.iniciar()
        worker_off.cancelar()
        assert len(erros_offline) == 1

        # Conectar agente customizado e autenticar (também valida aquecimento instantâneo de comando customizado)
        gerenciador.conectar_agente(
            ComandoAgenteResolvido(
                agente_id="customizado",
                nome_exibicao="Agente Customizado",
                comando="agy",
                args=["acp"],
            )
        )
        qtbot.waitUntil(lambda: gerenciador.esta_conectado, timeout=3000)
        assert gerenciador.preferencias.agente_comando_customizado == "agy"
        assert gerenciador.aquecer_se_configurado() is True
        qtbot.waitUntil(
            lambda: len(fake_acp.comandos_iniciados) >= 2 and gerenciador.esta_conectado,
            timeout=3000,
        )

        gerenciador.autenticar("oauth-personal")
        qtbot.waitUntil(lambda: "oauth-personal" in fake_acp.metodos_autenticados, timeout=3000)

        # 1. Geração bem-sucedida em background com sessão descartável SEM servidores MCP e COM histórico + arquivos
        resultados: list[tuple[str, str]] = []
        erros: list[str] = []
        worker = gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=db_atual,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml", "imagens/setor_norte.webp"],
            titulo_padrao="Pedra Riscada",
            historico_comandos=["Adicionar via Clássica", "Alterar nome do setor"],
        )
        worker.concluido.connect(lambda t, d: resultados.append((t, d)))
        worker.erro.connect(erros.append)
        worker.iniciar()
        qtbot.waitUntil(lambda: len(resultados) == 1, timeout=3000)
        assert erros == []
        assert resultados[0][0] == "Croqui: Pedra Riscada — setor norte"
        assert "2 vias" in resultados[0][1]
        sid_pr = fake_acp.prompts_recebidos[0][0]
        assert fake_acp.sessoes_criadas[sid_pr]["mcp_servers"] == []
        prompt_pr_enviado = str(fake_acp.prompts_recebidos[0][1][0].text)
        assert "imagens/setor_norte.webp" in prompt_pr_enviado
        assert "Adicionar via Clássica" in prompt_pr_enviado

        # 2. Cancelamento cooperativo durante geração em andamento
        worker_canc = gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=db_atual,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml"],
            titulo_padrao="Pedra Riscada",
        )
        resultados_canc: list[tuple[str, str]] = []
        worker_canc.concluido.connect(lambda t, d: resultados_canc.append((t, d)))
        worker_canc.iniciar()
        qtbot.waitUntil(lambda: fake_acp.aguardando_cancelamento_evento.is_set(), timeout=3000)
        worker_canc.cancelar()
        worker_canc.cancelar()  # idempotente
        assert resultados_canc == []

        # 3. Erro no prompt durante geração de resumo de PR -> sinal erro emitido
        fake_acp.aguardando_cancelamento_evento.clear()
        erros_pr: list[str] = []
        worker_err = gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=db_atual,
            caminho_db_base=None,
            arquivos_modificados=[],
            titulo_padrao="Pedra Riscada",
        )
        worker_err.erro.connect(erros_pr.append)
        worker_err.iniciar()
        qtbot.waitUntil(lambda: len(erros_pr) == 1, timeout=3000)

        # 4. Cancelamento de turno em sessão de janela + handoff não consumido limpo em encerrar()
        sessoes: list[str] = []
        concluidos: list[str] = []
        gerenciador.sessao_pronta.connect(
            lambda ch, sid, _m: sessoes.append(sid) if ch == "j_canc" else None
        )
        gerenciador.turno_concluido.connect(
            lambda ch, r, _rast: concluidos.append(r) if ch == "j_canc" else None
        )
        gerenciador.iniciar_sessao_janela(chave_janela="j_canc", porta_mcp=27378, id_croqui="c1")
        qtbot.waitUntil(lambda: len(sessoes) == 1, timeout=3000)
        gerenciador.enviar_mensagem("j_canc", "Longo")
        qtbot.waitUntil(lambda: fake_acp.aguardando_cancelamento_evento.is_set(), timeout=3000)
        gerenciador.cancelar_turno("j_canc")
        qtbot.waitUntil(lambda: len(concluidos) == 1, timeout=3000)
        assert concluidos[0] == "cancelled"

        # Operações em janela inexistente não quebram (fail-fast onde esperado)
        with pytest.raises(ValueError, match="Sessão de chat não encontrada"):
            gerenciador.anexar_arquivo("desconhecida", db_atual / "croqui.yaml")
        gerenciador.cancelar_turno("desconhecida")
        gerenciador.selecionar_modelo("desconhecida", "m")
        gerenciador.reiniciar_conversa("desconhecida")
        gerenciador.encerrar_sessao_janela("desconhecida")

        # Preparar handoff e encerrar sem consumir garante limpeza da pasta isolada
        sessao_ref = gerenciador.obter_sessao_janela("j_canc")
        assert sessao_ref is not None
        cwd_handoff = sessao_ref.pasta_isolada.caminho
        assert gerenciador.preparar_handoff("j_canc") is True
    finally:
        gerenciador.encerrar()
    assert not cwd_handoff.exists()


def test_gerenciador_agente_ia_cobre_reconexao_erros_sessao_handoff_sobrescrito_e_cancelamento_precoce(
    qtbot: Any, tmp_path: Path
) -> None:
    dir_dados = tmp_path / "appdata_extra"
    repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_dados)
    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados,
        cliente_http=RegistroAcpFake(),
        ambiente=AmbienteSistemaAcpFake(sistema="linux", arquitetura="x86_64"),
    )
    fake_acp = ServidorAcpFake(
        acoes_prompt=[
            AcaoPromptFake(chunks_texto=["   "]),  # resposta vazia -> erro de parsing no resumo PR
            AcaoPromptFake(aguardar_cancelamento=True, chunks_texto=["interrompido"]),
        ]
    )
    gerenciador = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
        fabrica_conexao=fake_acp.fabrica_conexao,
    )
    erros_gerais: list[tuple[str, str, str]] = []
    estados: list[tuple[bool, str]] = []
    sessoes: list[tuple[str, str]] = []
    gerenciador.erro_ocorrido.connect(lambda ch, cat, msg: erros_gerais.append((ch, cat, msg)))
    gerenciador.estado_conexao_alterado.connect(lambda ok, nome: estados.append((ok, nome)))
    gerenciador.sessao_pronta.connect(lambda ch, sid, _m: sessoes.append((ch, sid)))

    try:
        assert gerenciador.nome_agente_ativo == ""
        assert gerenciador.reconectar_ultimo_agente() is False
        agentes, _aviso = gerenciador.carregar_catalogo_agentes()
        assert isinstance(agentes, list)

        with pytest.raises(ValueError, match="Sessão de chat não encontrada"):
            gerenciador.enviar_mensagem("inexistente", "oi")

        cmd = ComandoAgenteResolvido(
            agente_id="antigravity-acp",
            nome_exibicao="Google Antigravity",
            comando="agy",
            args=["acp"],
        )
        gerenciador.conectar_agente(cmd)
        assert gerenciador.nome_agente_ativo in ("Google Antigravity", "Antigravity ACP Fake")
        qtbot.waitUntil(lambda: gerenciador.esta_conectado, timeout=3000)
        assert gerenciador.nome_agente_ativo == "Antigravity ACP Fake"

        # Reconectar último agente preserva comando e dispara desconectado + conectado
        assert gerenciador.reconectar_ultimo_agente() is True
        qtbot.waitUntil(
            lambda: len(fake_acp.comandos_iniciados) == 2 and gerenciador.esta_conectado,
            timeout=3000,
        )

        db_atual = tmp_path / "db_extra"
        db_atual.mkdir()
        (db_atual / "croqui.yaml").write_text("id: x\nnome: X\n", encoding="utf-8")

        # 1. Erro ao criar sessão de chat e erro ao criar sessão descartável de PR
        fake_acp.erro_new_session = RuntimeError("erro sessao chat")
        gerenciador.iniciar_sessao_janela(chave_janela="j_err", porta_mcp=27378, id_croqui="c1")
        qtbot.waitUntil(lambda: any(ch == "j_err" for ch, _, _ in erros_gerais), timeout=3000)

        erros_pr_sess: list[str] = []
        w_err_sess = gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=db_atual,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml"],
            titulo_padrao="X",
        )
        w_err_sess.erro.connect(erros_pr_sess.append)
        w_err_sess.iniciar()
        qtbot.waitUntil(lambda: len(erros_pr_sess) == 1, timeout=3000)

        # 2. Resposta vazia no resumo de PR -> erro de interpretação
        fake_acp.erro_new_session = None
        erros_pr_vazio: list[str] = []
        w_vazio = gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=db_atual,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml"],
            titulo_padrao="X",
        )
        w_vazio.erro.connect(erros_pr_vazio.append)
        w_vazio.iniciar()
        qtbot.waitUntil(lambda: len(erros_pr_vazio) == 1, timeout=3000)
        assert "interpretar" in erros_pr_vazio[0]

        # 3. Cancelamento imediato antes do diff chegar na UI thread
        w_precoce = gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=db_atual,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml"],
            titulo_padrao="X",
        )
        w_precoce.iniciar()
        w_precoce.cancelar()
        qtbot.wait(50)

        # 4. Sobrescrever handoff existente limpa a pasta do primeiro; encerrar janela em andamento cancela turno
        historico = GerenciadorHistorico()
        gerenciador.iniciar_sessao_janela(
            chave_janela="j1", porta_mcp=27378, id_croqui="c1", historico=historico
        )
        gerenciador.iniciar_sessao_janela(
            chave_janela="j2", porta_mcp=27378, id_croqui="c2", historico=historico
        )
        qtbot.waitUntil(lambda: len(sessoes) >= 2, timeout=3000)
        s1 = gerenciador.obter_sessao_janela("j1")
        assert s1 is not None
        cwd_s1 = s1.pasta_isolada.caminho
        assert gerenciador.preparar_handoff("j1") is True
        assert gerenciador.preparar_handoff("j2") is True
        assert not cwd_s1.exists()

        # Consome j2 (sem porta_mcp override), inicia turno e encerra janela no meio do turno
        s2 = gerenciador.consumir_handoff(
            chave_destino="j2_dest", id_croqui="c2", historico=historico
        )
        assert s2 is not None
        gerenciador.enviar_mensagem("j2_dest", "Turno 1")
        qtbot.waitUntil(lambda: fake_acp.aguardando_cancelamento_evento.is_set(), timeout=3000)
        gerenciador.enviar_mensagem("j2_dest", "Turno 2 sobreposto")
        gerenciador.encerrar_sessao_janela("j2_dest")

        # Erro genérico de handshake/autenticação emitido com chave vazia
        fake_acp.erro_authenticate = RuntimeError("falha auth generica")
        gerenciador.autenticar("oauth-personal")
        qtbot.waitUntil(
            lambda: any(cat == "autenticacao" for _, cat, _ in erros_gerais), timeout=3000
        )

        # Cancelamento durante new_session em voo descarta a sessão descartável sem erro
        fake_acp.atraso_new_session_s = 0.08
        w_meio_voo = gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=db_atual,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml"],
            titulo_padrao="X",
        )
        res_meio: list[tuple[str, str]] = []
        w_meio_voo.concluido.connect(lambda t, d: res_meio.append((t, d)))
        w_meio_voo.iniciar()
        qtbot.wait(30)
        w_meio_voo.cancelar()
        qtbot.wait(100)
        assert res_meio == []
        fake_acp.atraso_new_session_s = 0.0

        # Erro 401 durante prompt (sem pedido de sessão pendente) e durante new_session (limpa pedido pendente)
        auths_prompt: list[list[Any]] = []
        gerenciador.autenticacao_necessaria.connect(auths_prompt.append)
        fake_acp.acoes_prompt.append(AcaoPromptFake(erro_prompt=RuntimeError("401 unauthorized")))
        gerenciador.iniciar_sessao_janela(chave_janela="j_ativa", porta_mcp=27378, id_croqui="c_a")
        qtbot.waitUntil(
            lambda: gerenciador.obter_sessao_janela("j_ativa") is not None, timeout=3000
        )
        gerenciador.enviar_mensagem("j_ativa", "Token expirou")
        qtbot.waitUntil(lambda: len(auths_prompt) == 1, timeout=3000)

        fake_acp.exigir_autenticacao = True
        gerenciador.iniciar_sessao_janela(
            chave_janela="j_auth", porta_mcp=27378, id_croqui="c_auth"
        )
        qtbot.waitUntil(lambda: len(auths_prompt) == 2, timeout=3000)
        fake_acp.exigir_autenticacao = False

        # Encerrar janela enquanto iniciar_sessao_janela ainda está em voo cancela pedido pendente
        fake_acp.atraso_new_session_s = 0.08
        gerenciador.iniciar_sessao_janela(chave_janela="j_voo", porta_mcp=27378, id_croqui="c_v")
        gerenciador.encerrar_sessao_janela("j_voo")
        qtbot.wait(100)
        assert gerenciador.obter_sessao_janela("j_voo") is None

        # Sinal tardio quando não há pedido pendente é ignorado com segurança; pedido pendente e worker ativo limpos em encerrar()
        gerenciador.cliente.sessao_criada.emit("sid-tardio", [])
        gerenciador.iniciar_sessao_janela(
            chave_janela="j_pendente", porta_mcp=27378, id_croqui="c_p"
        )
        w_encerrar = gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=db_atual,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml"],
            titulo_padrao="X",
        )
        w_encerrar.iniciar()
    finally:
        gerenciador.encerrar()
        gerenciador.encerrar()
    qtbot.wait(80)


def test_gerenciador_handoff_no_meio_do_turno_erro_por_janela_e_queda_de_processo(
    qtbot: Any, tmp_path: Path
) -> None:
    dir_dados = tmp_path / "appdata_mid"
    repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_dados)
    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados,
        cliente_http=RegistroAcpFake(),
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
    )
    fake_acp = ServidorAcpFake(
        acoes_prompt=[
            AcaoPromptFake(
                chunks_texto=["Parte inicial "],
                aguardar_liberacao_meio_turno=True,
                chunks_pos_liberacao=["e continuação pós-handoff!"],
            ),
            AcaoPromptFake(
                chunks_texto=["Durante transicao "],
                aguardar_liberacao_meio_turno=True,
                chunks_pos_liberacao=["finalizado antes de consumir."],
            ),
            AcaoPromptFake(erro_prompt=RuntimeError("erro isolado janela a")),
            AcaoPromptFake(aguardar_cancelamento=True, chunks_texto=["nao termina"]),
        ]
    )
    gerenciador = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
        fabrica_conexao=fake_acp.fabrica_conexao,
    )
    erros: list[tuple[str, str, str]] = []
    concluidos: list[tuple[str, str, Any]] = []
    textos: list[tuple[str, str]] = []
    gerenciador.erro_ocorrido.connect(lambda ch, cat, msg: erros.append((ch, cat, msg)))
    gerenciador.turno_concluido.connect(lambda ch, r, rast: concluidos.append((ch, r, rast)))
    gerenciador.texto_recebido.connect(lambda ch, txt: textos.append((ch, txt)))

    try:
        gerenciador.conectar_agente(
            ComandoAgenteResolvido(
                agente_id="antigravity-acp",
                nome_exibicao="Google Antigravity",
                comando="agy",
                args=["acp"],
            )
        )
        qtbot.waitUntil(lambda: gerenciador.esta_conectado, timeout=3000)

        # 1. Handoff durante turno em andamento: rastreador é anexado e resto do turno continua na janela
        gerenciador.iniciar_sessao_janela(chave_janela="tela_abertura", porta_mcp=27378)
        qtbot.waitUntil(
            lambda: gerenciador.obter_sessao_janela("tela_abertura") is not None, timeout=3000
        )
        gerenciador.enviar_mensagem("tela_abertura", "Converta PDF e abra o croqui")
        qtbot.waitUntil(lambda: fake_acp.pausado_meio_turno_evento.is_set(), timeout=3000)
        qtbot.waitUntil(lambda: ("tela_abertura", "Parte inicial ") in textos, timeout=3000)

        assert gerenciador.preparar_handoff("tela_abertura") is True
        historico = GerenciadorHistorico()
        estado = {"v": 0}
        sessao_j = gerenciador.consumir_handoff(
            chave_destino="janela_principal",
            id_croqui="br_mg_cipo",
            nome_croqui="Serra do Cipó",
            historico=historico,
        )
        assert sessao_j is not None
        assert sessao_j.em_andamento is True
        assert sessao_j.rastreador_ativo is not None
        assert "".join(sessao_j.buffer_resposta_atual) == "Parte inicial "

        with contexto_execucao_mcp():
            historico.executar(_CmdSimples(estado, 0, 7))
        fake_acp.liberar_meio_turno()
        qtbot.waitUntil(lambda: len(concluidos) == 1, timeout=3000)
        assert concluidos[0][0] == "janela_principal"
        assert concluidos[0][2] is not None and concluidos[0][2].tem_alteracoes_mcp is True
        assert sessao_j.transcript[-1].conteudo == "Parte inicial e continuação pós-handoff!"

        # 2. Chunks e conclusão que chegam durante a janela de transição de handoff não são perdidos
        fake_acp.pausado_meio_turno_evento.clear()
        gerenciador.iniciar_sessao_janela(chave_janela="tela_2", porta_mcp=27378)
        qtbot.waitUntil(lambda: gerenciador.obter_sessao_janela("tela_2") is not None, timeout=3000)
        gerenciador.enviar_mensagem("tela_2", "Outro turno")
        qtbot.waitUntil(lambda: fake_acp.pausado_meio_turno_evento.is_set(), timeout=3000)
        assert gerenciador.preparar_handoff("tela_2") is True
        fake_acp.liberar_meio_turno()
        qtbot.wait(80)
        sessao_j2 = gerenciador.consumir_handoff(
            chave_destino="janela_2", id_croqui="br_mg_2", historico=historico
        )
        assert sessao_j2 is not None
        assert sessao_j2.em_andamento is False
        assert "finalizado antes de consumir." in sessao_j2.transcript[-1].conteudo

        # 3. Erro em prompt afeta apenas a janela dona da sessão e limpa em_andamento/rastreador
        gerenciador.enviar_mensagem("janela_principal", "Prompt que falha")
        qtbot.waitUntil(
            lambda: any(ch == "janela_principal" and cat == "prompt" for ch, cat, _ in erros),
            timeout=3000,
        )
        assert sessao_j.em_andamento is False
        assert sessao_j.rastreador_ativo is None

        # 4. Queda abrupta do processo ACP aborta sessões e consumidor descartável de PR com categoria "processo"
        db_tmp = tmp_path / "db_crash"
        db_tmp.mkdir()
        (db_tmp / "croqui.yaml").write_text("id: crash\n", encoding="utf-8")
        erros_pr_crash: list[str] = []
        w_crash = gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=db_tmp,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml"],
            titulo_padrao="Crash",
        )
        w_crash.erro.connect(erros_pr_crash.append)
        w_crash.iniciar()
        qtbot.waitUntil(lambda: fake_acp.aguardando_cancelamento_evento.is_set(), timeout=3000)

        fake_acp.simular_queda_processo(codigo_saida=9)
        qtbot.waitUntil(lambda: len(erros_pr_crash) == 1, timeout=3000)
        qtbot.waitUntil(lambda: any(cat == "processo" for _, cat, _ in erros), timeout=3000)
        qtbot.waitUntil(lambda: not gerenciador.esta_conectado, timeout=3000)
        assert gerenciador.nome_agente_ativo == "Google Antigravity"

        # Erro em session_id desconhecido cai no fallback global sem quebrar
        gerenciador.cliente.erro_ocorrido.emit("prompt", "erro sessao orfa", "sid-desconhecido")
        qtbot.waitUntil(lambda: any(msg == "erro sessao orfa" for _, _, msg in erros), timeout=3000)
    finally:
        gerenciador.encerrar()


def test_gerenciador_agente_ia_usa_qthread_e_libera_sem_ciclos_apos_encerrar(
    qtbot: Any, tmp_path: Path
) -> None:
    """Garante QThread no aquecimento/PR e coleta imediata de GerenciadorAgenteIa e ClienteAcp sem ciclos."""
    import threading
    import weakref

    from PySide6.QtWidgets import QApplication

    from editor.ia.cliente_acp import ClienteAcp
    from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake

    def _executar() -> tuple[weakref.ref[GerenciadorAgenteIa], weakref.ref[ClienteAcp]]:
        bin_dir = tmp_path / "bin_qthread"
        bin_dir.mkdir()
        (bin_dir / "agy.exe").write_text("stub", encoding="utf-8")
        registro = RegistroAcpFake(
            manifesto={
                "version": "1.0.0",
                "agents": [
                    {
                        "id": "antigravity-acp",
                        "name": "Google Antigravity",
                        "version": "1.0.0",
                        "description": "Local",
                        "distribution": {},
                    }
                ],
            }
        )
        catalogo = GestorCatalogoAcp(
            diretorio_base=tmp_path / "appdata_qt",
            cliente_http=registro,
            ambiente=AmbienteSistemaAcpFake(
                sistema="win32",
                arquitetura="amd64",
                diretorios_busca=[bin_dir],
            ),
        )
        repo_pref = RepositorioPreferenciasIa(diretorio_base=tmp_path / "appdata_qt")
        repo_pref.salvar(PreferenciasIa(agente_selecionado_id="antigravity-acp"))
        fake = ServidorAcpFake(
            acoes_prompt=[AcaoPromptFake(chunks_texto=['{"titulo": "T", "descricao": "D"}'])]
        )

        ger = GerenciadorAgenteIa(
            catalogo=catalogo,
            repositorio_preferencias=repo_pref,
            fabrica_conexao=fake.fabrica_conexao,
        )
        ref_g = weakref.ref(ger)
        ref_c = weakref.ref(ger.cliente)
        try:
            assert ger.aquecer_se_configurado() is True
            assert not any(t.name == "aresta-aquecimento-ia" for t in threading.enumerate())
            qtbot.waitUntil(lambda: ger.esta_conectado, timeout=3000)

            db_tmp = tmp_path / "db_qt"
            db_tmp.mkdir()
            (db_tmp / "croqui.yaml").write_text("id: qt\n", encoding="utf-8")
            res_pr: list[tuple[str, str]] = []
            worker = ger.criar_gerador_resumo_pr(
                caminho_db_atual=db_tmp,
                caminho_db_base=None,
                arquivos_modificados=["croqui.yaml"],
                titulo_padrao="T",
            )
            worker.concluido.connect(lambda t, d: res_pr.append((t, d)))
            worker.iniciar()
            assert not any(t.name == "aresta-diff-pr" for t in threading.enumerate())
            qtbot.waitUntil(lambda: len(res_pr) == 1, timeout=3000)
        finally:
            ger.encerrar()
        return ref_g, ref_c

    ref_ger, ref_cli = _executar()
    QApplication.processEvents()
    assert ref_ger() is None
    assert ref_cli() is None


def test_gerenciador_esta_conectado_sincronizado_com_sinal_em_queued_connection(
    tmp_path: Path,
) -> None:
    """
    Garante que `gerenciador.esta_conectado` só retorna True depois que `_ao_conectado`
    executa na UI thread e emite `estado_conexao_alterado`, evitando corrida em testes e UI.
    """
    import time

    from PySide6.QtWidgets import QApplication

    catalogo = GestorCatalogoAcp(
        diretorio_base=tmp_path / "appdata_sync",
        cliente_http=RegistroAcpFake(),
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
    )
    repo_pref = RepositorioPreferenciasIa(diretorio_base=tmp_path / "appdata_sync")
    fake = ServidorAcpFake()
    ger = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
        fabrica_conexao=fake.fabrica_conexao,
    )
    eventos: list[tuple[bool, str]] = []
    ger.estado_conexao_alterado.connect(lambda ok, nome: eventos.append((ok, nome)))
    try:
        ger.conectar_agente(
            ComandoAgenteResolvido(
                agente_id="antigravity-acp",
                nome_exibicao="Agente Sync",
                comando="agy",
                args=["acp"],
            )
        )
        # Aguarda a thread de fundo concluir o handshake SEM drenar o event loop da UI
        prazo = time.monotonic() + 3.0
        while not ger.cliente.esta_conectado and time.monotonic() < prazo:
            time.sleep(0.005)
        assert ger.cliente.esta_conectado is True
        # Antes da entrega em fila na UI thread, estado_conexao_alterado ainda não foi emitido
        assert eventos == []
        assert ger.esta_conectado is False

        QApplication.processEvents()
        assert ger.esta_conectado is True
        assert len(eventos) == 1
        assert eventos[0][0] is True
    finally:
        ger.encerrar()
        assert ger.esta_conectado is False


def test_threads_auxiliares_diff_pr_e_aquecimento_contrato_publico_run(tmp_path: Path) -> None:
    """Valida o contrato público `run()` de `ThreadDiffPr` e `ThreadAquecimentoIa`."""
    from editor.ia.gerenciador_agente_ia import ThreadAquecimentoIa, ThreadDiffPr

    db_atual = tmp_path / "db_diff"
    db_atual.mkdir()
    (db_atual / "croqui.yaml").write_text("id: teste\nnome: Novo\n", encoding="utf-8")

    diffs_emitidos: list[str] = []
    th_diff = ThreadDiffPr(
        caminho_db_atual=db_atual,
        caminho_db_base=None,
        arquivos_modificados=["croqui.yaml"],
    )
    th_diff.diff_pronto.connect(diffs_emitidos.append)
    th_diff.run()
    assert len(diffs_emitidos) == 1
    assert "Novo" in diffs_emitidos[0]

    bin_dir = tmp_path / "bin_aq"
    bin_dir.mkdir()
    (bin_dir / "agy.exe").write_text("stub", encoding="utf-8")
    catalogo = GestorCatalogoAcp(
        diretorio_base=tmp_path / "appdata_aq",
        cliente_http=RegistroAcpFake(
            manifesto={
                "version": "1.0.0",
                "agents": [
                    {
                        "id": "antigravity-acp",
                        "name": "Google Antigravity",
                        "version": "1.0.0",
                        "description": "Local",
                        "distribution": {},
                    }
                ],
            }
        ),
        ambiente=AmbienteSistemaAcpFake(
            sistema="win32",
            arquitetura="amd64",
            diretorios_busca=[bin_dir],
        ),
    )

    comandos: list[Any] = []
    th_aq = ThreadAquecimentoIa(
        catalogo=catalogo,
        preferencias=PreferenciasIa(agente_selecionado_id="antigravity-acp"),
    )
    th_aq.comando_resolvido.connect(comandos.append)
    th_aq.run()
    assert len(comandos) == 1
    assert comandos[0].agente_id == "antigravity-acp"

    # Quando o agente não existe no catálogo, ErroCatalogoAcp encerra silenciosamente sem emitir
    comandos_vazio: list[Any] = []
    th_aq_err = ThreadAquecimentoIa(
        catalogo=catalogo,
        preferencias=PreferenciasIa(agente_selecionado_id="agente-inexistente"),
    )
    th_aq_err.comando_resolvido.connect(comandos_vazio.append)
    th_aq_err.run()
    assert comandos_vazio == []

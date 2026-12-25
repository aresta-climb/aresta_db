# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Suíte de smoke tests de integração ponta a ponta para MCP (HTTP + ponte `--mcp-bridge` stdio)
e ACP (subprocesso real via `preparar_comando_subprocesso` + `fabrica_conexao_acp_sdk`)
cobrindo tanto a `TelaDeCarregamento` (sem croqui) quanto a `JanelaPrincipal` (com croqui aberto)
e o handoff contínuo entre ambas.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pygit2
from PySide6.QtCore import QTimer

from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
from editor.core.flags_experimentais import FlagsExperimentais
from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
from editor.core.servidor_celular_fake import ServidorCelularFake
from editor.core.storage import GerenciadorCaminhos
from editor.core.sync import ResultadoCompatibilidadeBase
from editor.ia.catalogo_acp import (
    ComandoAgenteResolvido,
    GestorCatalogoAcp,
    preparar_comando_subprocesso,
)
from editor.ia.cliente_acp import ClienteAcp
from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
from editor.ia.politica_permissoes_acp import PastaIsoladaSessaoAcp, PoliticaPermissoesAcp
from editor.ia.preferencias_ia import RepositorioPreferenciasIa
from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake, RegistroAcpFake
from editor.main import ControladorAplicativo
from editor.mcp.servidor import ServidorMCP
from editor.plataforma import obter_identificador_plataforma
from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
from scripts.gerenciar_uids_lib import gerar_uid
from scripts.migrador import obter_ultima_versao_migracao


class _SincronizadorSmokeLocal:
    """Sincronizador determinístico em memória que aponta para o repositório oficial criado em tmp_path."""

    def obter_sha_main_se_compativel(self, versao_editor: int) -> str | None:
        _ = versao_editor
        return "sha_smoke_main"

    def configurar_remotes(self) -> None:
        pass

    def fazer_fetch(self, progresso_callback: object = None) -> None:
        _ = progresso_callback

    def fazer_checkout_main_upstream(self) -> None:
        pass

    def garantir_base_compativel(
        self,
        versao_editor: int,
        *,
        sha_anterior_compativel: str | None = None,
        cliente_commits_github: Any = None,
        usar_origin: bool = True,
    ) -> ResultadoCompatibilidadeBase:
        _ = (sha_anterior_compativel, cliente_commits_github, usar_origin)
        return ResultadoCompatibilidadeBase(
            compativel=True,
            origem="main",
            versao_editor=versao_editor,
            versao_repo=versao_editor,
            commit_sha="sha_smoke_main",
        )


def _chamar_mcp_bridge_subprocesso(
    *,
    dir_dados: Path,
    nome_ferramenta: str,
    argumentos: dict[str, Any],
    req_id: int = 1,
) -> dict[str, Any]:
    env = dict(os.environ)
    env["ARESTA_DIRETORIO_DADOS"] = str(dir_dados)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    requisicao = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": nome_ferramenta, "arguments": argumentos},
        },
        ensure_ascii=False,
    )
    res = subprocess.run(
        [sys.executable, "-m", "editor.main", "--mcp-bridge"],
        input=requisicao + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=20.0,
        check=False,
    )
    assert res.returncode == 0, f"Bridge falhou: stderr={res.stderr}"
    linha = next((ln for ln in res.stdout.splitlines() if ln.strip()), "")
    assert linha, f"Resposta vazia do --mcp-bridge: stdout={res.stdout!r}, stderr={res.stderr!r}"
    corpo = json.loads(linha)
    assert "error" not in corpo, f"Erro JSON-RPC no bridge: {corpo}"
    resultado = corpo["result"]
    assert not resultado.get("isError"), f"isError na ferramenta {nome_ferramenta}: {resultado}"
    bloco_texto = next(b for b in resultado["content"] if b.get("type") == "text")
    return dict(json.loads(bloco_texto["text"]))


def _inicializar_base_oficial_smoke(storage: GerenciadorCaminhos, id_croqui: str) -> None:
    pasta_repo = storage.obter_caminho_base_repo()
    repo = pygit2.init_repository(str(pasta_repo), initial_head="main")
    pasta_croqui = pasta_repo / "database" / id_croqui
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    (pasta_croqui / "croqui.yaml").write_text(
        f"id: {id_croqui}\n"
        f"uid: {gerar_uid()}\n"
        f"nome: Serra do Smoke ACP\n"
        f"estado: MG\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    indice = repo.index
    indice.add_all()
    indice.write()
    arvore_oid = indice.write_tree()
    autor = pygit2.Signature("Aresta Smoke", "smoke@arestaclimb.com")
    repo.create_commit("refs/heads/main", autor, autor, "chore: base oficial smoke", arvore_oid, [])


def test_smoke_e2e_acp_e_mcp_tela_carregamento_handoff_e_janela_principal(
    qtbot: Any, tmp_path: Path
) -> None:
    """
    Valida o caminho real de produção sem mocks internos:
    1. `TelaDeCarregamento` (sem croqui): `--mcp-bridge` real lista croquis oficiais; botão
       `Assistente de IA` abre o painel unificado, alterna para MCP embutido e conecta o agente
       ACP real (`editor.main --acp-smoke-agent`) via `preparar_comando_subprocesso` +
       `fabrica_conexao_acp_sdk`; agente chama `aresta_listar_croquis` e `aresta_importar_croqui_oficial`.
    2. Handoff contínuo da sessão ACP para `JanelaPrincipal`.
    3. `JanelaPrincipal` (com croqui aberto): `--mcp-bridge` real lê `aresta_obter_arvore`;
       agente ACP altera `nome` via `aresta_alterar_campo`, o usuário reverte via botão
       "Desfazer ações deste turno" e o agente tem `run_command` negado em modo *fail-closed*.
    """
    id_oficial = "br_mg_smoke_acp"
    dir_dados = tmp_path / "appdata"
    storage = GerenciadorCaminhos(diretorio_base=dir_dados)
    storage.inicializar_diretorios()
    _inicializar_base_oficial_smoke(storage, id_oficial)

    fake_auth = ClienteAuthSupabaseFake(nome_autor_inicial="Escalador Smoke")
    dados_otp = fake_auth.verificar_codigo_otp("smoke@arestaclimb.com", "123456")
    uid = str(dados_otp["user"]["id"])
    perfil = fake_auth.perfis_por_user_id[uid]
    sessao = SessaoUsuario(
        email="smoke@arestaclimb.com",
        nome_completo="Escalador Smoke",
        jwt_supabase=str(dados_otp["access_token"]),
        token_atualizacao=str(dados_otp["refresh_token"]),
        user_id=uid,
        autor_id_publico=str(perfil["autor_id_publico"]),
    )
    ger_sessao = GerenciadorSessaoFake(sessao_inicial=sessao)
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja")

    # GerenciadorAgenteIa usando fabrica_conexao_acp_sdk REAL de produção (fabrica_conexao=None)
    sistema_atual = obter_identificador_plataforma()
    ger_ia = GerenciadorAgenteIa(
        catalogo=GestorCatalogoAcp(
            diretorio_base=dir_dados,
            cliente_http=RegistroAcpFake(),
            ambiente=AmbienteSistemaAcpFake(sistema=sistema_atual, arquitetura="amd64"),
        ),
        repositorio_preferencias=RepositorioPreferenciasIa(diretorio_base=dir_dados),
        fabrica_conexao=None,
    )

    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=_SincronizadorSmokeLocal(),
        fabrica_servidor_celular=ServidorCelularFake,
        diretorio_sessao_mcp=dir_dados,
        iniciar_rede_mcp=True,
        ativar_trava_croqui=False,
        gerenciador_agente_ia=ger_ia,
        flags_experimentais=FlagsExperimentais(acp=True),
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )

    relatorio: dict[str, Any] = {
        "etapa": "aguardando_tela",
        "erro": None,
        "bridge_tela_ok": False,
        "bridge_janela_ok": False,
        "acp_listar_ok": False,
        "handoff_ok": False,
        "edicao_e_undo_ok": False,
        "terminal_bloqueado_ok": False,
    }
    cmd_exe, cmd_args, t_kwargs = preparar_comando_subprocesso(
        sys.executable,
        ["-m", "editor.main", "--acp-smoke-agent"],
        sistema=sistema_atual,
    )
    comando_smoke = ComandoAgenteResolvido(
        agente_id="smoke-acp-real",
        nome_exibicao="Agente ACP Smoke",
        comando=cmd_exe,
        args=cmd_args,
        transport_kwargs=t_kwargs,
    )

    timer = QTimer(controlador.app)
    timer.setInterval(40)
    pool_bridge = ThreadPoolExecutor(max_workers=1)
    futuros_bridge: dict[str, Future[dict[str, Any]]] = {}

    def _passo() -> None:
        try:
            etapa = relatorio["etapa"]
            if etapa == "aguardando_tela":
                tela = controlador.tela_carregamento
                if (
                    tela is not None
                    and tela.isVisible()
                    and controlador.servidor_mcp is not None
                    and controlador.servidor_mcp.esta_ativo
                ):
                    # 1. Dispara ponte --mcp-bridge real fora da UI thread na TelaDeCarregamento (sem croqui)
                    futuros_bridge["tela"] = pool_bridge.submit(
                        _chamar_mcp_bridge_subprocesso,
                        dir_dados=dir_dados,
                        nome_ferramenta="aresta_listar_croquis",
                        argumentos={},
                        req_id=1,
                    )
                    relatorio["etapa"] = "aguardando_bridge_tela"
                return

            if etapa == "aguardando_bridge_tela":
                fut = futuros_bridge["tela"]
                if not fut.done():
                    return
                res_lista = fut.result()
                ids_oficiais = [
                    (c.get("id_croqui") or c.get("id")) if isinstance(c, dict) else str(c)
                    for c in res_lista.get("oficiais", [])
                ]
                assert id_oficial in ids_oficiais, f"Oficial ausente via bridge: {res_lista}"
                relatorio["bridge_tela_ok"] = True

                # 2. Abre painel lateral unificado, verifica alternância MCP embutida e conecta ACP real
                tela = controlador.tela_carregamento
                assert tela is not None
                painel = tela.ao_clicar_criar_com_ia(iniciar_rede_mcp=True)
                assert painel is not None and tela.btn_criar_com_ia.isChecked()
                painel.btn_modo_mcp.click()
                assert painel.paginas_modo.currentIndex() == 1
                painel.btn_modo_chat.click()
                assert painel.paginas_modo.currentIndex() == 0

                ger_ia.conectar_agente(comando_smoke, persistir_preferencia=False)
                relatorio["etapa"] = "aguardando_sessao_tela"
                return

            if etapa == "aguardando_sessao_tela":
                tela = controlador.tela_carregamento
                assert tela is not None
                sessao_tela = ger_ia.obter_sessao_janela(tela._chave_sessao_ia)
                if sessao_tela is not None and not sessao_tela.em_andamento:
                    assert tela.painel_agente_ia is not None
                    tela.painel_agente_ia.despachar_prompt_programatico(
                        "SMOKE:MCP:aresta_listar_croquis:{}"
                    )
                    relatorio["etapa"] = "aguardando_listar_acp"
                return

            if etapa == "aguardando_listar_acp":
                tela = controlador.tela_carregamento
                assert tela is not None
                sessao_tela = ger_ia.obter_sessao_janela(tela._chave_sessao_ia)
                if (
                    sessao_tela is not None
                    and not sessao_tela.em_andamento
                    and len(sessao_tela.transcript) >= 2
                ):
                    ultima = sessao_tela.transcript[-1].conteudo
                    assert "MCP_OK:" in ultima and id_oficial in ultima, f"Falha ACP tela: {ultima}"
                    relatorio["acp_listar_ok"] = True
                    assert tela.painel_agente_ia is not None
                    tela.painel_agente_ia.despachar_prompt_programatico(
                        f'SMOKE:MCP:aresta_importar_croqui_oficial:{{"id_oficial": "{id_oficial}"}}'
                    )
                    relatorio["etapa"] = "aguardando_janela"
                return

            if etapa == "aguardando_janela":
                janela = controlador.janela_principal
                if (
                    janela is not None
                    and janela.isVisible()
                    and janela.painel_agente_ia is not None
                ):
                    sessao_j = ger_ia.obter_sessao_janela(janela._chave_sessao_ia)
                    if (
                        sessao_j is not None
                        and not sessao_j.em_andamento
                        and len(sessao_j.transcript) >= 4
                    ):
                        # Handoff preservou a conversa da TelaDeCarregamento e atualizou id_croqui_sessao
                        assert sessao_j.politica.id_croqui_sessao == id_oficial
                        relatorio["handoff_ok"] = True

                        # Dispara ponte --mcp-bridge real na JanelaPrincipal (fora da UI thread)
                        futuros_bridge["janela"] = pool_bridge.submit(
                            _chamar_mcp_bridge_subprocesso,
                            dir_dados=dir_dados,
                            nome_ferramenta="aresta_obter_arvore",
                            argumentos={},
                            req_id=2,
                        )
                        relatorio["etapa"] = "aguardando_bridge_janela"
                return

            if etapa == "aguardando_bridge_janela":
                fut_j = futuros_bridge["janela"]
                if not fut_j.done():
                    return
                arvore = fut_j.result()
                assert id_oficial in json.dumps(arvore, ensure_ascii=False)
                relatorio["bridge_janela_ok"] = True

                # Agente ACP altera campo via MCP real
                janela = controlador.janela_principal
                assert janela is not None and janela.painel_agente_ia is not None
                janela.painel_agente_ia.despachar_prompt_programatico(
                    'SMOKE:MCP:aresta_alterar_campo:{"caminho": "", "campo": "nome", "valor": "Serra Editada via ACP"}'
                )
                relatorio["etapa"] = "aguardando_edicao_acp"
                return

            if etapa == "aguardando_edicao_acp":
                janela = controlador.janela_principal
                assert janela is not None and janela.painel_agente_ia is not None
                sessao_j = ger_ia.obter_sessao_janela(janela._chave_sessao_ia)
                if (
                    sessao_j is not None
                    and not sessao_j.em_andamento
                    and len(sessao_j.transcript) >= 6
                ):
                    assert janela.croqui_model is not None
                    assert (
                        janela.croqui_model.obter_croqui_readonly().nome == "Serra Editada via ACP"
                    )
                    botoes_undo = janela.painel_agente_ia.widget_conteudo.botoes_desfazer_turno
                    assert len(botoes_undo) >= 1
                    botoes_undo[-1].click()
                    assert janela.croqui_model.obter_croqui_readonly().nome == "Serra do Smoke ACP"
                    relatorio["edicao_e_undo_ok"] = True

                    # Testa bloqueio fail-closed de terminal (run_command)
                    janela.painel_agente_ia.despachar_prompt_programatico("SMOKE:TERMINAL:whoami")
                    relatorio["etapa"] = "aguardando_terminal_negado"
                return

            if etapa == "aguardando_terminal_negado":
                janela = controlador.janela_principal
                assert janela is not None
                sessao_j = ger_ia.obter_sessao_janela(janela._chave_sessao_ia)
                if (
                    sessao_j is not None
                    and not sessao_j.em_andamento
                    and len(sessao_j.transcript) >= 8
                ):
                    ultima = sessao_j.transcript[-1].conteudo
                    assert "TERMINAL_BLOQUEADO" in ultima, f"Terminal não bloqueado: {ultima}"
                    relatorio["terminal_bloqueado_ok"] = True
                    relatorio["etapa"] = "concluido"
                    timer.stop()
                    janela._forcar_fechamento = True
                    janela.close()
                    controlador.encerrar_servidores_locais()
                    controlador.app.quit()
        except Exception as exc:
            relatorio["erro"] = exc
            timer.stop()
            if controlador.tela_carregamento is not None:
                controlador.tela_carregamento.reject()
            if controlador.janela_principal is not None:
                controlador.janela_principal._forcar_fechamento = True
                controlador.janela_principal.close()
            controlador.encerrar_servidores_locais()
            controlador.app.quit()

    timer.timeout.connect(_passo)
    timer.start()

    timer_limite = QTimer(controlador.app)
    timer_limite.setSingleShot(True)

    def _timeout() -> None:
        relatorio["erro"] = TimeoutError(f"Timeout na etapa '{relatorio['etapa']}'")
        timer.stop()
        if controlador.tela_carregamento is not None:
            controlador.tela_carregamento.reject()
        if controlador.janela_principal is not None:
            controlador.janela_principal._forcar_fechamento = True
            controlador.janela_principal.close()
        controlador.encerrar_servidores_locais()
        controlador.app.quit()

    timer_limite.timeout.connect(_timeout)
    timer_limite.start(30000)

    try:
        controlador.executar()
        if relatorio["erro"] is not None:
            raise relatorio["erro"]
        assert relatorio["etapa"] == "concluido"
        assert relatorio["bridge_tela_ok"] is True
        assert relatorio["acp_listar_ok"] is True
        assert relatorio["handoff_ok"] is True
        assert relatorio["bridge_janela_ok"] is True
        assert relatorio["edicao_e_undo_ok"] is True
        assert relatorio["terminal_bloqueado_ok"] is True
    finally:
        timer.stop()
        timer_limite.stop()
        pool_bridge.shutdown(wait=False)
        if controlador.janela_principal is not None:
            controlador.janela_principal._forcar_fechamento = True
            controlador.janela_principal.close()
        controlador.encerrar_servidores_locais()
        ger_ia.encerrar()
        if controlador.abertura is not None:
            controlador.abertura.close()


def test_smoke_e2e_acp_via_ponte_mcp_bridge_stdio(qtbot: Any, tmp_path: Path) -> None:
    """
    Valida que quando o agente ACP não anuncia `mcpCapabilities.http` (`--sem-mcp-http`),
    o `ClienteAcp` real injeta a ponte `McpServerStdio` (`--mcp-bridge`) e o agente executa
    ferramentas no `ServidorMCP` real através do túnel `stdio -> HTTP`.
    """
    dir_sessao = tmp_path / "sess_bridge_e2e"
    servidor_mcp = ServidorMCP(porta_preferencial=0, diretorio_sessao=dir_sessao)
    servidor_mcp.registrar_ferramenta(
        nome="aresta_ping_e2e",
        descricao="Ping via ponte stdio real",
        esquema_entrada={"type": "object", "properties": {"origem": {"type": "string"}}},
        manipulador=lambda args: {"ok": True, "origem": args.get("origem", "")},
        requer_croqui=False,
        executar_na_thread_qt=False,
    )
    sessao_mcp = servidor_mcp.iniciar()

    sistema = obter_identificador_plataforma()
    cmd_exe, cmd_args, t_kwargs = preparar_comando_subprocesso(
        sys.executable,
        ["-m", "editor.main", "--acp-smoke-agent", "--sem-mcp-http"],
        sistema=sistema,
    )
    cliente = ClienteAcp(diretorio_dados=dir_sessao)
    conectados: list[Any] = []
    sessoes: list[str] = []
    textos: list[str] = []
    concluidos: list[str] = []
    cliente.conectado.connect(conectados.append)
    cliente.sessao_criada.connect(lambda sid, _m: sessoes.append(sid))
    cliente.texto_recebido.connect(lambda _sid, txt: textos.append(txt))
    cliente.turno_concluido.connect(lambda _sid, r: concluidos.append(r))

    pasta = PastaIsoladaSessaoAcp(base_temp=tmp_path / "cwd_stdio", id_sessao="stdio")
    try:
        cliente.iniciar_conexao(
            ComandoAgenteResolvido(
                agente_id="smoke-stdio",
                nome_exibicao="Agente ACP Smoke Stdio",
                comando=cmd_exe,
                args=cmd_args,
                transport_kwargs=t_kwargs,
            )
        )
        qtbot.waitUntil(lambda: len(conectados) == 1, timeout=10000)
        assert conectados[0].suporta_mcp_http is False

        cliente.criar_sessao(
            cwd=pasta.caminho,
            porta_mcp=sessao_mcp.porta,
            politica=PoliticaPermissoesAcp(id_croqui_sessao=""),
        )
        qtbot.waitUntil(lambda: len(sessoes) == 1, timeout=10000)
        cliente.enviar_prompt(
            session_id=sessoes[0],
            texto='SMOKE:MCP:aresta_ping_e2e:{"origem": "ponte_stdio_real"}',
        )
        qtbot.waitUntil(lambda: len(concluidos) == 1, timeout=15000)
        resposta = "".join(textos)
        assert "MCP_OK:" in resposta and "ponte_stdio_real" in resposta
    finally:
        cliente.encerrar()
        pasta.limpar()
        servidor_mcp.parar()

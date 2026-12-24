# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.croqui_controller import CroquiController
from editor.core.historico import GerenciadorHistorico
from editor.mcp.despachante import DespachanteQt
from editor.mcp.ferramentas_ciclo_vida import registrar_ferramentas_ciclo_vida
from editor.mcp.servidor import ServidorMCP
from editor.models.croqui_model import CroquiModel


class _WorkspaceFake:
    """Fake determinístico de Workspace para testes comportamentais sem I/O externo."""

    def __init__(self, pasta_raiz: Path, id_croqui_atual: str = "cipo_teste") -> None:
        self.caminho_raiz = pasta_raiz
        self.id_croqui_atual = id_croqui_atual
        self.compilacoes = 0
        self.ultimo_id_atual_recebido: str | None = None

    def obter_caminho_database(self) -> Path:
        caminho = self.caminho_raiz / "database"
        caminho.mkdir(parents=True, exist_ok=True)
        return caminho

    def obter_id_croqui_atual(self) -> str:
        return self.id_croqui_atual

    def processar_renomeacao_e_compilacao(self, novo_id: str, id_atual: str, _storage: object):
        self.compilacoes += 1
        self.ultimo_id_atual_recebido = id_atual
        return self.caminho_raiz, ["Aviso: teste de compilação"], False


def _chamar(servidor: ServidorMCP, nome: str, argumentos: dict) -> dict:
    resp = servidor.processar_mensagem_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": nome, "arguments": argumentos},
        }
    )
    assert resp is not None
    res = resp["result"]
    if res.get("isError"):
        raise RuntimeError(res["content"][0]["text"])
    return res["structuredContent"]


def test_ciclo_vida_status_foco_salvar_compilar_sem_expor_undo_redo(qapp, tmp_path: Path):
    """Valida aresta_status_workspace, aresta_focar_elemento, aresta_salvar, aresta_compilar e ausência de undo/redo."""
    croqui = croqui_pb2.Croqui(uid="uid_croqui_cv1", id="cipo_teste", nome="Serra do Cipó")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "uid_setor_cv01"
    setor.nome = "Setor Central"

    model = CroquiModel(croqui)
    historico = GerenciadorHistorico()
    controller = CroquiController(model, historico)
    workspace = _WorkspaceFake(tmp_path)
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)

    uris_focadas: list[str] = []
    model.foco_requisitado.connect(uris_focadas.append)
    focos_custom: list[tuple[str, str]] = []

    registrar_ferramentas_ciclo_vida(
        servidor=servidor,
        model=model,
        undo_stack=historico,
        workspace=workspace,
        callback_foco=lambda cam, pag: focos_custom.append((cam, pag)),
    )

    # Garante que aresta_desfazer e aresta_refazer NÃO são expostas no catálogo MCP
    resp_list = servidor.processar_mensagem_jsonrpc(
        {"jsonrpc": "2.0", "id": 99, "method": "tools/list", "params": {}}
    )
    nomes_tools = {t["name"] for t in resp_list["result"]["tools"]}
    assert "aresta_desfazer" not in nomes_tools
    assert "aresta_refazer" not in nomes_tools

    # 1. Status inicial limpo
    status_ini = _chamar(servidor, "aresta_status_workspace", {})
    assert status_ini["id_croqui"] == "cipo_teste"
    assert status_ini["modificado"] is False
    assert status_ini["total_comandos"] == 0

    # 2. Mutação via controller -> histórico sujo refletido no status_workspace
    raiz = model.obter_croqui_readonly()
    controller.alterar_primitivo(raiz, "nome", "Serra do Cipó", "Cipó Editado")
    status_mod = _chamar(servidor, "aresta_status_workspace", {})
    assert status_mod["modificado"] is True
    assert status_mod["pode_desfazer"] is True

    # 3. Focar elemento por UID e na raiz
    res_foco = _chamar(
        servidor,
        "aresta_focar_elemento",
        {"alvo": "uid_setor_cv01", "pagina": "dados"},
    )
    assert res_foco["caminho"] == "setores_ou_grupos.0.setor.conteudo"
    assert res_foco["uri"] == "page:dados/setores_ou_grupos.0.setor.conteudo"
    assert uris_focadas[-1] == "page:dados/setores_ou_grupos.0.setor.conteudo"
    assert focos_custom[-1] == (
        "setores_ou_grupos.0.setor.conteudo",
        "dados",
    )

    res_foco_raiz = _chamar(
        servidor,
        "aresta_focar_elemento",
        {"alvo": "", "pagina": "mapas"},
    )
    assert res_foco_raiz["uri"] == "page:mapas"

    # 4. Salvar e compilar no workspace (incluindo caso em que o id no modelo mudou em relação ao workspace)
    controller.alterar_primitivo(model.obter_croqui_readonly(), "id", "cipo_teste", "cipo_novo")
    res_salvar = _chamar(servidor, "aresta_salvar", {})
    assert res_salvar["status"] == "ok"
    assert workspace.compilacoes == 1
    assert workspace.ultimo_id_atual_recebido == "cipo_teste"
    assert (workspace.obter_caminho_database() / "croqui.yaml").is_file()

    res_compilar = _chamar(servidor, "aresta_compilar", {})
    assert res_compilar["status"] == "ok"
    assert "Aviso: teste de compilação" in res_compilar["mensagens"]
    assert workspace.compilacoes == 2


def test_ciclo_vida_com_qundostack_puro_e_sem_workspace(qapp, tmp_path: Path):
    """Valida operação com QUndoStack direto e erro amigável ao salvar sem workspace configurado."""
    croqui = croqui_pb2.Croqui(uid="uid_croqui_cv2", nome="Teste")
    model = CroquiModel(croqui)
    pilha = QUndoStack()
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)

    registrar_ferramentas_ciclo_vida(
        servidor=servidor,
        model=model,
        undo_stack=pilha,
        workspace=None,
    )

    status_pilha = _chamar(servidor, "aresta_status_workspace", {})
    assert status_pilha["total_comandos"] == 0

    resp_sem_ws = servidor.processar_mensagem_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "aresta_salvar", "arguments": {}},
        }
    )
    assert resp_sem_ws is not None
    assert resp_sem_ws["result"]["isError"] is True


class _StorageFake:
    """Fake determinístico de GerenciadorCaminhos apontando para diretórios temporários reais."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.exp_dir = base / "croquis_experimentais"
        self.repo_dir = base / "repo_oficial"
        self.exp_dir.mkdir(parents=True, exist_ok=True)
        (self.repo_dir / "database").mkdir(parents=True, exist_ok=True)

    def obter_caminho_croquis_experimentais(self) -> Path:
        return self.exp_dir

    def obter_caminho_base_repo(self) -> Path:
        return self.repo_dir


def test_gestao_croquis_listar_criar_importar_e_abrir(qapp, tmp_path: Path):
    """
    Valida aresta_listar_croquis, aresta_criar_novo_croqui, aresta_importar_croqui_oficial
    e aresta_abrir_croqui_existente funcionando inclusive sem croqui aberto (TelaDeCarregamento).
    """
    import pymupdf

    from editor.mcp.ferramentas_ciclo_vida import registrar_ferramentas_gestao_croquis
    from editor.mcp.sessao import gravar_sessao_mcp
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    storage = _StorageFake(tmp_path)

    # Prepara um croqui oficial mínimo em um repositório Git real (`refs/heads/main`)
    raiz_repo = storage.obter_caminho_base_repo()
    pasta_oficial = raiz_repo / "database" / "br_mg_cipo_setor_sol"
    pasta_oficial.mkdir(parents=True, exist_ok=True)
    (pasta_oficial / "croqui.yaml").write_text(
        f"id: br_mg_cipo_setor_sol\nuid: {gerar_uid()}\nnome: Setor do Sol\nultima_migracao: {obter_ultima_versao_migracao()}\npicos:\n  - nome: Serra do Cipó\n    estado: MG\n",
        encoding="utf-8",
    )
    import pygit2

    repo_base = pygit2.init_repository(str(raiz_repo), initial_head="main")
    repo_base.index.add_all()
    repo_base.index.write()
    autor = pygit2.Signature("Teste", "teste@aresta.local")
    repo_base.create_commit(
        "refs/heads/main",
        autor,
        autor,
        "chore: inicializa base oficial para teste mcp",
        repo_base.index.write_tree(),
        [],
    )

    # Cria um PDF temporário para testar cópia automática no criar_novo_croqui
    pdf_origem = tmp_path / "meu_guia.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(str(pdf_origem))
    doc.close()

    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    servidor.definir_croqui_ativo("", croqui_aberto=False)

    abertos_via_callback: list[Path] = []
    registrar_ferramentas_gestao_croquis(
        servidor=servidor,
        storage=storage,
        usuario="Agente Teste",
        callback_abrir_croqui=lambda p: abertos_via_callback.append(p) or {"janela_aberta": True},
    )

    # 1. Cria novo croqui com cópia de PDF original (mesmo com croqui_aberto=False)
    res_criado = _chamar(
        servidor,
        "aresta_criar_novo_croqui",
        {
            "nome_pico": "Pedra do Baú",
            "cidade": "São Bento",
            "estado": "SP",
            "pais": "BR",
            "caminho_pdf_original": str(pdf_origem),
        },
    )
    assert res_criado["status"] == "criado"
    assert res_criado["id_croqui"] == "br_sp_sao_bento_pedra_do_bau"
    assert res_criado["janela_aberta"] is True
    caminho_exp_criado = Path(res_criado["caminho"])
    assert (caminho_exp_criado / "database" / "raw_original_pdf" / "croqui_original.pdf").is_file()
    assert len(abertos_via_callback) == 1

    # 2. Importa croqui oficial (sem resumo_edicao no esquema nem no YAML gerado)
    esquema_imp = servidor.ferramentas["aresta_importar_croqui_oficial"].esquema_entrada
    assert "resumo_edicao" not in esquema_imp.get("properties", {})
    res_imp = _chamar(
        servidor,
        "aresta_importar_croqui_oficial",
        {"id_oficial": "br_mg_cipo_setor_sol"},
    )
    assert res_imp["status"] == "importado"
    assert res_imp["id_croqui"] == "br_mg_cipo_setor_sol"

    # 3. Lista croquis com e sem filtro
    gravar_sessao_mcp(
        porta=27378,
        diretorio_base=tmp_path,
        id_croqui="br_sp_sao_bento_pedra_do_bau",
        caminho_database=str(caminho_exp_criado / "database"),
    )
    res_lista = _chamar(servidor, "aresta_listar_croquis", {})
    assert len(res_lista["abertos"]) == 1
    assert len(res_lista["experimentais"]) == 2
    assert len(res_lista["oficiais"]) == 1

    res_filtrado = _chamar(servidor, "aresta_listar_croquis", {"filtro": "baú"})
    assert len(res_filtrado["experimentais"]) == 1
    assert res_filtrado["oficiais"] == []

    # 4. Abrir croqui já aberto retorna status 'ja_aberto'
    res_ja_aberto = _chamar(
        servidor,
        "aresta_abrir_croqui_existente",
        {"identificador": "br_sp_sao_bento_pedra_do_bau"},
    )
    assert res_ja_aberto["status"] == "ja_aberto"

    res_imp_ja_aberto = _chamar(
        servidor,
        "aresta_importar_croqui_oficial",
        {"id_oficial": "br_sp_sao_bento_pedra_do_bau"},
    )
    assert res_imp_ja_aberto["status"] == "ja_aberto"

    # 5. Abrir croqui experimental existente por id_croqui lógico
    res_abrir = _chamar(
        servidor,
        "aresta_abrir_croqui_existente",
        {"identificador": "br_mg_cipo_setor_sol"},
    )
    assert res_abrir["status"] == "aberto"
    assert res_abrir["id_croqui"] == "br_mg_cipo_setor_sol"


def test_gestao_croquis_poda_sessao_zumbi_quando_servidor_rede_ativo(qapp, tmp_path: Path) -> None:
    """
    Quando o ServidorMCP está em execução na rede, aresta_listar_croquis e aresta_abrir_croqui_existente
    devem descartar sessões órfãs cujas portas morreram abruptamente sem desregistro.
    """
    from editor.mcp.ferramentas_ciclo_vida import registrar_ferramentas_gestao_croquis
    from editor.mcp.sessao import DadosSessaoMcp, alocar_porta_mcp, registrar_sessao_multi_mcp
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    storage = _StorageFake(tmp_path)
    pasta_exp = storage.obter_caminho_croquis_experimentais() / "br_mg_zumbi_teste"
    (pasta_exp / "database").mkdir(parents=True, exist_ok=True)
    (pasta_exp / "database" / "croqui.yaml").write_text(
        f"id: br_mg_zumbi_teste\nuid: {gerar_uid()}\nnome: Zumbi Teste\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    porta_base = alocar_porta_mcp(porta_preferencial=38410)
    servidor = ServidorMCP(
        despachante=DespachanteQt(),
        porta_preferencial=porta_base,
        diretorio_sessao=tmp_path,
    )
    servidor.definir_croqui_ativo("br_mg_ativo", "/db/ativo", croqui_aberto=True)
    registrar_ferramentas_gestao_croquis(
        servidor=servidor,
        storage=storage,
        usuario="Agente Teste",
        callback_abrir_croqui=lambda _p: {"janela_aberta": True},
    )
    servidor.iniciar()
    try:
        # Injeta uma sessão morta (porta 65428 sem socket vinculado) em mcp_sessoes.json
        registrar_sessao_multi_mcp(
            DadosSessaoMcp(
                porta=65428,
                pid=999998,
                token="tok_morto",
                id_croqui="br_mg_zumbi_teste",
                caminho_database=str(pasta_exp / "database"),
            ),
            diretorio_base=tmp_path,
        )

        res_lista = _chamar(servidor, "aresta_listar_croquis", {})
        ids_abertos = [item["id_croqui"] for item in res_lista["abertos"]]
        assert ids_abertos == ["br_mg_ativo"]

        # Como br_mg_zumbi_teste foi podado das sessões vivas, abri-lo abre de verdade (status 'aberto', não 'ja_aberto')
        res_abrir = _chamar(
            servidor,
            "aresta_abrir_croqui_existente",
            {"identificador": "br_mg_zumbi_teste"},
        )
        assert res_abrir["status"] == "aberto"
    finally:
        servidor.parar()


def test_particionar_pdf_croqui_aloca_e_preserva_uids(qapp, tmp_path: Path):
    """
    Valida aresta_particionar_pdf_croqui extraindo sub-PDFs e imagens WebP via repartir_pdf,
    pré-alocando PaginaTexto em PaginasCroqui, Setor, Grupo e ColecaoDeMapas com UIDs NanoID
    e preservando-os ao reexecutar.
    """
    import pymupdf
    from PIL import Image

    # Cria um PDF real de 4 páginas com imagem embutida na página 1
    pdf_origem = tmp_path / "origem.pdf"
    img_temp = tmp_path / "foto_parede.png"
    Image.new("RGB", (200, 120), color=(40, 100, 180)).save(img_temp)

    doc = pymupdf.open()
    for i in range(4):
        pag = doc.new_page(width=400, height=400)
        pag.insert_text((40, 50), f"Pagina {i}")
        if i == 1:
            pag.insert_image(pymupdf.Rect(50, 80, 250, 200), filename=str(img_temp))
    doc.save(str(pdf_origem))
    doc.close()

    croqui = croqui_pb2.Croqui(uid="uid_croqui_pdf", id="croqui_pdf", nome="Croqui PDF")
    model = CroquiModel(croqui)
    historico = GerenciadorHistorico()
    workspace = _WorkspaceFake(tmp_path)
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)

    registrar_ferramentas_ciclo_vida(
        servidor=servidor,
        model=model,
        undo_stack=historico,
        workspace=workspace,
    )

    partes_arg = {
        "00_introducao": [0],
        "00_regras_conduta": [0],
        "00_creditos_comunidade": [0],
        "01_setor_principal": [1],
        "02_grupo_leste": [2],
        "03_mapas_gerais": [3],
    }
    tipos_arg = {
        "02_grupo_leste": "grupo",
    }

    res1 = _chamar(
        servidor,
        "aresta_particionar_pdf_croqui",
        {
            "partes": partes_arg,
            "tipos_partes": tipos_arg,
            "caminho_pdf": str(pdf_origem),
        },
    )
    assert res1["status"] == "ok"
    proc1 = res1["partes_processadas"]
    assert proc1["00_introducao"]["tipo"] == "pagina_explorar"
    assert proc1["00_regras_conduta"]["tipo"] == "pagina_regras"
    assert proc1["00_creditos_comunidade"]["tipo"] == "pagina_comunidade"
    assert proc1["01_setor_principal"]["tipo"] == "setor"
    assert proc1["02_grupo_leste"]["tipo"] == "grupo"
    assert proc1["03_mapas_gerais"]["tipo"] == "mapas_gerais"
    assert len(proc1["01_setor_principal"]["imagens_extraidas"]) == 1

    uid_explorar_1 = proc1["00_introducao"]["uid"]
    uid_regras_1 = proc1["00_regras_conduta"]["uid"]
    uid_comunidade_1 = proc1["00_creditos_comunidade"]["uid"]
    uid_setor_1 = proc1["01_setor_principal"]["uid"]
    uid_grupo_1 = proc1["02_grupo_leste"]["uid"]
    uid_mapas_1 = proc1["03_mapas_gerais"]["uid"]
    assert all(
        [uid_explorar_1, uid_regras_1, uid_comunidade_1, uid_setor_1, uid_grupo_1, uid_mapas_1]
    )

    # Reexecutar aresta_particionar_pdf_croqui (fluxo de atualização) deve preservar os mesmos UIDs!
    res2 = _chamar(
        servidor,
        "aresta_particionar_pdf_croqui",
        {
            "partes": partes_arg,
            "tipos_partes": tipos_arg,
        },
    )
    proc2 = res2["partes_processadas"]
    assert proc2["00_introducao"]["uid"] == uid_explorar_1
    assert proc2["00_regras_conduta"]["uid"] == uid_regras_1
    assert proc2["00_creditos_comunidade"]["uid"] == uid_comunidade_1
    assert proc2["01_setor_principal"]["uid"] == uid_setor_1
    assert proc2["02_grupo_leste"]["uid"] == uid_grupo_1
    assert proc2["03_mapas_gerais"]["uid"] == uid_mapas_1
    assert uid_mapas_1 == "mapas_gerais.conteudo"
    paginas_raiz = model.obter_croqui_readonly().paginas
    assert len(paginas_raiz.explorar.subpaginas) == 1
    assert len(paginas_raiz.regras.subpaginas) == 1
    assert len(paginas_raiz.comunidade.subpaginas) == 1
    assert len(model.obter_croqui_readonly().setores_ou_grupos) == 2


def test_aresta_criar_pull_request_via_mcp_acoplada_a_gui_sem_bloquear(qtbot, tmp_path: Path):
    """Valida aresta_criar_pull_request com dry_run, escape gate, criação real com diálogo não-modal, conflito e rejeição sem suporte."""
    import threading

    import pytest
    from PySide6.QtWidgets import QWidget

    from editor.controllers.publish_controller import PublishController
    from editor.core.gerenciador_sessao import SessaoUsuario
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.servico_submissao import StatusSincronizacao
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake

    class _WorkspacePrFake(_WorkspaceFake):
        def __init__(self, pasta_raiz: Path) -> None:
            super().__init__(pasta_raiz, id_croqui_atual="cipo_pr_mcp")
            self.erros_compilacao: list[str] = []

        def can_publish_pr(self) -> bool:
            return True

        def processar_renomeacao_e_compilacao(self, novo_id: str, id_atual: str, _storage: object):
            self.compilacoes += 1
            return self.caminho_raiz, list(self.erros_compilacao), False

    pasta_exp = tmp_path / "exp_mcp_pr"
    pasta_repo = tmp_path / "repo_mcp_pr"
    pasta_repo.mkdir()
    ws = _WorkspacePrFake(pasta_exp)
    croqui = croqui_pb2.Croqui(uid="uid_croqui_pr1", id="cipo_pr_mcp", nome="Serra do Cipó PR")
    model = CroquiModel(croqui)
    historico = GerenciadorHistorico()
    (ws.obter_caminho_database() / "croqui.yaml").write_text(
        "id: cipo_pr_mcp\nnome: Serra do Cipó PR\n", encoding="utf-8"
    )

    janela_parent = QWidget()
    janela_parent.croqui_data = {"id": "cipo_pr_mcp", "nome": "Serra do Cipó PR"}  # type: ignore[attr-defined]
    qtbot.addWidget(janela_parent)

    sessao = SessaoUsuario(
        email="agente@arestaclimb.com",
        nome_completo="Agente Hillclimb",
        jwt_supabase="jwt_mcp_123",
        token_atualizacao="ref_mcp_123",
    )
    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=sessao)
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)
    publish_ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=historico,
        parent=janela_parent,
        servico_loja=loja,
        servico_submissao=servico,
        verificador_pr_aberta=lambda _url: True,
    )

    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    servidor.definir_croqui_ativo("cipo_pr_mcp", str(ws.obter_caminho_database()))
    registrar_ferramentas_ciclo_vida(
        servidor=servidor,
        model=model,
        undo_stack=historico,
        workspace=ws,
        provedor_publish_controller=lambda: publish_ctrl,
    )

    assert servidor.ferramentas["aresta_criar_pull_request"].executar_na_thread_qt is False
    assert servidor.ferramentas["aresta_criar_pull_request"].timeout_proxy_s >= 120.0

    def _chamar_em_thread(argumentos: dict) -> dict:
        caixa: dict = {}

        def _rodar() -> None:
            try:
                caixa["ok"] = _chamar(servidor, "aresta_criar_pull_request", argumentos)
            except Exception as exc:
                caixa["erro"] = exc

        th = threading.Thread(target=_rodar, daemon=True)
        th.start()
        qtbot.waitUntil(lambda: not th.is_alive(), timeout=5000)
        if "erro" in caixa:
            raise caixa["erro"]
        return caixa["ok"]

    # 1. dry_run retorna prévia sem submeter
    previa = _chamar_em_thread({"dry_run": True})
    assert previa["status"] == "previa"
    assert previa["modo_previsto"] == "nova_pr"
    assert previa["arquivos_modificados"] == ["croqui.yaml"]
    assert servico.submissoes_registradas == []

    # 2. Escape gate de compilação: falha com False, prossegue com True
    ws.erros_compilacao = ["ERRO: referência inválida no mapa"]
    with pytest.raises(RuntimeError, match="permitir_com_erros_compilacao=True"):
        _chamar_em_thread({"titulo": "PR com erro"})

    res_ok = _chamar_em_thread(
        {
            "titulo": "Melhoria automática",
            "descricao": "Hillclimb de qualidade",
            "permitir_com_erros_compilacao": True,
        }
    )
    assert res_ok["status"] == "ok"
    assert res_ok["modo"] == "criada"
    assert res_ok["pr_number"] == 1
    assert res_ok["pr_url"] == "http://127.0.0.1/pull/1"
    assert publish_ctrl._dialogo_sucesso_ativo is not None
    assert publish_ctrl._dialogo_sucesso_ativo.isVisible() is True
    assert publish_ctrl._dialogo_sucesso_ativo.isModal() is False
    publish_ctrl._dialogo_sucesso_ativo.close()

    # 3. Conflito remoto na PR aberta retorna estruturado
    ws.erros_compilacao = []
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.CONFLITO,
        arquivos_conflito=["database/cipo_pr_mcp/croqui.yaml"],
    )
    res_conflito = _chamar_em_thread({"titulo": "Update"})
    assert res_conflito["status"] == "conflito"
    assert res_conflito["arquivos_conflito"] == ["database/cipo_pr_mcp/croqui.yaml"]

    # 4. Sem provedor_publish_controller (ex.: modo local/headless) falha explicitamente
    servidor_sem_pr = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_ferramentas_ciclo_vida(
        servidor=servidor_sem_pr,
        model=model,
        undo_stack=historico,
        workspace=ws,
        provedor_publish_controller=None,
    )
    with pytest.raises(RuntimeError, match="ExperimentalWorkspace"):
        _chamar(servidor_sem_pr, "aresta_criar_pull_request", {})


def test_aresta_salvar_emite_croqui_salvo_e_sincroniza_editores_vivos(qtbot, tmp_path: Path):
    """Valida que aresta_salvar emite croqui_salvo, apaga imagem órfã no disco e sincroniza Mapas e Imagens."""
    import io

    from PIL import Image
    from PySide6.QtWidgets import QGraphicsPixmapItem

    from editor.legacy_views.widget_editor_imagens import WidgetEditorImagens
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    workspace = _WorkspaceFake(tmp_path, id_croqui_atual="cipo_sync_mcp")
    caminho_db = workspace.obter_caminho_database()
    pasta_imagens = caminho_db / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (200, 150), color=(200, 30, 30)).save(
        pasta_imagens / "mapa_antigo.webp", format="WEBP"
    )

    croqui = croqui_pb2.Croqui(uid="uid_croqui_sync", id="cipo_sync_mcp", nome="Sync MCP")
    mapa = croqui.mapas_gerais.conteudo.mapas.add()
    mapa.caminho_imagem_mapa = "imagens/mapa_antigo.webp"
    mapa.largura_mapa = 200
    mapa.altura_mapa = 150

    model = CroquiModel(croqui)
    model.definir_caminho_db(caminho_db)
    historico = GerenciadorHistorico()
    controller = CroquiController(model, historico)

    widget_mapas = WidgetEditorMapas(croqui_model=model, croqui_controller=controller)
    widget_imagens = WidgetEditorImagens(
        imagens_path=str(pasta_imagens),
        croqui_model=model,
        croqui_controller=controller,
    )
    qtbot.addWidget(widget_mapas)
    qtbot.addWidget(widget_imagens)
    widget_mapas.configurar_lista_mapas()
    widget_mapas.carregar_mapa(mapa)
    widget_imagens.select_image_by_name("mapa_antigo.webp")

    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_ferramentas_ciclo_vida(
        servidor=servidor,
        model=model,
        undo_stack=historico,
        workspace=workspace,
    )

    sinais_salvo: list[bool] = []
    model.croqui_salvo.connect(lambda: sinais_salvo.append(True))

    # Troca a imagem do mapa (como faz aresta_alterar_campo_imagem) e salva via MCP
    buf_novo = io.BytesIO()
    Image.new("RGB", (480, 360), color=(20, 180, 90)).save(buf_novo, format="WEBP")
    controller.alterar_campo_imagem(
        mapa,
        "caminho_imagem_mapa",
        "imagens/mapa_antigo.webp",
        None,
        "imagens/mapa_novo.webp",
        buf_novo.getvalue(),
    )

    res_salvar = _chamar(servidor, "aresta_salvar", {})
    assert res_salvar["status"] == "ok"
    assert sinais_salvo == [True]
    assert not (pasta_imagens / "mapa_antigo.webp").exists()
    assert (pasta_imagens / "mapa_novo.webp").is_file()

    # Ambos os editores refletem apenas a imagem nova sem erro
    nomes_imagens = [
        widget_imagens.list_widget.item(i).text() for i in range(widget_imagens.list_widget.count())
    ]
    assert nomes_imagens == ["mapa_novo.webp"]
    assert widget_imagens.viewer.scene().sceneRect().width() == 480.0
    cena_mapas = widget_mapas.visualizador.scene()
    assert cena_mapas is not None
    pix_itens = [it for it in cena_mapas.items() if isinstance(it, QGraphicsPixmapItem)]
    assert len(pix_itens) == 1
    assert pix_itens[0].pixmap().width() == 480
    assert pix_itens[0].pixmap().height() == 360

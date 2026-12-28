# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QPushButton, QWidget

from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
from editor.core.serializacao_util import carregar_yaml, serializar_yaml
from editor.core.storage import GerenciadorCaminhos
from editor.legacy_views.dialogo_busca_croqui import DialogoBuscaCroqui
from editor.legacy_views.tela_de_carregamento import DialogoNovoCroqui, TelaDeCarregamento
from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor


def _interagir_com_modal_ativo(parent: QWidget, acao: Callable[[QWidget], None]) -> None:
    """Aguarda a abertura de um modal filho e executa `acao`, fechando-o com segurança em caso de erro."""
    timer = QTimer(parent)
    timer.setInterval(10)

    def _verificar() -> None:
        modal = QApplication.activeModalWidget()
        if modal is not None and modal is not parent:
            timer.stop()
            try:
                acao(modal)
            except Exception:
                modal.reject()
                raise

    timer.timeout.connect(_verificar)
    timer.start()


@pytest.fixture
def storage_real(tmp_path: Path) -> GerenciadorCaminhos:
    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "editor_aresta")
    storage.inicializar_diretorios()
    return storage


def test_tela_de_carregamento_e_um_dialog(qtbot):
    tela = TelaDeCarregamento()
    qtbot.addWidget(tela)
    assert isinstance(tela, QDialog)


def test_tela_de_carregamento_tem_botoes_com_nomes_completos(qtbot):
    tela = TelaDeCarregamento()
    qtbot.addWidget(tela)

    botoes = tela.findChildren(QPushButton)
    textos_botoes = [b.text() for b in botoes]

    assert "Novo croqui" in textos_botoes
    assert "Editar croqui oficial" in textos_botoes
    assert "Importar croqui experimental" not in textos_botoes


def test_tela_de_carregamento_carrega_croquis(qtbot, storage_real: GerenciadorCaminhos):
    croquis_dir = storage_real.obter_caminho_croquis_experimentais()
    (croquis_dir / "20260501_brasil_mg_bh_curral").mkdir(parents=True, exist_ok=True)

    tela = TelaDeCarregamento(storage=storage_real)
    qtbot.addWidget(tela)

    tela.carregar_croquis()

    assert tela.lista_croquis.count() == 1
    items = []
    for i in range(tela.lista_croquis.count()):
        item = tela.lista_croquis.item(i)
        widget = tela.lista_croquis.itemWidget(item)
        items.append(widget.label_nome.text().lower())

    assert any("curral" in item for item in items)


def test_tela_de_carregamento_exibe_mensagem_vazia(qtbot, storage_real: GerenciadorCaminhos):
    tela = TelaDeCarregamento(storage=storage_real)
    qtbot.addWidget(tela)
    tela.show()

    tela.carregar_croquis()

    label_vazio = tela.findChild(QLabel, "label_historico_vazio")
    assert label_vazio is not None
    assert label_vazio.isVisible()
    assert "nenhum croqui no histórico" in label_vazio.text().lower()
    assert not tela.lista_croquis.isVisible()


def _commitar_base_oficial_git(storage_real: GerenciadorCaminhos, arquivos: dict[str, str]) -> None:
    """Inicializa `base_repo` como repositório Git real com `refs/heads/main` contendo `arquivos`."""
    import pygit2

    caminho_repo = storage_real.obter_caminho_base_repo()
    caminho_repo.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(caminho_repo), initial_head="main")
    for rel, conteudo in arquivos.items():
        destino = caminho_repo / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(conteudo, encoding="utf-8")
    repo.index.add_all()
    repo.index.write()
    tree_oid = repo.index.write_tree()
    autor = pygit2.Signature("Teste", "teste@aresta.local")
    repo.create_commit("refs/heads/main", autor, autor, "Commit oficial teste", tree_oid, [])
    repo.set_head("refs/heads/main")


def test_tela_de_carregamento_editar_oficial_sem_prompt_resumo(
    qtbot, storage_real: GerenciadorCaminhos
):
    """
    Garante que clicar em 'Editar croqui oficial' abre o DialogoBuscaCroqui com o primeiro
    item já pré-selecionado e, ao confirmar, importa o croqui diretamente sem QInputDialog.
    """
    _commitar_base_oficial_git(
        storage_real,
        {
            "database/br_mg_oficial/croqui.yaml": (
                "id: br_mg_oficial\nnome: Croqui Oficial\nultima_migracao: 5\n"
                "picos:\n  - nome: Croqui Oficial\n    estado: MG\n"
            )
        },
    )

    tela = TelaDeCarregamento(storage=storage_real, usuario="TesteUser")
    qtbot.addWidget(tela)

    def _confirmar_dialogo_busca(modal: QWidget) -> None:
        assert isinstance(modal, DialogoBuscaCroqui)
        assert modal.obter_id_selecionado() == "br_mg_oficial"
        modal.accept()

    _interagir_com_modal_ativo(tela, _confirmar_dialogo_busca)
    qtbot.mouseClick(tela.btn_oficial, Qt.MouseButton.LeftButton)

    assert tela.caminho_croqui_selecionado is not None
    assert (tela.caminho_croqui_selecionado / "database" / "croqui.yaml").is_file()
    dados_meta = carregar_yaml(
        (tela.caminho_croqui_selecionado / "croqui_experimental.yaml").read_text(encoding="utf-8")
    )
    assert "TesteUser" in dados_meta["autores"]
    assert "resumo_edicao" not in dados_meta


def test_tela_de_carregamento_abrir_historico(qtbot, storage_real: GerenciadorCaminhos):
    croquis_dir = storage_real.obter_caminho_croquis_experimentais()
    pasta_croqui = croquis_dir / "20260501_brasil_mg_bh_curral"
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    with open(pasta_croqui / "croqui_experimental.yaml", "w", encoding="utf-8") as f:
        serializar_yaml({"autores": ["Outro"]}, f)

    tela = TelaDeCarregamento(storage=storage_real, usuario="TesteUser")
    qtbot.addWidget(tela)
    tela.carregar_croquis()

    item = tela.lista_croquis.item(0)
    tela.lista_croquis.itemDoubleClicked.emit(item)

    assert tela.caminho_croqui_selecionado == pasta_croqui
    dados_meta = carregar_yaml((pasta_croqui / "croqui_experimental.yaml").read_text("utf-8"))
    assert "TesteUser" in dados_meta["autores"]


def test_tela_de_carregamento_exibe_data_edicao_sem_label_resumo(
    qtbot, storage_real: GerenciadorCaminhos
):
    croquis_dir = storage_real.obter_caminho_croquis_experimentais()
    pasta_croqui = croquis_dir / "20260501_brasil_mg_bh_curral"
    pasta_croqui.mkdir(parents=True, exist_ok=True)

    yaml_content = {
        "ultima_edicao": "2026-05-01T14:30:00Z",
        "data_criacao": "2026-05-01T10:00:00Z",
    }
    with open(pasta_croqui / "croqui_experimental.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(yaml_content, f)

    tela = TelaDeCarregamento(storage=storage_real)
    qtbot.addWidget(tela)
    tela.carregar_croquis()

    dt_utc = datetime.fromisoformat("2026-05-01T14:30:00+00:00")
    dt_local = dt_utc.astimezone()
    texto_esperado = dt_local.strftime("%d/%m/%Y %H:%M")

    item = tela.lista_croquis.item(0)
    widget = tela.lista_croquis.itemWidget(item)

    assert "Curral" in widget.label_nome.text()
    assert texto_esperado in widget.lbl_edicao.text()
    assert not hasattr(widget, "label_resumo")


def test_tela_de_carregamento_excluir_croqui(qtbot, storage_real: GerenciadorCaminhos):
    croquis_dir = storage_real.obter_caminho_croquis_experimentais()
    pasta_croqui = croquis_dir / "20260501_brasil_mg_bh_curral"
    pasta_croqui.mkdir(parents=True, exist_ok=True)

    tela = TelaDeCarregamento(storage=storage_real)
    qtbot.addWidget(tela)
    tela.carregar_croquis()

    item = tela.lista_croquis.item(0)
    widget = tela.lista_croquis.itemWidget(item)
    btn_excluir = widget.btn_excluir

    def _confirmar_exclusao(modal: QWidget) -> None:
        assert isinstance(modal, QMessageBox)
        btn_yes = modal.button(QMessageBox.StandardButton.Yes)
        assert btn_yes is not None
        btn_yes.click()

    _interagir_com_modal_ativo(tela, _confirmar_exclusao)
    qtbot.mouseClick(btn_excluir, Qt.MouseButton.LeftButton)

    assert not pasta_croqui.exists()
    assert tela.lista_croquis.count() == 0


def test_tela_de_carregamento_verifica_exaustividade_dos_dados(
    qtbot, storage_real: GerenciadorCaminhos
):
    """
    Verifica se Nome do croqui.yaml, ID e data formatada estão presentes no widget,
    sem exibir subtítulo de resumo de edição.
    """
    croquis_dir = storage_real.obter_caminho_croquis_experimentais()

    id_pasta = "20260501123000_brasil_mg_bh_popeye"
    pasta_croqui = croquis_dir / id_pasta
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    (pasta_croqui / "database").mkdir()

    with open(pasta_croqui / "database" / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml({"nome": "Pedra do Popeye", "id": "br_mg_bh_popeye_logico"}, f)

    data_iso = "2026-05-01T14:30:00Z"
    with open(pasta_croqui / "croqui_experimental.yaml", "w", encoding="utf-8") as f:
        serializar_yaml({"ultima_edicao": data_iso}, f)

    tela = TelaDeCarregamento(storage=storage_real)
    qtbot.addWidget(tela)
    tela.carregar_croquis()

    widget = tela.lista_croquis.itemWidget(tela.lista_croquis.item(0))

    assert widget.label_nome.text() == "Pedra do Popeye"
    assert not hasattr(widget, "label_resumo")
    assert widget.lbl_id.text() == f"ID: {id_pasta}"

    dt_local = datetime.fromisoformat(data_iso.replace("Z", "+00:00")).astimezone()
    data_formatada = dt_local.strftime("%d/%m/%Y %H:%M")
    assert f"Última Edição: {data_formatada}" in widget.lbl_edicao.text()


def test_tela_de_carregamento_ordenacao_historico(qtbot, storage_real: GerenciadorCaminhos):
    """Verifica se os croquis são listados em ordem decrescente de edição."""
    croquis_dir = storage_real.obter_caminho_croquis_experimentais()

    datas = [
        "2026-05-01T10:00:00Z",  # Mais antigo
        "2026-05-01T15:00:00Z",  # Mais novo
        "2026-05-01T12:00:00Z",  # Meio
    ]
    ids = ["antigo", "novo", "meio"]

    for i, data in enumerate(datas):
        pasta = croquis_dir / f"20260501_br_mg_{ids[i]}"
        pasta.mkdir(parents=True, exist_ok=True)
        with open(pasta / "croqui_experimental.yaml", "w", encoding="utf-8") as f:
            serializar_yaml({"ultima_edicao": data}, f)

    tela = TelaDeCarregamento(storage=storage_real)
    qtbot.addWidget(tela)
    tela.carregar_croquis()

    ids_na_lista = []
    for i in range(tela.lista_croquis.count()):
        widget = tela.lista_croquis.itemWidget(tela.lista_croquis.item(i))
        ids_na_lista.append(widget.lbl_id.text().split(": ")[1])

    assert ids_na_lista == ["20260501_br_mg_novo", "20260501_br_mg_meio", "20260501_br_mg_antigo"]


def test_dialogo_novo_croqui_limite_id(qtbot):
    """Verifica se o ID gerado é truncado para no máximo 100 caracteres para evitar WinError 123."""
    dialog = DialogoNovoCroqui()
    qtbot.addWidget(dialog)

    dialog.edit_pais.setText("br")
    dialog.edit_estado.setText("sp")
    dialog.edit_cidade.setText("sao bento do sapucai da serra da mantiqueira paulista")

    texto_pico_enorme = "pedra do bau queijo com suico sociedade da felicidade grande"
    dialog.edit_pico.setText(texto_pico_enorme)

    id_gerado = dialog.edit_id.text()
    assert len(id_gerado) <= 100
    assert len(id_gerado) >= 90
    assert not id_gerado.endswith("_")


def test_tela_de_carregamento_propriedades_janela(qtbot):
    """Verifica se a janela tem as propriedades de redimensionamento corretas."""
    tela = TelaDeCarregamento()
    qtbot.addWidget(tela)

    assert tela.minimumWidth() >= 650
    assert tela.minimumHeight() >= 600

    flags = tela.windowFlags()
    assert flags & Qt.WindowType.WindowMinMaxButtonsHint

    layout = tela.layout_principal
    assert layout.stretch(1) == 1
    assert layout.stretch(0) == 0


def test_tela_de_carregamento_fluxo_novo_croqui_completo(qtbot, storage_real: GerenciadorCaminhos):
    """
    Verifica se o botão 'Novo croqui' abre o diálogo de metadados e cria o croqui experimental
    sem gravar resumo_edicao.
    """
    tela = TelaDeCarregamento(storage=storage_real, usuario="TesteUser")
    qtbot.addWidget(tela)

    def _preencher_e_confirmar_novo(modal: QWidget) -> None:
        assert isinstance(modal, DialogoNovoCroqui)
        modal.edit_pico.setText("Pedra do Baú")
        modal.edit_cidade.setText("São Bento do Sapucaí")
        modal.edit_estado.setText("SP")
        modal.edit_pais.setText("BR")
        assert modal.btn_criar.isEnabled() is True
        modal.accept()

    _interagir_com_modal_ativo(tela, _preencher_e_confirmar_novo)
    qtbot.mouseClick(tela.btn_novo, Qt.MouseButton.LeftButton)

    assert tela.caminho_croqui_selecionado is not None
    croqui_yaml = tela.caminho_croqui_selecionado / "database" / "croqui.yaml"
    assert croqui_yaml.is_file()
    dados_croqui = carregar_yaml(croqui_yaml.read_text(encoding="utf-8"))
    assert dados_croqui["id"] == "br_sp_sao_bento_do_sapucai_pedra_do_bau"
    assert dados_croqui["nome"] == "Pedra do Baú"


def test_tela_de_carregamento_tem_icone_configurado(qtbot):
    """Garante que a Tela de Carregamento carrega o ícone de montanha."""
    tela = TelaDeCarregamento()
    qtbot.addWidget(tela)
    assert not tela.windowIcon().isNull()


def test_tela_de_carregamento_botao_desconectar_limpa_sessao_e_emite_sinal(qtbot):
    sessao_inicial = SessaoUsuario(
        email="renato@exemplo.com",
        nome_completo="Renato Autor",
        jwt_supabase="jwt_fake",
        token_atualizacao="refresh_fake",
        token_github=None,
    )
    gerenciador_sessao = GerenciadorSessaoFake(sessao_inicial=sessao_inicial)
    tela = TelaDeCarregamento(usuario="Renato Autor", gerenciador_sessao=gerenciador_sessao)
    qtbot.addWidget(tela)

    assert hasattr(tela, "btn_desconectar")
    assert "Renato Autor" in tela.label_usuario_logado.text()

    def _confirmar_logout(modal: QWidget) -> None:
        assert isinstance(modal, QMessageBox)
        btn_yes = modal.button(QMessageBox.StandardButton.Yes)
        assert btn_yes is not None
        btn_yes.click()

    _interagir_com_modal_ativo(tela, _confirmar_logout)
    with qtbot.waitSignal(tela.solicitar_logout, timeout=1000):
        qtbot.mouseClick(tela.btn_desconectar, Qt.MouseButton.LeftButton)

    assert gerenciador_sessao.obter_sessao() is None


def test_tela_de_carregamento_desconectar_cancelado(qtbot):
    sessao_inicial = SessaoUsuario(
        email="renato@exemplo.com",
        nome_completo="Renato Autor",
        jwt_supabase="jwt_fake",
        token_atualizacao="refresh_fake",
        token_github=None,
    )
    gerenciador_sessao = GerenciadorSessaoFake(sessao_inicial=sessao_inicial)
    tela = TelaDeCarregamento(usuario="Renato Autor", gerenciador_sessao=gerenciador_sessao)
    qtbot.addWidget(tela)

    def _cancelar_logout(modal: QWidget) -> None:
        assert isinstance(modal, QMessageBox)
        btn_no = modal.button(QMessageBox.StandardButton.No)
        assert btn_no is not None
        btn_no.click()

    _interagir_com_modal_ativo(tela, _cancelar_logout)
    qtbot.mouseClick(tela.btn_desconectar, Qt.MouseButton.LeftButton)

    assert gerenciador_sessao.obter_sessao() is not None


def test_tela_de_carregamento_alterar_nome_usuario(qtbot):
    sessao_inicial = SessaoUsuario(
        email="renato@exemplo.com",
        nome_completo="Renato Antigo",
        jwt_supabase="jwt_fake_1",
        token_atualizacao="refresh_fake_1",
        token_github=None,
    )
    gerenciador_sessao = GerenciadorSessaoFake(sessao_inicial=sessao_inicial)
    cliente_auth = ClienteAuthSupabaseFake()
    cliente_auth.usuarios_por_jwt["jwt_fake_1"] = {
        "id": "usr_fake_1",
        "email": "renato@exemplo.com",
        "user_metadata": {"autor_nome_publico": "Renato Antigo"},
    }

    tela = TelaDeCarregamento(
        usuario="Renato Antigo",
        gerenciador_sessao=gerenciador_sessao,
        cliente_auth=cliente_auth,
    )
    qtbot.addWidget(tela)

    assert hasattr(tela, "btn_alterar_nome")
    assert "Renato Antigo" in tela.label_usuario_logado.text()

    def _preencher_novo_nome(modal: QWidget) -> None:
        assert isinstance(modal, DialogoPerfilAutor)
        modal.edit_nome.setText("Tonico")
        modal.confirmar_e_fechar()

    _interagir_com_modal_ativo(tela, _preencher_novo_nome)
    qtbot.mouseClick(tela.btn_alterar_nome, Qt.MouseButton.LeftButton)

    assert tela.usuario == "Tonico"
    assert "Tonico" in tela.label_usuario_logado.text()
    sessao_salva = gerenciador_sessao.obter_sessao()
    assert sessao_salva is not None
    assert sessao_salva.nome_completo == "Tonico"
    assert (
        cliente_auth.usuarios_por_jwt["jwt_fake_1"]["user_metadata"]["autor_nome_publico"]
        == "Tonico"
    )


def test_tela_de_carregamento_estilo_define_contraste_legivel(qtbot):
    """Garante que a folha de estilo da TelaDeCarregamento define explicitamente cores de texto para botões e grupos."""
    import re

    tela = TelaDeCarregamento()
    qtbot.addWidget(tela)
    estilo = tela.styleSheet()

    assert "color:" in estilo
    assert "#grupo_acoes QPushButton" in estilo or "QGroupBox QPushButton" in estilo
    assert not re.search(r"(?m)^\s*QPushButton\s*\{", estilo), (
        "O seletor genérico QPushButton vaza para diálogos filhos"
    )


def test_tela_de_carregamento_titulo_e_icone_canal_beta(qtbot, monkeypatch):
    """Garante que a tela de carregamento adote o nome do canal Beta e seu respectivo ícone."""
    monkeypatch.setenv("ARESTA_CANAL", "beta")
    tela = TelaDeCarregamento()
    qtbot.addWidget(tela)

    assert "Beta" in tela.windowTitle()
    assert tela.windowTitle() == "Iniciar Editor Aresta (Beta)"
    assert not tela.windowIcon().isNull()
    tela.close()


def test_tela_de_carregamento_possui_botao_conectar_mcp_e_abre_croqui_via_mcp(qtbot, tmp_path):
    """
    Garante que a TelaDeCarregamento exibe o botão 'Conectar Agente de IA (MCP)...',
    inicia o servidor MCP em modo sem croqui aberto e permite abrir croqui via callback MCP.
    """
    tela = TelaDeCarregamento(diretorio_sessao_mcp=tmp_path)
    qtbot.addWidget(tela)

    assert hasattr(tela, "btn_mcp")
    assert tela.btn_mcp.text() == "Conectar Agente de IA (MCP)..."

    servidor = tela.garantir_servidor_mcp(iniciar_rede=False)
    assert servidor.croqui_aberto is False
    assert "aresta_listar_croquis" in servidor.ferramentas
    assert "aresta_criar_novo_croqui" in servidor.ferramentas

    pasta_croqui = tmp_path / "croqui_mcp_teste"
    pasta_croqui.mkdir()
    res = tela.abrir_croqui_via_mcp(pasta_croqui)
    assert res["janela_aberta"] is True
    assert tela.caminho_croqui_selecionado == pasta_croqui


def test_tela_de_carregamento_dialogo_mcp_prioriza_porta_primaria(qtbot, tmp_path):
    """Garante que ao clicar em Conectar MCP na TelaDeCarregamento a porta primária em mcp_sessao.json é exibida."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from editor.mcp.despachante import DespachanteQt
    from editor.mcp.servidor import ServidorMCP
    from editor.mcp.sessao import alocar_porta_mcp
    from editor.views.dialogos.dialogo_conexao_mcp import DialogoConexaoMcp

    porta_primaria = alocar_porta_mcp()
    servidor_primario = ServidorMCP(
        despachante=DespachanteQt(),
        porta_preferencial=porta_primaria,
        diretorio_sessao=tmp_path,
    )
    servidor_primario.iniciar()

    tela = TelaDeCarregamento(diretorio_sessao_mcp=tmp_path)
    qtbot.addWidget(tela)

    portas_exibidas: list[int] = []

    def _capturar_e_fechar() -> None:
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, DialogoConexaoMcp) and widget.isVisible():
                portas_exibidas.append(widget.porta)
                widget.btn_fechar.click()

    try:
        QTimer.singleShot(50, _capturar_e_fechar)
        tela.ao_clicar_conectar_mcp()

        assert tela.servidor_mcp is not None
        assert tela.servidor_mcp.porta != porta_primaria
        assert portas_exibidas == [porta_primaria]
    finally:
        if tela.servidor_mcp is not None:
            tela.servidor_mcp.parar()
        servidor_primario.parar()


def test_dialogo_novo_croqui_detecta_id_duplicado_e_campos_vazios(
    qtbot, storage_real: GerenciadorCaminhos
):
    """Garante que o DialogoNovoCroqui bloqueia ID já existente no histórico e limpa validação quando campos esvaziam."""
    pasta_existente = (
        storage_real.obter_caminho_croquis_experimentais() / "20260501_br_sp_sao_bento_pedra_do_bau"
    )
    pasta_existente.mkdir(parents=True, exist_ok=True)

    dialog = DialogoNovoCroqui(storage=storage_real)
    qtbot.addWidget(dialog)

    dialog.edit_pais.setText("BR")
    dialog.edit_estado.setText("SP")
    dialog.edit_cidade.setText("São Bento")
    dialog.edit_pico.setText("Pedra do Baú")

    assert dialog.btn_criar.isEnabled() is False
    assert "já existe" in dialog.lbl_validacao.text()

    dialog.edit_pico.setText("")
    assert dialog.edit_id.text() == ""
    assert dialog.btn_criar.isEnabled() is False


def test_tela_de_carregamento_sem_storage_e_metadados_invalidos(
    qtbot, storage_real: GerenciadorCaminhos
):
    """Garante resiliência ao carregar histórico sem storage, sem pasta ou com YAMLs/datas inválidos."""
    tela_sem_storage = TelaDeCarregamento(storage=None)
    qtbot.addWidget(tela_sem_storage)
    tela_sem_storage.carregar_croquis()
    qtbot.mouseClick(tela_sem_storage.btn_novo, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(tela_sem_storage.btn_oficial, Qt.MouseButton.LeftButton)
    assert tela_sem_storage.caminho_croqui_selecionado is None

    # Quando a pasta de croquis experimentais foi removida
    import shutil

    caminho_exp = storage_real.obter_caminho_croquis_experimentais()
    shutil.rmtree(caminho_exp)
    tela = TelaDeCarregamento(storage=storage_real)
    qtbot.addWidget(tela)
    assert tela.lista_croquis.count() == 0

    # Quando existem pastas com YAML corrompido ou datas malformadas
    caminho_exp.mkdir(parents=True, exist_ok=True)
    pasta_datas_invalidas = caminho_exp / "croqui_datas_invalidas"
    (pasta_datas_invalidas / "database").mkdir(parents=True)
    (pasta_datas_invalidas / "database" / "croqui.yaml").write_text(
        "[yaml_invalido", encoding="utf-8"
    )
    (pasta_datas_invalidas / "croqui_experimental.yaml").write_text(
        "data_criacao: data_invalida\nultima_edicao: outra_data_invalida\n",
        encoding="utf-8",
    )

    pasta_yaml_corrompido = caminho_exp / "croqui_yaml_corrompido"
    pasta_yaml_corrompido.mkdir(parents=True)
    (pasta_yaml_corrompido / "croqui_experimental.yaml").write_text(
        "[yaml_invalido", encoding="utf-8"
    )

    tela.carregar_croquis()
    assert tela.lista_croquis.count() == 2


def test_tela_de_carregamento_erros_ao_importar_oficial_e_abrir_item(
    qtbot, storage_real: GerenciadorCaminhos
):
    """Garante exibição de alerta de erro quando oficial falha na compilação ou histórico está corrompido."""
    _commitar_base_oficial_git(
        storage_real,
        {"database/br_mg_invalido/croqui.yaml": ":::yaml_quebrado\n[\n"},
    )

    pasta_hist = storage_real.obter_caminho_croquis_experimentais() / "20260501_hist_corrompido"
    pasta_hist.mkdir(parents=True, exist_ok=True)
    (pasta_hist / "croqui_experimental.yaml").write_text("autores: 12345\n", encoding="utf-8")

    tela = TelaDeCarregamento(storage=storage_real, usuario="TesteUser")
    qtbot.addWidget(tela)

    def _aceitar_busca_e_fechar_erro(modal: QWidget) -> None:
        assert isinstance(modal, DialogoBuscaCroqui)
        _interagir_com_modal_ativo(
            tela,
            lambda msg_box: msg_box.accept() if isinstance(msg_box, QMessageBox) else None,
        )
        modal.accept()

    _interagir_com_modal_ativo(tela, _aceitar_busca_e_fechar_erro)
    qtbot.mouseClick(tela.btn_oficial, Qt.MouseButton.LeftButton)
    assert tela.caminho_croqui_selecionado is None

    # Testar erro ao abrir item corrompido do histórico
    _interagir_com_modal_ativo(
        tela,
        lambda msg_box: msg_box.accept() if isinstance(msg_box, QMessageBox) else None,
    )
    item = tela.lista_croquis.item(0)
    tela.lista_croquis.itemDoubleClicked.emit(item)
    assert tela.caminho_croqui_selecionado is None


def test_tela_de_carregamento_alterar_nome_offline_e_dialogo_mcp(qtbot, tmp_path):
    """Garante resiliência ao alterar nome em modo offline e abertura do diálogo de conexão MCP."""
    sessao_inicial = SessaoUsuario(
        email="renato@exemplo.com",
        nome_completo="Renato Antigo",
        jwt_supabase="jwt_fake_1",
        token_atualizacao="refresh_fake_1",
        token_github=None,
    )
    gerenciador_sessao = GerenciadorSessaoFake(sessao_inicial=sessao_inicial)
    cliente_auth = ClienteAuthSupabaseFake()
    cliente_auth.modo_offline = True

    from editor.mcp.despachante import DespachanteQt
    from editor.mcp.servidor import ServidorMCP

    servidor_injetado = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    tela = TelaDeCarregamento(
        usuario="Renato Antigo",
        gerenciador_sessao=gerenciador_sessao,
        cliente_auth=cliente_auth,
        servidor_mcp=servidor_injetado,
        diretorio_sessao_mcp=tmp_path,
    )
    qtbot.addWidget(tela)

    def _preencher_nome(modal: QWidget) -> None:
        assert isinstance(modal, DialogoPerfilAutor)
        modal.edit_nome.setText("Renato Offline")
        modal.confirmar_e_fechar()

    _interagir_com_modal_ativo(tela, _preencher_nome)
    qtbot.mouseClick(tela.btn_alterar_nome, Qt.MouseButton.LeftButton)
    assert tela.usuario == "Renato Offline"

    _interagir_com_modal_ativo(tela, lambda modal: modal.accept())
    try:
        qtbot.mouseClick(tela.btn_mcp, Qt.MouseButton.LeftButton)
        assert servidor_injetado.esta_ativo is True
    finally:
        servidor_injetado.parar()


def test_tela_de_carregamento_bloqueia_e_eleva_croqui_ja_aberto_nos_tres_fluxos(
    qtbot, storage_real: GerenciadorCaminhos, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Garante que Novo, Oficial e Histórico bloqueiam e elevam croqui já aberto quando verificar_trava_croqui=True."""
    import time
    import uuid

    from editor.core.instancia_unica import encerrar_servidor_local, iniciar_trava_croqui
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    monkeypatch.setenv("ARESTA_PREFIXO_IPC", f"TelaSel_{uuid.uuid4().hex[:8]}_")

    id_novo = "br_sp_sao_bento_do_sapucai_pedra_do_bau"
    id_oficial = "br_mg_oficial_aberto"
    id_hist_aberto = "br_mg_hist_aberto"
    id_hist_livre = "br_mg_hist_livre"

    # Prepara oficial e histórico
    pasta_oficial = storage_real.obter_caminho_base_repo() / "database" / id_oficial
    pasta_oficial.mkdir(parents=True, exist_ok=True)
    (pasta_oficial / "croqui.yaml").write_text(
        f"id: {id_oficial}\nuid: {gerar_uid()}\nnome: Oficial Aberto\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n"
        "picos:\n  - nome: Pico Oficial\n    estado: MG\n",
        encoding="utf-8",
    )

    pasta_hist_aberto = storage_real.obter_caminho_croquis_experimentais() / "001_hist_aberto"
    (pasta_hist_aberto / "database").mkdir(parents=True, exist_ok=True)
    (pasta_hist_aberto / "database" / "croqui.yaml").write_text(
        f"id: {id_hist_aberto}\nuid: {gerar_uid()}\nnome: Hist Aberto\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    (pasta_hist_aberto / "croqui_experimental.yaml").write_text(
        'ultima_edicao: "2026-05-02T10:00:00Z"\n', encoding="utf-8"
    )

    pasta_hist_livre = storage_real.obter_caminho_croquis_experimentais() / "002_hist_livre"
    (pasta_hist_livre / "database").mkdir(parents=True, exist_ok=True)
    (pasta_hist_livre / "database" / "croqui.yaml").write_text(
        f"id: {id_hist_livre}\nuid: {gerar_uid()}\nnome: Hist Livre\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    (pasta_hist_livre / "croqui_experimental.yaml").write_text(
        'ultima_edicao: "2026-05-01T10:00:00Z"\n', encoding="utf-8"
    )

    ativacoes: list[str] = []
    srv_novo = iniciar_trava_croqui(id_novo, callback_ativacao=lambda: ativacoes.append(id_novo))
    srv_oficial = iniciar_trava_croqui(
        id_oficial, callback_ativacao=lambda: ativacoes.append(id_oficial)
    )
    srv_hist = iniciar_trava_croqui(
        id_hist_aberto, callback_ativacao=lambda: ativacoes.append(id_hist_aberto)
    )
    assert srv_novo is not None and srv_oficial is not None and srv_hist is not None

    tela = TelaDeCarregamento(
        storage=storage_real,
        usuario="TesteUser",
        verificar_trava_croqui=True,
    )
    qtbot.addWidget(tela)
    avisos_exibidos: list[str] = []
    modais_tratados: list[QWidget] = []
    prazo = time.monotonic() + 5.0

    timer_modais = QTimer(tela)
    timer_modais.setInterval(15)

    def _tratar_modais() -> None:
        modal = QApplication.activeModalWidget()
        if time.monotonic() > prazo:
            timer_modais.stop()
            if modal is not None and modal is not tela:
                modal.reject()
            return
        if modal is None or modal is tela or any(m is modal for m in modais_tratados):
            return
        modais_tratados.append(modal)
        if isinstance(modal, DialogoNovoCroqui):
            modal.edit_pico.setText("Pedra do Baú")
            modal.edit_cidade.setText("São Bento do Sapucaí")
            modal.edit_estado.setText("SP")
            modal.edit_pais.setText("BR")
            modal.accept()
        elif isinstance(modal, DialogoBuscaCroqui):
            modal.accept()
        elif isinstance(modal, QMessageBox):
            avisos_exibidos.append(modal.text())
            modal.accept()

    timer_modais.timeout.connect(_tratar_modais)
    timer_modais.start()

    try:
        # 1. Novo croqui bloqueado
        qtbot.mouseClick(tela.btn_novo, Qt.MouseButton.LeftButton)
        assert tela.caminho_croqui_selecionado is None

        # 2. Oficial bloqueado
        qtbot.mouseClick(tela.btn_oficial, Qt.MouseButton.LeftButton)
        assert tela.caminho_croqui_selecionado is None

        # 3. Histórico já aberto bloqueado
        tela.lista_croquis.itemDoubleClicked.emit(tela.lista_croquis.item(0))
        assert tela.caminho_croqui_selecionado is None

        assert ativacoes == [id_novo, id_oficial, id_hist_aberto]
        assert len(avisos_exibidos) == 3

        # 4. Histórico livre abre normalmente mesmo com verificar_trava_croqui=True
        tela.lista_croquis.itemDoubleClicked.emit(tela.lista_croquis.item(1))
        assert tela.caminho_croqui_selecionado == pasta_hist_livre
        assert len(avisos_exibidos) == 3
    finally:
        timer_modais.stop()
        encerrar_servidor_local(srv_novo)
        encerrar_servidor_local(srv_oficial)
        encerrar_servidor_local(srv_hist)


def test_tela_de_carregamento_exec_modal_carrega_pacote_em_qthread(
    qtbot, storage_real: GerenciadorCaminhos
) -> None:
    """Garante que durante `exec()` modal, selecionar um croqui carrega `pacote_croqui_selecionado` via QThread."""
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    pasta = storage_real.obter_caminho_croquis_experimentais() / "croqui_async_modal"
    (pasta / "database").mkdir(parents=True, exist_ok=True)
    (pasta / "database" / "croqui.yaml").write_text(
        f"id: croqui_async_modal\nuid: {gerar_uid()}\nnome: Croqui Modal Async\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    tela = TelaDeCarregamento(storage=storage_real, verificar_trava_croqui=False)
    qtbot.addWidget(tela)

    QTimer.singleShot(
        20, lambda: tela.lista_croquis.itemDoubleClicked.emit(tela.lista_croquis.item(0))
    )
    codigo = tela.exec()

    assert codigo == QDialog.DialogCode.Accepted
    assert tela.caminho_croqui_selecionado == pasta
    assert tela.pacote_croqui_selecionado is not None
    assert tela.pacote_croqui_selecionado.croqui_data["nome"] == "Croqui Modal Async"

    # Cenário de erro assíncrono durante exec() modal exibe QMessageBox.critical e reabilita a lista
    pasta_ruim = storage_real.obter_caminho_croquis_experimentais() / "croqui_ruim_modal"
    (pasta_ruim / "database").mkdir(parents=True, exist_ok=True)
    (pasta_ruim / "database" / "croqui.yaml").write_text(": [yaml_invalido", encoding="utf-8")

    tela_erro = TelaDeCarregamento(storage=storage_real, verificar_trava_croqui=False)
    qtbot.addWidget(tela_erro)
    erros_vistos: list[str] = []

    timer_err = QTimer(tela_erro)
    timer_err.setInterval(15)

    def _fechar_erro() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox):
            erros_vistos.append(modal.text())
            timer_err.stop()
            modal.accept()
            tela_erro.reject()

    timer_err.timeout.connect(_fechar_erro)
    timer_err.start()

    idx_ruim = next(
        i
        for i in range(tela_erro.lista_croquis.count())
        if Path(tela_erro.lista_croquis.item(i).data(Qt.ItemDataRole.UserRole)) == pasta_ruim
    )
    QTimer.singleShot(
        20,
        lambda: tela_erro.lista_croquis.itemDoubleClicked.emit(
            tela_erro.lista_croquis.item(idx_ruim)
        ),
    )
    assert tela_erro.exec() == QDialog.DialogCode.Rejected
    assert len(erros_vistos) == 1
    assert tela_erro.lista_croquis.isEnabled() is True


def test_tela_de_carregamento_criar_com_ia_anexa_pdf_e_limpa_cwd_ao_cancelar(
    qtbot, storage_real: GerenciadorCaminhos, tmp_path: Path
) -> None:
    """
    Valida o botão 'Criar croqui com IA / a partir de PDF' na TelaDeCarregamento:
    1. Abre o chat ACP integrado conectado ao ServidorMCP da tela de abertura.
    2. Permite anexar PDF na pasta isolada da sessão.
    3. Ao cancelar (`reject()`), encerra a sessão ACP e apaga o diretório temporário `cwd`.
    """
    from editor.ia.catalogo_acp import ComandoAgenteResolvido, GestorCatalogoAcp
    from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
    from editor.ia.preferencias_ia import RepositorioPreferenciasIa
    from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake, RegistroAcpFake
    from editor.ia.servidor_acp_fake import AcaoPromptFake, ServidorAcpFake

    dir_ia = tmp_path / "dados_ia_tela"
    gerenciador = GerenciadorAgenteIa(
        catalogo=GestorCatalogoAcp(
            diretorio_base=dir_ia,
            cliente_http=RegistroAcpFake(),
            ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
        ),
        repositorio_preferencias=RepositorioPreferenciasIa(diretorio_base=dir_ia),
        fabrica_conexao=ServidorAcpFake(
            acoes_prompt=[AcaoPromptFake(chunks_texto=["PDF recebido!"])]
        ).fabrica_conexao,
    )
    gerenciador.conectar_agente(
        ComandoAgenteResolvido(
            agente_id="antigravity-acp",
            nome_exibicao="Google Antigravity",
            comando="agy",
            args=["acp"],
        )
    )
    qtbot.waitUntil(lambda: gerenciador.esta_conectado, timeout=3000)

    from editor.core.flags_experimentais import FlagsExperimentais

    # Por padrão (acp=False), botão Criar com IA fica oculto e o botão MCP continua visível
    tela_padrao = TelaDeCarregamento(
        storage=storage_real,
        diretorio_sessao_mcp=tmp_path / "mcp_tela_padrao",
        gerenciador_agente_ia=gerenciador,
    )
    qtbot.addWidget(tela_padrao)
    assert tela_padrao.btn_criar_com_ia.isHidden() is True
    assert tela_padrao.btn_mcp.isHidden() is False
    assert tela_padrao.ao_clicar_criar_com_ia(iniciar_rede_mcp=False) is None
    assert tela_padrao.painel_agente_ia is None
    tela_padrao.close()

    tela = TelaDeCarregamento(
        storage=storage_real,
        diretorio_sessao_mcp=tmp_path / "mcp_tela",
        gerenciador_agente_ia=gerenciador,
        flags_experimentais=FlagsExperimentais(acp=True),
    )
    qtbot.addWidget(tela)
    tela.show()

    try:
        # Sob --habilitar-acp=True: 3 botões legíveis sem truncamento (btn_mcp oculto; IA é toggle checkable)
        assert tela.btn_criar_com_ia.isHidden() is False
        assert tela.btn_mcp.isHidden() is True
        assert tela.btn_criar_com_ia.text() == "Assistente de IA"
        assert tela.btn_criar_com_ia.isCheckable() is True
        assert not tela.btn_criar_com_ia.icon().isNull()
        assert tela.btn_criar_com_ia.isChecked() is False

        qtbot.wait(20)
        for botao in (tela.btn_novo, tela.btn_oficial, tela.btn_criar_com_ia):
            assert botao.width() >= botao.sizeHint().width()

        largura_inicial = tela.width()

        # 1º clique: abre o painel lateral unificado (ACP + MCP), expande a janela e marca o toggle
        painel = tela.ao_clicar_criar_com_ia(iniciar_rede_mcp=False)
        assert not tela.container_agente_ia.isHidden()
        assert tela.btn_criar_com_ia.isChecked() is True
        assert tela.width() >= 1120
        assert painel is not None

        qtbot.waitUntil(
            lambda: gerenciador.obter_sessao_janela(tela._chave_sessao_ia) is not None,
            timeout=3000,
        )
        sessao = gerenciador.obter_sessao_janela(tela._chave_sessao_ia)
        assert sessao is not None
        pdf_teste = tmp_path / "setor_novo.pdf"
        pdf_teste.write_bytes(b"%PDF-1.4")
        anexo = gerenciador.anexar_arquivo(tela._chave_sessao_ia, pdf_teste)
        assert anexo.is_file()
        cwd_tela = sessao.pasta_isolada.caminho

        # 2º clique: oculta a aba lateral, restaura a largura anterior e mantém a sessão ACP viva em memória
        tela.ao_clicar_criar_com_ia(iniciar_rede_mcp=False)
        assert tela.container_agente_ia.isHidden() is True
        assert tela.btn_criar_com_ia.isChecked() is False
        assert tela.width() == largura_inicial
        assert gerenciador.obter_sessao_janela(tela._chave_sessao_ia) is sessao

        # 3º clique: reabre com a mesma sessão preservada e permite alternar para o modo MCP embutido
        tela.ao_clicar_criar_com_ia(iniciar_rede_mcp=False)
        assert tela.container_agente_ia.isHidden() is False
        assert tela.btn_criar_com_ia.isChecked() is True
        painel.btn_modo_mcp.click()
        assert painel.paginas_modo.currentIndex() == 1
        assert "http://127.0.0.1:" in painel.widget_conexao_mcp.edit_url.text()

        # Cancelar sem abrir croqui limpa a sessão e a pasta isolada
        tela.reject()
        assert not cwd_tela.exists()
        assert gerenciador.obter_sessao_janela(tela._chave_sessao_ia) is None
    finally:
        gerenciador.encerrar()


def test_tela_de_carregamento_bloqueia_importar_oficial_quando_base_incompativel(
    qtbot, tmp_path
) -> None:
    """Quando base_incompativel=True ou oficial está em schema futuro, exibe aviso claro mantendo rascunhos acessíveis."""
    from scripts.migrador import obter_ultima_versao_migracao

    storage_real = GerenciadorCaminhos()
    storage_real.obter_diretorio_base = lambda: tmp_path / "app_base_incomp"  # type: ignore[method-assign]
    storage_real.inicializar_diretorios()

    tela = TelaDeCarregamento(storage=storage_real, base_incompativel=True)
    qtbot.addWidget(tela)

    mensagens: list[tuple[str, str]] = []

    def _fechar_modal(modal: QWidget) -> None:
        if isinstance(modal, QMessageBox):
            mensagens.append((modal.windowTitle(), modal.text()))
            modal.accept()

    _interagir_com_modal_ativo(tela, _fechar_modal)
    tela.ao_clicar_oficial()

    assert len(mensagens) == 1
    assert "atualize o Aresta Editor" in mensagens[0][1]
    assert "rascunhos locais" in mensagens[0][1]
    assert tela.caminho_croqui_selecionado is None
    tela.close()

    # Também cobre ErroSchemaIncompativel ao selecionar oficial em schema futuro
    versao_futura = obter_ultima_versao_migracao() + 4
    _commitar_base_oficial_git(
        storage_real,
        {
            "database/br_mg_futuro/croqui.yaml": (
                f"id: br_mg_futuro\nnome: Futuro\nultima_migracao: {versao_futura}\n"
            )
        },
    )
    tela2 = TelaDeCarregamento(storage=storage_real, base_incompativel=False)
    qtbot.addWidget(tela2)
    mensagens2: list[tuple[str, str]] = []

    def _aceitar_busca_e_capturar_aviso(modal: QWidget) -> None:
        assert isinstance(modal, DialogoBuscaCroqui)

        def _fechar_aviso(aviso_modal: QWidget) -> None:
            if isinstance(aviso_modal, QMessageBox):
                mensagens2.append((aviso_modal.windowTitle(), aviso_modal.text()))
                aviso_modal.accept()

        _interagir_com_modal_ativo(tela2, _fechar_aviso)
        modal.accept()

    _interagir_com_modal_ativo(tela2, _aceitar_busca_e_capturar_aviso)
    tela2.ao_clicar_oficial()
    assert len(mensagens2) == 1
    assert "Atualize o Aresta Editor" in mensagens2[0][1]
    assert str(versao_futura) in mensagens2[0][1]
    assert tela2.caminho_croqui_selecionado is None
    tela2.close()


def test_tela_de_carregamento_instancia_gerenciador_ia_proprio_e_resolve_uid_perfil(
    qtbot, tmp_path
) -> None:
    """
    Cobre criação/encerramento de GerenciadorAgenteIa próprio (via storage e diretorio_sessao_mcp),
    callback MCP do botão do painel IA, closeEvent e resolução de user_id ausente ao alterar perfil.
    """
    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.core.flags_experimentais import FlagsExperimentais
    from editor.core.gerenciador_sessao import SessaoUsuario
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor

    # 1. Criação de GerenciadorAgenteIa próprio a partir de storage + encerramento via close()
    storage_real = GerenciadorCaminhos()
    storage_real.obter_diretorio_base = lambda: tmp_path / "app_ia_proprio"  # type: ignore[method-assign]
    storage_real.inicializar_diretorios()

    tela_ia_storage = TelaDeCarregamento(
        storage=storage_real,
        flags_experimentais=FlagsExperimentais(acp=True),
        carregar_catalogo_ia_automatico=False,
    )
    qtbot.addWidget(tela_ia_storage)
    painel = tela_ia_storage.ao_clicar_criar_com_ia(iniciar_rede_mcp=False)
    assert painel is not None
    assert tela_ia_storage._gerenciador_agente_ia_proprio is True
    # Aciona botão de modo MCP no painel (dispara _garantir_servidor_mcp_para_painel_ia)
    painel.btn_modo_mcp.click()
    assert painel.paginas_modo.currentIndex() == 1
    # Também testa o clique pelo botão principal da toolbar e o closeEvent via show()+close()
    tela_ia_storage.show()
    tela_ia_storage.btn_criar_com_ia.click()
    assert tela_ia_storage.container_agente_ia.isHidden() is True
    tela_ia_storage.close()

    # 2. Criação de GerenciadorAgenteIa próprio usando diretorio_sessao_mcp quando storage=None + handoff via MCP
    tela_ia_dir = TelaDeCarregamento(
        storage=None,
        diretorio_sessao_mcp=tmp_path / "dir_mcp_ia",
        flags_experimentais=FlagsExperimentais(acp=True),
        carregar_catalogo_ia_automatico=False,
    )
    qtbot.addWidget(tela_ia_dir)
    painel2 = tela_ia_dir.ao_clicar_criar_com_ia(iniciar_rede_mcp=False)
    assert painel2 is not None
    pasta_mcp = tmp_path / "croqui_handoff_mcp"
    pasta_mcp.mkdir()
    assert tela_ia_dir.abrir_croqui_via_mcp(pasta_mcp) == {"janela_aberta": True}
    tela_ia_dir.close()

    # 3. Alterar nome quando sessao.user_id está vazio busca uid via cliente_auth.obter_usuario_atual
    cliente_auth = ClienteAuthSupabaseFake(nome_autor_inicial="Antigo Nome")
    cliente_auth.solicitar_codigo_otp("escalador@teste.com")
    dados_auth = cliente_auth.verificar_codigo_otp("escalador@teste.com", "123456")
    sessao_sem_uid = SessaoUsuario(
        email="escalador@teste.com",
        nome_completo="Antigo Nome",
        jwt_supabase=str(dados_auth["access_token"]),
        token_atualizacao=str(dados_auth["refresh_token"]),
        user_id="",
    )
    ger_sessao = GerenciadorSessaoFake(sessao_inicial=sessao_sem_uid)
    tela_perfil = TelaDeCarregamento(
        storage=None,
        usuario="Antigo Nome",
        gerenciador_sessao=ger_sessao,
        cliente_auth=cliente_auth,
    )
    qtbot.addWidget(tela_perfil)

    def _confirmar_perfil(modal: QWidget) -> None:
        assert isinstance(modal, DialogoPerfilAutor)
        modal.edit_nome.setText("Novo Nome Público")
        modal.usar_avatar_padrao()
        modal.confirmar_e_fechar()

    _interagir_com_modal_ativo(tela_perfil, _confirmar_perfil)
    tela_perfil.ao_clicar_alterar_nome()

    sessao_pos = ger_sessao.obter_sessao()
    assert sessao_pos is not None
    assert sessao_pos.nome_completo == "Novo Nome Público"
    assert sessao_pos.user_id != ""
    tela_perfil.close()

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors


import pytest
from PySide6.QtWidgets import QApplication

from editor.core.serializacao_util import carregar_yaml, serializar_yaml
from editor.legacy_views.area_principal import JanelaPrincipal


def _get_id(obj):
    return obj.obter_id_nativo() if hasattr(obj, "obter_id_nativo") else id(obj)


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_salvar_croqui_extrai_arquivos_wrapper(tmp_path, qapp):
    # Setup database dir and croqui.yaml
    db_path = tmp_path / "database"
    db_path.mkdir(parents=True)

    croqui_yaml = {
        "id": "test_croqui",
        "nome": "Test Croqui",
        "picos": [
            {
                "id": "pico_1",
                "nome": "Pico 1",
                "setores_ou_grupos": [{"setor": {"conteudo": {"nome": "Setor Novo"}}}],
            }
        ],
    }
    with open(db_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    from editor.core.workspace import ExperimentalWorkspace

    janela = JanelaPrincipal(workspace=ExperimentalWorkspace(tmp_path))

    # We must explicitly set the croqui_msg on the editor_dados mock
    # to test the extraction logic, or trigger _extrair_arquivos_externos.
    from google.protobuf.json_format import ParseDict

    from aresta_api.proto.generated.croqui_pb2 import Croqui

    croqui_msg = ParseDict(croqui_yaml, Croqui(), ignore_unknown_fields=True)
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel

    janela.croqui_model = CroquiModel(croqui_msg)
    janela.croqui_controller = CroquiController(janela.croqui_model, janela.historico.obter_pilha())
    janela.pagina_dados.carregar_dados(janela.croqui_model, janela.croqui_controller)

    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    janela.salvamento_finalizado.connect(loop.quit)
    janela.salvar_croqui()
    QTimer.singleShot(5000, loop.quit)
    loop.exec()

    with open(db_path / "croqui.yaml", encoding="utf-8") as f:
        saved_yaml = carregar_yaml(f)

    setor_saved = saved_yaml["picos"][0]["setores_ou_grupos"][0]["setor"]
    assert "conteudo" not in setor_saved
    assert "caminho" in setor_saved
    assert setor_saved["caminho"] == "setor_novo.md"

    assert (db_path / "setor_novo.md").exists()


def test_carregar_croqui_carrega_conteudos_externos(tmp_path, qapp):
    db_path = tmp_path / "database"
    db_path.mkdir(parents=True)

    # 1. Escreve arquivo do setor com frontmatter e corpo
    setor_content = """---
nome: Setor de Teste
amigavel_a_criancas: true
---
Descrição detalhada do setor de teste.
"""
    with open(db_path / "setor_teste.md", "w", encoding="utf-8") as f:
        f.write(setor_content)

    # 2. Escreve arquivo de seção textual (doc_capa.md)
    capa_content = """---
mapas:
- caminho_imagem_mapa: imagens/mapa.webp
  largura_mapa: 100
  altura_mapa: 100
  pontos_de_interesse:
  - id: '1'
    label: Via 1
    box:
      x: 10
      y: 10
      comprimento: 20
      largura: 20
---
# Capa Principal
Texto da capa do croqui.
"""
    with open(db_path / "doc_capa.md", "w", encoding="utf-8") as f:
        f.write(capa_content)

    # 3. Escreve croqui.yaml referenciando os caminhos
    croqui_yaml = {
        "id": "test_croqui",
        "nome": "Test Croqui",
        "botoes": [
            {"texto": "Capa Principal", "destino": {"secao_textual": {"caminho": "doc_capa.md"}}}
        ],
        "picos": [
            {
                "id": "pico_1",
                "nome": "Pico 1",
                "setores_ou_grupos": [{"setor": {"caminho": "setor_teste.md"}}],
            }
        ],
    }
    with open(db_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    from editor.core.workspace import ExperimentalWorkspace

    janela = JanelaPrincipal(workspace=ExperimentalWorkspace(tmp_path))
    janela.carregar_croqui()

    croqui_msg = janela.pagina_dados.editor_dados.croqui

    # Verifica resolução em memória do Markdown
    assert "Capa Principal" in croqui_msg.botoes[0].destino.secao_textual.conteudo

    # Verifica resolução em memória do Setor
    setor_msg = croqui_msg.picos[0].setores_ou_grupos[0].setor.conteudo
    assert setor_msg.nome == "Setor de Teste"
    assert "Descrição detalhada" in setor_msg.descricao

    # Verifica que os mapeamentos de nomes de arquivo foram povoados usando as extensions
    from aresta_api.proto.generated import croqui_pb2

    assert (
        croqui_msg.botoes[0]
        .destino.secao_textual.Extensions[croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo]
        .caminho_novo
        == "doc_capa.md"
    )

    assert (
        croqui_msg.picos[0]
        .setores_ou_grupos[0]
        .setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo]
        .caminho_novo
        == "setor_teste.md"
    )


def test_salvar_croqui_com_renomeacao_de_arquivos(tmp_path, qapp):
    db_path = tmp_path / "database"
    db_path.mkdir(parents=True)

    # Escreve arquivo original do setor
    setor_content = """---
nome: Setor de Teste
---
Corpo original.
"""
    with open(db_path / "setor_teste.md", "w", encoding="utf-8") as f:
        f.write(setor_content)

    croqui_yaml = {
        "id": "test_croqui",
        "nome": "Test Croqui",
        "picos": [
            {
                "id": "pico_1",
                "nome": "Pico 1",
                "setores_ou_grupos": [{"setor": {"caminho": "setor_teste.md"}}],
            }
        ],
    }
    with open(db_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    from editor.core.workspace import ExperimentalWorkspace

    janela = JanelaPrincipal(workspace=ExperimentalWorkspace(tmp_path))
    janela.carregar_croqui()

    croqui_msg = janela.pagina_dados.editor_dados.croqui
    setor_msg = croqui_msg.picos[0].setores_ou_grupos[0].setor.conteudo

    # Renomeia o arquivo na extension usando CmdAlterarCampo
    from aresta_api.proto.generated import croqui_pb2
    from editor.commands.comandos_protobuf import CmdAlterarCampo

    wrapper = croqui_msg.picos[0].setores_ou_grupos[0].setor
    ext_desc = croqui_pb2.ArquivoSetor.ext_metadados_arquivo

    cmd = CmdAlterarCampo(
        janela.croqui_model,
        wrapper,
        "caminho_novo",
        "setor_novo.md",
        field_ext=ext_desc,
    )
    janela.croqui_controller.undo_stack.push(cmd)

    # Salva
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    janela.salvamento_finalizado.connect(loop.quit)
    janela.salvar_croqui()
    QTimer.singleShot(5000, loop.quit)
    loop.exec()

    # O arquivo antigo deve ter sido excluído e o novo deve ter sido criado
    assert not (db_path / "setor_teste.md").exists()
    assert (db_path / "setor_novo.md").exists()

    # O YAML do croqui deve estar apontando para o novo caminho
    with open(db_path / "croqui.yaml", encoding="utf-8") as f:
        saved_yaml = carregar_yaml(f)
    assert saved_yaml["picos"][0]["setores_ou_grupos"][0]["setor"]["caminho"] == "setor_novo.md"

    # Em memória, a mensagem ativa continua intacta
    assert croqui_msg.picos[0].setores_ou_grupos[0].setor.conteudo.nome == "Setor de Teste"


def test_carregamento_aplica_migracoes_automaticamente(tmp_path, qapp):
    db_path = tmp_path / "database"
    db_path.mkdir(parents=True)

    # 1. Escreve arquivo de seção textual (doc_capa.md)
    capa_content = """---
mapas:
- caminho_imagem_mapa: imagens/mapa.webp
  largura_mapa: 100
  altura_mapa: 100
  pontos_de_interesse:
  - id: '1'
    label: Via 1
    box:
      x: 10
      y: 10
      comprimento: 20
      largura: 20
---
# Capa Principal
Texto da capa do croqui.
"""
    with open(db_path / "doc_capa.md", "w", encoding="utf-8") as f:
        f.write(capa_content)

    # 2. Escreve croqui.yaml legada (sem ultima_migracao, com secoes_textuais)
    croqui_yaml = {
        "id": "legacy_croqui",
        "nome": "Legacy Croqui",
        "secoes_textuais": [{"titulo": "Capa Principal", "caminho": "doc_capa.md"}],
    }
    with open(db_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    # 3. Abre a janela e carrega o croqui
    from editor.core.workspace import ExperimentalWorkspace

    janela = JanelaPrincipal(workspace=ExperimentalWorkspace(tmp_path))
    janela.carregar_croqui()

    # 4. Verifica se os dados em memória e no arquivo foram migrados com sucesso
    croqui_msg = janela.pagina_dados.editor_dados.croqui
    assert len(croqui_msg.botoes) == 1
    assert croqui_msg.botoes[0].texto == "Capa Principal"
    assert "Capa Principal" in croqui_msg.botoes[0].destino.secao_textual.conteudo

    with open(db_path / "croqui.yaml", encoding="utf-8") as f:
        dados_yaml = carregar_yaml(f)
    assert "secoes_textuais" not in dados_yaml
    assert "botoes" in dados_yaml
    assert dados_yaml["ultima_migracao"] >= 1


def test_carregar_croqui_experimental_aplica_migracao_5(tmp_path, qapp):
    """Garante que JanelaPrincipal.carregar_croqui roda a migração 5 gerando UIDs e rotulos."""
    from editor.core.workspace import ExperimentalWorkspace
    from scripts.gerenciar_uids_lib import validar_uid

    db_path = tmp_path / "database"
    db_path.mkdir(parents=True)

    croqui_yaml = {
        "id": "croqui_legado",
        "nome": "Croqui Legado",
        "ultima_migracao": 4,
    }
    with open(db_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    janela = JanelaPrincipal(workspace=ExperimentalWorkspace(tmp_path))
    janela.carregar_croqui()

    with open(db_path / "croqui.yaml", encoding="utf-8") as f:
        dados_salvos = carregar_yaml(f)

    from scripts.migrador import obter_ultima_versao_migracao

    assert dados_salvos.get("ultima_migracao") == obter_ultima_versao_migracao()
    assert "uid" in dados_salvos
    assert validar_uid(dados_salvos["uid"]) is True


def test_e2e_selecao_mapa_por_node_path(tmp_path, qapp):
    db_path = tmp_path / "database"
    db_path.mkdir(parents=True)
    croqui_yaml = {
        "picos": [
            {
                "setores_ou_grupos": [
                    {
                        "setor": {
                            "conteudo": {
                                "mapas": [
                                    {"caminho_imagem_mapa": "mapa_1.webp"},
                                    {"caminho_imagem_mapa": "mapa_2.webp"},
                                ]
                            }
                        }
                    }
                ]
            }
        ]
    }
    with open(db_path / "croqui.yaml", "w", encoding="utf-8") as fw:
        serializar_yaml(croqui_yaml, fw)
    from editor.core.workspace import ExperimentalWorkspace

    janela = JanelaPrincipal(workspace=ExperimentalWorkspace(tmp_path))
    janela.carregar_croqui()
    janela.pagina_mapas.garantir_editor_criado()
    assert janela.pagina_mapas.editor is not None
    list_widget = janela.pagina_mapas.editor.list_widget
    uri = "page:mapas/node:Croqui/expando:picos/item:0/expando:setores_ou_grupos/item:0/node:Setor/expando:mapas/item:1"

    janela.stack.setCurrentIndex(0)
    janela.croqui_model.notificar_foco_requisitado(uri)
    assert janela.stack.currentIndex() == 3
    item_selecionado = list_widget.currentItem()
    assert item_selecionado is not None
    assert item_selecionado.text() == "mapa_2.webp"
    assert janela.pagina_mapas.editor.dados_atuais["mapa_idx"] == 1


def test_salvar_croqui_duas_vezes_preserva_base_navegacao_e_foto_marco(tmp_path, qapp):
    """
    Regressão E2E: garante que após baixar Base OSM + Relevo (base_navegacao.yaml) e anexar
    foto em MarcoNavegacao, salvar o croqui múltiplas vezes consecutivas NÃO apaga
    base_navegacao.yaml nem a foto do marco como falsos órfãos.
    """
    from PIL import Image
    from PySide6.QtCore import QEventLoop, QTimer

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.navegacao_controller import NavegacaoController
    from editor.core.workspace import ExperimentalWorkspace

    db_path = tmp_path / "database"
    (db_path / "imagens").mkdir(parents=True)
    Image.new("RGB", (24, 24), (10, 90, 180)).save(
        db_path / "imagens" / "marco_ref.webp", format="WEBP"
    )

    croqui_yaml = {
        "id": "br_mg_igarape_e2e_nav",
        "nome": "Pedra Grande E2E",
        "picos": [
            {
                "nome": "Pedra Grande",
                "cidade": "Igarapé",
                "estado": "MG",
                "localizacao": {"latitude": -200800000, "longitude": -443200000},
            }
        ],
    }
    with open(db_path / "croqui.yaml", "w", encoding="utf-8") as fw:
        serializar_yaml(croqui_yaml, fw)

    janela = JanelaPrincipal(workspace=ExperimentalWorkspace(tmp_path))
    janela.carregar_croqui()
    assert janela.croqui_model is not None

    nav_ctrl = NavegacaoController(janela.croqui_model, janela.historico.obter_pilha())
    nav_ctrl.adicionar_trecho(
        0, [(-200800000, -443200000), (-200805000, -443205000)], nome="Trilha 1"
    )
    nav_ctrl.adicionar_marco(
        0,
        (-200802000, -443202000),
        titulo="Marco Foto",
        caminho_foto="imagens/marco_ref.webp",
    )
    base = croqui_pb2.BaseContextoVetorial(versao=1)
    base.envelope.min_latitude_e7 = -200810000
    base.envelope.min_longitude_e7 = -443210000
    base.envelope.max_latitude_e7 = -200790000
    base.envelope.max_longitude_e7 = -443190000
    base.curvas_nivel.add(
        cota_metros=1180,
        mestra=True,
        lat_inicial_e7=-200800000,
        lon_inicial_e7=-443200000,
        deltas_lat_lon_e7=[1000, 1000],
    )
    nav_ctrl.aplicar_base_vetorial_sincronizada(0, base)

    def _salvar_e_aguardar() -> None:
        loop = QEventLoop()
        janela.salvamento_finalizado.connect(loop.quit)
        janela.salvar_croqui()
        QTimer.singleShot(8000, loop.quit)
        loop.exec()
        janela.salvamento_finalizado.disconnect(loop.quit)

    # 1º Salvamento: cria mapa_navegacao.yaml e base_navegacao.yaml no disco
    _salvar_e_aguardar()
    assert (db_path / "base_navegacao.yaml").is_file()
    assert (db_path / "imagens" / "marco_ref.webp").is_file()

    # 2º Salvamento após nova edição na navegação: base_navegacao.yaml DEVE permanecer vivo!
    nav_ctrl_2 = NavegacaoController(janela.croqui_model, janela.historico.obter_pilha())
    nav_ctrl_2.alterar_propriedades_trecho(0, 0, nome="Trilha Editada")
    _salvar_e_aguardar()

    assert (db_path / "base_navegacao.yaml").is_file()
    assert (db_path / "imagens" / "marco_ref.webp").is_file()
    ro = janela.croqui_model.obter_croqui_readonly()
    assert ro.picos[0].mapa_navegacao.conteudo.base_vetorial.WhichOneof("arquivo") == "conteudo"
    assert len(ro.picos[0].mapa_navegacao.conteudo.base_vetorial.conteudo.curvas_nivel) == 1

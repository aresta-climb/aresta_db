# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated.croqui_pb2 import Croqui, Patrocinador
from editor.controllers.croqui_controller import CroquiController
from editor.models.croqui_model import CroquiModel
from editor.models.referencias_util import resolver_caminho_referencia


def test_croqui_controller_alterar_primitivo(qapp):
    croqui = Croqui(nome="Antigo")
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy = model.obter_croqui_readonly()

    # A view despacha a intenção
    controller.alterar_primitivo(proxy, "nome", "Antigo", "Novo")

    # O Controller deve ter empurrado um comando, e o comando já rodou redo()
    assert proxy.nome == "Novo"
    assert undo_stack.count() == 1

    # Desfazendo a ação
    undo_stack.undo()
    assert proxy.nome == "Antigo"

    controller.set_contexto("page:dados")
    assert controller.contexto_atual_path == "page:dados"


def test_croqui_controller_adicionar_repeated(qapp):
    from editor.commands.comandos_protobuf import CmdMacro

    croqui = Croqui()
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy = model.obter_croqui_readonly()

    patrocinador = Patrocinador(nome="Novo Patrocinador")
    controller.adicionar_repeated(proxy, "patrocinadores", 0, patrocinador)

    assert len(proxy.patrocinadores) == 1
    assert proxy.patrocinadores[0].nome == "Novo Patrocinador"

    undo_stack.undo()
    assert len(proxy.patrocinadores) == 0

    # adicionar_multiplos_repeated: lista vazia não empilha, 1 item empilha direto, N itens empilham CmdMacro
    controller.adicionar_multiplos_repeated(proxy, "creditos", 0, [])
    assert undo_stack.index() == 0

    controller.adicionar_multiplos_repeated(proxy, "creditos", 0, ["Autor Único"])
    assert undo_stack.count() == 1
    assert list(proxy.creditos) == ["Autor Único"]
    undo_stack.undo()
    assert list(proxy.creditos) == []

    controller.adicionar_multiplos_repeated(proxy, "creditos", 0, ["Autor 1", "Autor 2", "Autor 3"])
    assert undo_stack.count() == 1
    assert isinstance(undo_stack.command(0), CmdMacro)
    assert list(proxy.creditos) == ["Autor 1", "Autor 2", "Autor 3"]
    undo_stack.undo()
    assert list(proxy.creditos) == []


def test_croqui_controller_remover_repeated(qapp):
    croqui = Croqui()
    croqui.patrocinadores.add(nome="A Remover")
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy = model.obter_croqui_readonly()

    item_removido = proxy.patrocinadores[0]
    controller.remover_repeated(proxy, "patrocinadores", 0, item_removido)

    assert len(proxy.patrocinadores) == 0

    undo_stack.undo()
    assert len(proxy.patrocinadores) == 1
    assert proxy.patrocinadores[0].nome == "A Remover"


def test_croqui_controller_remover_repeated_com_imagens_em_memoria(qapp):
    from aresta_api.proto.generated import croqui_pb2

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor Sul"
    mapa = setor.mapas.add()
    mapa.caminho_imagem_mapa = "imagens/setor_sul_p0.webp"

    model = CroquiModel(croqui)
    model.definir_imagem_memoria("imagens/setor_sul_p0.webp", b"conteudo_bytes")
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy_setor = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
    mapa_removido = proxy_setor.mapas[0]

    controller.remover_repeated(proxy_setor, "mapas", 0, mapa_removido)

    assert len(proxy_setor.mapas) == 0
    assert "imagens/setor_sul_p0.webp" not in model.obter_imagens_em_memoria()

    undo_stack.undo()
    assert len(proxy_setor.mapas) == 1
    assert "imagens/setor_sul_p0.webp" in model.obter_imagens_em_memoria()
    assert model.obter_bytes_imagem("imagens/setor_sul_p0.webp") == b"conteudo_bytes"


def test_croqui_controller_alterar_oneof(qapp):
    from aresta_api.proto.generated.croqui_pb2 import ArquivoGrupo, ArquivoSetor

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.setor.caminho = "Setor"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy = model.obter_croqui_readonly()
    proxy_sg = proxy.setores_ou_grupos[0]

    novo_grupo = ArquivoGrupo()
    novo_grupo.caminho = "Grupo"

    arq_grupo = ArquivoGrupo()
    arq_grupo.caminho = "Grupo"

    arq_setor = ArquivoSetor()
    arq_setor.caminho = "Setor"

    controller.alterar_oneof(proxy_sg, "tipo", "setor", arq_setor, "grupo", arq_grupo)

    assert proxy_sg.WhichOneof("tipo") == "grupo"
    assert proxy_sg.grupo.caminho == "Grupo"

    undo_stack.undo()
    assert proxy_sg.WhichOneof("tipo") == "setor"
    assert proxy_sg.setor.caminho == "Setor"


def test_croqui_controller_mover_repeated_para_cima(qapp):
    croqui = Croqui()
    croqui.creditos.extend(["Renato", "Silva"])
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    proxy = model.obter_croqui_readonly()

    controller.mover_repeated_para_cima(proxy, "creditos", 0)
    assert undo_stack.count() == 0
    assert list(proxy.creditos) == ["Renato", "Silva"]

    controller.mover_repeated_para_cima(proxy, "creditos", 1)
    assert undo_stack.count() == 1
    assert list(proxy.creditos) == ["Silva", "Renato"]

    undo_stack.undo()
    assert list(proxy.creditos) == ["Renato", "Silva"]


def test_croqui_controller_alterar_metadados_caminho_novo(qapp):
    from aresta_api.proto.generated.croqui_pb2 import ArquivoSetor

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy = model.obter_croqui_readonly()
    proxy_setor = proxy.setores_ou_grupos[0].setor

    controller.alterar_metadados_caminho_novo(
        proxy_setor, ArquivoSetor.ext_metadados_arquivo, "", "novo_caminho.md"
    )

    assert proxy_setor.HasExtension(ArquivoSetor.ext_metadados_arquivo)
    assert (
        proxy_setor.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_novo == "novo_caminho.md"
    )
    assert undo_stack.count() == 1

    undo_stack.undo()
    assert proxy_setor.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_novo == ""


def test_croqui_controller_mover_repeated_para_baixo(qapp):
    croqui = Croqui()
    croqui.creditos.extend(["A", "B", "C"])
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    proxy = model.obter_croqui_readonly()

    # Testa mover no último elemento (deve ignorar)
    controller.mover_repeated_para_baixo(proxy, "creditos", 2)
    assert undo_stack.count() == 0

    # Testa mover num elemento válido
    controller.mover_repeated_para_baixo(proxy, "creditos", 0)
    assert undo_stack.count() == 1
    assert list(proxy.creditos) == ["B", "A", "C"]


def test_mover_repeated_para_baixo_quando_ultimo(qapp):
    """Garante que mover o último item para baixo não faz nada."""
    croqui = Croqui()
    croqui.creditos.extend(["A", "B", "C"])
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    proxy = model.obter_croqui_readonly()

    controller.mover_repeated_para_baixo(proxy, "creditos", 2)
    assert undo_stack.count() == 0


def test_mover_repeated_para_cima_quando_primeiro(qapp):
    """Garante que mover o primeiro item para cima não faz nada."""
    croqui = Croqui()
    croqui.creditos.extend(["A", "B", "C"])
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    proxy = model.obter_croqui_readonly()

    controller.mover_repeated_para_cima(proxy, "creditos", 0)
    assert undo_stack.count() == 0


def test_mover_repeated_quando_unico_elemento(qapp):
    """Garante que mover para cima ou para baixo num array de um elemento não faz nada."""
    croqui = Croqui()
    croqui.creditos.extend(["Unico"])
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    proxy = model.obter_croqui_readonly()

    controller.mover_repeated_para_cima(proxy, "creditos", 0)
    assert undo_stack.count() == 0

    controller.mover_repeated_para_baixo(proxy, "creditos", 0)
    assert undo_stack.count() == 0


def test_croqui_controller_mover_repeated_para_posicao(qapp):
    """Garante que mover_repeated_para_posicao move o item ou ignora se índices forem iguais."""
    croqui = Croqui()
    croqui.creditos.extend(["A", "B", "C"])
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    proxy = model.obter_croqui_readonly()

    controller.mover_repeated_para_posicao(proxy, "creditos", 1, 1)
    assert undo_stack.count() == 0

    controller.mover_repeated_para_posicao(proxy, "creditos", 0, 2)
    assert undo_stack.count() == 1
    assert list(proxy.creditos) == ["B", "C", "A"]

    undo_stack.undo()
    assert list(proxy.creditos) == ["A", "B", "C"]


def test_croqui_controller_adicionar_mapa_com_arquivo(qapp, tmp_path):
    from aresta_api.proto.generated.croqui_pb2 import Mapa
    from editor.commands.comandos_protobuf import CmdMacro

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor Mapa"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy = model.obter_croqui_readonly()
    proxy_setor = proxy.setores_ou_grupos[0].setor.conteudo

    img_bytes = b"fake_webp_bytes"
    caminho_absoluto = tmp_path / "mapa.webp"
    novo_mapa = Mapa(caminho_imagem_mapa="imagens/mapa.webp")

    controller.adicionar_mapa_com_arquivo(
        proxy_setor, "mapas", 0, novo_mapa, caminho_absoluto, img_bytes
    )

    assert undo_stack.count() == 1
    cmd = undo_stack.command(0)
    assert isinstance(cmd, CmdMacro)
    assert len(proxy_setor.mapas) == 1
    assert model.obter_bytes_imagem("imagens/mapa.webp") == img_bytes


def test_croqui_controller_substituir_imagem(qapp):
    croqui = Croqui()
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    bytes_iniciais = b"antigo"
    bytes_novos = b"novo"
    model.definir_imagem_memoria("imagens/mapa.webp", bytes_iniciais)

    # Substitui a imagem
    controller.substituir_imagem("imagens/mapa.webp", bytes_novos)
    assert model.obter_bytes_imagem("imagens/mapa.webp") == bytes_novos
    assert undo_stack.count() == 1

    # Undo
    undo_stack.undo()
    assert model.obter_bytes_imagem("imagens/mapa.webp") == bytes_iniciais

    # Redo
    undo_stack.redo()
    assert model.obter_bytes_imagem("imagens/mapa.webp") == bytes_novos


def test_croqui_controller_alterar_campo_imagem(qapp):
    croqui = Croqui()
    croqui.caminho_thumbnail = "imagens/thumb_antiga.webp"
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    bytes_antigo = b"bytes_antigo"
    bytes_novo = b"bytes_novo"
    model.definir_imagem_memoria("imagens/thumb_antiga.webp", bytes_antigo)

    controller.alterar_campo_imagem(
        croqui,
        "caminho_thumbnail",
        "imagens/thumb_antiga.webp",
        bytes_antigo,
        "imagens/thumb_nova.webp",
        bytes_novo,
    )
    assert croqui.caminho_thumbnail == "imagens/thumb_nova.webp"
    assert model.obter_bytes_imagem("imagens/thumb_nova.webp") == bytes_novo

    undo_stack.undo()
    assert croqui.caminho_thumbnail == "imagens/thumb_antiga.webp"
    assert model.obter_bytes_imagem("imagens/thumb_antiga.webp") == bytes_antigo


def test_croqui_controller_alterar_repeated_item(qapp):
    croqui = Croqui()
    pat = croqui.patrocinadores.add(nome="Patrocinador 1")
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    pat_novo = Patrocinador(nome="Patrocinador 1 Modificado")
    controller.alterar_repeated_item(croqui, "patrocinadores", 0, pat, pat_novo)
    assert croqui.patrocinadores[0].nome == "Patrocinador 1 Modificado"

    undo_stack.undo()
    assert croqui.patrocinadores[0].nome == "Patrocinador 1"


def test_croqui_controller_alterar_multiplos_repeated_items(qapp):
    """Verifica a alteração simultânea de múltiplos itens repeated com undo/redo."""
    croqui = Croqui()
    croqui.creditos.extend(["Autor 1", "Autor 2", "Autor 3"])
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    proxy = model.obter_croqui_readonly()

    # Lista vazia não deve empilhar comando
    controller.alterar_multiplos_repeated_items(proxy, "creditos", [])
    assert undo_stack.count() == 0

    alteracoes = [
        (0, "Autor 1", "Autor A"),
        (2, "Autor 3", "Autor C"),
    ]
    controller.alterar_multiplos_repeated_items(proxy, "creditos", alteracoes)
    assert undo_stack.count() == 1
    assert list(proxy.creditos) == ["Autor A", "Autor 2", "Autor C"]

    undo_stack.undo()
    assert list(proxy.creditos) == ["Autor 1", "Autor 2", "Autor 3"]

    undo_stack.redo()
    assert list(proxy.creditos) == ["Autor A", "Autor 2", "Autor C"]


def test_croqui_controller_grupo_undo_macro(qapp):
    """Verifica que iniciar_grupo_undo e finalizar_grupo_undo agrupam comandos em um único CmdMacro."""
    from editor.commands.comandos_protobuf import CmdMacro

    croqui = Croqui(nome="Original")
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    proxy = model.obter_croqui_readonly()

    # Finalizar sem iniciar não faz nada
    controller.finalizar_grupo_undo()
    assert undo_stack.count() == 0

    # Iniciar e finalizar vazio não empilha macro vazio
    controller.iniciar_grupo_undo("Macro Vazia")
    controller.finalizar_grupo_undo()
    assert undo_stack.count() == 0

    # Macro com múltiplos comandos e sub-macro aninhado
    controller.iniciar_grupo_undo("Lote MCP")
    controller.alterar_primitivo(proxy, "nome", "Original", "Novo Nome")
    controller.iniciar_grupo_undo("Sub-lote")
    controller.adicionar_repeated(proxy, "creditos", 0, "Crédito 1")
    controller.finalizar_grupo_undo()
    # Enquanto o macro externo está aberto, nada foi para a pilha principal ainda
    assert undo_stack.count() == 0
    assert proxy.nome == "Novo Nome"
    assert list(proxy.creditos) == ["Crédito 1"]

    controller.finalizar_grupo_undo()
    assert undo_stack.count() == 1
    cmd_topo = undo_stack.command(0)
    assert isinstance(cmd_topo, CmdMacro)
    assert cmd_topo.text() == "Lote MCP"

    # Um único undo reverte todas as operações do macro
    undo_stack.undo()
    assert proxy.nome == "Original"
    assert len(proxy.creditos) == 0

    # Um único redo reaplica todas as operações
    undo_stack.redo()
    assert proxy.nome == "Novo Nome"
    assert list(proxy.creditos) == ["Crédito 1"]


def test_croqui_controller_grava_no_diario_com_gerenciador_historico(qapp, tmp_path):
    from editor.core.diario import GerenciadorDiario
    from editor.core.historico import GerenciadorHistorico

    croqui = Croqui(nome="Original")
    model = CroquiModel(croqui)
    diario = GerenciadorDiario(tmp_path)
    historico = GerenciadorHistorico(diario=diario)

    controller = CroquiController(model, historico)
    proxy = model.obter_croqui_readonly()

    # Executa mutação pelo controller
    controller.alterar_primitivo(proxy, "nome", "Original", "Modificado")

    assert proxy.nome == "Modificado"
    assert diario.tem_alteracoes_pendentes()
    comandos_pendentes = diario.ler_diario_pendente()
    assert len(comandos_pendentes) == 1
    assert comandos_pendentes[0]["classe"] == "CmdAlterarCampo"
    assert comandos_pendentes[0]["valor_novo"] == "Modificado"


def test_croqui_controller_alterar_primitivo_escalada_cria_cmd_renomear_escalada(qapp):
    from aresta_api.proto.generated import croqui_pb2
    from editor.commands.comandos_protobuf import CmdAlterarCampo

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor 1"

    esc = setor.escaladas.add()
    esc.uid = "via_1"
    esc.via_esportiva.nome = "Via Inicial"

    mapa = setor.mapas.add()
    ref = mapa.referencias.add(alvo_uid="via_1", pontos_uids=["linha_1"])

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy_via = (
        model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.escaladas[0].via_esportiva
    )
    proxy_ref = (
        model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0].referencias[0]
    )

    # Altera o nome da via pelo alterar_primitivo
    controller.alterar_primitivo(
        proxy_via, "nome", "Via Inicial", "Via Renomeada", pode_mesclar=True, session_id=42
    )

    # Verifica que o comando gerado foi CmdAlterarCampo
    cmd = undo_stack.command(0)
    assert isinstance(cmd, CmdAlterarCampo)
    assert cmd.session_id == 42
    assert proxy_via.nome == "Via Renomeada"
    assert proxy_ref.alvo_uid == "via_1"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref)
        == "Setor 1 > Via Renomeada"
    )

    # Undo
    undo_stack.undo()
    assert proxy_via.nome == "Via Inicial"
    assert proxy_ref.alvo_uid == "via_1"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref)
        == "Setor 1 > Via Inicial"
    )


def test_croqui_controller_renomear_escalada_direto(qapp):
    from aresta_api.proto.generated import croqui_pb2
    from editor.commands.comandos_protobuf import CmdAlterarCampo

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor 1"

    esc = setor.escaladas.add()
    esc.uid = "boulder_1"
    esc.boulder.nome = "Boulder 1"

    mapa = setor.mapas.add()
    ref = mapa.referencias.add(alvo_uid="boulder_1", pontos_uids=["linha_b"])

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy_boulder = (
        model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.escaladas[0].boulder
    )
    proxy_ref = (
        model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0].referencias[0]
    )

    controller.renomear_escalada(
        proxy_boulder, "Boulder 1", "Boulder Novo", pode_mesclar=False, session_id=10
    )

    cmd = undo_stack.command(0)
    assert isinstance(cmd, CmdAlterarCampo)
    assert cmd.session_id == 10
    assert proxy_boulder.nome == "Boulder Novo"
    assert proxy_ref.alvo_uid == "boulder_1"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref)
        == "Setor 1 > Boulder Novo"
    )

    # Renomeação subsequente na mesma sessão via renomear_escalada direto
    controller.renomear_escalada(
        proxy_boulder, "Boulder Novo", "Boulder Mesclado", pode_mesclar=True, session_id=20
    )
    controller.renomear_escalada(
        proxy_boulder, "Boulder Mesclado", "Boulder Final", pode_mesclar=True, session_id=20
    )
    assert undo_stack.count() == 2
    assert proxy_boulder.nome == "Boulder Final"


def test_croqui_controller_inserir_imagem_markdown(qapp):
    from editor.commands.comandos_protobuf import CmdMacro

    croqui = Croqui()
    croqui.resumo = "Descricao antes"
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy = model.obter_croqui_readonly()
    controller.inserir_imagem_markdown(
        proxy,
        "resumo",
        "Descricao antes",
        "Descricao antes\n![Foto](imagens/via.webp)",
        caminho_imagem="imagens/via.webp",
        bytes_imagem=b"bytes_da_imagem",
    )

    assert proxy.resumo == "Descricao antes\n![Foto](imagens/via.webp)"
    assert model.obter_imagens_em_memoria().get("imagens/via.webp") == b"bytes_da_imagem"
    assert undo_stack.count() == 1
    assert isinstance(undo_stack.command(0), CmdMacro)

    undo_stack.undo()
    assert proxy.resumo == "Descricao antes"
    assert "imagens/via.webp" not in model.obter_imagens_em_memoria()


def test_croqui_controller_inserir_botao_markdown(qapp):
    from editor.commands.comandos_protobuf import CmdMacro

    croqui = Croqui()
    croqui.resumo = "Texto base"
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy = model.obter_croqui_readonly()
    controller.inserir_botao_markdown(
        proxy,
        "resumo",
        "Texto base",
        "Texto base\n[Guia PDF](anexos/guia.pdf)",
        caminho_anexo="anexos/guia.pdf",
        bytes_anexo=b"pdf_bytes",
    )

    assert proxy.resumo == "Texto base\n[Guia PDF](anexos/guia.pdf)"
    assert undo_stack.count() == 1
    assert isinstance(undo_stack.command(0), CmdMacro)

    undo_stack.undo()
    assert proxy.resumo == "Texto base"


def test_croqui_controller_alterar_primitivo_escalada_mescla_mesma_sessao(qapp):
    """Garante que digitações consecutivas com mesmo session_id mesclam no mesmo CmdAlterarCampo."""
    from aresta_api.proto.generated import croqui_pb2

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor 1"

    esc = setor.escaladas.add()
    esc.uid = "via_1"
    esc.via_esportiva.nome = "Via Inicial"

    esc2 = setor.escaladas.add()
    esc2.uid = "via_2"
    esc2.via_esportiva.nome = "Via Outra"

    mapa = setor.mapas.add()
    ref = mapa.referencias.add(alvo_uid="via_1", pontos_uids=["linha_1"])

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy_via = (
        model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.escaladas[0].via_esportiva
    )
    proxy_via2 = (
        model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.escaladas[1].via_esportiva
    )
    proxy_ref = (
        model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0].referencias[0]
    )

    # 1ª digitação: Inicializa sessão com session_id=99
    controller.alterar_primitivo(
        proxy_via, "nome", "Via Inicial", "Via A", pode_mesclar=True, session_id=99
    )
    assert undo_stack.count() == 1
    assert proxy_via.nome == "Via A"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref) == "Setor 1 > Via A"
    )

    # 2ª digitação consecutiva: mesmo session_id e mesma via -> mescla
    controller.alterar_primitivo(
        proxy_via, "nome", "Via A", "Via AB", pode_mesclar=True, session_id=99
    )
    assert undo_stack.count() == 1
    assert proxy_via.nome == "Via AB"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref) == "Setor 1 > Via AB"
    )

    # Mesmo session_id mas outra via -> não reutiliza topo da primeira via
    controller.alterar_primitivo(
        proxy_via2, "nome", "Via Outra", "Via Outra 2", pode_mesclar=True, session_id=99
    )
    assert undo_stack.count() == 2
    assert proxy_via2.nome == "Via Outra 2"

    # 3ª digitação: nova sessão (ex: mudou de campo ou perdeu foco e voltou)
    controller.alterar_primitivo(
        proxy_via, "nome", "Via AB", "Via ABC", pode_mesclar=True, session_id=100
    )
    assert undo_stack.count() == 3
    assert proxy_via.nome == "Via ABC"

    # Quando o topo da pilha é outro comando (não CmdAlterarCampo), cria novo CmdAlterarCampo
    controller.alterar_primitivo(proxy_via, "extensao", 0, 25)
    controller.alterar_primitivo(
        proxy_via, "nome", "Via ABC", "Via ABCD", pode_mesclar=True, session_id=100
    )
    assert undo_stack.count() == 5
    assert proxy_via.nome == "Via ABCD"


def test_croqui_controller_migrar_setor(qapp):
    """Testa que controller despacha CmdMacro na pilha de undo."""
    croqui = Croqui(nome="Croqui Central")

    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.nome = "Savassinha"
    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Vale Oculto"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    controller.migrar_setor(
        pai_origem=croqui,
        campo_origem="setores_ou_grupos",
        indice_origem=0,
        pai_destino=sg_grupo.grupo.conteudo,
        campo_destino="setores",
        indice_destino=0,
        caminho_novo="grupo_vale_oculto_setor_savassinha.md",
        caminho_antigo="setor_savassinha.md",
    )

    assert undo_stack.count() == 1
    assert len(croqui.setores_ou_grupos) == 1
    assert len(sg_grupo.grupo.conteudo.setores) == 1


def test_croqui_controller_comandos_individuais_e_migracao_reversa(qapp):
    """Cobre branches de comando único (len==1) e migração de Grupo para raiz do Croqui."""
    from aresta_api.proto.generated.croqui_pb2 import Mapa

    croqui = Croqui(nome="Croqui 1")
    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Grupo 1"
    setor_grupo = sg_grupo.grupo.conteudo.setores.add()
    setor_grupo.conteudo.nome = "Setor no Grupo"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. alterar_campo_imagem com len(comandos) == 1 (só altera caminho, bytes_novo é None)
    controller.alterar_campo_imagem(croqui, "caminho_thumbnail", "", None, "thumb.webp", None)
    assert croqui.caminho_thumbnail == "thumb.webp"

    # 2. inserir_imagem_markdown sem bytes
    controller.inserir_imagem_markdown(croqui, "resumo", "", "Novo Markdown")
    assert croqui.resumo == "Novo Markdown"

    # 3. inserir_botao_markdown sem bytes
    controller.inserir_botao_markdown(croqui, "resumo", "Novo Markdown", "Botao Markdown")
    assert croqui.resumo == "Botao Markdown"

    # 4. alterar_multiplos_repeated_items com apenas 1 item
    croqui.creditos.append("Antigo")
    controller.alterar_multiplos_repeated_items(croqui, "creditos", [(0, "Antigo", "Novo")])
    assert croqui.creditos[0] == "Novo"

    # 5. adicionar_mapa_com_arquivo sem bytes
    mapa = Mapa(caminho_imagem_mapa="mapa.webp")
    controller.adicionar_mapa_com_arquivo(setor_grupo.conteudo, "mapas", 0, mapa, None, None)
    assert len(setor_grupo.conteudo.mapas) == 1

    # 6. migrar_setor de Grupo para raiz do Croqui
    controller.migrar_setor(
        pai_origem=sg_grupo.grupo.conteudo,
        campo_origem="setores",
        indice_origem=0,
        pai_destino=croqui,
        campo_destino="setores_ou_grupos",
        indice_destino=1,
        caminho_novo="setor_migrado.md",
    )
    assert len(sg_grupo.grupo.conteudo.setores) == 0
    assert len(croqui.setores_ou_grupos) == 2
    assert croqui.setores_ou_grupos[1].setor.conteudo.nome == "Setor no Grupo"


def test_croqui_controller_alterar_campo_unico_e_lote_atomico(qapp):
    """Valida alterar_campo canônico com campo único, lote atômico via CmdMacro e rejeição fail-fast."""
    import pytest

    from editor.commands.comandos_protobuf import CmdAlterarCampo, CmdMacro

    croqui = Croqui(nome="Inicial", resumo="Desc Inicial")
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. Chamada vazia não empilha comando
    controller.alterar_campo(croqui)
    controller.alterar_campo(croqui, campos={})
    assert undo_stack.count() == 0

    # 2. Campo único empilha CmdAlterarCampo direto
    controller.alterar_campo(croqui, campo_nome="nome", valor_novo="Modificado")
    assert undo_stack.count() == 1
    assert isinstance(undo_stack.command(0), CmdAlterarCampo)
    assert croqui.nome == "Modificado"
    undo_stack.undo()
    assert croqui.nome == "Inicial"

    # 3. Lote de múltiplos campos empilha 1 CmdMacro e reverte atomicamente
    controller.alterar_campo(
        croqui,
        campos={"nome": "Nome Lote", "resumo": "Desc Lote", "publicar_croqui": True},
    )
    assert undo_stack.count() == 1
    assert isinstance(undo_stack.command(0), CmdMacro)
    assert croqui.nome == "Nome Lote"
    assert croqui.resumo == "Desc Lote"
    assert croqui.publicar_croqui is True

    undo_stack.undo()
    assert croqui.nome == "Inicial"
    assert croqui.resumo == "Desc Inicial"
    assert croqui.publicar_croqui is False

    # 4. Erro em qualquer campo do lote aborta antes de empilhar ou alterar qualquer campo
    with pytest.raises(TypeError):
        controller.alterar_campo(
            croqui,
            campos={"nome": "Nao Deve Aplicar", "ultima_migracao": "tipo_invalido"},
        )
    assert croqui.nome == "Inicial"
    assert not undo_stack.canUndo()


def test_croqui_controller_alterar_campo_substituicao_declarativa_repeated(qapp):
    """Valida que alterar_campo substitui listas repeated atomicamente preservando UIDs e imagens em RAM."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.commands.comandos_protobuf import CmdMacro

    croqui = croqui_pb2.Croqui(nome="Croqui Base")
    croqui.creditos.extend(["Antigo 1", "Antigo 2"])
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_uid_1"
    setor.nome = "Setor Original"

    esc1 = setor.escaladas.add(uid="esc_fixo_1")
    esc1.via_esportiva.nome = "Via Antiga"

    mapa_mantido = setor.mapas.add(caminho_imagem_mapa="imagens/mantido.webp")
    poi_orig = mapa_mantido.pontos_de_interesse.add(uid="poi_fixo_1", rotulo="1")
    poi_orig.circulo.x = 10
    poi_orig.circulo.y = 20
    poi_orig.circulo.raio = 15
    setor.mapas.add(caminho_imagem_mapa="imagens/orfao.webp")

    model = CroquiModel(croqui)
    model.definir_imagem_memoria("imagens/mantido.webp", b"bytes_mantido")
    model.definir_imagem_memoria("imagens/orfao.webp", b"bytes_orfao")
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. Substituição de lista vazia por lista vazia não empilha comando
    controller.alterar_campo(croqui, campo_nome="patrocinadores", valor_novo=[])
    assert undo_stack.count() == 0

    # 2. Substituição de lista repeated primitiva (creditos)
    controller.alterar_campo(
        croqui, campo_nome="creditos", valor_novo=["Novo A", "Novo B", "Novo C"]
    )
    assert undo_stack.count() == 1
    assert list(croqui.creditos) == ["Novo A", "Novo B", "Novo C"]
    undo_stack.undo()
    assert list(croqui.creditos) == ["Antigo 1", "Antigo 2"]
    undo_stack.redo()
    assert list(croqui.creditos) == ["Novo A", "Novo B", "Novo C"]

    # 3. Substituição em lote de Setor com escaladas e mapas (preservando UID existente e gerando novo)
    nova_esc_1 = croqui_pb2.Escalada(uid="esc_fixo_1")
    nova_esc_1.via_esportiva.nome = "Via Atualizada"
    nova_esc_2 = croqui_pb2.Escalada()
    nova_esc_2.boulder.nome = "Boulder Novo Sem UID"

    novo_mapa = croqui_pb2.Mapa(caminho_imagem_mapa="imagens/mantido.webp")
    poi_preservado = novo_mapa.pontos_de_interesse.add(uid="poi_fixo_1", rotulo="1")
    poi_preservado.circulo.x = 100
    poi_preservado.circulo.y = 200
    poi_preservado.circulo.raio = 15
    poi_novo = novo_mapa.pontos_de_interesse.add(rotulo="2")
    poi_novo.circulo.x = 300
    poi_novo.circulo.y = 400
    poi_novo.circulo.raio = 15

    controller.alterar_campo(
        "setor_uid_1",
        campos={
            "nome": "Setor Substituido",
            "escaladas": [nova_esc_1, nova_esc_2],
            "mapas": [novo_mapa],
        },
    )
    assert undo_stack.count() == 2
    assert isinstance(undo_stack.command(1), CmdMacro)
    assert setor.nome == "Setor Substituido"
    assert len(setor.escaladas) == 2
    assert setor.escaladas[0].uid == "esc_fixo_1"
    assert setor.escaladas[0].via_esportiva.nome == "Via Atualizada"
    assert len(setor.escaladas[1].uid) == 14
    assert setor.escaladas[1].boulder.nome == "Boulder Novo Sem UID"
    assert len(setor.mapas) == 1
    assert setor.mapas[0].pontos_de_interesse[0].uid == "poi_fixo_1"
    assert len(setor.mapas[0].pontos_de_interesse[1].uid) == 14
    # A imagem mantida continua na RAM; a imagem órfã foi removida
    assert model.obter_bytes_imagem("imagens/mantido.webp") == b"bytes_mantido"
    assert model.obter_bytes_imagem("imagens/orfao.webp") is None

    # Undo reverte todo o lote em um único passo
    undo_stack.undo()
    assert setor.nome == "Setor Original"
    assert len(setor.escaladas) == 1
    assert setor.escaladas[0].via_esportiva.nome == "Via Antiga"
    assert len(setor.mapas) == 2
    assert model.obter_bytes_imagem("imagens/orfao.webp") == b"bytes_orfao"


def test_croqui_controller_substituir_imagem_mapa_com_reescala_pois_e_undo(qapp):
    """Valida substituição atômica de imagem de mapa com atualização de resolução, reescala de POIs e Undo único."""
    from aresta_api.proto.generated import croqui_pb2

    croqui = croqui_pb2.Croqui(nome="Croqui Mapa")
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.uid = "setor_uid_1"
    mapa = sg.setor.conteudo.mapas.add(
        caminho_imagem_mapa="imagens/mapa_antigo.webp",
        largura_mapa=1000,
        altura_mapa=500,
    )
    poi = mapa.pontos_de_interesse.add(uid="poi_1", rotulo="1")
    poi.circulo.x = 200
    poi.circulo.y = 100
    poi.circulo.raio = 20

    model = CroquiModel(croqui)
    model.definir_imagem_memoria("imagens/mapa_antigo.webp", b"bytes_antigos")
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]

    # 1. Substituir por nova imagem com dobro da resolução e reescalar POIs
    controller.substituir_imagem_mapa(
        msg_mapa=proxy_mapa,
        caminho_relativo_novo="imagens/mapa_novo.webp",
        bytes_novo=b"bytes_novos",
        largura_nova=2000,
        altura_nova=1000,
        reescalar_pois=True,
    )

    assert undo_stack.count() == 1
    assert mapa.caminho_imagem_mapa == "imagens/mapa_novo.webp"
    assert mapa.largura_mapa == 2000
    assert mapa.altura_mapa == 1000
    assert mapa.pontos_de_interesse[0].circulo.x == 400
    assert mapa.pontos_de_interesse[0].circulo.y == 200
    assert mapa.pontos_de_interesse[0].circulo.raio == 40
    assert model.obter_bytes_imagem("imagens/mapa_novo.webp") == b"bytes_novos"

    # 2. Um único Undo reverte caminho, dimensões, POIs e imagem em RAM
    undo_stack.undo()
    assert mapa.caminho_imagem_mapa == "imagens/mapa_antigo.webp"
    assert mapa.largura_mapa == 1000
    assert mapa.altura_mapa == 500
    assert mapa.pontos_de_interesse[0].circulo.x == 200
    assert mapa.pontos_de_interesse[0].circulo.y == 100
    assert mapa.pontos_de_interesse[0].circulo.raio == 20
    assert model.obter_bytes_imagem("imagens/mapa_novo.webp") is None

    # 3. Substituir mantendo mesma resolução e mesmo caminho (apenas bytes novos) empilha 1 comando
    controller.substituir_imagem_mapa(
        msg_mapa="setor_uid_1.mapas.0",
        caminho_relativo_novo="imagens/mapa_antigo.webp",
        bytes_novo=b"bytes_atualizados",
        largura_nova=1000,
        altura_nova=500,
        reescalar_pois=False,
    )
    assert model.obter_bytes_imagem("imagens/mapa_antigo.webp") == b"bytes_atualizados"
    assert mapa.pontos_de_interesse[0].circulo.x == 200
    undo_stack.undo()
    assert model.obter_bytes_imagem("imagens/mapa_antigo.webp") == b"bytes_antigos"

    # 4. Chamada sem nenhuma alteração efetiva não empilha comando
    count_antes = undo_stack.count()
    controller.substituir_imagem_mapa(
        msg_mapa=proxy_mapa,
        caminho_relativo_novo="imagens/mapa_antigo.webp",
        bytes_novo=None,
        largura_nova=1000,
        altura_nova=500,
        reescalar_pois=False,
    )
    assert undo_stack.count() == count_antes


def test_croqui_controller_migrar_escalada_preserva_uid_e_imagens_ram(qapp):
    """Valida que migrar_escalada move uma Escalada entre setores via CmdMacro, preservando UID e imagens em RAM."""
    import pytest

    from aresta_api.proto.generated import croqui_pb2
    from editor.commands.comandos_protobuf import CmdMacro

    croqui = croqui_pb2.Croqui(nome="Croqui Migracao")

    sg1 = croqui.setores_ou_grupos.add()
    setor1 = sg1.setor.conteudo
    setor1.uid = "setor_1_uid"
    setor1.nome = "Setor 1"

    sg2 = croqui.setores_ou_grupos.add()
    setor2 = sg2.setor.conteudo
    setor2.uid = "setor_2_uid"
    setor2.nome = "Setor 2"

    esc_a = setor1.escaladas.add(uid="esc_uid_a")
    esc_a.via_esportiva.nome = "Via A"
    esc_a.via_esportiva.descricao = "![Foto](imagens/via_a.webp)"

    esc_b = setor1.escaladas.add(uid="esc_uid_b")
    esc_b.via_movel.nome = "Meio Cubanos"

    esc_c = setor2.escaladas.add(uid="esc_uid_c")
    esc_c.via_esportiva.nome = "Via C"

    model = CroquiModel(croqui)
    model.definir_imagem_memoria("imagens/via_a.webp", b"bytes_via_a")
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. Migrar esc_a (com imagem em RAM) do setor1[0] para o final do setor2 (indice_destino omitido/-1)
    controller.migrar_escalada(
        setor_origem=setor1,
        indice_origem=0,
        setor_destino="setor_2_uid",
    )
    assert undo_stack.count() == 1
    assert isinstance(undo_stack.command(0), CmdMacro)
    assert len(setor1.escaladas) == 1
    assert setor1.escaladas[0].uid == "esc_uid_b"
    assert len(setor2.escaladas) == 2
    assert setor2.escaladas[1].uid == "esc_uid_a"
    assert setor2.escaladas[1].via_esportiva.nome == "Via A"
    assert model.obter_bytes_imagem("imagens/via_a.webp") == b"bytes_via_a"

    # Um único Undo reverte a migração mantendo a imagem em RAM e o UID original
    undo_stack.undo()
    assert len(setor1.escaladas) == 2
    assert setor1.escaladas[0].uid == "esc_uid_a"
    assert len(setor2.escaladas) == 1
    assert model.obter_bytes_imagem("imagens/via_a.webp") == b"bytes_via_a"

    # 2. Migrar com indice_destino explícito (0) usando UIDs de setores
    controller.migrar_escalada(
        setor_origem="setor_1_uid",
        indice_origem=1,
        setor_destino="setor_2_uid",
        indice_destino=0,
    )
    assert len(setor1.escaladas) == 1
    assert setor2.escaladas[0].uid == "esc_uid_b"
    assert setor2.escaladas[0].via_movel.nome == "Meio Cubanos"

    # 3. Migrar dentro do mesmo setor reordena sem perder itens
    controller.migrar_escalada(
        setor_origem=setor2,
        indice_origem=0,
        setor_destino=setor2,
        indice_destino=1,
    )
    assert [e.uid for e in setor2.escaladas] == ["esc_uid_c", "esc_uid_b"]

    # 4. Índice fora de alcance lança IndexError sem empilhar comando
    with pytest.raises(IndexError):
        controller.migrar_escalada(
            setor_origem=setor1,
            indice_origem=99,
            setor_destino=setor2,
        )


def test_croqui_controller_migrar_pagina_entre_secoes_e_undo_redo(qapp):
    """Valida que migrar_pagina move PaginaTexto entre seções em 1 CmdMacro preservando UID e shadow state."""
    import pytest

    from aresta_api.proto.generated import croqui_pb2
    from editor.commands.comandos_protobuf import CmdMacro

    croqui = croqui_pb2.Croqui(uid="croqui_pag_uid", nome="Croqui Páginas")
    p1 = croqui.paginas.explorar.subpaginas.add(uid="pag_uid_000001", titulo="Como Chegar")
    p1.subtitulo = "Acesso"
    p1.conteudo.conteudo = "# Acesso\nSiga pela estrada."
    p1.conteudo.Extensions[
        croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    ].caminho_original = "como_chegar.md"
    p1.conteudo.Extensions[
        croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    ].caminho_novo = "como_chegar.md"
    p2 = croqui.paginas.explorar.subpaginas.add(uid="pag_uid_000002", titulo="História")
    p2.conteudo.conteudo = "# História"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. Migrar de Explorar[0] para Comunidade (padrão ao final)
    idx_final = controller.migrar_pagina(
        secao_origem=croqui.paginas.explorar,
        indice_origem=0,
        secao_destino="paginas.comunidade",
    )
    assert idx_final == 0
    assert undo_stack.count() == 1
    assert isinstance(undo_stack.command(0), CmdMacro)
    assert [p.uid for p in croqui.paginas.explorar.subpaginas] == ["pag_uid_000002"]
    assert [p.uid for p in croqui.paginas.comunidade.subpaginas] == ["pag_uid_000001"]
    movida = croqui.paginas.comunidade.subpaginas[0]
    assert movida.titulo == "Como Chegar"
    assert movida.subtitulo == "Acesso"
    assert (
        movida.conteudo.Extensions[croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo].caminho_novo
        == "como_chegar.md"
    )
    assert model.indice_uids.obter("pag_uid_000001").secao_pagina == "comunidade"

    # 2. Um único Undo restaura na seção original com UID e metadados preservados
    undo_stack.undo()
    assert [p.uid for p in croqui.paginas.explorar.subpaginas] == [
        "pag_uid_000001",
        "pag_uid_000002",
    ]
    assert len(croqui.paginas.comunidade.subpaginas) == 0
    assert model.indice_uids.obter("pag_uid_000001").secao_pagina == "explorar"

    # 3. Migrar com índice explícito usando caminho string na origem
    idx_dest = controller.migrar_pagina(
        secao_origem="paginas.explorar",
        indice_origem=1,
        secao_destino=croqui.paginas.regras,
        indice_destino=0,
    )
    assert idx_dest == 0
    assert [p.uid for p in croqui.paginas.regras.subpaginas] == ["pag_uid_000002"]

    # 4. Índice fora de alcance lança IndexError sem empilhar comando
    with pytest.raises(IndexError):
        controller.migrar_pagina(
            secao_origem=croqui.paginas.regras,
            indice_origem=5,
            secao_destino=croqui.paginas.comunidade,
        )


def test_croqui_controller_alterar_em_lote_multi_alvo_atomico(qapp):
    """Valida que alterar_em_lote aplica mutações em múltiplos alvos em 1 CmdMacro com fail-fast."""
    import pytest

    from aresta_api.proto.generated import croqui_pb2
    from editor.commands.comandos_protobuf import CmdAlterarCampo, CmdMacro

    croqui = croqui_pb2.Croqui(uid="croqui_uid", nome="Croqui Inicial")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_uid"
    setor.nome = "Setor 1"
    esc1 = setor.escaladas.add(uid="via_1_uid")
    esc1.via_esportiva.nome = "Via 1"
    esc2 = setor.escaladas.add(uid="via_2_uid")
    esc2.via_esportiva.nome = "Via 2"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. Lista vazia ou operações sem campos não empilham comandos
    controller.alterar_em_lote([])
    controller.alterar_em_lote([{"alvo": "croqui_uid", "campos": {}}])
    assert undo_stack.count() == 0

    # 2. Lote com apenas 1 comando (usando chave 'campo'/'valor') empilha o comando diretamente
    controller.alterar_em_lote([{"alvo": "croqui_uid", "campo": "nome", "valor": "Croqui Único"}])
    assert undo_stack.count() == 1
    assert isinstance(undo_stack.command(0), CmdAlterarCampo)
    assert croqui.nome == "Croqui Único"
    undo_stack.undo()
    assert croqui.nome == "Croqui Inicial"

    # 3. Lote multi-alvo empilha 1 único CmdMacro e reverte tudo em 1 Undo
    controller.alterar_em_lote(
        [
            {"alvo": "croqui_uid", "campos": {"nome": "Croqui Lote", "creditos": ["Autor 1"]}},
            {
                "alvo": "via_1_uid",
                "campos": {
                    "nome": "Via 1 Nova",
                    "dificuldade": croqui_pb2.GrauVia.BR_8A,
                },
            },
            {
                "alvo": "via_2_uid",
                "campos": {
                    "nome": "Via 2 Nova",
                    "data_abertura": "1997",
                },
            },
        ],
        texto_macro="Atualizar Lote Lapinha",
    )
    assert undo_stack.count() == 1
    cmd_macro = undo_stack.command(0)
    assert isinstance(cmd_macro, CmdMacro)
    assert cmd_macro.text() == "Atualizar Lote Lapinha"
    assert croqui.nome == "Croqui Lote"
    assert list(croqui.creditos) == ["Autor 1"]
    assert esc1.via_esportiva.nome == "Via 1 Nova"
    assert esc1.via_esportiva.dificuldade == croqui_pb2.GrauVia.BR_8A
    assert esc2.via_esportiva.nome == "Via 2 Nova"
    assert esc2.via_esportiva.data_abertura == "1997"

    undo_stack.undo()
    assert croqui.nome == "Croqui Inicial"
    assert list(croqui.creditos) == []
    assert esc1.via_esportiva.nome == "Via 1"
    assert esc2.via_esportiva.nome == "Via 2"

    # 4. Erro na última operação do lote aborta antes de tocar no modelo (fail-fast)
    with pytest.raises(ValueError, match="não existe"):
        controller.alterar_em_lote(
            [
                {"alvo": "via_1_uid", "campos": {"nome": "Nao Deve Persistir"}},
                {"alvo": "via_2_uid", "campos": {"campo_invalido": 123}},
            ]
        )
    assert esc1.via_esportiva.nome == "Via 1"
    assert not undo_stack.canUndo()


def test_croqui_controller_ciclo_completo_curadoria_betas_undo_redo(qapp):
    """
    Valida que todas as transições 1 a 1 da curadoria de betas (coleta em betas_nao_scorados,
    promoção para betas_nao_revisados, aprovação para escalada.betas, rejeição para
    betas_rejeitados e restauração) operam via comandos reversíveis no QUndoStack.
    """
    import pytest

    from aresta_api.proto.generated import beta_pb2, croqui_pb2

    croqui = croqui_pb2.Croqui(uid="croqui_uid", nome="Croqui Betas")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_uid"
    setor.nome = "Setor 1"
    esc = setor.escaladas.add(uid="esc_1")
    esc.via_esportiva.nome = "Via Clássica"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    c1 = beta_pb2.CandidatoMidiaBeta()
    c1.midia.url = "https://www.youtube.com/watch?v=vid1"
    c1.midia.titulo = "Vídeo 1"
    c1.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    c1.snippets.append("Snippet 1")

    c2 = beta_pb2.CandidatoMidiaBeta()
    c2.midia.url = "https://blogescalada.com/via-classica"
    c2.midia.titulo = "Post no Blog"
    c2.midia.fonte = beta_pb2.FonteMidia.BLOG
    c2.snippets.append("Snippet Blog")

    # 1. Adicionar candidatos em betas_nao_scorados (cria entrada CuradoriaBetasEscalada sob demanda)
    adicionados = controller.adicionar_candidatos_nao_scorados("esc_1", [c1, c2])
    assert adicionados == 2
    assert undo_stack.count() == 1
    curadoria_esc = croqui.curadoria_betas.conteudo.escaladas[0]
    assert curadoria_esc.escalada_uid == "esc_1"
    assert len(curadoria_esc.betas_nao_scorados) == 2

    # Tentar adicionar novamente as mesmas URLs (ou variante /shorts/ do mesmo ID YouTube) ignora duplicatas e não empilha comando
    c1_shorts = beta_pb2.CandidatoMidiaBeta()
    c1_shorts.midia.url = "https://www.youtube.com/shorts/vid1"
    c1_shorts.midia.titulo = "Vídeo 1 Shorts"
    c1_shorts.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    assert controller.adicionar_candidatos_nao_scorados("esc_1", [c1, c1_shorts]) == 0
    assert undo_stack.count() == 1

    # Undo e Redo da coleta
    undo_stack.undo()
    assert len(croqui.curadoria_betas.conteudo.escaladas) == 0
    undo_stack.redo()
    curadoria_esc = croqui.curadoria_betas.conteudo.escaladas[0]
    assert len(curadoria_esc.betas_nao_scorados) == 2

    # 2. Promover c1 (índice 0) para betas_nao_revisados com score 85 e c2 (agora índice 0) com score 95
    controller.promover_candidato_para_nao_revisado("esc_1", 0, 85, "Bom vídeo")
    controller.promover_candidato_para_nao_revisado("esc_1", 0, 95, "Relato detalhado")
    assert len(curadoria_esc.betas_nao_scorados) == 0
    assert len(curadoria_esc.betas_nao_revisados) == 2
    # Ordenados por score decrescente (95 primeiro, 85 depois)
    assert curadoria_esc.betas_nao_revisados[0].resultado_llm.llm_confidence_score == 95
    assert curadoria_esc.betas_nao_revisados[1].resultado_llm.llm_confidence_score == 85

    undo_stack.undo()
    assert len(curadoria_esc.betas_nao_scorados) == 1
    assert len(curadoria_esc.betas_nao_revisados) == 1
    undo_stack.redo()

    # 3. Aprovar 1 a 1 o primeiro candidato de betas_nao_revisados (Post no Blog, score 95)
    controller.aprovar_beta_curadoria("esc_1", "betas_nao_revisados", 0)
    assert len(esc.betas) == 1
    assert esc.betas[0].url == "https://blogescalada.com/via-classica"
    assert esc.betas[0].fonte == beta_pb2.FonteMidia.BLOG
    assert len(curadoria_esc.betas_nao_revisados) == 1

    undo_stack.undo()
    assert len(esc.betas) == 0
    assert len(curadoria_esc.betas_nao_revisados) == 2
    undo_stack.redo()

    # 4. Rejeitar 1 a 1 o candidato restante em betas_nao_revisados (Vídeo 1)
    controller.rejeitar_beta_curadoria("esc_1", "betas_nao_revisados", 0)
    assert len(curadoria_esc.betas_nao_revisados) == 0
    assert len(curadoria_esc.betas_rejeitados) == 1
    assert curadoria_esc.betas_rejeitados[0].url == "https://youtube.com/watch?v=vid1"

    undo_stack.undo()
    assert len(curadoria_esc.betas_nao_revisados) == 1
    assert len(curadoria_esc.betas_rejeitados) == 0
    undo_stack.redo()

    # 5. Restaurar beta rejeitado de volta para betas_nao_scorados
    controller.restaurar_beta_rejeitado("esc_1", 0)
    assert len(curadoria_esc.betas_rejeitados) == 0
    assert len(curadoria_esc.betas_nao_scorados) == 1
    assert curadoria_esc.betas_nao_scorados[0].midia.url == "https://youtube.com/watch?v=vid1"

    undo_stack.undo()
    assert len(curadoria_esc.betas_rejeitados) == 1
    assert len(curadoria_esc.betas_nao_scorados) == 0
    undo_stack.redo()

    # 6. Também permite rejeitar um beta já aprovado em escalada.betas (movendo para betas_rejeitados)
    controller.rejeitar_beta_curadoria("esc_1", "betas", 0)
    assert len(esc.betas) == 0
    assert len(curadoria_esc.betas_rejeitados) == 1
    assert curadoria_esc.betas_rejeitados[0].url == "https://blogescalada.com/via-classica"

    # 7. APIs legadas de auto-filtro não devem mais existir no controlador
    assert not hasattr(controller, "adicionar_betas_rejeitados_lote")
    assert not hasattr(controller, "reavaliar_betas_auto_filtrados")

    # Validação de erro para origem inválida ou escalada inexistente
    with pytest.raises(ValueError):
        controller.aprovar_beta_curadoria("esc_1", "origem_invalida", 0)
    with pytest.raises(KeyError):
        controller.aprovar_beta_curadoria("uid_inexistente", "betas_nao_scorados", 0)
    with pytest.raises(IndexError):
        controller.promover_candidato_para_nao_revisado("esc_1", 99, 50, "Fora")
    with pytest.raises(IndexError):
        controller.aprovar_beta_curadoria("esc_1", "betas_nao_scorados", 99)
    with pytest.raises(ValueError):
        controller.rejeitar_beta_curadoria("esc_1", "origem_invalida", 0)
    with pytest.raises(IndexError):
        controller.rejeitar_beta_curadoria("esc_1", "betas", 99)
    with pytest.raises(IndexError):
        controller.rejeitar_beta_curadoria("esc_1", "betas_nao_scorados", 99)
    with pytest.raises(IndexError):
        controller.restaurar_beta_rejeitado("esc_1", 99)

    esc_sem_curadoria = setor.escaladas.add(uid="esc_sem_cur")
    esc_sem_curadoria.via_esportiva.nome = "Sem Curadoria"
    with pytest.raises(IndexError):
        controller.aprovar_beta_curadoria("esc_sem_cur", "betas_nao_scorados", 0)
    with pytest.raises(IndexError):
        controller.rejeitar_beta_curadoria("esc_sem_cur", "betas_nao_scorados", 0)


def test_croqui_controller_aprovar_e_rejeitar_betas_nao_revisados_por_score_em_lote(qapp):
    """Valida aprovação (>= Y) e rejeição (< X) em lote por score da LLM com Undo/Redo atômico."""
    from aresta_api.proto.generated import beta_pb2, croqui_pb2

    croqui = croqui_pb2.Croqui(uid="croqui_lote_score")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_1"
    esc1 = setor.escaladas.add(uid="esc_1")
    esc1.via_esportiva.nome = "Via 1"
    esc2 = setor.escaladas.add(uid="esc_2")
    esc2.via_esportiva.nome = "Via 2"

    cur1 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_1")
    for score, url in [
        (95, "https://yt.com/v95"),
        (80, "https://yt.com/v80"),
        (40, "https://yt.com/v40"),
    ]:
        c = cur1.betas_nao_revisados.add()
        c.midia.url = url
        c.midia.titulo = f"T {score}"
        c.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
        c.resultado_llm.llm_confidence_score = score

    cur2 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_2")
    for score, url in [(85, "https://ig.com/p85"), (20, "https://ig.com/p20")]:
        c = cur2.betas_nao_revisados.add()
        c.midia.url = url
        c.midia.titulo = f"T {score}"
        c.midia.fonte = beta_pb2.FonteMidia.INSTAGRAM
        c.resultado_llm.llm_confidence_score = score

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # Sem itens correspondentes retorna 0 sem empilhar comando
    assert controller.aprovar_betas_nao_revisados_por_score(99) == 0
    assert controller.rejeitar_betas_nao_revisados_por_score(10) == 0
    assert undo_stack.count() == 0

    # Aprova >= 80 filtrando apenas esc_1 (2 itens: 95 e 80) em um único comando Undo
    aprovados_esc1 = controller.aprovar_betas_nao_revisados_por_score(80, escalada_uid="esc_1")
    assert aprovados_esc1 == 2
    assert undo_stack.count() == 1
    assert [b.url for b in esc1.betas] == ["https://yt.com/v95", "https://yt.com/v80"]
    assert len(cur1.betas_nao_revisados) == 1
    assert len(esc2.betas) == 0

    # Undo reverte ambos os itens aprovados de uma vez
    undo_stack.undo()
    assert len(esc1.betas) == 0
    assert len(cur1.betas_nao_revisados) == 3
    undo_stack.redo()
    assert len(esc1.betas) == 2

    # Rejeita < 80 globalmente em todas as escaladas (v40 em esc_1 e p20 em esc_2)
    rejeitados_global = controller.rejeitar_betas_nao_revisados_por_score(80)
    assert rejeitados_global == 2
    assert undo_stack.count() == 2
    assert len(cur1.betas_nao_revisados) == 0
    assert [r.url for r in cur1.betas_rejeitados] == ["https://yt.com/v40"]
    assert len(cur2.betas_nao_revisados) == 1
    assert [r.url for r in cur2.betas_rejeitados] == ["https://ig.com/p20"]

    undo_stack.undo()
    assert len(cur1.betas_nao_revisados) == 1
    assert len(cur1.betas_rejeitados) == 0
    assert len(cur2.betas_nao_revisados) == 2
    assert len(cur2.betas_rejeitados) == 0


def test_croqui_controller_curadoria_endereca_caminho_direto_em_o1(qapp):
    """Garante que mutações de curadoria endereçam curadoria_betas.conteudo.escaladas.<idx> e escalada_uid diretamente sem varrer a árvore."""
    from aresta_api.proto.generated import beta_pb2, croqui_pb2

    croqui = croqui_pb2.Croqui(uid="croqui_grande_o1", nome="Pico Grande")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_grande"
    for i in range(150):
        esc_i = setor.escaladas.add(uid=f"esc_{i}")
        esc_i.via_esportiva.nome = f"Via {i}"
        for j in range(5):
            esc_i.betas.add(url=f"https://yt.com/{i}_{j}", titulo=f"B {j}")

    cur_esc = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_149")
    for k in range(10):
        cand = cur_esc.betas_nao_revisados.add()
        cand.midia.url = f"https://youtube.com/watch?v=v{k}"
        cand.midia.titulo = f"Video {k}"
        cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
        cand.resultado_llm.llm_confidence_score = 90

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    emissoes_indice: list[bool] = []
    model.indice_uids.indice_alterado.connect(lambda: emissoes_indice.append(True))

    controller.aprovar_beta_curadoria("esc_149", "betas_nao_revisados", 0)
    controller.rejeitar_beta_curadoria("esc_149", "betas_nao_revisados", 0)

    macro_aprovar = undo_stack.command(0)
    assert len(macro_aprovar.comandos) == 2
    assert macro_aprovar.comandos[0].caminho_msg == "curadoria_betas.conteudo.escaladas.0"
    assert macro_aprovar.comandos[1].caminho_msg == "esc_149"
    assert len(emissoes_indice) == 0


def test_croqui_controller_preservar_campos_compativeis_na_troca_de_oneof(qapp):
    """Valida que preservar_campos_compativeis=True copia campos homônimos compatíveis ao trocar variante oneof."""
    from aresta_api.proto.generated import croqui_pb2

    croqui = croqui_pb2.Croqui(uid="croqui_oneof")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_oneof"

    esc = setor.escaladas.add(uid="via_oneof_1")
    esc.via_esportiva.nome = "Meio Cubanos"
    esc.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_6SUP
    esc.via_esportiva.extensao = 25
    esc.via_esportiva.conquistadores.extend(["Autor 1", "Autor 2"])

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. Com preservar_campos_compativeis=False (padrão), não copia campos não informados
    controller.alterar_campo(
        "via_oneof_1",
        campo_nome="via_movel",
        valor_novo=croqui_pb2.ViaMovel(nome="Apenas Nome"),
    )
    assert esc.WhichOneof("tipo") == "via_movel"
    assert esc.via_movel.nome == "Apenas Nome"
    assert not esc.via_movel.HasField("extensao")
    assert list(esc.via_movel.conquistadores) == []
    undo_stack.undo()
    assert esc.WhichOneof("tipo") == "via_esportiva"

    # 2. Com preservar_campos_compativeis=True trocando via_esportiva -> via_movel
    nova_movel = croqui_pb2.ViaMovel(descricao="Fenda clássica")
    controller.alterar_campo(
        "via_oneof_1",
        campo_nome="via_movel",
        valor_novo=nova_movel,
        preservar_campos_compativeis=True,
    )
    assert esc.WhichOneof("tipo") == "via_movel"
    assert esc.via_movel.nome == "Meio Cubanos"
    assert esc.via_movel.dificuldade == croqui_pb2.GrauVia.BR_6SUP
    assert esc.via_movel.extensao == 25
    assert list(esc.via_movel.conquistadores) == ["Autor 1", "Autor 2"]
    assert esc.via_movel.descricao == "Fenda clássica"

    undo_stack.undo()
    assert esc.WhichOneof("tipo") == "via_esportiva"
    assert esc.via_esportiva.extensao == 25

    # 3. Troca via_esportiva -> boulder via tupla de oneof ("tipo") em alterar_em_lote:
    # dificuldade (GrauVia vs GrauBoulder) é ignorada por incompatibilidade de enum, mas nome e conquistadores são copiados
    novo_boulder = croqui_pb2.Boulder(conquistadores=["Sobrescrito"])
    controller.alterar_em_lote(
        [
            {
                "alvo": esc,
                "campos": {
                    "tipo": ("boulder", novo_boulder),
                    "uid": "via_oneof_1",
                },
                "preservar_campos_compativeis": True,
            }
        ]
    )
    assert esc.WhichOneof("tipo") == "boulder"
    assert esc.boulder.nome == "Meio Cubanos"
    assert not esc.boulder.HasField("dificuldade")
    assert list(esc.boulder.conquistadores) == ["Sobrescrito"]


def test_croqui_controller_lote_curadoria_reutiliza_caminhos_em_o1_sem_reconstruir_indice(qapp):
    """
    Lote com dezenas de CuradoriaBetasEscalada e lotes repeated deve reutilizar caminho_res
    em O(1) e não disparar reconstrução de IndiceUidsModel.
    """
    from aresta_api.proto.generated import beta_pb2, croqui_pb2

    croqui = croqui_pb2.Croqui(uid="croqui_perf_lote", nome="Pico Grande")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_perf_lote"

    operacoes: list[dict[str, object]] = []
    for i in range(85):
        esc = setor.escaladas.add(uid=f"esc_perf_{i:03d}")
        esc.via_esportiva.nome = f"Via {i}"
        cur = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid=f"esc_perf_{i:03d}")
        for r in range(50):
            cur.betas_rejeitados.add(
                url=f"https://instagram.com/p/rej_{i}_{r}",
                titulo=f"Rejeitado manual {r}",
                fonte=beta_pb2.FonteMidia.INSTAGRAM,
            )
        cand = cur.betas_nao_scorados.add()
        cand.midia.url = f"https://youtube.com/watch?v=vid_{i:03d}"
        cand.midia.titulo = f"Via {i} Pico Grande"
        cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE

        promovido = beta_pb2.CandidatoMidiaBeta()
        promovido.CopyFrom(cand)
        promovido.resultado_llm.llm_confidence_score = 92
        promovido.resultado_llm.llm_reasoning = "Correspondência exata"
        operacoes.append(
            {
                "alvo": f"curadoria_betas.conteudo.escaladas.{i}",
                "campos": {
                    "betas_nao_scorados": [],
                    "betas_nao_revisados": [promovido],
                },
            }
        )

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    emissoes_indice: list[bool] = []
    model.indice_uids.indice_alterado.connect(lambda: emissoes_indice.append(True))

    controller.alterar_em_lote(operacoes, texto_macro="Pontuar Lote O(1)")

    assert len(emissoes_indice) == 0
    assert undo_stack.count() == 1
    assert len(croqui.curadoria_betas.conteudo.escaladas[0].betas_nao_scorados) == 0
    assert len(croqui.curadoria_betas.conteudo.escaladas[84].betas_nao_revisados) == 1

    undo_stack.undo()
    assert len(croqui.curadoria_betas.conteudo.escaladas[0].betas_nao_scorados) == 1
    assert len(croqui.curadoria_betas.conteudo.escaladas[84].betas_nao_revisados) == 0

    # Também valida adicionar_multiplos_repeated e alterar_multiplos_repeated_items com objeto Message
    controller.adicionar_multiplos_repeated(croqui, "creditos", 0, ["Autor A", "Autor B"])
    controller.alterar_multiplos_repeated_items(
        croqui,
        "creditos",
        [(0, "Autor A", "Autor A2"), (1, "Autor B", "Autor B2")],
    )
    assert list(croqui.creditos) == ["Autor A2", "Autor B2"]
    assert len(emissoes_indice) == 0


def test_croqui_controller_pontuar_betas_em_lote_preserva_snippets_ordena_e_falha_cedo(qapp):
    """
    Valida que pontuar_betas_em_lote promove candidatos de betas_nao_scorados para
    betas_nao_revisados preservando snippets e metadados originais, mesclando em ordem
    decrescente com itens existentes, revertendo em 1 undo e validando erros fail-fast.
    """
    import pytest

    from aresta_api.proto.generated import beta_pb2, croqui_pb2

    croqui = croqui_pb2.Croqui(uid="croqui_pontuar_lote", nome="Pedra Grande")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_pontuar"
    esc1 = setor.escaladas.add(uid="esc_pont_1")
    esc1.via_esportiva.nome = "Via Inanição"
    esc2 = setor.escaladas.add(uid="esc_pont_2")
    esc2.boulder.nome = "Via Sem Curadoria"

    cur1 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_pont_1")
    cand_a = cur1.betas_nao_scorados.add()
    cand_a.midia.url = "https://www.youtube.com/watch?v=JZsMiVEl8YA&t=5s"
    cand_a.midia.titulo = "Inanição Pedra Grande de Igarapé"
    cand_a.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    cand_a.match_multiplas_fontes = True
    cand_a.match_nome_no_snippet = True
    cand_a.snippets.extend(["Cadena na via Inanição em Igarapé", "Snippet 2"])

    cand_b = cur1.betas_nao_scorados.add()
    cand_b.midia.url = "https://instagram.com/p/CandB"
    cand_b.midia.titulo = "Menção ambígua"
    cand_b.midia.fonte = beta_pb2.FonteMidia.INSTAGRAM
    cand_b.snippets.append("Foto na base")

    cand_restante = cur1.betas_nao_scorados.add()
    cand_restante.midia.url = "https://tiktok.com/@user/video/999"
    cand_restante.midia.titulo = "Não avaliado agora"
    cand_restante.midia.fonte = beta_pb2.FonteMidia.TIKTOK

    existente = cur1.betas_nao_revisados.add()
    existente.midia.url = "https://blog.exemplo.com/antigo"
    existente.midia.titulo = "Existente 80"
    existente.midia.fonte = beta_pb2.FonteMidia.BLOG
    existente.resultado_llm.llm_confidence_score = 80
    existente.resultado_llm.llm_reasoning = "Antigo 80"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # Erros fail-fast não devem mutar o modelo
    with pytest.raises(ValueError, match="não vazia"):
        controller.pontuar_betas_em_lote([])

    with pytest.raises(KeyError, match="esc_inexistente"):
        controller.pontuar_betas_em_lote(
            [
                {
                    "escalada_uid": "esc_inexistente",
                    "avaliacoes": [
                        {
                            "url": "https://youtube.com/watch?v=JZsMiVEl8YA",
                            "llm_confidence_score": 90,
                            "llm_reasoning": "Ok",
                        }
                    ],
                }
            ]
        )

    with pytest.raises(ValueError, match="não possui candidatos"):
        controller.pontuar_betas_em_lote(
            [
                {
                    "escalada_uid": "esc_pont_2",
                    "avaliacoes": [
                        {
                            "url": "https://youtube.com/watch?v=abc",
                            "llm_confidence_score": 90,
                            "llm_reasoning": "Ok",
                        }
                    ],
                }
            ]
        )

    with pytest.raises(ValueError, match="não vazia"):
        controller.pontuar_betas_em_lote([{"escalada_uid": "esc_pont_1", "avaliacoes": []}])

    with pytest.raises(ValueError, match="não encontrado em betas_nao_scorados"):
        controller.pontuar_betas_em_lote(
            [
                {
                    "escalada_uid": "esc_pont_1",
                    "avaliacoes": [
                        {
                            "url": "https://youtube.com/watch?v=DESCONHECIDO",
                            "llm_confidence_score": 90,
                            "llm_reasoning": "Ok",
                        }
                    ],
                }
            ]
        )

    with pytest.raises(ValueError, match="duplicada"):
        controller.pontuar_betas_em_lote(
            [
                {
                    "escalada_uid": "esc_pont_1",
                    "avaliacoes": [
                        {
                            "url": "https://youtube.com/watch?v=JZsMiVEl8YA",
                            "llm_confidence_score": 95,
                            "llm_reasoning": "Ok",
                        },
                        {
                            "url": "https://youtube.com/watch?v=JZsMiVEl8YA",
                            "llm_confidence_score": 90,
                            "llm_reasoning": "Dup",
                        },
                    ],
                }
            ]
        )

    with pytest.raises(ValueError, match="0 e 100"):
        controller.pontuar_betas_em_lote(
            [
                {
                    "escalada_uid": "esc_pont_1",
                    "avaliacoes": [
                        {
                            "url": "https://youtube.com/watch?v=JZsMiVEl8YA",
                            "llm_confidence_score": True,
                            "llm_reasoning": "Booleano inválido",
                        }
                    ],
                }
            ]
        )

    with pytest.raises(ValueError, match="llm_reasoning"):
        controller.pontuar_betas_em_lote(
            [
                {
                    "escalada_uid": "esc_pont_1",
                    "avaliacoes": [
                        {
                            "url": "https://youtube.com/watch?v=JZsMiVEl8YA",
                            "llm_confidence_score": 95,
                            "llm_reasoning": "   ",
                        }
                    ],
                }
            ]
        )

    assert undo_stack.count() == 0

    # Execução válida cobrindo as 3 faixas canônicas (>= 80 auto-aprova, 30..79 revisão humana, < 30 auto-rejeita)
    cand_c = cur1.betas_nao_scorados.add()
    cand_c.midia.url = "https://pt.scribd.com/document/999/Guia"
    cand_c.midia.titulo = "PDF Scribd Ruído"
    cand_c.midia.fonte = beta_pb2.FonteMidia.OUTRO_UGC

    cand_dup_aprov = cur1.betas_nao_scorados.add()
    cand_dup_aprov.midia.url = "https://youtube.com/watch?v=JaAprovado1"
    cand_dup_aprov.midia.titulo = "Já aprovado antes"
    cand_dup_aprov.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    esc1.betas.add(
        url="https://youtube.com/shorts/JaAprovado1",
        titulo="Já aprovado antes",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )

    cand_dup_rej = cur1.betas_nao_scorados.add()
    cand_dup_rej.midia.url = "https://pt.scribd.com/document/888/JaRejeitado"
    cand_dup_rej.midia.titulo = "PDF já rejeitado antes"
    cand_dup_rej.midia.fonte = beta_pb2.FonteMidia.OUTRO_UGC
    cur1.betas_rejeitados.add(
        url="https://pt.scribd.com/document/888/JaRejeitado",
        titulo="Já rejeitado antes",
        fonte=beta_pb2.FonteMidia.OUTRO_UGC,
    )

    resumo = controller.pontuar_betas_em_lote(
        [
            {
                "escalada_uid": "esc_pont_1",
                "avaliacoes": [
                    {
                        "url": "https://instagram.com/p/CandB",
                        "llm_confidence_score": 60,
                        "llm_reasoning": "Apenas foto na base (faixa amarela).",
                    },
                    {
                        "url": "https://youtube.com/watch?v=JZsMiVEl8YA",
                        "llm_confidence_score": 98,
                        "llm_reasoning": "Vídeo exato da via Inanição em Igarapé.",
                    },
                    {
                        "url": "https://youtube.com/watch?v=JaAprovado1",
                        "llm_confidence_score": 80,
                        "llm_reasoning": "Mesmo vídeo já aprovado (deduplicado).",
                    },
                    {
                        "url": "https://pt.scribd.com/document/999/Guia",
                        "llm_confidence_score": 20,
                        "llm_reasoning": "Apenas PDF no Scribd.",
                    },
                    {
                        "url": "https://pt.scribd.com/document/888/JaRejeitado",
                        "llm_confidence_score": 10,
                        "llm_reasoning": "PDF duplicado já rejeitado.",
                    },
                ],
            }
        ],
        context_path="mcp_contexto_teste",
    )
    assert resumo == {
        "escaladas_atualizadas": 1,
        "candidatos_pontuados": 5,
        "aprovados_automaticamente": 2,
        "enviados_revisao_humana": 1,
        "rejeitados_automaticamente": 2,
    }
    assert undo_stack.count() == 1
    assert [c.midia.url for c in cur1.betas_nao_scorados] == ["https://tiktok.com/@user/video/999"]
    # >= 80 foi aprovado direto em Escalada.betas (deduplicando shorts == watch?v=)
    assert [b.url for b in esc1.betas] == [
        "https://youtube.com/shorts/JaAprovado1",
        "https://www.youtube.com/watch?v=JZsMiVEl8YA&t=5s",
    ]
    # 30..79 foi para betas_nao_revisados mesclado e ordenado decrescente preservando snippets
    assert [c.resultado_llm.llm_confidence_score for c in cur1.betas_nao_revisados] == [80, 60]
    amarelo = cur1.betas_nao_revisados[1]
    assert list(amarelo.snippets) == ["Foto na base"]
    assert amarelo.resultado_llm.llm_reasoning == "Apenas foto na base (faixa amarela)."
    # < 30 foi rejeitado direto para betas_rejeitados (sem duplicar existente)
    assert len(cur1.betas_rejeitados) == 2
    assert "https://pt.scribd.com/document/999/Guia" in [r.url for r in cur1.betas_rejeitados]

    # 1 Undo reverte tudo atomicamente (betas aprovados, não scorados, não revisados e rejeitados)
    undo_stack.undo()
    assert len(esc1.betas) == 1
    assert len(cur1.betas_nao_scorados) == 6
    assert len(cur1.betas_nao_revisados) == 1
    assert len(cur1.betas_rejeitados) == 1
    assert cur1.betas_nao_revisados[0].midia.url == "https://blog.exemplo.com/antigo"

    # Testa fronteiras exatas 30 (amarelo) e 29 (vermelho)
    resumo_fronteiras = controller.pontuar_betas_em_lote(
        [
            {
                "escalada_uid": "esc_pont_1",
                "avaliacoes": [
                    {
                        "url": "https://instagram.com/p/CandB",
                        "llm_confidence_score": 30,
                        "llm_reasoning": "Fronteira inferior do amarelo.",
                    },
                    {
                        "url": "https://pt.scribd.com/document/999/Guia",
                        "llm_confidence_score": 29,
                        "llm_reasoning": "Fronteira superior do vermelho.",
                    },
                ],
            }
        ]
    )
    assert resumo_fronteiras["enviados_revisao_humana"] == 1
    assert resumo_fronteiras["rejeitados_automaticamente"] == 1
    assert resumo_fronteiras["aprovados_automaticamente"] == 0
    assert any(c.midia.url == "https://instagram.com/p/CandB" for c in cur1.betas_nao_revisados)
    assert any(r.url == "https://pt.scribd.com/document/999/Guia" for r in cur1.betas_rejeitados)


def test_adicionar_betas_para_revisao_e_remover_por_url_com_undo_redo_e_resgate(qapp):
    """
    Valida CroquiController.adicionar_betas_para_revisao e remover_betas_por_url cobrindo:
    - Adição sem score (betas_nao_scorados) e com score (betas_nao_revisados ordenado)
    - Inferência automática de FonteMidia e aceitação de fonte explícita
    - Resgate incondicional de betas_rejeitados preservando metadados
    - Preservação de item já aprovado em Escalada.betas sem duplicar (inclusive /shorts/ vs /watch?v=)
    - Atualização/promoção de item já pendente sem duplicar
    - Remoção por URL de aprovados/pendentes com bloqueio ou exclusão definitiva
    - Reversibilidade integral via Undo/Redo e validações fail-fast
    """
    from aresta_api.proto.generated import beta_pb2, croqui_pb2

    croqui = croqui_pb2.Croqui(uid="croqui_cur_mcp", id="br_mg_teste", nome="Pico Teste")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_cur_1"
    esc = setor.escaladas.add(uid="esc_cur_1")
    esc.via_esportiva.nome = "Via Clássica"
    esc.betas.add(
        url="https://youtube.com/watch?v=ja_aprovada",
        titulo="Já Aprovada",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )

    cur = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_cur_1")
    cur.betas_rejeitados.add(
        url="https://youtube.com/watch?v=rejeitada_manual",
        titulo="Rejeitada Manual",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )
    cur.betas_rejeitados.add(
        url="https://instagram.com/reel/CreelAuto1",
        titulo="Reel Rejeitado",
        fonte=beta_pb2.FonteMidia.INSTAGRAM,
    )
    cand_nr_ex = cur.betas_nao_revisados.add()
    cand_nr_ex.midia.url = "https://blog.com/post-existente"
    cand_nr_ex.midia.titulo = "Post Existente"
    cand_nr_ex.midia.fonte = beta_pb2.FonteMidia.BLOG
    cand_nr_ex.resultado_llm.llm_confidence_score = 70
    cand_nr_ex.resultado_llm.llm_reasoning = "Menção razoável."

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. Lote de adições variado (sem score, com score, resgate de rejeitados, /shorts/ já aprovada, atualização)
    res_add = controller.adicionar_betas_para_revisao(
        [
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://youtu.be/novo_sem_score?si=tracking",
                "titulo": "Vídeo Sem Score",
                "snippets": ["Trecho 1"],
            },
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://youtube.com/watch?v=rejeitada_manual",
                "llm_confidence_score": 92,
                "llm_reasoning": "Beta real resgatado manualmente.",
            },
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://instagram.com/reels/CreelAuto1/",
            },
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://youtube.com/shorts/ja_aprovada",
                "titulo": "Tentativa Duplicada Shorts",
            },
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://instagram.com/escalador_generico",
                "titulo": "Perfil Escalador",
                "fonte": "INSTAGRAM",
                "llm_confidence_score": 55,
                "llm_reasoning": "Perfil do conquistador.",
            },
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://blog.com/post-existente",
                "snippets": ["Trecho extra"],
            },
        ]
    )
    assert res_add == {
        "adicionados_nao_revisados": 2,
        "adicionados_nao_scorados": 2,
        "resgatados_de_rejeitados": 2,
        "ja_aprovados": 1,
    }
    assert undo_stack.count() == 1
    assert len(cur.betas_rejeitados) == 0
    assert [c.midia.url for c in cur.betas_nao_scorados] == [
        "https://youtube.com/watch?v=novo_sem_score",
        "https://instagram.com/reel/CreelAuto1",
    ]
    assert cur.betas_nao_scorados[1].midia.titulo == "Reel Rejeitado"
    assert [
        (c.midia.url, c.resultado_llm.llm_confidence_score) for c in cur.betas_nao_revisados
    ] == [
        ("https://youtube.com/watch?v=rejeitada_manual", 92),
        ("https://blog.com/post-existente", 70),
        ("https://instagram.com/escalador_generico", 55),
    ]
    assert cur.betas_nao_revisados[0].midia.titulo == "Rejeitada Manual"
    assert list(cur.betas_nao_revisados[1].snippets) == ["Trecho extra"]

    # 2. Promover item existente em betas_nao_scorados com score via adicionar_betas_para_revisao
    res_prom = controller.adicionar_betas_para_revisao(
        [
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://youtube.com/watch?v=novo_sem_score",
                "snippets": ["Trecho 2"],
                "llm_confidence_score": 88,
                "llm_reasoning": "Mostra a via inteira.",
            }
        ]
    )
    assert res_prom["adicionados_nao_revisados"] == 1
    assert [c.midia.url for c in cur.betas_nao_scorados] == [
        "https://instagram.com/reel/CreelAuto1"
    ]
    promovido = next(
        c
        for c in cur.betas_nao_revisados
        if c.midia.url == "https://youtube.com/watch?v=novo_sem_score"
    )
    assert list(promovido.snippets) == ["Trecho 1", "Trecho 2"]
    assert promovido.resultado_llm.llm_confidence_score == 88

    # 3. Remover beta aprovado (com bloqueio padrão -> betas_rejeitados) e beta pendente (sem bloqueio)
    res_rem = controller.remover_betas_por_url(
        [
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://youtube.com/watch?v=ja_aprovada",
            },
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://instagram.com/reel/CreelAuto1",
                "bloquear_futura_coleta": False,
            },
        ]
    )
    assert res_rem == {
        "removidos_de_aprovados": 1,
        "removidos_de_pendentes": 1,
        "movidos_para_rejeitados": 1,
    }
    assert len(esc.betas) == 0
    assert len(cur.betas_nao_scorados) == 0
    assert [m.url for m in cur.betas_rejeitados] == ["https://youtube.com/watch?v=ja_aprovada"]

    # 4. Remover definitivamente um item que está em betas_rejeitados (bloquear_futura_coleta=False)
    res_rem_rej = controller.remover_betas_por_url(
        [
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://youtube.com/watch?v=ja_aprovada",
                "bloquear_futura_coleta": False,
            }
        ]
    )
    assert res_rem_rej["movidos_para_rejeitados"] == 0
    assert len(cur.betas_rejeitados) == 0

    # 5. Undo / Redo integral até o estado inicial
    while undo_stack.canUndo():
        undo_stack.undo()
    assert len(esc.betas) == 1
    assert len(cur.betas_rejeitados) == 2
    assert len(cur.betas_nao_scorados) == 0
    assert len(cur.betas_nao_revisados) == 1

    while undo_stack.canRedo():
        undo_stack.redo()
    assert len(esc.betas) == 0
    assert len(cur.betas_rejeitados) == 0

    # 6. Apenas itens já aprovados não empilha macro vazio no histórico
    qtd_hist = undo_stack.count()
    res_noop = controller.adicionar_betas_para_revisao(
        [
            {
                "escalada_uid": "esc_cur_1",
                "url": "https://youtube.com/watch?v=inexistente",
                "fonte": beta_pb2.FonteMidia.YOUTUBE,
            }
        ]
    )
    assert res_noop["adicionados_nao_scorados"] == 1
    assert undo_stack.count() == qtd_hist + 1

    # Escalar nova adição em nova via que ainda não tinha entrada em curadoria_betas e já aprovada -> no-op
    esc2 = setor.escaladas.add(uid="esc_cur_2")
    esc2.betas.add(url="https://youtube.com/watch?v=so_aprovada", fonte=beta_pb2.FonteMidia.YOUTUBE)
    idx_antes_noop = undo_stack.count()
    assert controller.adicionar_betas_para_revisao(
        [{"escalada_uid": "esc_cur_2", "url": "https://youtube.com/watch?v=so_aprovada"}]
    ) == {
        "adicionados_nao_revisados": 0,
        "adicionados_nao_scorados": 0,
        "resgatados_de_rejeitados": 0,
        "ja_aprovados": 1,
    }
    assert undo_stack.count() == idx_antes_noop


def test_adicionar_e_remover_betas_validacoes_fail_fast(qapp):
    """Garante rejeição fail-fast antes de mutar o modelo em parâmetros inválidos."""
    import pytest

    from aresta_api.proto.generated import croqui_pb2

    croqui = croqui_pb2.Croqui(uid="croqui_ff", id="br_mg_ff", nome="FF")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_ff"
    esc_ff = setor.escaladas.add(uid="esc_ff")
    esc_ff.via_esportiva.nome = "Via FF"
    esc_ff.betas.add(url="https://youtube.com/watch?v=existente_ff")

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    with pytest.raises(ValueError, match="lista não vazia"):
        controller.adicionar_betas_para_revisao([])

    with pytest.raises(ValueError, match="URL inválida"):
        controller.adicionar_betas_para_revisao([{"escalada_uid": "esc_ff", "url": "sem_dominio"}])

    with pytest.raises(ValueError, match="duplicada"):
        controller.adicionar_betas_para_revisao(
            [
                {"escalada_uid": "esc_ff", "url": "https://youtube.com/watch?v=abc"},
                {"escalada_uid": "esc_ff", "url": "https://youtu.be/abc"},
            ]
        )

    with pytest.raises(ValueError, match="Fonte"):
        controller.adicionar_betas_para_revisao(
            [
                {
                    "escalada_uid": "esc_ff",
                    "url": "https://youtube.com/watch?v=abc",
                    "fonte": "INVALIDA",
                }
            ]
        )

    with pytest.raises(ValueError, match="Não foi possível inferir"):
        controller.adicionar_betas_para_revisao(
            [{"escalada_uid": "esc_ff", "url": "https://instagram.com/apenas_perfil"}]
        )

    with pytest.raises(ValueError, match="snippets"):
        controller.adicionar_betas_para_revisao(
            [
                {
                    "escalada_uid": "esc_ff",
                    "url": "https://youtube.com/watch?v=abc",
                    "snippets": "texto_solto",
                }
            ]
        )

    with pytest.raises(ValueError, match="llm_confidence_score"):
        controller.adicionar_betas_para_revisao(
            [
                {
                    "escalada_uid": "esc_ff",
                    "url": "https://youtube.com/watch?v=abc",
                    "llm_confidence_score": 85,
                }
            ]
        )

    with pytest.raises(ValueError, match="llm_confidence_score"):
        controller.adicionar_betas_para_revisao(
            [
                {
                    "escalada_uid": "esc_ff",
                    "url": "https://youtube.com/watch?v=abc",
                    "llm_confidence_score": 150,
                    "llm_reasoning": "Inválido",
                }
            ]
        )

    with pytest.raises(ValueError, match="lista não vazia"):
        controller.remover_betas_por_url([])

    with pytest.raises(ValueError, match="URL inválida"):
        controller.remover_betas_por_url([{"escalada_uid": "esc_ff", "url": ""}])

    with pytest.raises(ValueError, match="duplicada"):
        controller.remover_betas_por_url(
            [
                {"escalada_uid": "esc_ff", "url": "https://youtube.com/watch?v=existente_ff"},
                {"escalada_uid": "esc_ff", "url": "https://youtu.be/existente_ff"},
            ]
        )

    with pytest.raises(ValueError, match="não encontrada"):
        controller.remover_betas_por_url(
            [{"escalada_uid": "esc_ff", "url": "https://youtube.com/watch?v=nao_existe"}]
        )

    assert undo_stack.count() == 0
    assert len(esc_ff.betas) == 1


def test_croqui_controller_lote_por_score_respeita_alvos_filtrados_com_undo_redo(qapp):
    """Garante que aprovar/rejeitar em lote por score restringe a mutação a alvos_filtrados quando informado."""
    from aresta_api.proto.generated import beta_pb2, croqui_pb2

    croqui = croqui_pb2.Croqui(uid="croqui_lote_filtrado")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_1"
    esc1 = setor.escaladas.add(uid="esc_1")
    esc1.via_esportiva.nome = "Via 1"
    esc2 = setor.escaladas.add(uid="esc_2")
    esc2.via_esportiva.nome = "Via 2"

    cur1 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_1")
    for score, url in [
        (95, "https://yt.com/ignorado_95"),
        (85, "https://yt.com/alvo_85"),
        (40, "https://yt.com/ignorado_40"),
        (30, "https://yt.com/alvo_30"),
    ]:
        cand = cur1.betas_nao_revisados.add()
        cand.midia.url = url
        cand.midia.titulo = url
        cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
        cand.resultado_llm.llm_confidence_score = score

    cur2 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_2")
    for score, url in [
        (90, "https://ig.com/ignorado_90"),
        (25, "https://ig.com/alvo_25"),
    ]:
        cand = cur2.betas_nao_revisados.add()
        cand.midia.url = url
        cand.midia.titulo = url
        cand.midia.fonte = beta_pb2.FonteMidia.INSTAGRAM
        cand.resultado_llm.llm_confidence_score = score

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # Conjunto vazio não altera nada nem empilha comando
    assert controller.aprovar_betas_nao_revisados_por_score(80, alvos_filtrados=set()) == 0
    assert controller.rejeitar_betas_nao_revisados_por_score(80, alvos_filtrados=set()) == 0
    assert undo_stack.count() == 0

    # 1. Aprova apenas ("esc_1", 1) -> alvo_85, preservando ignorado_95 e ignorado_90
    aprovados = controller.aprovar_betas_nao_revisados_por_score(
        80,
        alvos_filtrados={("esc_1", 1)},
    )
    assert aprovados == 1
    assert undo_stack.count() == 1
    assert [b.url for b in esc1.betas] == ["https://yt.com/alvo_85"]
    assert [c.midia.url for c in cur1.betas_nao_revisados] == [
        "https://yt.com/ignorado_95",
        "https://yt.com/ignorado_40",
        "https://yt.com/alvo_30",
    ]
    assert len(esc2.betas) == 0

    # 2. Rejeita apenas ("esc_1", 2) -> alvo_30 e ("esc_2", 1) -> alvo_25, preservando ignorado_40
    rejeitados = controller.rejeitar_betas_nao_revisados_por_score(
        80,
        alvos_filtrados={("esc_1", 2), ("esc_2", 1)},
    )
    assert rejeitados == 2
    assert undo_stack.count() == 2
    assert [c.midia.url for c in cur1.betas_nao_revisados] == [
        "https://yt.com/ignorado_95",
        "https://yt.com/ignorado_40",
    ]
    assert [r.url for r in cur1.betas_rejeitados] == ["https://yt.com/alvo_30"]
    assert [c.midia.url for c in cur2.betas_nao_revisados] == ["https://ig.com/ignorado_90"]
    assert [r.url for r in cur2.betas_rejeitados] == ["https://ig.com/alvo_25"]

    # Undo/Redo atômico de ambas as operações filtradas
    undo_stack.undo()
    assert len(cur1.betas_rejeitados) == 0
    assert len(cur2.betas_rejeitados) == 0
    assert len(cur1.betas_nao_revisados) == 3
    undo_stack.undo()
    assert len(esc1.betas) == 0
    assert len(cur1.betas_nao_revisados) == 4
    undo_stack.redo()
    undo_stack.redo()
    assert [b.url for b in esc1.betas] == ["https://yt.com/alvo_85"]
    assert [r.url for r in cur1.betas_rejeitados] == ["https://yt.com/alvo_30"]


def test_substituir_imagem_mapa_remove_antiga_orfa_no_disco_e_restaura_no_undo_pos_salvamento(
    qapp, tmp_path
):
    from aresta_api.proto.generated import croqui_pb2
    from editor.commands.comandos_protobuf import deserializar_comando
    from editor.core.diario import GerenciadorDiario

    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir()
    bytes_v1 = b"RIFF_v1_antigo"
    bytes_v2 = b"RIFF_v2_novo"
    arq_v1 = pasta_img / "mapa_v1.webp"
    arq_v1.write_bytes(bytes_v1)

    croqui = croqui_pb2.Croqui(uid="crq_sub_orfa", nome="Teste")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "set_sub_orfa"
    mapa = setor.mapas.add(
        caminho_imagem_mapa="imagens/mapa_v1.webp",
        largura_mapa=800,
        altura_mapa=600,
    )

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    controller.substituir_imagem_mapa(
        mapa,
        "imagens/mapa_v2.webp",
        bytes_v2,
        1000,
        750,
    )

    # 1. Antes do salvamento: tombstone imediato oculta mapa_v1
    assert mapa.caminho_imagem_mapa == "imagens/mapa_v2.webp"
    assert model.obter_bytes_imagem("imagens/mapa_v1.webp") is None
    assert "imagens/mapa_v1.webp" in model.obter_imagens_removidas()
    assert model.obter_bytes_imagem("imagens/mapa_v2.webp") == bytes_v2

    # 2. Grava comando no diário (como ocorreria em produção antes/depois do salvamento)
    diario = GerenciadorDiario(tmp_path)
    diario.gravar_comando_pendente(undo_stack.command(0))
    diario.consolidar_salvamento()

    # 3. Salvamento remove mapa_v1.webp do disco e grava mapa_v2.webp
    model.extrair_arquivos_e_serializar(tmp_path)
    assert not arq_v1.exists()
    assert (pasta_img / "mapa_v2.webp").read_bytes() == bytes_v2

    # 4. Undo após salvamento restaura mapa_v1 em RAM e remove mapa_v2 (tombstone)
    undo_stack.undo()
    assert mapa.caminho_imagem_mapa == "imagens/mapa_v1.webp"
    assert model.obter_bytes_imagem("imagens/mapa_v1.webp") == bytes_v1
    assert model.obter_bytes_imagem("imagens/mapa_v2.webp") is None

    # 5. Re-salvar restaura mapa_v1.webp no disco e remove mapa_v2.webp do disco
    model.extrair_arquivos_e_serializar(tmp_path)
    assert arq_v1.read_bytes() == bytes_v1
    assert not (pasta_img / "mapa_v2.webp").exists()

    # 6. Redo remove mapa_v1 novamente e deserialização do diário preserva restauração
    undo_stack.redo()
    model.extrair_arquivos_e_serializar(tmp_path)
    assert not arq_v1.exists()
    assert (pasta_img / "mapa_v2.webp").read_bytes() == bytes_v2

    comandos_salvos = diario.ler_diario_salvo()
    assert len(comandos_salvos) == 1
    cmd_reidratado = deserializar_comando(comandos_salvos[0], model)
    cmd_reidratado.undo()
    assert mapa.caminho_imagem_mapa == "imagens/mapa_v1.webp"
    assert model.obter_bytes_imagem("imagens/mapa_v1.webp") == bytes_v1


def test_alterar_campo_imagem_preserva_imagem_compartilhada_e_remove_exclusiva(qapp, tmp_path):
    from aresta_api.proto.generated import croqui_pb2

    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir()
    arq_comp = pasta_img / "compartilhada.webp"
    arq_comp.write_bytes(b"bytes_comp")
    arq_excl = pasta_img / "exclusiva.webp"
    arq_excl.write_bytes(b"bytes_excl")

    croqui = croqui_pb2.Croqui(
        uid="crq_campo_img",
        nome="Teste",
        caminho_thumbnail="imagens/compartilhada.webp",
    )
    croqui.paginas.explorar.conteudo.conteudo = (
        "Usada também no markdown: ![Capa](imagens/compartilhada.webp)"
    )
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "set_capa"
    setor.caminho_imagem_capa = "imagens/exclusiva.webp"

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. Trocar thumbnail cuja imagem ainda é referenciada no Markdown NÃO remove a antiga
    controller.alterar_campo_imagem(
        croqui,
        "caminho_thumbnail",
        "imagens/compartilhada.webp",
        b"bytes_comp",
        "imagens/nova_thumb.webp",
        b"bytes_nova_thumb",
    )
    assert "imagens/compartilhada.webp" not in model.obter_imagens_removidas()
    assert model.obter_bytes_imagem("imagens/compartilhada.webp") == b"bytes_comp"

    # 2. Limpar capa exclusiva do setor remove reversivelmente do disco
    controller.alterar_campo_imagem(
        setor,
        "caminho_imagem_capa",
        "imagens/exclusiva.webp",
        None,
        "",
        None,
    )
    assert "imagens/exclusiva.webp" in model.obter_imagens_removidas()
    model.extrair_arquivos_e_serializar(tmp_path)
    assert arq_comp.exists()
    assert not arq_excl.exists()

    undo_stack.undo()
    assert setor.caminho_imagem_capa == "imagens/exclusiva.webp"
    assert model.obter_bytes_imagem("imagens/exclusiva.webp") == b"bytes_excl"


def test_migrar_setor_nao_remove_imagens_do_disco(qapp, tmp_path):
    from aresta_api.proto.generated import croqui_pb2

    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir()
    arq_mapa = pasta_img / "mapa_migrado.webp"
    arq_mapa.write_bytes(b"bytes_mapa_migrado")

    croqui = croqui_pb2.Croqui(uid="crq_mig_img", nome="Teste")
    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.uid = "set_mig_1"
    sg_setor.setor.conteudo.nome = "Setor Origem"
    sg_setor.setor.conteudo.mapas.add(caminho_imagem_mapa="imagens/mapa_migrado.webp")
    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.uid = "grp_mig_1"
    sg_grupo.grupo.conteudo.nome = "Grupo Destino"

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    controller.migrar_setor(
        pai_origem=croqui,
        campo_origem="setores_ou_grupos",
        indice_origem=0,
        pai_destino=sg_grupo.grupo.conteudo,
        campo_destino="setores",
        indice_destino=0,
    )

    assert "imagens/mapa_migrado.webp" not in model.obter_imagens_removidas()
    model.extrair_arquivos_e_serializar(tmp_path)
    assert arq_mapa.exists()


def test_migracoes_e_lote_preservam_traducoes_e_exclusao_poda_com_undo_redo(qapp, tmp_path):
    """Valida preservação de traduções em migrações/alterar_campos_lote e poda reversível na exclusão."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.core.traducoes_croqui import (
        EntradaTraducao,
        SidecarTraducao,
        calcular_hash_origem,
        carregar_sidecar_traducao,
    )

    croqui = croqui_pb2.Croqui(
        uid="CrqCtrlTrad001", nome="Croqui Ctrl", idioma_original="pt-BR", resumo="Resumo"
    )
    sg_setor = croqui.setores_ou_grupos.add()
    setor_orig = sg_setor.setor.conteudo
    setor_orig.uid = "SetCtrlTrad001"
    setor_orig.nome = "Setor Origem"
    esc = setor_orig.escaladas.add(uid="EscCtrlTrad001")
    esc.via_esportiva.nome = "Via 1"
    esc.via_esportiva.descricao = "Desc via 1"

    sg_grupo = croqui.setores_ou_grupos.add()
    grupo_dest = sg_grupo.grupo.conteudo
    grupo_dest.uid = "GrpCtrlTrad001"
    grupo_dest.nome = "Grupo Destino"
    setor_dest = grupo_dest.setores.add().conteudo
    setor_dest.uid = "SetCtrlDest001"
    setor_dest.nome = "Setor Destino"

    sub_pag = croqui.paginas.regras.subpaginas.add(uid="PagCtrlTrad001", titulo="Regra 1")
    sub_pag.conteudo.conteudo = "Corpo regra"
    croqui.patrocinadores.add(uid="PatKeepTrad001", nome="Apoiador 1", mensagem="Valeu 1")
    croqui.patrocinadores.add(uid="PatDropTrad001", nome="Apoiador 2", mensagem="Valeu 2")

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    h = calcular_hash_origem("orig")
    model.definir_sidecar_traducao_memoria(
        "en",
        SidecarTraducao(
            idioma="en",
            entidades={
                "CrqCtrlTrad001": {
                    "resumo": EntradaTraducao(texto="Summary", hash_origem=h, origem="humano")
                },
                "SetCtrlTrad001": {
                    "descricao": EntradaTraducao(texto="Origin sector", hash_origem=h, origem="ia")
                },
                "EscCtrlTrad001": {
                    "descricao": EntradaTraducao(texto="Route 1 desc", hash_origem=h, origem="ia")
                },
                "PagCtrlTrad001": {
                    "titulo": EntradaTraducao(texto="Rule 1", hash_origem=h, origem="humano")
                },
                "PatKeepTrad001": {
                    "mensagem": EntradaTraducao(texto="Thanks 1", hash_origem=h, origem="ia")
                },
                "PatDropTrad001": {
                    "mensagem": EntradaTraducao(texto="Thanks 2", hash_origem=h, origem="ia")
                },
            },
        ),
    )

    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. Migrar setor, escalada e página preserva 100% das traduções em memória
    controller.migrar_escalada(setor_orig, 0, setor_dest, 0)
    assert model.obter_entrada_traducao_memoria("en", "EscCtrlTrad001", "descricao") is not None

    controller.migrar_setor(
        pai_origem=croqui,
        campo_origem="setores_ou_grupos",
        indice_origem=0,
        pai_destino=grupo_dest,
        campo_destino="setores",
        indice_destino=1,
    )
    assert model.obter_entrada_traducao_memoria("en", "SetCtrlTrad001", "descricao") is not None

    controller.migrar_pagina(croqui.paginas.regras, 0, croqui.paginas.explorar, 0)
    assert model.obter_entrada_traducao_memoria("en", "PagCtrlTrad001", "titulo") is not None

    # 2. alterar_em_lote substituindo lista repeated preserva UID mantido e poda UID removido
    pat_mantido = croqui_pb2.Patrocinador(
        uid="PatKeepTrad001", nome="Apoiador 1", mensagem="Valeu 1 editado"
    )
    controller.alterar_em_lote(
        [{"alvo": croqui, "campo": "patrocinadores", "valor": [pat_mantido]}]
    )
    assert model.obter_entrada_traducao_memoria("en", "PatKeepTrad001", "mensagem") is not None
    assert model.obter_entrada_traducao_memoria("en", "PatDropTrad001", "mensagem") is None
    undo_stack.undo()
    assert model.obter_entrada_traducao_memoria("en", "PatDropTrad001", "mensagem") is not None
    undo_stack.redo()
    assert model.obter_entrada_traducao_memoria("en", "PatDropTrad001", "mensagem") is None

    # 3. Remover setor via controller poda suas traduções com Undo/Redo e reflete no disco ao salvar
    controller.remover_repeated(grupo_dest, "setores", 1)
    assert model.obter_entrada_traducao_memoria("en", "SetCtrlTrad001", "descricao") is None
    assert model.obter_entrada_traducao_memoria("en", "EscCtrlTrad001", "descricao") is not None

    undo_stack.undo()
    assert model.obter_entrada_traducao_memoria("en", "SetCtrlTrad001", "descricao") is not None

    undo_stack.redo()
    assert model.obter_entrada_traducao_memoria("en", "SetCtrlTrad001", "descricao") is None

    model.extrair_arquivos_e_serializar(tmp_path)
    en_disco = carregar_sidecar_traducao(
        tmp_path / "i18n" / "en.yaml", idioma_esperado="en", idioma_original="pt-BR"
    )
    assert "SetCtrlTrad001" not in en_disco.entidades
    assert "PatDropTrad001" not in en_disco.entidades
    assert "EscCtrlTrad001" in en_disco.entidades
    assert "PagCtrlTrad001" in en_disco.entidades
    assert "PatKeepTrad001" in en_disco.entidades


def test_alterar_campo_imagem_normalizacao_prefixo_relativo_e_sem_bytes(qapp, tmp_path) -> None:
    """Cobre normalização './' em caminhos antigo/novo, igualdade pós-normalização e ausência de bytes."""
    from aresta_api.proto.generated import croqui_pb2

    croqui = croqui_pb2.Croqui(
        uid="crq_norm_img",
        nome="Teste Norm",
        caminho_thumbnail="./imagens/mesma.webp",
    )
    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 1. './imagens/mesma.webp' -> 'imagens/mesma.webp': caminhos equivalentes após normalizar './'
    controller.alterar_campo_imagem(
        croqui,
        "caminho_thumbnail",
        "./imagens/mesma.webp",
        None,
        "./imagens/mesma.webp",
        None,
    )
    controller.alterar_campo_imagem(
        croqui,
        "caminho_thumbnail",
        "./imagens/mesma.webp",
        None,
        "imagens/mesma.webp",
        None,
    )
    assert "imagens/mesma.webp" not in model.obter_imagens_removidas()

    # 2. Caminho antigo diferente mas sem bytes em RAM ou disco -> não cria CmdAlterarImagem de órfã
    controller.alterar_campo_imagem(
        croqui,
        "caminho_thumbnail",
        "imagens/fantasma.webp",
        None,
        "./imagens/nova.webp",
        b"bytes_nova",
    )
    assert "imagens/fantasma.webp" not in model.obter_imagens_removidas()
    assert croqui.caminho_thumbnail == "./imagens/nova.webp"


def test_aprovar_e_rejeitar_betas_ignoram_escalada_orfa_e_filtro_nao_correspondente(qapp) -> None:
    """Cobre descarte de entradas órfãs em curadoria_betas e filtro por escalada_uid na rejeição."""
    from aresta_api.proto.generated import beta_pb2, croqui_pb2

    croqui = croqui_pb2.Croqui(uid="crq_cur_borda", nome="Borda Curadoria")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "set_cur_borda"
    esc1 = setor.escaladas.add(uid="esc_real_1")
    esc1.via_esportiva.nome = "Via Real 1"
    esc2 = setor.escaladas.add(uid="esc_real_2")
    esc2.via_esportiva.nome = "Via Real 2"

    # Entrada órfã (UID inexistente no croqui)
    cur_orfa = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="uid_orfao_inexistente")
    c_orfa = cur_orfa.betas_nao_revisados.add()
    c_orfa.midia.url = "https://yt.com/orfa"
    c_orfa.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    c_orfa.resultado_llm.llm_confidence_score = 95

    # Entrada real 1 (score baixo) e real 2 (score baixo)
    cur1 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_real_1")
    c1 = cur1.betas_nao_revisados.add()
    c1.midia.url = "https://yt.com/r1"
    c1.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    c1.resultado_llm.llm_confidence_score = 10

    cur2 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_real_2")
    c2 = cur2.betas_nao_revisados.add()
    c2.midia.url = "https://yt.com/r2"
    c2.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    c2.resultado_llm.llm_confidence_score = 15

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # Aprovação pula entrada órfã e retorna 0
    assert controller.aprovar_betas_nao_revisados_por_score(80) == 0

    # Rejeição com filtro de escalada_uid pula esc_real_2 e entrada órfã
    rejeitados = controller.rejeitar_betas_nao_revisados_por_score(30, escalada_uid="esc_real_1")
    assert rejeitados == 1
    assert len(cur1.betas_rejeitados) == 1
    assert len(cur2.betas_nao_revisados) == 1
    # Rejeição sem filtro também pula entrada órfã e rejeita esc_real_2
    assert controller.rejeitar_betas_nao_revisados_por_score(30) == 1
    assert len(cur2.betas_rejeitados) == 1

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from PySide6.QtCore import QModelIndex, Qt

from aresta_api.proto.generated.croqui_pb2 import Croqui, PaginaTexto
from editor.views.tree_view_adapter import ProtobufTreeViewAdapter


def _obter_expando(model, parent_index, nome_expando):
    """Auxiliar para localizar um nó expando pelo nome exibido."""
    total = model.rowCount(parent_index)
    for r in range(total):
        idx = model.index(r, 0, parent_index)
        if model.data(idx, Qt.ItemDataRole.DisplayRole) == nome_expando:
            return idx
    return QModelIndex()


def test_protobuf_tree_model_empty():
    croqui = Croqui()
    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()
    # A raiz (invisível) deve conter exatamente 1 nó correspondente ao Croqui
    assert model.rowCount(root_index) == 1
    croqui_index = model.index(0, 0, root_index)

    # Mesmo com coleções vazias, o nó Croqui deve conter "Páginas do Croqui" e "Setores ou grupos"
    assert model.rowCount(croqui_index) == 2

    nomes_filhos = [
        model.data(model.index(r, 0, croqui_index), Qt.ItemDataRole.DisplayRole)
        for r in range(model.rowCount(croqui_index))
    ]
    assert "Picos" not in nomes_filhos
    assert "Botões" not in nomes_filhos
    assert "Páginas do Croqui" in nomes_filhos
    assert "Setores ou grupos" in nomes_filhos

    # Sob "Páginas do Croqui" devem existir os 3 expandos: Regras, Explorar e Comunidade
    paginas_idx = _obter_expando(model, croqui_index, "Páginas do Croqui")
    assert paginas_idx.isValid()
    assert [
        model.data(model.index(r, 0, paginas_idx), Qt.ItemDataRole.DisplayRole)
        for r in range(model.rowCount(paginas_idx))
    ] == ["Regras", "Explorar", "Comunidade"]

    # O expando Setores ou grupos vazio deve conter exatamente 1 nó virtual de adição
    expando_sg_idx = _obter_expando(model, croqui_index, "Setores ou grupos")
    assert expando_sg_idx.isValid()
    assert model.rowCount(expando_sg_idx) == 1
    no_virtual = model.index(0, 0, expando_sg_idx)
    assert no_virtual.internalPointer().eh_no_adicao is True
    assert "Setor" in model.data(no_virtual, Qt.ItemDataRole.DisplayRole)


def test_protobuf_tree_model_colecoes_vazias_em_croqui_grupo_setor():
    croqui = Croqui(nome="Croqui Vazio")

    model = ProtobufTreeViewAdapter(croqui)
    croqui_idx = model.index(0, 0, QModelIndex())

    # Croqui vazio deve conter expando 'Setores ou grupos' com nó virtual
    sg_expando = _obter_expando(model, croqui_idx, "Setores ou grupos")
    assert sg_expando.isValid()
    assert model.rowCount(sg_expando) == 1
    assert model.index(0, 0, sg_expando).internalPointer().eh_no_adicao is True

    # Adiciona Setor vazio diretamente no Croqui
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor Vazio"

    model_setor = ProtobufTreeViewAdapter(croqui)
    croqui_idx2 = model_setor.index(0, 0, QModelIndex())
    sg_expando2 = _obter_expando(model_setor, croqui_idx2, "Setores ou grupos")
    setor_node = model_setor.index(0, 0, sg_expando2)
    assert model_setor.data(setor_node) == "Setor Vazio"

    # Setor vazio deve conter expando 'Escaladas' com nó virtual
    assert model_setor.rowCount(setor_node) >= 1
    esc_expando = model_setor.index(0, 0, setor_node)
    assert "scalada" in model_setor.data(esc_expando)
    assert model_setor.rowCount(esc_expando) == 1
    assert model_setor.index(0, 0, esc_expando).internalPointer().eh_no_adicao is True


def test_protobuf_tree_model_root_categories():
    croqui = Croqui(nome="Serra do Cipó")
    # Adiciona um setor e um arquivo markdown sob um botão diretamente no Croqui
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor Grande"

    pagina = croqui.paginas.explorar.add()
    pagina.titulo = "Como chegar"
    pagina.conteudo.caminho = "como_chegar.md"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()

    # A raiz (invisível) deve conter o nó Croqui
    assert model.rowCount(root_index) == 1
    croqui_index = model.index(0, 0, root_index)

    # O nó Croqui deve conter 2 filhos: "Páginas do Croqui" e "Setores ou grupos"
    assert model.rowCount(croqui_index) == 2

    no_paginas = _obter_expando(model, croqui_index, "Páginas do Croqui")
    expando_sg = _obter_expando(model, croqui_index, "Setores ou grupos")

    assert no_paginas.isValid()
    assert expando_sg.isValid()

    # Sob o expando setores_ou_grupos deve ter "Setor Grande" + o nó virtual de adição
    assert model.rowCount(expando_sg) == 2
    setor_node = model.index(0, 0, expando_sg)
    assert model.data(setor_node, Qt.ItemDataRole.DisplayRole) == "Setor Grande"

    no_virtual_sg = model.index(1, 0, expando_sg)
    assert no_virtual_sg.internalPointer().eh_no_adicao is True

    # Sob Páginas do Croqui -> Explorar deve ter a página "Como chegar" + nó virtual
    expando_explorar = _obter_expando(model, no_paginas, "Explorar")
    assert expando_explorar.isValid()
    assert model.rowCount(expando_explorar) == 2
    pagina_node = model.index(0, 0, expando_explorar)
    assert model.data(pagina_node, Qt.ItemDataRole.DisplayRole) == "Como chegar"
    # ArquivoMarkdown é editado inline: PaginaTexto não deve gerar nó filho redundante
    assert model.rowCount(pagina_node) == 0


def test_protobuf_tree_model_nested_transparency():
    croqui = Croqui(nome="Gruta da Lapinha")

    # Adiciona SetorOuGrupo -> ArquivoSetor -> Setor diretamente no Croqui
    sg = croqui.setores_ou_grupos.add()
    arq_setor = sg.setor
    arq_setor.conteudo.nome = "Setor Principal"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()

    croqui_index = model.index(0, 0, root_index)
    expando_sg = _obter_expando(model, croqui_index, "Setores ou grupos")
    assert expando_sg.isValid()

    # Sob o expando "Setores ou grupos", deve conter o Setor + o nó virtual
    assert model.rowCount(expando_sg) == 2
    setor_node = model.index(0, 0, expando_sg)
    assert model.data(setor_node, Qt.ItemDataRole.DisplayRole) == "Setor Principal"

    # O último filho deve ser o nó virtual de adição
    no_virtual = model.index(1, 0, expando_sg)
    assert no_virtual.internalPointer().eh_no_adicao is True


def test_protobuf_tree_model_escalada_oneof():
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Bloco A"

    # Adiciona Escalada
    esc = setor.escaladas.add()
    esc.via_esportiva.nome = "Fenda do Bicho"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()

    croqui_index = model.index(0, 0, root_index)
    sg_exp = _obter_expando(model, croqui_index, "Setores ou grupos")
    setor_node = model.index(0, 0, sg_exp)

    # Sob o setor, deve ter o expando "Escaladas"
    assert model.rowCount(setor_node) == 1
    escaladas_exp = model.index(0, 0, setor_node)
    assert model.data(escaladas_exp, Qt.ItemDataRole.DisplayRole) == "Escaladas"

    # Sob o expando "Escaladas", deve ter a Escalada + o nó virtual
    assert model.rowCount(escaladas_exp) == 2
    esc_node = model.index(0, 0, escaladas_exp)
    assert model.data(esc_node, Qt.ItemDataRole.DisplayRole) == "Fenda do Bicho"

    # O último filho deve ser o nó virtual de adição
    no_virtual = model.index(1, 0, escaladas_exp)
    assert no_virtual.internalPointer().eh_no_adicao is True


def test_protobuf_tree_model_croqui_display_name():
    croqui = Croqui()
    croqui.nome = "Complexo Pedra Grande"
    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()
    croqui_index = model.index(0, 0, root_index)

    # O nó do Croqui deve exibir "Croqui" em vez do nome do croqui
    assert model.data(croqui_index, Qt.ItemDataRole.DisplayRole) == "Croqui"


def test_protobuf_tree_model_titulo_na_ui():
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.grupo.conteudo.nome = "Grupo Cipó"  # grupo.nome tem (titulo_na_ui) = true

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()
    croqui_index = model.index(0, 0, root_index)
    expando_sg = _obter_expando(model, croqui_index, "Setores ou grupos")
    grupo_node = model.index(0, 0, expando_sg)

    # Deve usar o valor de grupo.nome porque tem (titulo_na_ui) = true
    assert model.data(grupo_node, Qt.ItemDataRole.DisplayRole) == "Grupo Cipó"


def test_protobuf_tree_model_arquivo_markdown_titulo():
    croqui = Croqui()

    # 1. Com conteudo contendo H1
    pag1 = croqui.paginas.explorar.add()
    pag1.titulo = "Título Bacana"
    pag1.conteudo.conteudo = "# Título Bacana\nEste é o corpo do texto"

    # 2. Com conteudo sem H1
    pag2 = croqui.paginas.explorar.add()
    pag2.titulo = "Conteúdo Markdown"
    pag2.conteudo.conteudo = "Este é um texto sem título H1"

    # 3. Com caminho
    pag3 = croqui.paginas.explorar.add()
    pag3.titulo = "Recomendacoes e regras"
    pag3.conteudo.caminho = "recomendacoes_e_regras.md"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()
    croqui_index = model.index(0, 0, root_index)
    paginas_idx = _obter_expando(model, croqui_index, "Páginas do Croqui")
    expando_md = _obter_expando(model, paginas_idx, "Explorar")

    node_1 = model.index(0, 0, expando_md)
    node_2 = model.index(1, 0, expando_md)
    node_3 = model.index(2, 0, expando_md)

    assert model.data(node_1, Qt.ItemDataRole.DisplayRole) == "Título Bacana"
    assert model.data(node_2, Qt.ItemDataRole.DisplayRole) == "Conteúdo Markdown"
    assert model.data(node_3, Qt.ItemDataRole.DisplayRole) == "Recomendacoes e regras"


def test_protobuf_tree_model_oneof_invisible():
    croqui = Croqui(nome="Croqui de Teste")

    # Adiciona SetorOuGrupo (ONEOF) -> ArquivoSetor (ONEOF_CONTEUDO) -> Setor (SEPARADO)
    sg = croqui.setores_ou_grupos.add()
    arq_setor = sg.setor
    setor = arq_setor.conteudo
    setor.nome = "Setor Invisivel Test"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()

    croqui_index = model.index(0, 0, root_index)
    expando_sg = _obter_expando(model, croqui_index, "Setores ou grupos")
    assert expando_sg.isValid()

    # O expando "Setores ou grupos" deve conter o Setor + o nó virtual
    assert model.rowCount(expando_sg) == 2
    setor_node = model.index(0, 0, expando_sg)

    # O último filho deve ser o nó virtual de adição
    no_virtual = model.index(1, 0, expando_sg)
    assert no_virtual.internalPointer().eh_no_adicao is True

    # O rótulo exibido deve ser o nome do Setor e o pai do Setor na árvore deve ser o expando
    assert model.data(setor_node, Qt.ItemDataRole.DisplayRole) == "Setor Invisivel Test"
    assert setor_node.parent().internalPointer() == expando_sg.internalPointer()

    # Nenhuma mensagem intermediária do tipo ONEOF (SetorOuGrupo ou ArquivoSetor) deve existir como nó intermediário
    node_setor = setor_node.internalPointer()
    assert node_setor.message.DESCRIPTOR.name == "Setor"
    assert node_setor.parent_node.name == "Setores ou grupos"
    assert node_setor.parent_node.parent_node.message.DESCRIPTOR.name == "Croqui"


def test_no_virtual_nome_usa_espacos_em_vez_de_camel_case():
    """O nome do no virtual de adicao deve usar o rótulo amigável da mensagem."""
    croqui = Croqui()
    pag = croqui.paginas.explorar.add()
    pag.titulo = "Introdução"
    pag.conteudo.caminho = "intro.md"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()
    croqui_index = model.index(0, 0, root_index)
    paginas_idx = _obter_expando(model, croqui_index, "Páginas do Croqui")
    expando_md = _obter_expando(model, paginas_idx, "Explorar")

    total_filhos = model.rowCount(expando_md)
    no_virtual_idx = model.index(total_filhos - 1, 0, expando_md)
    no_virtual = no_virtual_idx.internalPointer()
    assert no_virtual.eh_no_adicao is True

    texto = model.data(no_virtual_idx, Qt.ItemDataRole.DisplayRole)
    assert texto == "+ Adicionar Página"


def test_no_virtual_fonte_em_italico():
    """O no virtual de adicao deve retornar fonte em italico via FontRole."""
    from PySide6.QtGui import QFont

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor Teste"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()
    croqui_index = model.index(0, 0, root_index)
    expando_sg = _obter_expando(model, croqui_index, "Setores ou grupos")

    total_filhos = model.rowCount(expando_sg)
    no_virtual_idx = model.index(total_filhos - 1, 0, expando_sg)
    no_virtual = no_virtual_idx.internalPointer()
    assert no_virtual.eh_no_adicao is True

    fonte = model.data(no_virtual_idx, Qt.ItemDataRole.FontRole)
    assert fonte is not None
    assert isinstance(fonte, QFont)
    assert fonte.italic() is True

    # Itens normais nao devem ter italico forcado
    setor_idx = model.index(0, 0, expando_sg)
    fonte_setor = model.data(setor_idx, Qt.ItemDataRole.FontRole)
    assert fonte_setor is None


def test_oneof_conteudo_resolve_arquivo_setor_para_setor():
    """_resolve_transparency em ArquivoSetor com ONEOF_CONTEUDO e conteudo ativo
    deve retornar o Setor interno, nao o wrapper ArquivoSetor."""
    from aresta_api.proto.generated.croqui_pb2 import ArquivoSetor, Setor
    from editor.views.tree_view_adapter import ProtobufNode

    arq = ArquivoSetor()
    arq.conteudo.nome = "Setor Teste"

    node = ProtobufNode(name="arq", message=arq)
    resolvido = node._resolve_transparency(arq)

    assert isinstance(resolvido, Setor), (
        f"_resolve_transparency(ArquivoSetor) deveria retornar Setor, mas retornou {type(resolvido).__name__}"
    )
    assert resolvido.nome == "Setor Teste"


def test_oneof_conteudo_arquivo_markdown_retorna_wrapper():
    """_resolve_transparency em ArquivoMarkdown com ONEOF_CONTEUDO e conteudo (string)
    deve retornar o proprio ArquivoMarkdown (nao pode desembrulhar uma string)."""
    from aresta_api.proto.generated.croqui_pb2 import ArquivoMarkdown
    from editor.views.tree_view_adapter import ProtobufNode

    arq = ArquivoMarkdown()
    arq.conteudo = "# Titulo\n\nTexto do markdown."

    node = ProtobufNode(name="arq", message=arq)
    resolvido = node._resolve_transparency(arq)

    assert isinstance(resolvido, ArquivoMarkdown), (
        f"_resolve_transparency(ArquivoMarkdown) deveria retornar ArquivoMarkdown, mas retornou {type(resolvido).__name__}"
    )


def test_protobuf_tree_model_reactive_updates():
    croqui = Croqui()
    pagina = croqui.paginas.explorar.add(titulo="Página A")

    model = ProtobufTreeViewAdapter(croqui)
    root_idx = QModelIndex()
    croqui_idx = model.index(0, 0, root_idx)
    paginas_idx = _obter_expando(model, croqui_idx, "Páginas do Croqui")
    explorar_exp_idx = _obter_expando(model, paginas_idx, "Explorar")

    # Garante que os filhos de explorar estão populados na árvore
    model.rowCount(explorar_exp_idx)

    # 1. Teste _on_campo_alterado (renomeia Página A)
    sinais = []
    model.dataChanged.connect(lambda top, bottom, roles=None: sinais.append((top, bottom)))

    pagina.titulo = "Página Alterada"
    model._on_campo_alterado(id(pagina), "titulo", "Página Alterada")

    assert len(sinais) == 1
    pagina_node_idx = model.index(0, 0, explorar_exp_idx)
    assert sinais[0][0] == pagina_node_idx
    assert model.data(pagina_node_idx) == "Página Alterada"

    # 2. Teste _on_item_adicionado (insere uma página no indice 0)
    pagina_nova = PaginaTexto(titulo="Página Nova")
    croqui.paginas.explorar.insert(0, pagina_nova)

    insercoes = []
    model.rowsInserted.connect(lambda parent, start, end: insercoes.append((parent, start, end)))

    model._on_item_adicionado(id(croqui.paginas), "explorar", 0)

    assert len(insercoes) == 1
    assert insercoes[0] == (explorar_exp_idx, 0, 0)

    # Verifica que a Página Nova está no índice 0 e a Página Alterada foi para o índice 1
    assert model.data(model.index(0, 0, explorar_exp_idx)) == "Página Nova"
    assert model.data(model.index(1, 0, explorar_exp_idx)) == "Página Alterada"

    # 3. Teste _on_item_removido
    remocoes = []
    model.rowsRemoved.connect(lambda parent, start, end: remocoes.append((parent, start, end)))

    croqui.paginas.explorar.pop(0)
    model._on_item_removido(id(croqui.paginas), "explorar", 0)

    assert len(remocoes) == 1
    assert remocoes[0] == (explorar_exp_idx, 0, 0)
    assert model.data(model.index(0, 0, explorar_exp_idx)) == "Página Alterada"


def test_protobuf_tree_model_oneof_generico():
    """Testa se a resolução de nomes na árvore funciona genericamente para qualquer ONEOF ativo
    que delegue o título para uma mensagem interna com titulo_na_ui."""
    from aresta_api.proto.generated.croqui_pb2 import SetorOuGrupo
    from editor.views.tree_view_adapter import ProtobufNode

    # SetorOuGrupo é um wrapper puro com um oneof "tipo"
    sg = SetorOuGrupo()
    sg.setor.conteudo.nome = "Setor Via ONEOF Genérico"

    node = ProtobufNode(name="sg", message=sg)
    model = ProtobufTreeViewAdapter(Croqui())

    class MockIndex:
        def isValid(self):
            return True

        def internalPointer(self):
            return node

    mock_idx = MockIndex()
    nome_extraido = model.data(mock_idx, Qt.ItemDataRole.DisplayRole)
    assert nome_extraido == "Setor Via ONEOF Genérico"


def test_tree_view_adapter_on_item_adicionado_resolve_transparency(qapp):
    """Garante que _on_item_adicionado chame _resolve_transparency para o item inserido."""
    import editor.views.widget_editor_dados

    croqui = Croqui(nome="Croqui de Teste")
    model = ProtobufTreeViewAdapter(croqui)
    model.rebuild_tree()

    croqui_id = editor.views.widget_editor_dados._get_id(croqui)

    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor Adicionado Direto"

    model._on_item_adicionado(croqui_id, "setores_ou_grupos", 0)

    exp_idx = model.find_expando_index(croqui_id, "setores_ou_grupos")
    exp_node = exp_idx.internalPointer()

    assert len(exp_node.children) >= 1
    new_node = exp_node.children[0]
    assert new_node.message.DESCRIPTOR.name == "Setor"


def test_tree_view_adapter_on_item_movido(qapp):
    croqui = Croqui()
    p1 = croqui.paginas.explorar.add(titulo="A")
    p2 = croqui.paginas.explorar.add(titulo="B")
    p3 = croqui.paginas.explorar.add(titulo="C")
    assert (p1.titulo, p2.titulo, p3.titulo) == ("A", "B", "C")

    adapter = ProtobufTreeViewAdapter(croqui)

    root_idx = QModelIndex()
    croqui_idx = adapter.index(0, 0, root_idx)
    paginas_idx = _obter_expando(adapter, croqui_idx, "Páginas do Croqui")
    explorar_idx = _obter_expando(adapter, paginas_idx, "Explorar")
    assert explorar_idx.isValid()
    adapter.rowCount(explorar_idx)
    explorar_node = explorar_idx.internalPointer()

    # Move 0 para 2
    p = croqui.paginas.explorar.pop(0)
    croqui.paginas.explorar.insert(2, p)
    adapter._on_item_movido(id(croqui.paginas), "explorar", 0, 2)

    assert [
        c.message.titulo for c in explorar_node.children if hasattr(c, "message") and c.message
    ] == [
        "B",
        "C",
        "A",
    ]
    assert [
        c.index_in_repeated
        for c in explorar_node.children
        if hasattr(c, "index_in_repeated") and c.index_in_repeated is not None
    ] == [0, 1, 2]


def test_protobuf_tree_model_mapas_gerais():
    croqui = Croqui(nome="Croqui Teste Mapas")
    croqui.mapas_gerais.caminho = "mapas_gerais.md"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()

    croqui_index = model.index(0, 0, root_index)
    model.rowCount(croqui_index)

    mapas_gerais_node = None
    labels = []
    for r in range(model.rowCount(croqui_index)):
        idx = model.index(r, 0, croqui_index)
        label = model.data(idx, Qt.ItemDataRole.DisplayRole)
        labels.append(label)
        if label == "Mapas gerais":
            mapas_gerais_node = idx
            break

    assert mapas_gerais_node is not None, (
        f"O nó Mapas gerais deve aparecer na árvore do Croqui. Encontrados: {labels}"
    )
    node_ptr = mapas_gerais_node.internalPointer()
    assert node_ptr.message.DESCRIPTOR.name == "ArquivoMapas"


def test_on_item_movido_atualiza_referencias_mensagens_vivas():
    """Garante que ao mover itens repeated, os nós da árvore atualizem node.message
    para a instância ativa real no Protobuf, tanto para mensagens diretas quanto
    para nós com resolução de transparência (ex: SetorOuGrupo -> Setor).
    """
    croqui = Croqui(nome="Croqui 1")
    s1 = croqui.setores_ou_grupos.add().setor.conteudo
    s1.nome = "Setor 1"
    s2 = croqui.setores_ou_grupos.add().setor.conteudo
    s2.nome = "Setor 2"
    s3 = croqui.setores_ou_grupos.add().setor.conteudo
    s3.nome = "Setor 3"

    adapter = ProtobufTreeViewAdapter(croqui)
    croqui_idx = adapter.index(0, 0, QModelIndex())
    adapter.rowCount(croqui_idx)

    sog_idx = _obter_expando(adapter, croqui_idx, "Setores ou grupos")
    assert sog_idx.isValid()
    adapter.rowCount(sog_idx)
    sog_node = sog_idx.internalPointer()

    # 1. Mover Setor 3 para cima (índice 2 para 0)
    item = croqui.setores_ou_grupos.pop(2)
    croqui.setores_ou_grupos.insert(0, item)
    adapter._on_item_movido(id(croqui), "setores_ou_grupos", 2, 0)

    # Verifica que o nó 0 agora tem como message EXATAMENTE a instância viva no Protobuf
    setor_vivo_0 = croqui.setores_ou_grupos[0].setor.conteudo
    assert sog_node.children[0].message is setor_vivo_0, (
        f"Nó movido [0] deve apontar para a instância viva {id(setor_vivo_0)}, "
        f"mas aponta para {id(sog_node.children[0].message)}"
    )

    # 2. Mover Setor de volta para baixo (índice 0 para 2)
    item = croqui.setores_ou_grupos.pop(0)
    croqui.setores_ou_grupos.insert(2, item)
    adapter._on_item_movido(id(croqui), "setores_ou_grupos", 0, 2)

    setor_vivo_2 = croqui.setores_ou_grupos[2].setor.conteudo
    assert sog_node.children[2].message is setor_vivo_2, (
        f"Nó movido [2] deve apontar para a instância viva {id(setor_vivo_2)}, "
        f"mas aponta para {id(sog_node.children[2].message)}"
    )


def test_sincronizar_mensagem_recursiva_ramos_especiais():
    from editor.views.tree_view_adapter import ProtobufNode

    croqui = Croqui(nome="Croqui Especial")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Especial"
    adapter = ProtobufTreeViewAdapter(croqui)

    # 1. Nó não populado ou nova_msg is None
    no_vazio = ProtobufNode(name="teste", message=setor)
    no_vazio._is_populated = False
    adapter._sincronizar_mensagem_recursiva(no_vazio, None)
    assert no_vazio.message is None

    # 2. Nó com filho virtual de adição e filho submensagem singular
    no_pai = ProtobufNode(name="pai", message=croqui, descriptor=Croqui.DESCRIPTOR)
    no_pai._is_populated = True
    no_add = ProtobufNode(name="+ Adicionar", parent=no_pai)
    no_add.eh_no_adicao = True
    no_pai.children.append(no_add)

    # Filho singular (que não seja expando)
    campo_mapas_gerais = Croqui.DESCRIPTOR.fields_by_name["mapas_gerais"]
    no_singular = ProtobufNode(
        name="mapas_gerais_singular", parent=no_pai, descriptor=campo_mapas_gerais, is_expando=False
    )
    no_singular._is_populated = True
    no_pai.children.append(no_singular)

    croqui_novo = Croqui(nome="Novo Croqui")
    croqui_novo.mapas_gerais.caminho = "mapas_gerais.yaml"
    adapter._sincronizar_mensagem_recursiva(no_pai, croqui_novo)
    assert no_pai.message is croqui_novo


def test_tree_view_adapter_drag_drop_flags_e_mime():
    """Testa flags de arrastar/soltar e empacotamento MIME no ProtobufTreeViewAdapter."""
    import json

    croqui = Croqui(nome="Croqui 1")
    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.nome = "Setor A"
    esc_a = sg_setor.setor.conteudo.escaladas.add()
    esc_a.via_esportiva.nome = "Via 1"
    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Grupo G"

    adapter = ProtobufTreeViewAdapter(croqui)

    # 1. supportedDropActions e mimeTypes
    assert adapter.supportedDropActions() == Qt.DropAction.MoveAction
    assert ProtobufTreeViewAdapter.MIME_TYPE in adapter.mimeTypes()

    # 2. flags em índice inválido
    assert adapter.flags(QModelIndex()) == Qt.ItemFlag.NoItemFlags

    # Root -> Croqui -> Setores ou grupos -> Setor A / Grupo G
    idx_croqui = adapter.index(0, 0, QModelIndex())
    idx_sog_exp = _obter_expando(adapter, idx_croqui, "Setores ou grupos")
    assert idx_sog_exp.isValid()
    idx_setor = adapter.index(0, 0, idx_sog_exp)  # Setor A
    idx_grupo = adapter.index(1, 0, idx_sog_exp)  # Grupo G
    idx_add = adapter.index(2, 0, idx_sog_exp)  # + Adicionar Setor ou Grupo
    idx_esc_exp = adapter.index(0, 0, idx_setor)  # Expando Escaladas
    idx_escalada = adapter.index(0, 0, idx_esc_exp)  # Via 1

    # 3. Flags do Setor: ItemIsDragEnabled e ItemIsDropEnabled (aceita escaladas)
    flags_setor = adapter.flags(idx_setor)
    assert bool(flags_setor & Qt.ItemFlag.ItemIsDragEnabled)
    assert bool(flags_setor & Qt.ItemFlag.ItemIsDropEnabled)

    # 3b. Flags da Escalada: ItemIsDragEnabled e não ItemIsDropEnabled (nó folha)
    flags_esc = adapter.flags(idx_escalada)
    assert bool(flags_esc & Qt.ItemFlag.ItemIsDragEnabled)
    assert not bool(flags_esc & Qt.ItemFlag.ItemIsDropEnabled)

    # 4. Flags do Grupo: ItemIsDragEnabled e ItemIsDropEnabled
    flags_grupo = adapter.flags(idx_grupo)
    assert bool(flags_grupo & Qt.ItemFlag.ItemIsDragEnabled)
    assert bool(flags_grupo & Qt.ItemFlag.ItemIsDropEnabled)

    # 5. Flags do Expando "Setores ou grupos": ItemIsDropEnabled (mas não drag)
    flags_exp = adapter.flags(idx_sog_exp)
    assert not bool(flags_exp & Qt.ItemFlag.ItemIsDragEnabled)
    assert bool(flags_exp & Qt.ItemFlag.ItemIsDropEnabled)

    # 6. Flags do nó virtual de adição: nem drag nem drop
    flags_add = adapter.flags(idx_add)
    assert not bool(flags_add & Qt.ItemFlag.ItemIsDragEnabled)
    assert not bool(flags_add & Qt.ItemFlag.ItemIsDropEnabled)

    # 7. mimeData de item válido
    mime = adapter.mimeData([idx_setor])
    assert mime.hasFormat(ProtobufTreeViewAdapter.MIME_TYPE)
    payload = json.loads(bytes(mime.data(ProtobufTreeViewAdapter.MIME_TYPE)).decode("utf-8"))
    assert payload["tipo"] == "Setor"
    assert payload["id_nativo"] == id(sg_setor.setor.conteudo)

    # 8. mimeData com lista vazia ou nó de adição
    mime_vazio = adapter.mimeData([])
    assert not mime_vazio.hasFormat(ProtobufTreeViewAdapter.MIME_TYPE)
    mime_add = adapter.mimeData([idx_add])
    assert not mime_add.hasFormat(ProtobufTreeViewAdapter.MIME_TYPE)

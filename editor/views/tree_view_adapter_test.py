# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from PySide6.QtCore import QModelIndex, Qt

from aresta_api.proto.generated.croqui_pb2 import Croqui, PaginaTexto
from editor.views.tree_view_adapter import ProtobufTreeViewAdapter


def _obter_expando(model, parent_index, nome_expando):
    """Auxiliar para localizar um nó filho pelo nome exibido (exato ou com contador '(N)')."""
    total = model.rowCount(parent_index)
    for r in range(total):
        idx = model.index(r, 0, parent_index)
        texto = model.data(idx, Qt.ItemDataRole.DisplayRole) or ""
        if texto == nome_expando or texto.startswith(f"{nome_expando} ("):
            return idx
    return QModelIndex()


def test_protobuf_tree_model_empty():
    croqui = Croqui()
    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()
    # A raiz (invisível) deve conter exatamente 1 nó correspondente ao Croqui
    assert model.rowCount(root_index) == 1
    croqui_index = model.index(0, 0, root_index)

    # PaginasCroqui é TRANSPARENTE: promove Regras, Explorar e Comunidade diretamente sob Croqui antes de Setores ou grupos
    assert model.rowCount(croqui_index) == 4

    nomes_filhos = [
        model.data(model.index(r, 0, croqui_index), Qt.ItemDataRole.DisplayRole)
        for r in range(model.rowCount(croqui_index))
    ]
    assert "Picos" not in nomes_filhos
    assert "Botões" not in nomes_filhos
    assert "Páginas do Croqui" not in nomes_filhos
    assert nomes_filhos == ["Regras", "Explorar", "Comunidade", "Setores ou grupos (0)"]

    # Cada SecaoPaginas exibe "+ Adicionar Subpágina" diretamente (sem expando intermediário "Subpáginas")
    for nome_sec in ("Regras", "Explorar", "Comunidade"):
        sec_idx = _obter_expando(model, croqui_index, nome_sec)
        assert sec_idx.isValid()
        assert sec_idx.internalPointer().is_expando is False
        assert model.rowCount(sec_idx) == 1
        no_add_pag = model.index(0, 0, sec_idx)
        assert no_add_pag.internalPointer().eh_no_adicao is True
        assert model.data(no_add_pag, Qt.ItemDataRole.DisplayRole) == "+ Adicionar Subpágina"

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

    pagina = croqui.paginas.explorar.subpaginas.add()
    pagina.titulo = "Como chegar"
    pagina.conteudo.caminho = "como_chegar.md"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()

    # A raiz (invisível) deve conter o nó Croqui
    assert model.rowCount(root_index) == 1
    croqui_index = model.index(0, 0, root_index)

    # O nó Croqui deve conter 4 filhos: Regras, Explorar (1), Comunidade, Setores ou grupos (1)
    assert model.rowCount(croqui_index) == 4

    no_explorar = _obter_expando(model, croqui_index, "Explorar")
    expando_sg = _obter_expando(model, croqui_index, "Setores ou grupos")

    assert no_explorar.isValid()
    assert model.data(no_explorar, Qt.ItemDataRole.DisplayRole) == "Explorar (1)"
    assert expando_sg.isValid()
    assert model.data(expando_sg, Qt.ItemDataRole.DisplayRole) == "Setores ou grupos (1)"

    # Sob o expando setores_ou_grupos deve ter "Setor Grande" + o nó virtual de adição
    assert model.rowCount(expando_sg) == 2
    setor_node = model.index(0, 0, expando_sg)
    assert model.data(setor_node, Qt.ItemDataRole.DisplayRole) == "Setor Grande"

    no_virtual_sg = model.index(1, 0, expando_sg)
    assert no_virtual_sg.internalPointer().eh_no_adicao is True

    # Sob Explorar deve ter diretamente a página "Como chegar" + nó virtual (sem expando "Subpáginas")
    assert model.rowCount(no_explorar) == 2
    pagina_node = model.index(0, 0, no_explorar)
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

    # Sob o setor, deve ter o expando "Escaladas (1)"
    assert model.rowCount(setor_node) == 1
    escaladas_exp = model.index(0, 0, setor_node)
    assert model.data(escaladas_exp, Qt.ItemDataRole.DisplayRole) == "Escaladas (1)"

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
    pag1 = croqui.paginas.explorar.subpaginas.add()
    pag1.titulo = "Título Bacana"
    pag1.conteudo.conteudo = "# Título Bacana\nEste é o corpo do texto"

    # 2. Com conteudo sem H1
    pag2 = croqui.paginas.explorar.subpaginas.add()
    pag2.titulo = "Conteúdo Markdown"
    pag2.conteudo.conteudo = "Este é um texto sem título H1"

    # 3. Com caminho
    pag3 = croqui.paginas.explorar.subpaginas.add()
    pag3.titulo = "Recomendacoes e regras"
    pag3.conteudo.caminho = "recomendacoes_e_regras.md"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()
    croqui_index = model.index(0, 0, root_index)
    secao_explorar = _obter_expando(model, croqui_index, "Explorar")

    node_1 = model.index(0, 0, secao_explorar)
    node_2 = model.index(1, 0, secao_explorar)
    node_3 = model.index(2, 0, secao_explorar)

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
    pag = croqui.paginas.explorar.subpaginas.add()
    pag.titulo = "Introdução"
    pag.conteudo.caminho = "intro.md"

    model = ProtobufTreeViewAdapter(croqui)
    root_index = QModelIndex()
    croqui_index = model.index(0, 0, root_index)
    secao_explorar = _obter_expando(model, croqui_index, "Explorar")

    total_filhos = model.rowCount(secao_explorar)
    no_virtual_idx = model.index(total_filhos - 1, 0, secao_explorar)
    no_virtual = no_virtual_idx.internalPointer()
    assert no_virtual.eh_no_adicao is True

    texto = model.data(no_virtual_idx, Qt.ItemDataRole.DisplayRole)
    assert texto == "+ Adicionar Subpágina"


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
    resolvido = node.resolver_transparencia(arq)

    assert isinstance(resolvido, Setor), (
        f"resolver_transparencia(ArquivoSetor) deveria retornar Setor, mas retornou {type(resolvido).__name__}"
    )
    assert resolvido.nome == "Setor Teste"


def test_oneof_conteudo_arquivo_markdown_retorna_wrapper():
    """resolver_transparencia em ArquivoMarkdown com ONEOF_CONTEUDO e conteudo (string)
    deve retornar o proprio ArquivoMarkdown (nao pode desembrulhar uma string)."""
    from aresta_api.proto.generated.croqui_pb2 import ArquivoMarkdown
    from editor.views.tree_view_adapter import ProtobufNode

    arq = ArquivoMarkdown()
    arq.conteudo = "# Titulo\n\nTexto do markdown."

    node = ProtobufNode(name="arq", message=arq)
    resolvido = node.resolver_transparencia(arq)

    assert isinstance(resolvido, ArquivoMarkdown), (
        f"resolver_transparencia(ArquivoMarkdown) deveria retornar ArquivoMarkdown, mas retornou {type(resolvido).__name__}"
    )


def test_protobuf_tree_model_reactive_updates():
    croqui = Croqui()
    pagina = croqui.paginas.explorar.subpaginas.add(titulo="Página A")

    model = ProtobufTreeViewAdapter(croqui)
    root_idx = QModelIndex()
    croqui_idx = model.index(0, 0, root_idx)
    explorar_idx = _obter_expando(model, croqui_idx, "Explorar")

    # Garante que os filhos de explorar estão populados na árvore
    model.rowCount(explorar_idx)
    assert model.data(explorar_idx) == "Explorar (1)"

    # 1. Teste notificar_campo_alterado (renomeia Página A)
    sinais = []
    model.dataChanged.connect(lambda top, bottom, roles=None: sinais.append((top, bottom)))

    pagina.titulo = "Página Alterada"
    model.notificar_campo_alterado(id(pagina), "titulo", "Página Alterada")

    assert len(sinais) == 1
    pagina_node_idx = model.index(0, 0, explorar_idx)
    assert sinais[0][0] == pagina_node_idx
    assert model.data(pagina_node_idx) == "Página Alterada"

    # 2. Teste notificar_item_adicionado (insere uma página no indice 0)
    pagina_nova = PaginaTexto(titulo="Página Nova")
    croqui.paginas.explorar.subpaginas.insert(0, pagina_nova)

    insercoes = []
    model.rowsInserted.connect(lambda parent, start, end: insercoes.append((parent, start, end)))

    model.notificar_item_adicionado(id(croqui.paginas.explorar), "subpaginas", 0)

    assert len(insercoes) == 1
    assert insercoes[0] == (explorar_idx, 0, 0)
    assert model.data(explorar_idx) == "Explorar (2)"

    # Verifica que a Página Nova está no índice 0 e a Página Alterada foi para o índice 1
    assert model.data(model.index(0, 0, explorar_idx)) == "Página Nova"
    assert model.data(model.index(1, 0, explorar_idx)) == "Página Alterada"

    # 3. Teste notificar_item_removido
    remocoes = []
    model.rowsRemoved.connect(lambda parent, start, end: remocoes.append((parent, start, end)))

    croqui.paginas.explorar.subpaginas.pop(0)
    model.notificar_item_removido(id(croqui.paginas.explorar), "subpaginas", 0)

    assert len(remocoes) == 1
    assert remocoes[0] == (explorar_idx, 0, 0)
    assert model.data(explorar_idx) == "Explorar (1)"
    assert model.data(model.index(0, 0, explorar_idx)) == "Página Alterada"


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
    """Garante que notificar_item_adicionado resolva transparência para o item inserido."""
    croqui = Croqui(nome="Croqui de Teste")
    model = ProtobufTreeViewAdapter(croqui)
    model.rebuild_tree()

    croqui_id = id(croqui)

    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor Adicionado Direto"

    model.notificar_item_adicionado(croqui_id, "setores_ou_grupos", 0)

    exp_idx = model.find_expando_index(croqui_id, "setores_ou_grupos")
    exp_node = exp_idx.internalPointer()

    assert len(exp_node.children) >= 1
    new_node = exp_node.children[0]
    assert new_node.message.DESCRIPTOR.name == "Setor"


def test_tree_view_adapter_on_item_movido(qapp):
    croqui = Croqui()
    p1 = croqui.paginas.explorar.subpaginas.add(titulo="A")
    p2 = croqui.paginas.explorar.subpaginas.add(titulo="B")
    p3 = croqui.paginas.explorar.subpaginas.add(titulo="C")
    assert (p1.titulo, p2.titulo, p3.titulo) == ("A", "B", "C")

    adapter = ProtobufTreeViewAdapter(croqui)

    root_idx = QModelIndex()
    croqui_idx = adapter.index(0, 0, root_idx)
    explorar_idx = _obter_expando(adapter, croqui_idx, "Explorar")
    assert explorar_idx.isValid()
    adapter.rowCount(explorar_idx)
    explorar_node = explorar_idx.internalPointer()

    # Move 0 para 2
    p = croqui.paginas.explorar.subpaginas.pop(0)
    croqui.paginas.explorar.subpaginas.insert(2, p)
    adapter.notificar_item_movido(id(croqui.paginas.explorar), "subpaginas", 0, 2)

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
    adapter.notificar_item_movido(id(croqui), "setores_ou_grupos", 2, 0)

    # Verifica que o nó 0 agora tem como message EXATAMENTE a instância viva no Protobuf
    setor_vivo_0 = croqui.setores_ou_grupos[0].setor.conteudo
    assert sog_node.children[0].message is setor_vivo_0, (
        f"Nó movido [0] deve apontar para a instância viva {id(setor_vivo_0)}, "
        f"mas aponta para {id(sog_node.children[0].message)}"
    )

    # 2. Mover Setor de volta para baixo (índice 0 para 2)
    item = croqui.setores_ou_grupos.pop(0)
    croqui.setores_ou_grupos.insert(2, item)
    adapter.notificar_item_movido(id(croqui), "setores_ou_grupos", 0, 2)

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
    adapter.sincronizar_mensagem_recursiva(no_vazio, None)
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
    adapter.sincronizar_mensagem_recursiva(no_pai, croqui_novo)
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

    # 5. Flags do Expando puro "Setores ou grupos": DropEnabled, mas NÃO selecionável e NÃO draggable
    flags_exp = adapter.flags(idx_sog_exp)
    assert not bool(flags_exp & Qt.ItemFlag.ItemIsSelectable)
    assert not bool(flags_exp & Qt.ItemFlag.ItemIsDragEnabled)
    assert bool(flags_exp & Qt.ItemFlag.ItemIsDropEnabled)

    # 5b. Flags da SecaoPaginas (Explorar) e de suas PaginaTexto filhas
    pag_exp = croqui.paginas.explorar.subpaginas.add(titulo="Acesso")
    adapter.rebuild_tree()
    idx_croqui_b = adapter.index(0, 0, QModelIndex())
    idx_explorar = _obter_expando(adapter, idx_croqui_b, "Explorar")
    idx_pagina = adapter.index(0, 0, idx_explorar)
    flags_sec = adapter.flags(idx_explorar)
    assert bool(flags_sec & Qt.ItemFlag.ItemIsSelectable)
    assert bool(flags_sec & Qt.ItemFlag.ItemIsDropEnabled)
    assert not bool(flags_sec & Qt.ItemFlag.ItemIsDragEnabled)
    flags_pag = adapter.flags(idx_pagina)
    assert bool(flags_pag & Qt.ItemFlag.ItemIsSelectable)
    assert bool(flags_pag & Qt.ItemFlag.ItemIsDragEnabled)
    assert not bool(flags_pag & Qt.ItemFlag.ItemIsDropEnabled)
    assert pag_exp.titulo == "Acesso"

    # Re-resolve índices após rebuild_tree para verificar add e mimeData
    idx_sog_exp = _obter_expando(adapter, idx_croqui_b, "Setores ou grupos")
    idx_setor = adapter.index(0, 0, idx_sog_exp)
    idx_add = adapter.index(2, 0, idx_sog_exp)

    # 6. Flags do nó virtual de adição: nem drag, nem drop, nem selecionável
    flags_add = adapter.flags(idx_add)
    assert not bool(flags_add & Qt.ItemFlag.ItemIsSelectable)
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


def test_tree_view_adapter_distincao_visual_icones_cores_e_contadores(qapp):
    """Valida DecorationRole (QIcon), ForegroundRole e contadores inline nas 3 categorias de nós."""
    from PySide6.QtGui import QBrush, QIcon

    from editor.views.estilo import Icones

    croqui = Croqui(nome="Croqui Visual")
    croqui.paginas.explorar.subpaginas.add(titulo="Acesso")
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor Alfa"
    esc = sg.setor.conteudo.escaladas.add()
    esc.via_esportiva.nome = "Via Alfa"

    adapter = ProtobufTreeViewAdapter(croqui)
    idx_croqui = adapter.index(0, 0, QModelIndex())
    idx_regras = _obter_expando(adapter, idx_croqui, "Regras")
    idx_explorar = _obter_expando(adapter, idx_croqui, "Explorar")
    idx_comunidade = _obter_expando(adapter, idx_croqui, "Comunidade")
    idx_sog = _obter_expando(adapter, idx_croqui, "Setores ou grupos")
    idx_pagina = adapter.index(0, 0, idx_explorar)
    idx_add_pag = adapter.index(1, 0, idx_explorar)
    idx_setor = adapter.index(0, 0, idx_sog)
    idx_esc_exp = adapter.index(0, 0, idx_setor)
    idx_via = adapter.index(0, 0, idx_esc_exp)

    # 1. Ícones temáticos não nulos para todas as categorias
    for idx in (
        idx_croqui,
        idx_regras,
        idx_explorar,
        idx_comunidade,
        idx_pagina,
        idx_add_pag,
        idx_sog,
        idx_setor,
        idx_esc_exp,
        idx_via,
    ):
        icone = adapter.data(idx, Qt.ItemDataRole.DecorationRole)
        assert isinstance(icone, QIcon) and not icone.isNull()

    # 2. Cores distintas em ForegroundRole (editável, expando puro e + Adicionar)
    cor_editavel = adapter.data(idx_croqui, Qt.ItemDataRole.ForegroundRole)
    cor_expando = adapter.data(idx_sog, Qt.ItemDataRole.ForegroundRole)
    cor_add = adapter.data(idx_add_pag, Qt.ItemDataRole.ForegroundRole)
    assert isinstance(cor_editavel, QBrush)
    assert isinstance(cor_expando, QBrush)
    assert isinstance(cor_add, QBrush)
    assert cor_editavel.color().name().lower() == Icones.COR_ARVORE_TEXTO.lower()
    assert cor_expando.color().name().lower() == Icones.COR_EXPANDO_TEXTO.lower()
    assert cor_add.color().name().lower() == Icones.COR_DESTAQUE.lower()

    # 3. Contadores inline em SecaoPaginas (apenas quando > 0) e em expandos puros (sempre)
    assert adapter.data(idx_regras) == "Regras"
    assert adapter.data(idx_explorar) == "Explorar (1)"
    assert adapter.data(idx_comunidade) == "Comunidade"
    assert adapter.data(idx_sog) == "Setores ou grupos (1)"
    assert adapter.data(idx_esc_exp) == "Escaladas (1)"


def test_on_item_removido_remove_no_de_expando_ja_criado_sem_expansao_previa() -> None:
    """
    Garante que remover um item de uma lista repeated cujo nó pai já populou o expando
    (mesmo sem o expando ter sido expandido via rowCount) remova o nó órfão imediatamente.
    """
    croqui = Croqui(nome="Croqui Expando")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Alfa"
    esc_a = setor.escaladas.add()
    esc_a.boulder.nome = "Boulder A"
    esc_b = setor.escaladas.add()
    esc_b.boulder.nome = "Boulder B"

    adapter = ProtobufTreeViewAdapter(croqui)
    idx_croqui = adapter.index(0, 0, QModelIndex())
    idx_sog = _obter_expando(adapter, idx_croqui, "Setores ou grupos")
    idx_setor = adapter.index(0, 0, idx_sog)
    # Popula apenas os filhos do Setor (criando o expando 'Escaladas'), sem chamar rowCount(exp_idx)
    assert adapter.rowCount(idx_setor) >= 1

    del setor.escaladas[1]
    adapter.notificar_item_removido(id(setor), "escaladas", 1)

    idx_esc_exp = adapter.index(0, 0, idx_setor)
    assert adapter.data(idx_esc_exp) == "Escaladas (1)"
    # Deve haver apenas Boulder A + nó virtual '+ Adicionar Escalada' (nenhum órfão!)
    assert adapter.rowCount(idx_esc_exp) == 2
    assert adapter.data(adapter.index(0, 0, idx_esc_exp)) == "Boulder A"
    assert adapter.index(0, 0, idx_esc_exp).internalPointer().message is setor.escaladas[0]


def test_on_item_adicionado_nao_duplica_quando_pai_ainda_nao_foi_populado() -> None:
    """
    Garante que _on_item_adicionado em um setor ainda não populado na árvore não cause
    duplicação de nós quando o setor for expandido posteriormente.
    """
    croqui = Croqui(nome="Croqui Lazy Add")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Lazy"
    esc_a = setor.escaladas.add()
    esc_a.boulder.nome = "Boulder Inicial"

    adapter = ProtobufTreeViewAdapter(croqui)
    # Nenhum filho do Setor foi populado ainda
    esc_b = setor.escaladas.add()
    esc_b.boulder.nome = "Boulder Novo"
    adapter.notificar_item_adicionado(id(setor), "escaladas", 1)

    idx_exp = adapter.find_expando_index(id(setor), "escaladas")
    assert adapter.data(idx_exp) == "Escaladas (2)"
    assert adapter.rowCount(idx_exp) == 3  # 2 escaladas + nó '+ Adicionar'
    assert adapter.data(adapter.index(0, 0, idx_exp)) == "Boulder Inicial"
    assert adapter.data(adapter.index(1, 0, idx_exp)) == "Boulder Novo"


def test_on_item_removido_nao_remove_duplicado_quando_pai_ainda_nao_foi_populado() -> None:
    """
    Garante que _on_item_removido no índice 0 de um setor ainda não populado não remova
    o item sobrevivente quando o setor for expandido posteriormente.
    """
    croqui = Croqui(nome="Croqui Lazy Rem")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Lazy"
    esc_a = setor.escaladas.add()
    esc_a.boulder.nome = "Boulder Removido"
    esc_b = setor.escaladas.add()
    esc_b.boulder.nome = "Boulder Sobrevivente"

    adapter = ProtobufTreeViewAdapter(croqui)
    del setor.escaladas[0]
    adapter.notificar_item_removido(id(setor), "escaladas", 0)

    idx_exp = adapter.find_expando_index(id(setor), "escaladas")
    assert adapter.data(idx_exp) == "Escaladas (1)"
    assert adapter.rowCount(idx_exp) == 2  # 1 escalada + nó '+ Adicionar'
    assert adapter.data(adapter.index(0, 0, idx_exp)) == "Boulder Sobrevivente"


def test_on_item_em_secao_paginas_nao_populada_atualiza_contador_sem_duplicar() -> None:
    """
    Garante que adicionar/remover subpágina em uma SecaoPaginas visível mas ainda fechada
    emita dataChanged no rótulo da seção sem popular nem duplicar os filhos.
    """
    croqui = Croqui(nome="Croqui Paginas Lazy")
    adapter = ProtobufTreeViewAdapter(croqui)
    idx_croqui = adapter.index(0, 0, QModelIndex())
    idx_explorar = _obter_expando(adapter, idx_croqui, "Explorar")
    assert adapter.data(idx_explorar) == "Explorar"

    alteracoes: list[QModelIndex] = []
    adapter.dataChanged.connect(lambda top, _bot, _roles=None: alteracoes.append(top))

    croqui.paginas.explorar.subpaginas.add(titulo="Guia Local")
    adapter.notificar_item_adicionado(id(croqui.paginas.explorar), "subpaginas", 0)
    assert idx_explorar in alteracoes
    assert adapter.data(idx_explorar) == "Explorar (1)"

    del croqui.paginas.explorar.subpaginas[0]
    adapter.notificar_item_removido(id(croqui.paginas.explorar), "subpaginas", 0)
    assert adapter.data(idx_explorar) == "Explorar"

    # Ao expandir agora, contém apenas o nó '+ Adicionar Subpágina'
    assert adapter.rowCount(idx_explorar) == 1


def test_on_item_movido_e_alterado_em_pai_nao_populado_ou_populado() -> None:
    """
    Garante que _on_item_movido em pai ainda não populado não duplique/corrompa a árvore
    e que _on_repeated_item_alterado notifique dataChanged no item já populado.
    """
    croqui = Croqui(nome="Croqui Mov Alter")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Mov"
    esc_a = setor.escaladas.add()
    esc_a.boulder.nome = "Primeiro"
    esc_b = setor.escaladas.add()
    esc_b.boulder.nome = "Segundo"

    adapter = ProtobufTreeViewAdapter(croqui)
    # Move em setor ainda não populado na árvore
    tmp_b = setor.escaladas.pop(1)
    setor.escaladas.insert(0, tmp_b)
    adapter.notificar_item_movido(id(setor), "escaladas", 1, 0)

    idx_exp = adapter.find_expando_index(id(setor), "escaladas")
    assert adapter.data(adapter.index(0, 0, idx_exp)) == "Segundo"
    assert adapter.data(adapter.index(1, 0, idx_exp)) == "Primeiro"

    # Agora populado: notificar_item_repeated_alterado emite dataChanged no item afetado
    alteracoes: list[QModelIndex] = []
    adapter.dataChanged.connect(lambda top, _bot, _roles=None: alteracoes.append(top))
    setor.escaladas[0].boulder.nome = "Segundo Editado"
    adapter.notificar_item_repeated_alterado(id(setor), "escaladas", 0, setor.escaladas[0])
    assert adapter.index(0, 0, idx_exp) in alteracoes
    assert adapter.data(adapter.index(0, 0, idx_exp)) == "Segundo Editado"


def test_sincronizar_mensagem_recursiva_em_no_campo_repeated_direto() -> None:
    """Garante sincronização recursiva de filhos em nós `SecaoPaginas` (`campo_repeated_direto`)."""
    croqui = Croqui(nome="Croqui Sync Direto")
    croqui.paginas.explorar.subpaginas.add(titulo="Antigo")

    adapter = ProtobufTreeViewAdapter(croqui)
    idx_croqui = adapter.index(0, 0, QModelIndex())
    idx_explorar = _obter_expando(adapter, idx_croqui, "Explorar")
    assert adapter.rowCount(idx_explorar) == 2  # 1 subpágina + '+ Adicionar Subpágina'
    no_explorar = idx_explorar.internalPointer()
    assert no_explorar.campo_repeated_direto is not None

    croqui_novo = Croqui(nome="Croqui Sync Direto")
    croqui_novo.paginas.explorar.subpaginas.add(titulo="Sincronizado")
    adapter.sincronizar_mensagem_recursiva(no_explorar, croqui_novo.paginas.explorar)

    assert adapter.data(adapter.index(0, 0, idx_explorar)) == "Sincronizado"

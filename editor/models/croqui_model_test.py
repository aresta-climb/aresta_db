# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from PySide6.QtCore import QObject

from aresta_api.proto.generated.croqui_pb2 import Croqui, Patrocinador
from editor.models.croqui_model import CroquiModel


def test_croqui_model_is_qobject(qapp):
    croqui = Croqui()
    model = CroquiModel(croqui)
    assert isinstance(model, QObject), "CroquiModel deve herdar de QObject para emitir sinais"


def test_croqui_model_obter_readonly_protege_mutacoes(qapp):
    croqui = Croqui(nome="Original")
    croqui.patrocinadores.add(nome="Patrocinador Original")

    model = CroquiModel(croqui)
    proxy = model.obter_croqui_readonly()

    assert proxy.nome == "Original"
    assert proxy.patrocinadores[0].nome == "Patrocinador Original"

    import pytest

    with pytest.raises(RuntimeError):
        proxy.nome = "Mutei"

    with pytest.raises(RuntimeError):
        proxy.patrocinadores[0].nome = "Baguncei"


def test_croqui_model_readonly_reflete_mudancas(qapp):
    croqui = Croqui(nome="Inicial")
    croqui.patrocinadores.add(nome="Patrocinador 1")

    model = CroquiModel(croqui)
    proxy = model.obter_croqui_readonly()

    assert proxy.nome == "Inicial"
    assert proxy.patrocinadores[0].nome == "Patrocinador 1"

    model._set_primitivo(croqui, "nome", "Novo Nome Modificado")

    novo_patr = Patrocinador(nome="Patrocinador 2 (Novo Objeto)")
    model._alterar_repeated_item(croqui, "patrocinadores", 0, novo_patr)

    assert proxy.nome == "Novo Nome Modificado"
    assert proxy.patrocinadores[0].nome == "Patrocinador 2 (Novo Objeto)"


def test_croqui_model_emite_sinal_dado_alterado(qapp):
    croqui = Croqui()
    patr = croqui.patrocinadores.add()
    patr.nome = "Antigo"

    model = CroquiModel(croqui)

    eventos: list[tuple[object, str]] = []
    model.dado_alterado.connect(lambda obj, campo: eventos.append((obj, campo)))

    model._set_primitivo(patr, "nome", "Novo")

    assert patr.nome == "Novo"
    assert eventos == [(patr, "nome")]


def test_croqui_model_adicionar_repeated(qapp):
    croqui = Croqui()
    model = CroquiModel(croqui)

    eventos: list[tuple[object, str, int]] = []
    model.repeated_adicionado.connect(lambda obj, campo, idx: eventos.append((obj, campo, idx)))

    novo_patr = Patrocinador(nome="Patrocinador 1")
    model._adicionar_repeated(croqui, "patrocinadores", 0, novo_patr)

    assert len(croqui.patrocinadores) == 1
    assert croqui.patrocinadores[0].nome == "Patrocinador 1"
    assert eventos == [(croqui, "patrocinadores", 0)]


def test_croqui_model_remover_repeated(qapp):
    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patrocinador A")
    model = CroquiModel(croqui)

    eventos: list[tuple[object, str, int]] = []
    model.repeated_removido.connect(lambda obj, campo, idx: eventos.append((obj, campo, idx)))

    model._remover_repeated(croqui, "patrocinadores", 0)

    assert len(croqui.patrocinadores) == 0
    assert eventos == [(croqui, "patrocinadores", 0)]


def test_croqui_model_alterar_repeated_item(qapp):
    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patrocinador Antigo")
    model = CroquiModel(croqui)

    eventos: list[tuple[object, str, int]] = []
    model.repeated_item_alterado.connect(lambda obj, campo, idx: eventos.append((obj, campo, idx)))

    novo_patr = Patrocinador(nome="Patrocinador Atualizado")
    model._alterar_repeated_item(croqui, "patrocinadores", 0, novo_patr)

    assert croqui.patrocinadores[0].nome == "Patrocinador Atualizado"
    assert eventos == [(croqui, "patrocinadores", 0)]


def test_croqui_model_alterar_repeated_item_message():
    croqui = Croqui()
    p1 = Patrocinador(nome="P1")
    croqui.patrocinadores.extend([p1])

    model = CroquiModel(croqui)
    proxy = model.obter_croqui_readonly()

    p2 = Patrocinador(nome="P2")
    model2 = CroquiModel(p2)
    p2_proxy_novo = model2.obter_croqui_readonly()

    model._alterar_repeated_item(proxy, "patrocinadores", 0, p2_proxy_novo)

    assert croqui.patrocinadores[0].nome == "P2"
    p2.nome = "P2 Alterado"
    assert croqui.patrocinadores[0].nome == "P2"


def test_croqui_model_alterar_repeated_item_primitivo():
    croqui = Croqui()
    croqui.creditos.extend(["A"])

    model = CroquiModel(croqui)
    proxy = model.obter_croqui_readonly()

    model._alterar_repeated_item(proxy, "creditos", 0, "B")

    assert croqui.creditos[0] == "B"


def test_croqui_model_alterar_oneof():
    from aresta_api.proto.generated.croqui_pb2 import ArquivoGrupo

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.setor.caminho = "S1.md"

    model = CroquiModel(croqui)
    proxy_sg = model.obter_croqui_readonly().setores_ou_grupos[0]

    grupo = ArquivoGrupo(caminho="G1.md")
    model2 = CroquiModel(grupo)
    grupo_proxy = model2.obter_croqui_readonly()

    model._alterar_oneof(proxy_sg, "tipo", "setor", "grupo", grupo_proxy)

    assert sg.WhichOneof("tipo") == "grupo"
    assert sg.grupo.caminho == "G1.md"

    model._alterar_oneof(proxy_sg, "tipo", "grupo", None, None)
    assert sg.WhichOneof("tipo") is None


def test_croqui_model_alterar_oneof_emite_campo_afetado_correto(qapp):
    from aresta_api.proto.generated.croqui_pb2 import ArquivoSetor, Croqui, Setor

    setor = Setor()
    model = CroquiModel(setor)

    eventos: list[tuple[object, str]] = []
    model.oneof_alterado.connect(lambda obj, campo: eventos.append((obj, campo)))

    model._alterar_oneof(setor, None, None, "amigavel_a_criancas", True)
    assert eventos[-1] == (setor, "amigavel_a_criancas")

    model._alterar_oneof(setor, None, "amigavel_a_criancas", None, None)
    assert eventos[-1] == (setor, "amigavel_a_criancas")

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    arq_setor = ArquivoSetor()
    model2 = CroquiModel(arq_setor)
    arq_setor_proxy = model2.obter_croqui_readonly()

    model._alterar_oneof(sg, "tipo", None, "setor", arq_setor_proxy)
    assert eventos[-1] == (sg, "tipo")


def test_croqui_model_mover_repeated(qapp):
    croqui = Croqui()
    croqui.creditos.extend(["A", "B", "C"])
    model = CroquiModel(croqui)
    eventos: list[tuple[object, str, int, int]] = []
    model.repeated_movido.connect(
        lambda obj, campo, orig, dest: eventos.append((obj, campo, orig, dest))
    )

    model._mover_repeated(croqui, "creditos", 0, 2)
    assert croqui.creditos == ["B", "C", "A"]
    assert eventos == [(croqui, "creditos", 0, 2)]


def test_croqui_model_migrar_setor(qapp):
    from aresta_api.proto.generated import croqui_pb2

    croqui = Croqui(nome="Croqui 1")
    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.nome = "Setor A"
    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Grupo G"

    model = CroquiModel(croqui)
    removidos: list[tuple[object, str, int]] = []
    adicionados: list[tuple[object, str, int]] = []
    model.repeated_removido.connect(lambda obj, campo, idx: removidos.append((obj, campo, idx)))
    model.repeated_adicionado.connect(lambda obj, campo, idx: adicionados.append((obj, campo, idx)))

    # 1. Raiz do Croqui -> Grupo com novo caminho
    model._migrar_setor(
        pai_origem=croqui,
        campo_origem="setores_ou_grupos",
        indice_origem=0,
        pai_destino=sg_grupo.grupo.conteudo,
        campo_destino="setores",
        indice_destino=0,
        novo_caminho="grupo_g_setor_a.md",
    )

    assert len(croqui.setores_ou_grupos) == 1
    assert len(sg_grupo.grupo.conteudo.setores) == 1
    assert sg_grupo.grupo.conteudo.setores[0].conteudo.nome == "Setor A"
    assert (
        sg_grupo.grupo.conteudo.setores[0]
        .Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo]
        .caminho_novo
        == "grupo_g_setor_a.md"
    )
    assert removidos == [(croqui, "setores_ou_grupos", 0)]
    assert adicionados == [(sg_grupo.grupo.conteudo, "setores", 0)]

    # 2. Grupo -> Raiz do Croqui sem alterar novo caminho (novo_caminho=None)
    removidos.clear()
    adicionados.clear()
    model._migrar_setor(
        pai_origem=sg_grupo.grupo.conteudo,
        campo_origem="setores",
        indice_origem=0,
        pai_destino=croqui,
        campo_destino="setores_ou_grupos",
        indice_destino=0,
        novo_caminho=None,
    )
    assert len(sg_grupo.grupo.conteudo.setores) == 0
    assert len(croqui.setores_ou_grupos) == 2
    assert croqui.setores_ou_grupos[0].setor.conteudo.nome == "Setor A"
    assert removidos == [(sg_grupo.grupo.conteudo, "setores", 0)]
    assert adicionados == [(croqui, "setores_ou_grupos", 0)]


def test_croqui_model_carrega_e_salva_arquivos_externos_shadow_state(tmp_path):
    import json

    from aresta_api.proto.generated import croqui_pb2

    db_path = tmp_path / "database"
    db_path.mkdir()

    caminho_setor = db_path / "setor_teste.md"
    caminho_setor.write_text("---\nnome: 'Setor Teste'\n---\nDescricao setor", encoding="utf-8")

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.setor.caminho = "setor_teste.md"

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(db_path)

    assert sg.setor.HasExtension(croqui_pb2.ArquivoSetor.ext_metadados_arquivo)
    ext = sg.setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo]
    assert ext.caminho_original == "setor_teste.md"
    assert ext.caminho_novo == "setor_teste.md"
    assert json.loads(ext.dados_json_originais) == {"nome": "Setor Teste"}

    sg.setor.conteudo.nome = "Setor Modificado"
    ext.caminho_novo = "setor_renomeado.md"
    dict_salvo = model.extrair_arquivos_e_serializar(db_path)

    sg_salvo = dict_salvo["setores_ou_grupos"][0]["setor"]
    assert sg_salvo == {"caminho": "setor_renomeado.md"}
    assert not (db_path / "setor_teste.md").exists()
    caminho_salvo = db_path / "setor_renomeado.md"
    assert caminho_salvo.exists()
    assert "Setor Modificado" in caminho_salvo.read_text(encoding="utf-8")
    assert ext.caminho_original == "setor_renomeado.md"


def test_croqui_model_salva_setores_dentro_de_grupo(tmp_path):
    from aresta_api.proto.generated import croqui_pb2
    from editor.core.serializacao_util import carregar_yaml

    db_path = tmp_path / "database"
    db_path.mkdir()

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()

    sg.grupo.conteudo.nome = "Grupo Teste"
    sg.grupo.Extensions[
        croqui_pb2.ArquivoGrupo.ext_metadados_arquivo
    ].caminho_original = "grupo_teste.md"
    sg.grupo.Extensions[
        croqui_pb2.ArquivoGrupo.ext_metadados_arquivo
    ].caminho_novo = "grupo_teste.md"

    setor_interno = sg.grupo.conteudo.setores.add()
    setor_interno.conteudo.nome = "Setor Interno"
    setor_interno.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_original = "setor_interno.md"
    setor_interno.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_novo = "setor_interno.md"

    model = CroquiModel(croqui)
    dict_salvo = model.extrair_arquivos_e_serializar(db_path)

    sg_salvo = dict_salvo["setores_ou_grupos"][0]["grupo"]
    assert "caminho" in sg_salvo
    assert "conteudo" not in sg_salvo

    caminho_grupo = db_path / "grupo_teste.md"
    assert caminho_grupo.exists()

    caminho_setor = db_path / "setor_interno.md"
    assert caminho_setor.exists()

    with open(caminho_grupo, encoding="utf-8") as f:
        content = f.read()
        parts = content.split("---")
        yaml_grupo = carregar_yaml(parts[1])

        assert "setores" in yaml_grupo
        setor_serializado = yaml_grupo["setores"][0]
        assert "caminho" in setor_serializado
        assert setor_serializado["caminho"] == "setor_interno.md"
        assert "conteudo" not in setor_serializado
        assert "ext_metadados_arquivo" not in setor_serializado

    # 4. Verifica o conteúdo do arquivo do setor
    with open(caminho_setor, encoding="utf-8") as f:
        content = f.read()
        parts = content.split("---")
        yaml_setor = carregar_yaml(parts[1])

        assert yaml_setor["nome"] == "Setor Interno"
        assert "ext_metadados_arquivo" not in yaml_setor


def test_croqui_model_preserva_ordem_dos_campos(tmp_path):
    from aresta_api.proto.generated.croqui_pb2 import Croqui, SetorOuGrupo

    db_path = tmp_path / "database"
    db_path.mkdir(parents=True)
    caminho_setor = db_path / "setor_ordem.md"
    caminho_setor.write_text(
        "---\n"
        "sinal_de_celular: true\n"
        "nome: 'A Nome'\n"
        "amigavel_a_bebes: false\n"
        "escaladas:\n"
        "  - boulder:\n"
        "      nome: 'Meu Boulder'\n"
        "---\n"
        "Corpo markdown",
        encoding="utf-8",
    )

    croqui = Croqui(nome="Pico 1")
    sg = SetorOuGrupo()
    sg.setor.caminho = "setor_ordem.md"
    croqui.setores_ou_grupos.append(sg)

    from editor.models.croqui_model import CroquiModel

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(db_path)

    sg_real = croqui.setores_ou_grupos[0]
    sg_real.setor.conteudo.amigavel_a_criancas = True
    sg_real.setor.conteudo.escaladas[0].boulder.data_abertura = "2024"

    model.extrair_arquivos_e_serializar(db_path)

    texto_salvo = caminho_setor.read_text(encoding="utf-8")
    from editor.core.serializacao_util import carregar_yaml

    parts = texto_salvo.split("---", 2)
    frontmatter = carregar_yaml(parts[1])

    chaves = list(frontmatter.keys())
    assert chaves[0] == "uid"
    assert chaves[1:4] == ["sinal_de_celular", "nome", "amigavel_a_bebes"]
    assert "amigavel_a_criancas" in chaves[4:]

    boulder_keys = list(frontmatter["escaladas"][0]["boulder"].keys())
    assert boulder_keys[:1] == ["nome"]
    assert "data_abertura" in boulder_keys[1:]


def test_croqui_model_nao_vaza_extensoes_no_croqui_raiz(tmp_path):
    from aresta_api.proto.generated import croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.models.croqui_model import CroquiModel

    croqui = Croqui(id="meu-croqui", nome="Pico Root", resumo="Teste")

    ext = croqui.Extensions[croqui_pb2.Croqui.ext_metadados_arquivo]
    ext.caminho_original = "teste"
    ext.dados_json_originais = '{"autor": "João", "id": "meu-croqui"}'

    model = CroquiModel(croqui)
    db_path = tmp_path / "database"
    db_path.mkdir(parents=True)

    resultado = model.extrair_arquivos_e_serializar(db_path)

    assert "ext_metadados_arquivo" not in resultado
    assert "[aresta.MetadadosArquivoNoEditor]" not in resultado

    from editor.core.serializacao_util import serializar_yaml

    yaml_dump = serializar_yaml(resultado)
    assert "ext_metadados" not in yaml_dump


def test_croqui_model_preserva_ordem_croqui_raiz(tmp_path):
    import json

    from google.protobuf.json_format import ParseDict

    from aresta_api.proto.generated import croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.models.croqui_model import CroquiModel

    dict_original = {
        "id": "meu-croqui",
        "nome": "Meu Croqui",
        "url_google_maps": "http://maps.com",
        "paginas": {
            "explorar": {
                "subpaginas": [{"conteudo": {"caminho": "intro.md"}, "titulo": "Pagina 1"}]
            }
        },
    }

    croqui_msg = ParseDict(dict_original, Croqui(), ignore_unknown_fields=True)

    ext = croqui_msg.Extensions[croqui_pb2.Croqui.ext_metadados_arquivo]
    ext.dados_json_originais = json.dumps(dict_original, ensure_ascii=False)

    model = CroquiModel(croqui_msg)

    croqui_msg.resumo = "Adicionado pelo UI"

    db_path = tmp_path / "database"
    resultado = model.extrair_arquivos_e_serializar(db_path)

    chaves_raiz = list(resultado.keys())
    assert chaves_raiz[0] == "uid"
    assert chaves_raiz[1:5] == ["id", "nome", "url_google_maps", "paginas"]
    assert "resumo" in chaves_raiz[5:]

    chaves_pagina = list(resultado["paginas"]["explorar"]["subpaginas"][0].keys())
    assert chaves_pagina[0] == "uid"
    assert chaves_pagina[1:] == ["conteudo", "titulo"]


def test_croqui_model_preserva_ordem_grupo(tmp_path):
    from aresta_api.proto.generated.croqui_pb2 import Croqui, SetorOuGrupo

    db_path = tmp_path / "database"
    db_path.mkdir(parents=True)
    caminho_grupo = db_path / "grupo_ordem.md"
    caminho_grupo.write_text(
        "---\n"
        "nome: 'Grupo 1'\n"
        "mapas:\n"
        "  - largura_mapa: 100\n"
        "    caminho_imagem_mapa: 'img.webp'\n"
        "---\n"
        "Corpo markdown",
        encoding="utf-8",
    )

    croqui = Croqui(nome="Pico 1")
    sg = SetorOuGrupo()
    sg.grupo.caminho = "grupo_ordem.md"
    croqui.setores_ou_grupos.append(sg)

    from editor.models.croqui_model import CroquiModel

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(db_path)

    sg_real = croqui.setores_ou_grupos[0]
    sg_real.grupo.conteudo.caminho_imagem_capa = "imagens/capa_grupo.webp"

    model.extrair_arquivos_e_serializar(db_path)

    from editor.core.serializacao_util import carregar_yaml

    texto_salvo = caminho_grupo.read_text(encoding="utf-8")
    frontmatter = carregar_yaml(texto_salvo.split("---", 2)[1])

    chaves_grupo = list(frontmatter.keys())
    assert chaves_grupo[0] == "uid"
    assert chaves_grupo[1:3] == ["nome", "mapas"]
    assert "caminho_imagem_capa" in chaves_grupo[3:]

    chaves_mapa = list(frontmatter["mapas"][0].keys())
    assert chaves_mapa == ["largura_mapa", "caminho_imagem_mapa"]


def test_croqui_model_preserva_formatacao_corpo_markdown(tmp_path):
    from aresta_api.proto.generated.croqui_pb2 import Croqui, SetorOuGrupo

    db_path = tmp_path / "database"
    db_path.mkdir(parents=True)
    caminho_setor = db_path / "setor_corpo.md"

    conteudo_original = "---\nnome: 'Setor 1'\n---\nMeu corpo markdown"
    caminho_setor.write_text(conteudo_original, encoding="utf-8")

    croqui = Croqui(nome="Pico 1")
    sg = SetorOuGrupo()
    sg.setor.caminho = "setor_corpo.md"
    croqui.setores_ou_grupos.append(sg)

    from editor.models.croqui_model import CroquiModel

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(db_path)

    sg_real = croqui.setores_ou_grupos[0]
    sg_real.setor.conteudo.sinal_de_celular = True

    model.extrair_arquivos_e_serializar(db_path)

    texto_salvo = caminho_setor.read_text(encoding="utf-8")
    assert "---" in texto_salvo
    partes = texto_salvo.split("---")
    corpo = partes[-1]
    assert corpo == "\nMeu corpo markdown"


def test_croqui_model_carrega_arquivo_mapas(tmp_path):
    from aresta_api.proto.generated import croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.models.croqui_model import CroquiModel

    db_path = tmp_path / "database"
    db_path.mkdir()

    caminho_mapas = db_path / "mapas_gerais.md"
    caminho_mapas.write_text(
        "---\nmapas:\n  - caminho_imagem_mapa: 'mapa1.webp'\n---\n", encoding="utf-8"
    )

    croqui = Croqui()
    croqui.mapas_gerais.caminho = "mapas_gerais.md"

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(db_path)

    assert croqui.mapas_gerais.HasExtension(croqui_pb2.ArquivoMapas.ext_metadados_arquivo)
    ext = croqui.mapas_gerais.Extensions[croqui_pb2.ArquivoMapas.ext_metadados_arquivo]
    assert ext.caminho_original == "mapas_gerais.md"

    assert not croqui.mapas_gerais.HasField("caminho")
    assert croqui.mapas_gerais.HasField("conteudo")
    assert len(croqui.mapas_gerais.conteudo.mapas) == 1
    assert croqui.mapas_gerais.conteudo.mapas[0].caminho_imagem_mapa == "mapa1.webp"


def test_croqui_model_extrai_arquivo_mapas(tmp_path):
    from aresta_api.proto.generated import croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.core.serializacao_util import carregar_yaml
    from editor.models.croqui_model import CroquiModel

    db_path = tmp_path / "database"
    db_path.mkdir()

    croqui = Croqui()
    croqui.mapas_gerais.conteudo.mapas.add().caminho_imagem_mapa = "mapa_salvo.webp"
    croqui.mapas_gerais.Extensions[
        croqui_pb2.ArquivoMapas.ext_metadados_arquivo
    ].caminho_original = "mapas_gerais.md"
    croqui.mapas_gerais.Extensions[
        croqui_pb2.ArquivoMapas.ext_metadados_arquivo
    ].caminho_novo = "mapas_gerais.md"

    model = CroquiModel(croqui)
    dict_salvo = model.extrair_arquivos_e_serializar(db_path)

    assert "mapas_gerais" in dict_salvo
    assert dict_salvo["mapas_gerais"]["caminho"] == "mapas_gerais.md"

    caminho_mapas = db_path / "mapas_gerais.md"
    assert caminho_mapas.exists()

    with open(caminho_mapas, encoding="utf-8") as f:
        dados = carregar_yaml(f.read().split("---")[1])
        assert len(dados["mapas"]) == 1
        assert dados["mapas"][0]["caminho_imagem_mapa"] == "mapa_salvo.webp"


def test_salvar_croqui_quotes_string_digits(tmp_path):
    croqui = Croqui(nome="Pico 1")
    sg = croqui.setores_ou_grupos.add()
    mapa = sg.setor.conteudo.mapas.add(caminho_imagem_mapa="mapa.webp")
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_1"
    poi.rotulo = "10"

    model = CroquiModel(croqui)
    model.extrair_arquivos_e_serializar(tmp_path)

    caminho_yaml = tmp_path / "setor.md"
    with open(caminho_yaml, encoding="utf-8") as f:
        conteudo = f.read()
        assert "rotulo: '10'" in conteudo, "Rótulo composto apenas por digitos deve ter aspas"
        assert "label" not in conteudo, (
            "O campo obsoleto label não deve ser emitido na serialização"
        )
        from scripts.preparar_submissao_lib import parse_md_com_frontmatter

        fm, _ = parse_md_com_frontmatter(caminho_yaml)
        assert fm is not None
        assert "id" not in fm["mapas"][0]["pontos_de_interesse"][0], (
            "O campo depreciado id não deve ser emitido na serialização"
        )


def test_buffer_imagens_em_memoria_emite_sinal_imagem_alterada(tmp_path):
    croqui = Croqui()
    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)

    imagens_alteradas: list[str] = []
    model.imagem_alterada.connect(imagens_alteradas.append)

    # 1. Definir imagem emite sinal
    model.definir_imagem_memoria("imagens/mapa1.webp", b"bytes1")
    assert imagens_alteradas == ["imagens/mapa1.webp"]

    # 2. Remover imagem emite sinal
    imagens_alteradas.clear()
    model.remover_imagem_memoria("imagens/mapa1.webp")
    assert imagens_alteradas == ["imagens/mapa1.webp"]


def test_buffer_imagens_em_memoria(tmp_path):
    croqui = Croqui()
    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)

    # 1. Obter imagem inexistente retorna None
    assert model.obter_bytes_imagem("imagens/inexistente.webp") is None

    # 2. Gravar no buffer em RAM
    dados_ram = b"conteudo_ram"
    model.definir_imagem_memoria("imagens/foto.webp", dados_ram)
    assert model.obter_bytes_imagem("imagens/foto.webp") == dados_ram
    assert model.obter_imagens_em_memoria() == {"imagens/foto.webp": dados_ram}

    # 3. Remover do buffer em RAM
    model.remover_imagem_memoria("imagens/foto.webp")
    assert model.obter_bytes_imagem("imagens/foto.webp") is None

    # 4. Fallback para o disco
    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir(parents=True, exist_ok=True)
    (pasta_img / "disco.webp").write_bytes(b"conteudo_disco")

    assert model.obter_bytes_imagem("imagens/disco.webp") == b"conteudo_disco"

    # 5. Prioridade da RAM sobre o disco
    model.definir_imagem_memoria("imagens/disco.webp", b"sobreposicao_ram")
    assert model.obter_bytes_imagem("imagens/disco.webp") == b"sobreposicao_ram"

    # 6. Limpar buffer
    model.limpar_imagens_em_memoria()
    assert model.obter_bytes_imagem("imagens/disco.webp") == b"conteudo_disco"


def test_extrair_arquivos_e_serializar_grava_imagens_em_memoria(tmp_path):
    croqui = Croqui()
    croqui.caminho_thumbnail = "imagens/thumbnail.webp"
    model = CroquiModel(croqui)

    model.definir_imagem_memoria("imagens/thumbnail.webp", b"bytes_thumbnail_salvo")
    model.extrair_arquivos_e_serializar(tmp_path)

    arquivo_gravado = tmp_path / "imagens" / "thumbnail.webp"
    assert arquivo_gravado.exists()
    assert arquivo_gravado.read_bytes() == b"bytes_thumbnail_salvo"


def test_extrair_arquivos_e_serializar_salva_com_quebras_lf(tmp_path):
    croqui = Croqui(nome="Croqui Teste LF")
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor A"
    sg.setor.conteudo.descricao = "Linha 1\r\nLinha 2\r\nLinha 3"

    croqui.paginas.explorar.conteudo.conteudo = "# Capa\r\n\r\nCorpo da capa\r\n"
    pagina = croqui.paginas.explorar.subpaginas.add(titulo="Sobre")
    pagina.conteudo.conteudo = "# Titulo\r\n\r\nCorpo do texto\r\n"

    model = CroquiModel(croqui)
    model.extrair_arquivos_e_serializar(tmp_path)

    for arq in tmp_path.rglob("*.md"):
        bytes_conteudo = arq.read_bytes()
        assert b"\r\n" not in bytes_conteudo, (
            f"Arquivo {arq.name} contém CRLF (\\r\\n), esperado apenas LF (\\n)"
        )


def test_extrair_arquivos_e_serializar_grava_comentarios_spdx_e_copyright_no_topo(tmp_path):
    croqui = Croqui(nome="Croqui Teste SPDX")

    # 1. Setor
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor A"
    sg.setor.conteudo.descricao = "Descricao do setor"

    # 2. Grupo
    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Grupo B"
    setor_interno = sg_grupo.grupo.conteudo.setores.add()
    setor_interno.conteudo.nome = "Setor Interno"

    # 3. Mapas Gerais
    croqui.mapas_gerais.conteudo.mapas.add(caminho_imagem_mapa="imagens/mapa.webp")

    # 4. Pagina de secao textual
    pagina = croqui.paginas.explorar.subpaginas.add(titulo="Informacoes")
    pagina.conteudo.conteudo = "# Titulo"

    model = CroquiModel(croqui)
    model.extrair_arquivos_e_serializar(tmp_path)

    arquivos_md = list(tmp_path.glob("*.md"))
    assert len(arquivos_md) >= 4

    spdx_esperado = "# SPDX-License-Identifier: ODbL-1.0"
    copy_esperado = "# Copyright (C) 2026 Aresta Climb Contributors"

    arquivos_com_frontmatter = [arq for arq in arquivos_md if arq.name != "secao_informacoes.md"]
    assert len(arquivos_com_frontmatter) >= 3

    for arq in arquivos_com_frontmatter:
        linhas = arq.read_text(encoding="utf-8").splitlines()
        assert len(linhas) >= 3, f"Arquivo {arq.name} muito curto"
        assert linhas[0].strip() == "---", f"Arquivo {arq.name} deve comecar com ---"
        assert linhas[1].strip() == spdx_esperado, f"Arquivo {arq.name} deve conter SPDX na linha 2"
        assert linhas[2].strip() == copy_esperado, (
            f"Arquivo {arq.name} deve conter Copyright na linha 3"
        )


def test_carregar_arquivos_externos_separa_frontmatter_de_pagina(tmp_path):
    croqui_dir = tmp_path / "meu_croqui"
    croqui_dir.mkdir()
    capa_md = croqui_dir / "capa.md"
    capa_md.write_text(
        "---\n"
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "---\n"
        "# Titulo da Capa\n\n"
        "Corpo da secao textual.\n",
        encoding="utf-8",
    )

    croqui = Croqui(nome="Croqui com Pagina")
    croqui.paginas.explorar.conteudo.caminho = "capa.md"

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(croqui_dir)

    md = croqui.paginas.explorar.conteudo
    assert md.WhichOneof("arquivo") == "conteudo"
    assert "---" not in md.conteudo
    assert "SPDX-License-Identifier" not in md.conteudo
    assert md.conteudo.startswith("# Titulo da Capa")
    assert "Corpo da secao textual." in md.conteudo


def test_extrair_arquivos_e_serializar_recompoe_frontmatter_de_pagina(tmp_path):
    croqui_dir = tmp_path / "meu_croqui"
    croqui_dir.mkdir()
    capa_md = croqui_dir / "capa.md"
    frontmatter_original = (
        "---\n"
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "---\n"
    )
    capa_md.write_text(
        frontmatter_original + "# Titulo Antigo\n\nTexto original.\n", encoding="utf-8"
    )

    croqui = Croqui(nome="Croqui com Pagina")
    croqui.paginas.explorar.conteudo.caminho = "capa.md"

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(croqui_dir)

    # Modifica o conteudo da apresentacao em explorar
    croqui.paginas.explorar.conteudo.conteudo = "# Titulo Modificado\n\nNovo texto."

    dest_dir = tmp_path / "salvo"
    dest_dir.mkdir()
    model.extrair_arquivos_e_serializar(dest_dir)

    arquivo_salvo = dest_dir / "capa.md"
    assert arquivo_salvo.exists()
    conteudo_salvo = arquivo_salvo.read_text(encoding="utf-8")

    assert conteudo_salvo.startswith(frontmatter_original)
    assert "# Titulo Modificado\n\nNovo texto." in conteudo_salvo


def test_carregar_e_serializar_pagina_sem_frontmatter_preserva_sem_frontmatter(tmp_path):
    croqui_dir = tmp_path / "meu_croqui"
    croqui_dir.mkdir()
    sobre_md = croqui_dir / "sobre.md"
    sobre_md.write_text("# Sobre o Local\n\nApenas texto puro sem frontmatter.\n", encoding="utf-8")

    croqui = Croqui(nome="Croqui Sem Frontmatter")
    pagina = croqui.paginas.explorar.subpaginas.add(titulo="Sobre")
    pagina.conteudo.caminho = "sobre.md"

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(croqui_dir)

    md = croqui.paginas.explorar.subpaginas[0].conteudo
    assert md.conteudo == "# Sobre o Local\n\nApenas texto puro sem frontmatter.\n"

    dest_dir = tmp_path / "salvo_sem_fm"
    dest_dir.mkdir()
    model.extrair_arquivos_e_serializar(dest_dir)

    conteudo_salvo = (dest_dir / "sobre.md").read_text(encoding="utf-8")
    assert not conteudo_salvo.startswith("---")
    assert conteudo_salvo == "# Sobre o Local\n\nApenas texto puro sem frontmatter.\n"


def test_extrair_arquivos_e_serializar_garante_uids_e_rotulos(tmp_path):
    from scripts.gerenciar_uids_lib import validar_uid
    from scripts.preparar_submissao_lib import parse_md_com_frontmatter

    croqui = Croqui(nome="Croqui Teste UIDs")
    sg = croqui.setores_ou_grupos.add()
    setor_arq = sg.setor
    setor_arq.caminho = "setor_1.md"
    from aresta_api.proto.generated.croqui_pb2 import ArquivoSetor

    setor_arq.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_original = "setor_1.md"
    conteudo = setor_arq.conteudo
    conteudo.nome = "Setor Um"

    # Adiciona escalada sem uid
    esc = conteudo.escaladas.add()
    esc.via_esportiva.nome = "Via Fantástica"

    # Adiciona mapa com POI contendo label (ou sem uid)
    mapa = conteudo.mapas.add(caminho_imagem_mapa="mapa.webp")
    poi = mapa.pontos_de_interesse.add(id="poi1", label="12")
    poi.circulo.x = 10
    poi.circulo.y = 20
    poi.circulo.raio = 5

    ref = mapa.referencias.add(escalada="Via Fantástica", ids=["poi1"])

    model = CroquiModel(croqui)
    dest_dir = tmp_path / "salvo_uids"
    dest_dir.mkdir()

    dados_yaml = model.extrair_arquivos_e_serializar(dest_dir)

    # Valida croqui.yaml dict retornado
    assert "uid" in dados_yaml
    assert validar_uid(dados_yaml["uid"]) is True

    # Valida setor_1.md
    arquivo_md = dest_dir / "setor_1.md"
    assert arquivo_md.exists()

    fm, _ = parse_md_com_frontmatter(arquivo_md)
    assert fm is not None
    assert "uid" in fm
    assert validar_uid(fm["uid"]) is True

    # Valida escaladas no frontmatter
    escaladas = fm.get("escaladas", [])
    assert len(escaladas) == 1
    assert "uid" in escaladas[0]
    assert validar_uid(escaladas[0]["uid"]) is True
    via_uid = escaladas[0]["uid"]

    # Valida POI no frontmatter: rotulo presente, label ausente, uid presente
    pois = fm["mapas"][0]["pontos_de_interesse"]
    assert len(pois) == 1
    assert pois[0]["rotulo"] == "12"
    assert "label" not in pois[0]
    assert "uid" in pois[0]
    assert validar_uid(pois[0]["uid"]) is True
    poi_uid = pois[0]["uid"]

    # Valida referências no frontmatter: alvo_uid e pontos_uids presentes, escalada ausente
    refs = fm["mapas"][0]["referencias"]
    assert len(refs) == 1
    assert refs[0]["alvo_uid"] == via_uid
    assert refs[0]["pontos_uids"] == [poi_uid]
    assert "escalada" not in refs[0]


def test_carregar_arquivos_externos_atualiza_indice_uids(tmp_path, qapp):
    """Garante que carregar_arquivos_externos reindexa o indice_uids com as entidades externas carregadas."""
    caminho_db = tmp_path / "croqui_teste"
    caminho_db.mkdir()

    md_conteudo = """---
nome: Setor Externo
uid: setr_externo123
escaladas:
  - uid: esca_externa123
    via_esportiva:
      nome: Via de Fora
---
# Descricao do Setor Externo
"""
    (caminho_db / "setor_ext.md").write_text(md_conteudo, encoding="utf-8")

    croqui = Croqui(uid="croq_1234567890")
    sg = croqui.setores_ou_grupos.add()
    sg.setor.caminho = "setor_ext.md"

    model = CroquiModel(croqui)
    assert not model.indice_uids.existe("setr_externo123")
    assert not model.indice_uids.existe("esca_externa123")

    model.carregar_arquivos_externos(caminho_db)

    assert model.indice_uids.existe("setr_externo123")
    assert model.indice_uids.existe("esca_externa123")
    assert model.indice_uids.obter_caminho("esca_externa123") == "Setor Externo > Via de Fora"


def test_croqui_model_extrair_arquivos_sem_extensoes_vazadas_em_nos_somente_caminho(tmp_path, qapp):
    """Garante que a extração limpa extensões de shadow state em nós que contêm apenas caminho e não conteúdo."""
    import json

    from aresta_api.proto.generated.croqui_pb2 import (
        ArquivoGrupo,
        ArquivoMapas,
        ArquivoMarkdown,
        ArquivoSetor,
        Croqui,
    )
    from scripts.gerenciar_uids_lib import gerar_uid

    croqui = Croqui(nome="Croqui Teste", uid=gerar_uid())
    croqui.Extensions[Croqui.ext_metadados_arquivo].caminho_original = "croqui.yaml"

    croqui.mapas_gerais.caminho = "mapas.md"
    croqui.mapas_gerais.Extensions[ArquivoMapas.ext_metadados_arquivo].caminho_original = "mapas.md"

    sg1 = croqui.setores_ou_grupos.add()
    sg1.setor.caminho = "setor.md"
    sg1.setor.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_original = "setor.md"

    sg2 = croqui.setores_ou_grupos.add()
    sg2.grupo.caminho = "grupo.md"
    sg2.grupo.Extensions[ArquivoGrupo.ext_metadados_arquivo].caminho_original = "grupo.md"

    pag = croqui.paginas.explorar.subpaginas.add(titulo="Ajuda", uid=gerar_uid())
    pag.conteudo.caminho = "ajuda.md"
    pag.conteudo.Extensions[ArquivoMarkdown.ext_metadados_arquivo].caminho_original = "ajuda.md"

    model = CroquiModel(croqui)
    dados = model.extrair_arquivos_e_serializar(tmp_path)

    dados_str = json.dumps(dados)
    assert "ext_metadados" not in dados_str
    assert "[aresta." not in dados_str


def test_croqui_model_carregar_arquivos_externos_limpa_extensoes_em_erro_ou_conteudo_vazio(
    tmp_path, qapp
):
    """Garante que carregar_arquivos_externos remove extensões se a carga falhar ou retornar vazia."""
    from aresta_api.proto.generated.croqui_pb2 import (
        ArquivoGrupo,
        ArquivoMapas,
        ArquivoMarkdown,
        ArquivoSetor,
        Croqui,
    )
    from scripts.gerenciar_uids_lib import gerar_uid

    caminho_db = tmp_path / "croqui_erros"
    caminho_db.mkdir()

    # Arquivo com frontmatter vazio para o setor
    (caminho_db / "setor_vazio.md").write_text("", encoding="utf-8")

    # Arquivo com YAML inválido gerando exceção no ParseDict para o grupo
    (caminho_db / "grupo_invalido.md").write_text(
        "---\nnome: [invalido_como_nome]\n---\n", encoding="utf-8"
    )

    # Arquivo com frontmatter vazio para mapas
    (caminho_db / "mapas_vazio.md").write_text("", encoding="utf-8")

    # Arquivo de markdown com erro de leitura simulado por diretório no caminho
    (caminho_db / "dir_como_md.md").mkdir()

    croqui = Croqui(uid=gerar_uid())
    croqui.mapas_gerais.caminho = "mapas_vazio.md"

    sg1 = croqui.setores_ou_grupos.add()
    sg1.setor.caminho = "setor_vazio.md"

    sg2 = croqui.setores_ou_grupos.add()
    sg2.grupo.caminho = "grupo_invalido.md"

    pag = croqui.paginas.explorar.subpaginas.add(titulo="Sobre", uid=gerar_uid())
    pag.conteudo.caminho = "dir_como_md.md"

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(caminho_db)

    assert not croqui.mapas_gerais.HasExtension(ArquivoMapas.ext_metadados_arquivo)
    assert not sg1.setor.HasExtension(ArquivoSetor.ext_metadados_arquivo)
    assert not sg2.grupo.HasExtension(ArquivoGrupo.ext_metadados_arquivo)
    assert not pag.conteudo.HasExtension(ArquivoMarkdown.ext_metadados_arquivo)


def test_croqui_model_extrair_arquivos_preserva_mtime_nao_modificados_e_usa_bloco_literal_multilinha(
    tmp_path, qapp
):
    """Garante que extrair_arquivos_e_serializar não reescreve arquivos .md inalterados e usa '|-' em multilinhas."""
    import os

    from aresta_api.proto.generated.croqui_pb2 import Croqui

    caminho_db = tmp_path / "croqui_mtime"
    caminho_db.mkdir()

    conteudo_setor_1 = (
        "---\n"
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "uid: set11234567890\n"
        "nome: Setor Intacto\n"
        "escaladas:\n"
        "- uid: esc11234567890\n"
        "  via_esportiva:\n"
        "    nome: Via Intacta\n"
        "---\n"
        "Descrição intacta."
    )
    arq_setor_1 = caminho_db / "setor_1.md"
    arq_setor_1.write_bytes(conteudo_setor_1.encode("utf-8"))

    conteudo_setor_2 = (
        "---\n"
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "uid: set21234567890\n"
        "nome: Setor Editado\n"
        "escaladas:\n"
        "- uid: esc21234567890\n"
        "  via_esportiva:\n"
        "    nome: Via Editada\n"
        "    descricao: |-\n"
        "      Linha 1\n\n"
        "      Linha 2\n"
        "---\n"
        "Corpo do setor 2."
    )
    arq_setor_2 = caminho_db / "setor_2.md"
    arq_setor_2.write_bytes(conteudo_setor_2.encode("utf-8"))

    conteudo_secao = (
        "---\n"
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "titulo: Sobre\n"
        "---\n"
        "Texto sobre o croqui."
    )
    arq_secao = caminho_db / "secao_sobre.md"
    arq_secao.write_bytes(conteudo_secao.encode("utf-8"))

    croqui = Croqui(uid="croq_1234567890", nome="Croqui Teste")
    sg1 = croqui.setores_ou_grupos.add()
    sg1.setor.caminho = "setor_1.md"
    sg2 = croqui.setores_ou_grupos.add()
    sg2.setor.caminho = "setor_2.md"
    pag = croqui.paginas.explorar.subpaginas.add(uid="bota_1234567890", titulo="Sobre")
    pag.conteudo.caminho = "secao_sobre.md"

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(caminho_db)

    mtime_antigo = 1_600_000_000
    os.utime(arq_setor_1, (mtime_antigo, mtime_antigo))
    os.utime(arq_secao, (mtime_antigo, mtime_antigo))

    # Edita apenas a descrição da via no setor 2
    via_editada = croqui.setores_ou_grupos[1].setor.conteudo.escaladas[0].via_esportiva
    via_editada.descricao = "Linha A\n\nLinha B"

    model.extrair_arquivos_e_serializar(caminho_db)

    assert int(arq_setor_1.stat().st_mtime) == mtime_antigo
    assert int(arq_secao.stat().st_mtime) == mtime_antigo

    bytes_setor_2 = arq_setor_2.read_bytes()
    assert b"\r\n" not in bytes_setor_2
    texto_setor_2 = bytes_setor_2.decode("utf-8")
    assert "descricao: |-\n      Linha A\n\n      Linha B" in texto_setor_2


def test_croqui_model_extrair_arquivos_em_memoria_sem_persistir_no_disco(tmp_path, qapp):
    """Garante que extrair_arquivos_e_serializar com persistir_no_disco=False popula caches em RAM sem gravar .md no disco."""
    from aresta_api.proto.generated.croqui_pb2 import Croqui

    caminho_db = tmp_path / "croqui_ram"
    caminho_db.mkdir()

    croqui = Croqui(uid="croq_1234567890", nome="Croqui RAM")
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.uid = "set11234567890"
    sg.setor.conteudo.nome = "Setor RAM"
    sg.setor.conteudo.descricao = "Corpo do setor em RAM\n"

    pag = croqui.paginas.explorar.subpaginas.add(uid="bota_1234567890", titulo="Sobre")
    pag.conteudo.conteudo = "Texto da seção em RAM\n"

    model = CroquiModel(croqui)
    cache_md = {}
    corpos_brutos = {}

    dados = model.extrair_arquivos_e_serializar(
        caminho_db,
        cache_md_out=cache_md,
        corpos_brutos_md_out=corpos_brutos,
        persistir_no_disco=False,
    )

    assert dados["nome"] == "Croqui RAM"
    assert not (caminho_db / "setor_ram.md").exists()
    assert not (caminho_db / "secao_sobre.md").exists()
    assert "setor_ram.md" in cache_md
    fm_setor, corpo_setor = cache_md["setor_ram.md"]
    assert fm_setor is not None
    assert fm_setor["nome"] == "Setor RAM"
    assert corpo_setor == "Corpo do setor em RAM"
    assert corpos_brutos["setor_ram.md"] == "Corpo do setor em RAM\n"
    assert "secao_sobre.md" in cache_md
    assert cache_md["secao_sobre.md"] == (None, "Texto da seção em RAM")
    assert corpos_brutos["secao_sobre.md"] == "Texto da seção em RAM\n"


def test_croqui_model_obter_objeto_por_uid():
    from aresta_api.proto.generated.croqui_pb2 import Croqui

    croqui = Croqui(nome="Croqui Teste")
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.uid = "set_1234567890"
    sg.setor.conteudo.nome = "Setor A"

    esc = sg.setor.conteudo.escaladas.add(uid="esc_1234567890")
    esc.via_esportiva.nome = "Via 1"

    pag = croqui.paginas.explorar.subpaginas.add(uid="btn_1234567890", titulo="Info")

    model = CroquiModel(croqui)

    # 1. Recupera entidades por UID
    assert model.obter_objeto_por_uid("set_1234567890") is sg.setor.conteudo
    assert model.obter_objeto_por_uid("esc_1234567890") is esc
    assert model.obter_objeto_por_uid("btn_1234567890") is pag

    # 2. UIDs inexistentes ou vazios retornam None com segurança
    assert model.obter_objeto_por_uid("uid_inexistente") is None
    assert model.obter_objeto_por_uid("") is None
    assert model.obter_objeto_por_uid(None) is None


def test_extrair_arquivos_e_serializar_higieniza_nomes_toxicos_em_setor_grupo_mapas_e_botao(
    tmp_path,
):
    """Garante que extrair_arquivos_e_serializar higieniza nomes de arquivos e títulos tóxicos sem falhar no SO."""
    from aresta_api.proto.generated import croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import Croqui

    croqui = Croqui(nome="Croqui Caos")

    # 1. Mapas gerais com caminho_novo tóxico (Issue #87)
    croqui.mapas_gerais.conteudo.mapas.add(caminho_imagem_mapa="imagens/mapa.webp")
    croqui.mapas_gerais.Extensions[
        croqui_pb2.ArquivoMapas.ext_metadados_arquivo
    ].caminho_novo = "<script>alert('caos')</script>"

    # 2. Setor com caminho_novo tóxico (Issue #86) e nome com caracteres especiais
    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.nome = "Setor: Fenda / Principal?"
    sg_setor.setor.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_novo = "YAML: 'aspas' \"duplas\" : # --- | > @ `"

    # 3. Grupo com caminho_novo tóxico e nome apenas com símbolos
    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "???: *** ///"
    sg_grupo.grupo.Extensions[
        croqui_pb2.ArquivoGrupo.ext_metadados_arquivo
    ].caminho_novo = "<script>alert('caos')</script> & <b>bold</b>"

    # 4. Página de seção textual com caminho_novo tóxico
    pagina = croqui.paginas.explorar.subpaginas.add(titulo="Sobre & Acesso!")
    pagina.conteudo.conteudo = "# Sobre\nTexto."
    pagina.conteudo.Extensions[
        croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    ].caminho_novo = "YAML: 'aspas' \"duplas\" : # ---"

    model = CroquiModel(croqui)
    dados = model.extrair_arquivos_e_serializar(tmp_path)

    assert dados["mapas_gerais"]["caminho"] == "mapas_gerais.md"
    assert (tmp_path / "mapas_gerais.md").exists()

    assert dados["setores_ou_grupos"][0]["setor"]["caminho"] == "setor_fenda_principal.md"
    assert (tmp_path / "setor_fenda_principal.md").exists()

    assert dados["setores_ou_grupos"][1]["grupo"]["caminho"] == "grupo.md"
    assert (tmp_path / "grupo.md").exists()

    assert (
        dados["paginas"]["explorar"]["subpaginas"][0]["conteudo"]["caminho"]
        == "secao_sobre_acesso.md"
    )
    assert (tmp_path / "secao_sobre_acesso.md").exists()


def test_croqui_model_carrega_e_extrai_curadoria_betas_omitindo_entradas_vazias(tmp_path):
    """
    Valida que CroquiModel carrega curadoria_betas.yaml (e migra eventual curadoria_betas.md legado)
    para a memória via ONEOF_CONTEUDO, persiste apenas escaladas com itens de curadoria não vazios
    em YAML puro (curadoria_betas.yaml) e remove o arquivo quando esvaziado.
    """
    from aresta_api.proto.generated import beta_pb2, croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import Croqui

    db_path = tmp_path / "database"
    db_path.mkdir()

    # Simula arquivo legado curadoria_betas.md que deve ser removido na migração para .yaml
    arquivo_legado_md = db_path / "curadoria_betas.md"
    arquivo_legado_md.write_text("---\nescaladas: []\n---\n", encoding="utf-8")

    croqui = Croqui(id="br_mg_teste", nome="Croqui Betas")
    croqui.curadoria_betas.Extensions[
        croqui_pb2.ArquivoCuradoriaBetas.ext_metadados_arquivo
    ].caminho_original = "curadoria_betas.md"
    esc_com_itens = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_com_itens1")
    cand = esc_com_itens.betas_nao_scorados.add()
    cand.midia.url = "https://blog.exemplo.com/via-1"
    cand.midia.titulo = "Post sobre a Via 1"
    cand.midia.fonte = beta_pb2.FonteMidia.BLOG
    cand.snippets.append("A Via 1 é um clássico do setor.")

    # Escalada sem nenhum item em nenhuma das 3 listas deve ser omitida no salvamento
    croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_vazia_0000")

    model = CroquiModel(croqui)
    cache_md: dict = {}
    dados = model.extrair_arquivos_e_serializar(db_path, cache_md_out=cache_md)

    assert dados["curadoria_betas"]["caminho"] == "curadoria_betas.yaml"
    arquivo_curadoria = db_path / "curadoria_betas.yaml"
    assert arquivo_curadoria.exists()
    assert not arquivo_legado_md.exists()
    texto_curadoria = arquivo_curadoria.read_text(encoding="utf-8")
    assert texto_curadoria.startswith("# SPDX-License-Identifier: ODbL-1.0\n")
    assert not texto_curadoria.startswith("---")
    assert "curadoria_betas.yaml" in cache_md

    # Recarrega em uma nova instância de Croqui a partir do caminho
    croqui_recarregado = Croqui(id="br_mg_teste", nome="Croqui Betas")
    croqui_recarregado.curadoria_betas.caminho = "curadoria_betas.yaml"
    model_recarregado = CroquiModel(croqui_recarregado)
    model_recarregado.carregar_arquivos_externos(db_path)

    assert croqui_recarregado.curadoria_betas.WhichOneof("arquivo") == "conteudo"
    assert len(croqui_recarregado.curadoria_betas.conteudo.escaladas) == 1
    esc_lida = croqui_recarregado.curadoria_betas.conteudo.escaladas[0]
    assert esc_lida.escalada_uid == "esc_com_itens1"
    assert len(esc_lida.betas_nao_scorados) == 1
    assert esc_lida.betas_nao_scorados[0].midia.fonte == beta_pb2.FonteMidia.BLOG

    # Se esvaziarmos todos os itens de curadoria, o arquivo deve ser removido e omitido do croqui.yaml
    del croqui_recarregado.curadoria_betas.conteudo.escaladas[:]
    dados_apos_limpeza = model_recarregado.extrair_arquivos_e_serializar(db_path)
    assert "curadoria_betas" not in dados_apos_limpeza
    assert not arquivo_curadoria.exists()


def test_croqui_model_carrega_e_extrai_malha_estrada_yaml(tmp_path):
    """
    Valida que CroquiModel extrai croqui.malha_estrada.conteudo para malha_estrada.yaml separado,
    mantém apenas caminho: malha_estrada.yaml no croqui.yaml, hidrata de volta em carregar_arquivos_externos
    e remove o arquivo quando os nós são esvaziados.
    """
    from aresta_api.proto.generated.croqui_pb2 import Croqui

    db_path = tmp_path / "database_malha"
    db_path.mkdir()

    croqui = Croqui(id="br_mg_lapinha", nome="Gruta da Lapinha")
    croqui.malha_estrada.conteudo.latitude_referencia_e7 = -195622616
    croqui.malha_estrada.conteudo.longitude_referencia_e7 = -439595684
    no = croqui.malha_estrada.conteudo.nos.add()
    no.no_osm_id = 123456789
    no.latitude_e7 = -195600000
    no.longitude_e7 = -439580000
    no.distancia_metros = 450
    no.na_borda = False

    model = CroquiModel(croqui)
    cache_md: dict = {}
    dados = model.extrair_arquivos_e_serializar(db_path, cache_md_out=cache_md)

    assert dados["malha_estrada"] == {"caminho": "malha_estrada.yaml"}
    arquivo_malha = db_path / "malha_estrada.yaml"
    assert arquivo_malha.exists()
    texto_malha = arquivo_malha.read_text(encoding="utf-8")
    assert texto_malha.startswith("# SPDX-License-Identifier: ODbL-1.0\n")
    assert "malha_estrada.yaml" in cache_md

    # Recarrega em uma nova instância de Croqui a partir do caminho
    croqui_recarregado = Croqui(id="br_mg_lapinha", nome="Gruta da Lapinha")
    croqui_recarregado.malha_estrada.caminho = "malha_estrada.yaml"
    model_recarregado = CroquiModel(croqui_recarregado)
    model_recarregado.carregar_arquivos_externos(db_path)

    assert croqui_recarregado.malha_estrada.WhichOneof("arquivo") == "conteudo"
    assert croqui_recarregado.malha_estrada.conteudo.latitude_referencia_e7 == -195622616
    assert len(croqui_recarregado.malha_estrada.conteudo.nos) == 1
    assert croqui_recarregado.malha_estrada.conteudo.nos[0].no_osm_id == 123456789
    assert croqui_recarregado.malha_estrada.conteudo.nos[0].distancia_metros == 450

    # Esvaziando os nós, o arquivo deve ser removido e omitido do croqui.yaml
    del croqui_recarregado.malha_estrada.conteudo.nos[:]
    dados_limpo = model_recarregado.extrair_arquivos_e_serializar(db_path)
    assert "malha_estrada" not in dados_limpo
    assert not arquivo_malha.exists()


def test_croqui_model_carrega_frontmatter_com_tres_hifens_embutidos_em_strings_yaml(tmp_path):
    """
    Garante que carregar_arquivos_externos não corta o frontmatter YAML na metade quando
    algum campo textual contém '---' (ex: 'Trecho A --- Trecho B'), preservando todas as escaladas.
    """
    from aresta_api.proto.generated.croqui_pb2 import Croqui

    db_path = tmp_path / "database_frontmatter_hifens"
    db_path.mkdir()

    conteudo_setor = (
        "---\r\n"
        'nome: "Setor --- Com Três Hífens"\r\n'
        "escaladas:\r\n"
        "  - via_esportiva:\r\n"
        '      nome: "Via --- Crucial"\r\n'
        "---\r\n"
        "Descrição em markdown --- com travessão triplo."
    )
    (db_path / "setor_hifens.md").write_bytes(conteudo_setor.encode("utf-8"))

    conteudo_acesso = (
        '---\r\nnota: "Metadado --- interno"\r\n---\r\nTrilha principal --- seguir placas.'
    )
    (db_path / "acesso_hifens.md").write_bytes(conteudo_acesso.encode("utf-8"))

    croqui = Croqui(id="br_mg_hifens", nome="Croqui Hífens")
    pagina = croqui.paginas.explorar.subpaginas.add(titulo="Acesso")
    pagina.conteudo.caminho = "acesso_hifens.md"
    sg = croqui.setores_ou_grupos.add()
    sg.setor.caminho = "setor_hifens.md"

    model = CroquiModel(croqui)
    model.carregar_arquivos_externos(db_path)

    setor = croqui.setores_ou_grupos[0].setor.conteudo
    assert setor.nome == "Setor --- Com Três Hífens"
    assert len(setor.escaladas) == 1
    assert setor.escaladas[0].via_esportiva.nome == "Via --- Crucial"
    assert setor.descricao == "Descrição em markdown --- com travessão triplo."
    assert (
        croqui.paginas.explorar.subpaginas[0].conteudo.conteudo
        == "Trilha principal --- seguir placas."
    )


def test_croqui_model_reconstroi_indice_uids_apenas_para_colecoes_indexadas(qapp):
    """
    Mutação repeated em coleções sem UIDs indexados (ex: curadoria_betas) não deve reconstruir
    IndiceUidsModel nem emitir indice_alterado; mutações em escaladas devem atualizar o índice.
    """
    from aresta_api.proto.generated import beta_pb2

    croqui = Croqui(uid="croqui_idx_seletivo")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_idx_sel"
    esc = setor.escaladas.add(uid="esc_idx_sel_1")
    esc.via_esportiva.nome = "Via 1"
    cur = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_idx_sel_1")

    model = CroquiModel(croqui)
    emissoes_indice: list[bool] = []
    model.indice_uids.indice_alterado.connect(lambda: emissoes_indice.append(True))

    cand1 = beta_pb2.CandidatoMidiaBeta()
    cand1.midia.url = "https://youtube.com/watch?v=abc"
    cand2 = beta_pb2.CandidatoMidiaBeta()
    cand2.midia.url = "https://youtube.com/watch?v=def"

    model._adicionar_repeated(cur, "betas_nao_scorados", 0, cand1)
    model._adicionar_repeated(cur, "betas_nao_scorados", 1, cand2)
    model._mover_repeated(cur, "betas_nao_scorados", 0, 1)
    cand_alt = beta_pb2.CandidatoMidiaBeta()
    cand_alt.midia.url = "https://youtube.com/watch?v=xyz"
    model._alterar_repeated_item(cur, "betas_nao_scorados", 0, cand_alt)
    model._remover_repeated(cur, "betas_nao_scorados", 0)
    assert len(emissoes_indice) == 0

    nova_esc = setor.escaladas.add(uid="esc_idx_sel_2")
    nova_esc.via_esportiva.nome = "Via 2"
    setor.escaladas.pop()
    model._adicionar_repeated(setor, "escaladas", 1, nova_esc)
    assert len(emissoes_indice) == 1
    assert model.indice_uids.existe("esc_idx_sel_2") is True


def test_croqui_model_hidrata_salva_e_compila_mapa_navegacao_e_base_vetorial(
    qapp, tmp_path
) -> None:
    """
    Valida o ciclo completo ONEOF_CONTEUDO recursivo para Croqui.mapa_navegacao:
    1. Extrai mapa_navegacao.yaml e base_navegacao.yaml em LF com SPDX ODbL-1.0 sem mutar a RAM.
    2. Hidrata recursivamente de volta ambos os arquivos ao recarregar.
    3. Compila inline em compilado.binarypb via compilar_croqui.
    4. Remove arquivos obsoletos quando mapa_navegacao ou base_vetorial ficam vazios.
    """
    from aresta_api.proto.generated import croqui_pb2
    from editor.core.serializacao_util import carregar_yaml, serializar_yaml
    from scripts.preparar_submissao_lib import compilar_croqui

    db_dir = tmp_path / "br_mg_nav_teste"
    db_dir.mkdir()

    croqui = Croqui(id="br_mg_nav_teste", uid="CroquiNav00001", nome="Pedra Grande")
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.uid = "SetorNav000001"
    sg.setor.conteudo.nome = "Setor Totem"

    nav = croqui.mapa_navegacao.conteudo
    est = nav.estacionamentos.add(
        nome="Estacionamento Principal",
        tipo_veiculo=croqui_pb2.TipoAcessoVeiculo.PASSEIO,
    )
    est.localizacao.latitude = -200680000
    est.localizacao.longitude = -443160000

    trecho = nav.trechos.add(
        nome="Trilha Tronco",
        modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_FACIL,
    )
    trecho.pontos.add(latitude=-200680000, longitude=-443160000)
    trecho.pontos.add(latitude=-200650000, longitude=-443150000)

    dest = nav.destinos.add(alvo_uid="SetorNav000001")
    dest.localizacao.latitude = -200650000
    dest.localizacao.longitude = -443150000

    base = nav.base_vetorial.conteudo
    base.versao = 1
    base.envelope.min_latitude_e7 = -200800000
    base.envelope.min_longitude_e7 = -443300000
    base.envelope.max_latitude_e7 = -200500000
    base.envelope.max_longitude_e7 = -443000000
    base.curvas_nivel.add(
        cota_metros=1200,
        mestra=True,
        lat_inicial_e7=-200660000,
        lon_inicial_e7=-443155000,
        deltas_lat_lon_e7=[100, 120, 80, 90],
    )

    model = CroquiModel(croqui)
    cache_md: dict[str, tuple[dict[str, object] | None, str]] = {}
    dados_croqui = model.extrair_arquivos_e_serializar(db_dir, cache_md_out=cache_md)
    (db_dir / "croqui.yaml").write_text(
        serializar_yaml(dados_croqui, incluir_cabecalho_spdx=True), encoding="utf-8"
    )

    # 1. Em memória (RAM), o modelo original permanece hidratado intacto
    ro = model.obter_croqui_readonly()
    assert ro.mapa_navegacao.WhichOneof("arquivo") == "conteudo"
    assert ro.mapa_navegacao.conteudo.base_vetorial.WhichOneof("arquivo") == "conteudo"

    # 2. No disco, croqui.yaml aponta para mapa_navegacao.yaml e este para base_navegacao.yaml
    assert dados_croqui["mapa_navegacao"] == {"caminho": "mapa_navegacao.yaml"}
    arq_mapa_nav = db_dir / "mapa_navegacao.yaml"
    arq_base_nav = db_dir / "base_navegacao.yaml"
    assert arq_mapa_nav.is_file()
    assert arq_base_nav.is_file()
    assert "mapa_navegacao.yaml" in cache_md
    assert "base_navegacao.yaml" in cache_md

    raw_mapa_bytes = arq_mapa_nav.read_bytes()
    raw_base_bytes = arq_base_nav.read_bytes()
    assert b"\r\n" not in raw_mapa_bytes
    assert b"\r\n" not in raw_base_bytes
    assert b"SPDX-License-Identifier: ODbL-1.0" in raw_mapa_bytes
    assert b"SPDX-License-Identifier: ODbL-1.0" in raw_base_bytes

    dict_mapa = carregar_yaml(arq_mapa_nav.read_text(encoding="utf-8"))
    assert dict_mapa["base_vetorial"] == {"caminho": "base_navegacao.yaml"}

    # 3. Hidratação recursiva ao reabrir do disco
    from google.protobuf import json_format

    croqui_reaberto = Croqui()
    json_format.ParseDict(
        carregar_yaml((db_dir / "croqui.yaml").read_text(encoding="utf-8")),
        croqui_reaberto,
        ignore_unknown_fields=True,
    )
    model_reaberto = CroquiModel(croqui_reaberto)
    model_reaberto.carregar_arquivos_externos(db_dir)

    ro_reab = model_reaberto.obter_croqui_readonly()
    nav_reab = ro_reab.mapa_navegacao.conteudo
    assert len(nav_reab.estacionamentos) == 1
    assert len(nav_reab.trechos) == 1
    assert len(nav_reab.destinos) == 1
    assert len(nav_reab.base_vetorial.conteudo.curvas_nivel) == 1
    assert nav_reab.base_vetorial.conteudo.curvas_nivel[0].cota_metros == 1200

    # 4. Compilação inline para compilado.binarypb
    out_dir = tmp_path / "generated" / "br_mg_nav_teste"
    compilar_croqui(
        db_dir,
        out_dir / "compilado.yaml",
        out_dir / "compilado.binarypb",
    )
    compilado_pb = Croqui()
    compilado_pb.ParseFromString((out_dir / "compilado.binarypb").read_bytes())
    nav_pb = compilado_pb.mapa_navegacao.conteudo
    assert len(nav_pb.trechos) == 1
    assert nav_pb.destinos[0].alvo_uid == "SetorNav000001"
    assert len(nav_pb.base_vetorial.conteudo.curvas_nivel) == 1

    # 5. Limpeza automática quando esvaziado
    del croqui_reaberto.mapa_navegacao.conteudo.base_vetorial.conteudo.curvas_nivel[:]
    croqui_reaberto.mapa_navegacao.conteudo.base_vetorial.conteudo.ClearField("envelope")
    del croqui_reaberto.mapa_navegacao.conteudo.estacionamentos[:]
    del croqui_reaberto.mapa_navegacao.conteudo.trechos[:]
    del croqui_reaberto.mapa_navegacao.conteudo.destinos[:]
    dados_vazio = model_reaberto.extrair_arquivos_e_serializar(db_dir)
    assert "mapa_navegacao" not in dados_vazio
    assert not arq_mapa_nav.exists()
    assert not arq_base_nav.exists()


def test_tombstones_imagem_ocultam_disco_removem_no_salvamento_e_restauram_ao_definir(
    tmp_path,
):
    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir()
    arq_antigo = pasta_img / "antiga.webp"
    arq_antigo.write_bytes(b"bytes_antigos_disco")
    arq_fora = tmp_path / "croqui.yaml"
    arq_fora.write_text("nome: Seguro\n", encoding="utf-8")

    model = CroquiModel(Croqui(nome="Teste Tombstone"))
    model.definir_caminho_db(tmp_path)

    alteracoes: list[str] = []
    salvos: list[bool] = []
    model.imagem_alterada.connect(alteracoes.append)
    model.croqui_salvo.connect(lambda: salvos.append(True))

    # 1. Remover imagem do disco cria tombstone e oculta imediatamente de obter_bytes_imagem
    model.remover_imagem_memoria("imagens/antiga.webp")
    assert model.obter_bytes_imagem("imagens/antiga.webp") is None
    assert "imagens/antiga.webp" in model.obter_imagens_removidas()
    assert alteracoes == ["imagens/antiga.webp"]

    # 2. Definir novamente limpa tombstone e restaura bytes
    model.definir_imagem_memoria("imagens/antiga.webp", b"bytes_restaurados")
    assert "imagens/antiga.webp" not in model.obter_imagens_removidas()
    assert model.obter_bytes_imagem("imagens/antiga.webp") == b"bytes_restaurados"

    # 3. Remover novamente e tentar traversal (deve ser bloqueado no salvamento)
    model.remover_imagem_memoria("imagens/antiga.webp")
    model.remover_imagem_memoria("imagens/../croqui.yaml")
    model.definir_imagem_memoria("imagens/nova.webp", b"bytes_nova")

    model.extrair_arquivos_e_serializar(tmp_path)
    assert not arq_antigo.exists()
    assert arq_fora.exists()
    assert (pasta_img / "nova.webp").read_bytes() == b"bytes_nova"
    assert model.obter_imagens_removidas() == set()
    assert "imagens/nova.webp" not in model.obter_imagens_em_memoria()

    # 4. Sinal croqui_salvo
    model.notificar_croqui_salvo()
    assert salvos == [True]


def test_buffer_traducoes_em_memoria_persiste_e_remove_i18n_apenas_ao_serializar(
    qapp, tmp_path
) -> None:
    """
    Dado um CroquiModel com traduções alteradas no buffer em memória,
    então `i18n/<locale>.yaml` só é escrito ou removido em `extrair_arquivos_e_serializar(persistir_no_disco=True)`,
    preservando descarte limpo e emitindo `traducoes_alteradas`.
    """
    _ = qapp
    from editor.core.traducoes_croqui import (
        EntradaTraducao,
        SidecarTraducao,
        calcular_hash_origem,
        carregar_sidecar_traducao,
    )

    uid_c = "CrqTradBuf0001"
    croqui = Croqui(
        uid=uid_c, id="br_mg_trad", nome="Serra Trad", idioma_original="pt", resumo="Olá"
    )
    model = CroquiModel(croqui)
    assert model.obter_caminho_db_atual() is None
    model.definir_caminho_db(tmp_path)
    assert model.obter_caminho_db_atual() == tmp_path

    sinais: list[str] = []
    model.traducoes_alteradas.connect(sinais.append)

    h = calcular_hash_origem("Olá")
    model.definir_entrada_traducao_memoria(
        "en", uid_c, "resumo", EntradaTraducao(texto="Hello", hash_origem=h, origem="humano")
    )
    assert sinais == ["en"]
    # Antes de salvar/extrair, nenhum arquivo existe no disco (garante Discard limpo)
    assert not (tmp_path / "i18n").exists()

    # Com persistir_no_disco=False (UI thread): ZERO I/O de i18n/ no disco; devolve snapshot em traducoes_out
    traducoes_out: dict[str, object] = {}
    model.extrair_arquivos_e_serializar(
        tmp_path,
        persistir_no_disco=False,
        traducoes_out=traducoes_out,
    )
    assert not (tmp_path / "i18n").exists()
    salvos_v1 = traducoes_out["salvar"]
    assert isinstance(salvos_v1, dict) and "en" in salvos_v1
    assert salvos_v1["en"].entidades[uid_c]["resumo"].texto == "Hello"
    assert traducoes_out["remover"] == set()

    # Edição concorrente antes da confirmação do worker mantém o idioma sujo
    model.definir_entrada_traducao_memoria(
        "en", uid_c, "resumo", EntradaTraducao(texto="Hello v2", hash_origem=h, origem="humano")
    )
    model.confirmar_traducoes_persistidas(salvos=salvos_v1, removidos=set())
    traducoes_out2: dict[str, object] = {}
    model.extrair_arquivos_e_serializar(
        tmp_path,
        persistir_no_disco=False,
        traducoes_out=traducoes_out2,
    )
    salvos_v2 = traducoes_out2["salvar"]
    assert isinstance(salvos_v2, dict) and "en" in salvos_v2
    assert salvos_v2["en"].entidades[uid_c]["resumo"].texto == "Hello v2"

    # Confirmar com a instância atual limpa o dirty flag
    model.confirmar_traducoes_persistidas(salvos=salvos_v2, removidos=set())
    traducoes_out3: dict[str, object] = {}
    model.extrair_arquivos_e_serializar(
        tmp_path,
        persistir_no_disco=False,
        traducoes_out=traducoes_out3,
    )
    assert traducoes_out3["salvar"] == {}
    assert traducoes_out3["remover"] == set()

    # Com persistir_no_disco=True: grava diretamente no disco
    model.definir_entrada_traducao_memoria(
        "en", uid_c, "resumo", EntradaTraducao(texto="Hello", hash_origem=h, origem="humano")
    )
    model.extrair_arquivos_e_serializar(tmp_path, persistir_no_disco=True)
    arq_en = tmp_path / "i18n" / "en.yaml"
    assert arq_en.is_file()
    assert "# SPDX-License-Identifier: ODbL-1.0" in arq_en.read_text(encoding="utf-8")
    carregado = carregar_sidecar_traducao(arq_en, idioma_original="pt")
    assert carregado.entidades[uid_c]["resumo"].texto == "Hello"

    # Novo model carrega sidecars de disco via carregar_arquivos_externos
    model2 = CroquiModel(
        Croqui(uid=uid_c, id="br_mg_trad", nome="Serra Trad", idioma_original="pt")
    )
    model2.carregar_arquivos_externos(tmp_path)
    assert model2.obter_entrada_traducao_memoria("en", uid_c, "resumo") is not None
    assert "en" in model2.obter_traducoes_em_memoria()

    # Remover última entrada em modo RAM coleta tombstone em traducoes_out sem tocar no disco
    model2.definir_entrada_traducao_memoria("en", uid_c, "resumo", None)
    assert model2.obter_sidecar_traducao("en") is None
    assert arq_en.is_file()  # disco intocado antes de salvar
    trad_rem_out: dict[str, object] = {}
    model2.extrair_arquivos_e_serializar(
        tmp_path,
        persistir_no_disco=False,
        traducoes_out=trad_rem_out,
    )
    assert arq_en.is_file()  # ainda intocado no modo persistir_no_disco=False
    assert trad_rem_out["remover"] == {"en"}
    model2.confirmar_traducoes_persistidas(salvos={}, removidos={"en"})
    trad_rem_out2: dict[str, object] = {}
    model2.extrair_arquivos_e_serializar(
        tmp_path,
        persistir_no_disco=False,
        traducoes_out=trad_rem_out2,
    )
    assert trad_rem_out2["remover"] == set()

    # Re-marcar tombstone e persistir direto no disco remove arquivo e pasta i18n/ vazia
    model2.definir_sidecar_traducao_memoria("en", None)
    model2.extrair_arquivos_e_serializar(tmp_path, persistir_no_disco=True)
    assert not arq_en.exists()
    assert not (tmp_path / "i18n").exists()

    # Definir sidecar completo, remover via None e limpar buffer
    sidecar_es = SidecarTraducao(
        idioma="es",
        entidades={uid_c: {"resumo": EntradaTraducao(texto="Hola", hash_origem=h, origem="ia")}},
    )
    model2.definir_sidecar_traducao_memoria("es", sidecar_es)
    assert model2.obter_sidecar_traducao("es") is not None
    model2.definir_sidecar_traducao_memoria("es", None)
    assert model2.obter_sidecar_traducao("es") is None
    model2.limpar_traducoes_em_memoria()
    assert model2.obter_traducoes_em_memoria() == {}

    # Carregar sidecar corrompido via carregar_arquivos_externos reporta erro sem travar
    (tmp_path / "i18n").mkdir(exist_ok=True)
    (tmp_path / "i18n" / "en.yaml").write_text(
        "idioma: xx_invalido\nentidades: {}\n", encoding="utf-8"
    )
    model_err = CroquiModel(
        Croqui(uid=uid_c, id="br_mg_trad", nome="Serra Trad", idioma_original="pt")
    )
    model_err.carregar_arquivos_externos(tmp_path)
    assert model_err.obter_traducoes_em_memoria() == {}

    # Patrocinador sem UID gera UID válido e o coloca como 1ª chave ao serializar
    croqui_pat = Croqui(uid=uid_c, id="br_mg_pat", nome="Serra Pat", idioma_original="pt")
    croqui_pat.patrocinadores.add(nome="Loja Local", mensagem="Apoio")
    model_pat = CroquiModel(croqui_pat)
    dados_pat = model_pat.extrair_arquivos_e_serializar(tmp_path, persistir_no_disco=False)
    assert list(dados_pat["patrocinadores"][0].keys())[0] == "uid"
    assert len(dados_pat["patrocinadores"][0]["uid"]) == 14


def test_alterar_metadados_caminho_novo_limpa_extensao_vazia_quando_valor_vazio_ou_nulo() -> None:
    """Limpar caminho_novo quando é o único campo da extensão deve remover a extensão via ClearExtension."""
    from aresta_api.proto.generated.croqui_pb2 import ArquivoMarkdown

    croqui = Croqui(id="br_mg_ext_limpa", uid="UidExtLimpa001", nome="Croqui Extensão")
    croqui.paginas.regras.conteudo.conteudo = "# Regras"
    model = CroquiModel(croqui)
    ext_desc = ArquivoMarkdown.ext_metadados_arquivo

    sinais: list[str] = []
    model.dado_alterado.connect(lambda _m, campo: sinais.append(campo))

    # Limpar antes de existir não deve ativar a extensão
    model._alterar_metadados_caminho_novo(croqui.paginas.regras.conteudo, ext_desc, "")
    assert not croqui.paginas.regras.conteudo.HasExtension(ext_desc)

    # Definir e depois limpar com "" remove a extensão vazia
    model._alterar_metadados_caminho_novo(croqui.paginas.regras.conteudo, ext_desc, "regras.md")
    assert croqui.paginas.regras.conteudo.HasExtension(ext_desc)
    assert croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_novo == "regras.md"

    model._alterar_metadados_caminho_novo(croqui.paginas.regras.conteudo, ext_desc, "")
    assert not croqui.paginas.regras.conteudo.HasExtension(ext_desc)

    # Definir e depois limpar com None também remove a extensão vazia
    model._alterar_metadados_caminho_novo(croqui.paginas.regras.conteudo, ext_desc, "regras2.md")
    assert croqui.paginas.regras.conteudo.HasExtension(ext_desc)
    model._alterar_metadados_caminho_novo(croqui.paginas.regras.conteudo, ext_desc, None)
    assert not croqui.paginas.regras.conteudo.HasExtension(ext_desc)
    assert sinais.count("ext_metadados_arquivo") == 5


def test_alterar_metadados_caminho_novo_preserva_extensao_quando_caminho_original_presente() -> (
    None
):
    """Limpar caminho_novo deve preservar a extensão e demais campos irmãos (ex.: caminho_original)."""
    from aresta_api.proto.generated.croqui_pb2 import ArquivoMarkdown

    croqui = Croqui(id="br_mg_ext_preserva", uid="UidExtPres0001", nome="Croqui Extensão Irmã")
    croqui.paginas.regras.conteudo.conteudo = "# Regras"
    ext_desc = ArquivoMarkdown.ext_metadados_arquivo
    croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_original = "regras_antigas.md"

    model = CroquiModel(croqui)
    model._alterar_metadados_caminho_novo(
        croqui.paginas.regras.conteudo, ext_desc, "regras_novas.md"
    )
    assert croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_novo == "regras_novas.md"

    model._alterar_metadados_caminho_novo(croqui.paginas.regras.conteudo, ext_desc, "")
    assert croqui.paginas.regras.conteudo.HasExtension(ext_desc)
    ext = croqui.paginas.regras.conteudo.Extensions[ext_desc]
    assert not ext.HasField("caminho_novo")
    assert ext.caminho_original == "regras_antigas.md"

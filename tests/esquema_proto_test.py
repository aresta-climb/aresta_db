# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes unitários do esquema Protobuf para identificadores estáveis e UIDs universais."""

from google.protobuf import descriptor

from aresta_api.proto.generated import croqui_experimental_pb2, croqui_pb2, indice_pb2


def test_resumo_croqui_croqui_uid() -> None:
    """Valida o campo croqui_uid na mensagem ResumoCroqui do índice."""
    campo = indice_pb2.ResumoCroqui.DESCRIPTOR.fields_by_name.get("croqui_uid")
    assert campo is not None, "Campo 'croqui_uid' deve existir em ResumoCroqui"
    assert campo.number == 12, "Tag do campo 'croqui_uid' deve ser 12"
    assert campo.type == descriptor.FieldDescriptor.TYPE_STRING, (
        "Tipo de 'croqui_uid' deve ser string"
    )


def test_croqui_uid() -> None:
    """Valida o campo uid e suas anotações na mensagem Croqui."""
    campo = croqui_pb2.Croqui.DESCRIPTOR.fields_by_name.get("uid")
    assert campo is not None, "Campo 'uid' deve existir em Croqui"
    assert campo.number == 17, "Tag do campo 'uid' deve ser 17"
    assert campo.type == descriptor.FieldDescriptor.TYPE_STRING, "Tipo de 'uid' deve ser string"

    opcoes = campo.GetOptions()
    formato = opcoes.Extensions[croqui_pb2.formato_na_ui]
    assert formato == croqui_pb2.CampoFormatoUi.INVISIVEL, (
        "Campo 'uid' deve ter formato_na_ui = INVISIVEL"
    )


def test_grupo_uid() -> None:
    """Valida o campo uid e suas anotações na mensagem Grupo."""
    campo = croqui_pb2.Grupo.DESCRIPTOR.fields_by_name.get("uid")
    assert campo is not None, "Campo 'uid' deve existir em Grupo"
    assert campo.number == 10, "Tag do campo 'uid' deve ser 10"
    assert campo.type == descriptor.FieldDescriptor.TYPE_STRING, "Tipo de 'uid' deve ser string"

    opcoes = campo.GetOptions()
    formato = opcoes.Extensions[croqui_pb2.formato_na_ui]
    assert formato == croqui_pb2.CampoFormatoUi.INVISIVEL, (
        "Campo 'uid' deve ter formato_na_ui = INVISIVEL"
    )


def test_setor_uid() -> None:
    """Valida o campo uid e suas anotações na mensagem Setor."""
    campo = croqui_pb2.Setor.DESCRIPTOR.fields_by_name.get("uid")
    assert campo is not None, "Campo 'uid' deve existir em Setor"
    assert campo.number == 16, "Tag do campo 'uid' deve ser 16"
    assert campo.type == descriptor.FieldDescriptor.TYPE_STRING, "Tipo de 'uid' deve ser string"

    opcoes = campo.GetOptions()
    formato = opcoes.Extensions[croqui_pb2.formato_na_ui]
    assert formato == croqui_pb2.CampoFormatoUi.INVISIVEL, (
        "Campo 'uid' deve ter formato_na_ui = INVISIVEL"
    )


def test_escalada_uid() -> None:
    """Valida o campo uid e suas anotações na mensagem Escalada."""
    campo = croqui_pb2.Escalada.DESCRIPTOR.fields_by_name.get("uid")
    assert campo is not None, "Campo 'uid' deve existir em Escalada"
    assert campo.number == 8, "Tag do campo 'uid' deve ser 8"
    assert campo.type == descriptor.FieldDescriptor.TYPE_STRING, "Tipo de 'uid' deve ser string"

    opcoes = campo.GetOptions()
    formato = opcoes.Extensions[croqui_pb2.formato_na_ui]
    assert formato == croqui_pb2.CampoFormatoUi.INVISIVEL, (
        "Campo 'uid' deve ter formato_na_ui = INVISIVEL"
    )


def test_pagina_texto_e_paginas_croqui_schema() -> None:
    """Valida as mensagens PaginaTexto, PaginasCroqui e a deprecação/invisibilidade de Botao/DestinoBotao."""
    desc_pagina = croqui_pb2.PaginaTexto.DESCRIPTOR
    assert (
        desc_pagina.GetOptions().Extensions[croqui_pb2.mensagem_formato_na_ui]
        == croqui_pb2.MensagemFormatoUi.SEPARADO
    )
    assert desc_pagina.GetOptions().Extensions[croqui_pb2.mensagem_texto_na_ui] == "Página"

    campo_uid = desc_pagina.fields_by_name.get("uid")
    assert campo_uid is not None
    assert campo_uid.number == 1
    assert campo_uid.type == descriptor.FieldDescriptor.TYPE_STRING
    assert (
        campo_uid.GetOptions().Extensions[croqui_pb2.formato_na_ui]
        == croqui_pb2.CampoFormatoUi.INVISIVEL
    )

    campo_titulo = desc_pagina.fields_by_name.get("titulo")
    assert campo_titulo is not None
    assert campo_titulo.number == 2
    assert campo_titulo.GetOptions().Extensions[croqui_pb2.titulo_na_ui] is True

    campo_subtitulo = desc_pagina.fields_by_name.get("subtitulo")
    assert campo_subtitulo is not None
    assert campo_subtitulo.number == 3

    campo_conteudo = desc_pagina.fields_by_name.get("conteudo")
    assert campo_conteudo is not None
    assert campo_conteudo.number == 4
    assert campo_conteudo.message_type.name == "ArquivoMarkdown"

    desc_paginas = croqui_pb2.PaginasCroqui.DESCRIPTOR
    assert (
        desc_paginas.GetOptions().Extensions[croqui_pb2.mensagem_formato_na_ui]
        == croqui_pb2.MensagemFormatoUi.TRANSPARENTE
    )
    assert "capa" not in desc_paginas.fields_by_name
    assert desc_paginas.fields_by_name["regras"].number == 5
    assert desc_paginas.fields_by_name["explorar"].number == 6
    assert desc_paginas.fields_by_name["comunidade"].number == 7
    for nome_secao in ("regras", "explorar", "comunidade"):
        assert desc_paginas.fields_by_name[nome_secao].message_type.name == "SecaoPaginas"

    desc_secao = croqui_pb2.SecaoPaginas.DESCRIPTOR
    assert (
        desc_secao.GetOptions().Extensions[croqui_pb2.mensagem_formato_na_ui]
        == croqui_pb2.MensagemFormatoUi.SEPARADO
    )
    assert desc_secao.fields_by_name["conteudo"].number == 1
    assert desc_secao.fields_by_name["subpaginas"].number == 2

    # Mensagens legadas deprecadas e invisíveis
    for nome_leg in ("Botao", "DestinoBotao"):
        opts_leg = croqui_pb2.DESCRIPTOR.message_types_by_name[nome_leg].GetOptions()
        assert opts_leg.deprecated is True
        assert (
            opts_leg.Extensions[croqui_pb2.mensagem_formato_na_ui]
            == croqui_pb2.MensagemFormatoUi.INVISIVEL
        )


def test_ponto_de_interesse_rotulo_e_uid() -> None:
    """Valida os campos rotulo, uid e a deprecação de label em Mapa.PontoDeInteresse."""
    desc = croqui_pb2.Mapa.PontoDeInteresse.DESCRIPTOR

    # Campo rotulo
    campo_rotulo = desc.fields_by_name.get("rotulo")
    assert campo_rotulo is not None, "Campo 'rotulo' deve existir em PontoDeInteresse"
    assert campo_rotulo.number == 12, "Tag de 'rotulo' deve ser 12"
    assert campo_rotulo.type == descriptor.FieldDescriptor.TYPE_STRING
    assert campo_rotulo.GetOptions().Extensions[croqui_pb2.texto_na_ui] == "Rótulo na Imagem"

    # Campo uid
    campo_uid = desc.fields_by_name.get("uid")
    assert campo_uid is not None, "Campo 'uid' deve existir em PontoDeInteresse"
    assert campo_uid.number == 13, "Tag de 'uid' deve ser 13"
    assert campo_uid.type == descriptor.FieldDescriptor.TYPE_STRING
    assert (
        campo_uid.GetOptions().Extensions[croqui_pb2.formato_na_ui]
        == croqui_pb2.CampoFormatoUi.INVISIVEL
    )

    # Campo label depreciado
    campo_label = desc.fields_by_name.get("label")
    assert campo_label is not None
    assert campo_label.GetOptions().deprecated is True, (
        "Campo 'label' deve ser marcado como deprecated"
    )

    # Campo id depreciado
    campo_id = desc.fields_by_name.get("id")
    assert campo_id is not None
    assert campo_id.GetOptions().deprecated is True, (
        "Campo 'id' deve ser marcado como deprecated em favor de uid"
    )


def test_referencia_alvo_uid_e_pontos_uids() -> None:
    """Valida alvo_uid, pontos_uids e a deprecação de strings textuais em Mapa.Referencia."""
    desc = croqui_pb2.Mapa.Referencia.DESCRIPTOR

    # Campo alvo_uid
    campo_alvo = desc.fields_by_name.get("alvo_uid")
    assert campo_alvo is not None, "Campo 'alvo_uid' deve existir em Referencia"
    assert campo_alvo.number == 7, "Tag de 'alvo_uid' deve ser 7"
    assert campo_alvo.type == descriptor.FieldDescriptor.TYPE_STRING
    assert (
        campo_alvo.GetOptions().Extensions[croqui_pb2.formato_na_ui]
        == croqui_pb2.CampoFormatoUi.INVISIVEL
    )

    # Campo pontos_uids
    campo_pontos = desc.fields_by_name.get("pontos_uids")
    assert campo_pontos is not None, "Campo 'pontos_uids' deve existir em Referencia"
    assert campo_pontos.number == 8, "Tag de 'pontos_uids' deve ser 8"
    assert campo_pontos.is_repeated is True, "Campo 'pontos_uids' deve ser repeated"
    assert campo_pontos.type == descriptor.FieldDescriptor.TYPE_STRING
    assert (
        campo_pontos.GetOptions().Extensions[croqui_pb2.formato_na_ui]
        == croqui_pb2.CampoFormatoUi.INVISIVEL
    )

    # Campos legados depreciados
    for nome in ("escalada", "setor", "grupo", "ids"):
        campo_legado = desc.fields_by_name.get(nome)
        assert campo_legado is not None
        assert campo_legado.GetOptions().deprecated is True, (
            f"Campo '{nome}' deve ser marcado como deprecated"
        )

    # Campo indice_mapa_alvo foi completamente removido do esquema
    assert desc.fields_by_name.get("indice_mapa_alvo") is None, (
        "Campo 'indice_mapa_alvo' deve ser completamente removido"
    )


def test_croqui_experimental_croqui_uid() -> None:
    """Valida o campo croqui_uid e a remoção de resumo_edicao na mensagem CroquiExperimental."""
    desc = croqui_experimental_pb2.CroquiExperimental.DESCRIPTOR
    campo = desc.fields_by_name.get("croqui_uid")
    assert campo is not None, "Campo 'croqui_uid' deve existir em CroquiExperimental"
    assert campo.number == 10, "Tag de 'croqui_uid' deve ser 10"
    assert campo.type == descriptor.FieldDescriptor.TYPE_STRING

    assert desc.fields_by_name.get("resumo_edicao") is None, (
        "Campo 'resumo_edicao' deve ser completamente removido de CroquiExperimental"
    )
    assert desc.fields_by_number.get(4) is None, (
        "Tag 4 de 'resumo_edicao' deve estar reservada em CroquiExperimental"
    )


def test_serializacao_desserializacao_uids() -> None:
    """Valida a serialização e desserialização completa de objetos com UIDs e rotulos."""
    croqui = croqui_pb2.Croqui(
        id="br_mg_cipoboulder",
        nome="Serra do Cipó",
        uid="x8siJek3FiG3aB",
    )
    setor = croqui_pb2.Setor(
        nome="Setor Savassinha",
        uid="m7Kv9TwR48aB12",
    )
    escalada = croqui_pb2.Escalada(
        uid="p9Ab8CxY34cD56",
    )
    mapa = croqui_pb2.Mapa()
    poi = mapa.pontos_de_interesse.add(
        id="poi_1",
        label="11",
        rotulo="11",
        uid="k1A2b3C4d5E6f7",
    )
    ref = mapa.referencias.add(
        alvo_uid="p9Ab8CxY34cD56",
        pontos_uids=["k1A2b3C4d5E6f7"],
        escalada="Via Teste",  # legado
    )

    # Serializa e desserializa
    dados_croqui = croqui.SerializeToString()
    croqui_lido = croqui_pb2.Croqui()
    croqui_lido.ParseFromString(dados_croqui)
    assert croqui_lido.uid == "x8siJek3FiG3aB"

    dados_setor = setor.SerializeToString()
    setor_lido = croqui_pb2.Setor()
    setor_lido.ParseFromString(dados_setor)
    assert setor_lido.uid == "m7Kv9TwR48aB12"

    dados_escalada = escalada.SerializeToString()
    escalada_lida = croqui_pb2.Escalada()
    escalada_lida.ParseFromString(dados_escalada)
    assert escalada_lida.uid == "p9Ab8CxY34cD56"

    dados_mapa = mapa.SerializeToString()
    mapa_lido = croqui_pb2.Mapa()
    mapa_lido.ParseFromString(dados_mapa)
    assert mapa_lido.pontos_de_interesse[0].rotulo == "11"
    assert mapa_lido.pontos_de_interesse[0].label == "11"
    assert mapa_lido.pontos_de_interesse[0].uid == "k1A2b3C4d5E6f7"
    assert mapa_lido.referencias[0].alvo_uid == "p9Ab8CxY34cD56"
    assert list(mapa_lido.referencias[0].pontos_uids) == ["k1A2b3C4d5E6f7"]
    assert mapa_lido.referencias[0].escalada == "Via Teste"


def test_ponto_destino_escalada_alvo_uid_sem_uid_proprio() -> None:
    """Valida que PontoDestinoEscalada usa alvo_uid (INVISIVEL na UI) e não declara uid próprio."""
    desc = croqui_pb2.PontoDestinoEscalada.DESCRIPTOR
    assert desc.fields_by_name.get("uid") is None

    campo_alvo = desc.fields_by_name.get("alvo_uid")
    assert campo_alvo is not None
    assert campo_alvo.number == 1
    assert campo_alvo.type == descriptor.FieldDescriptor.TYPE_STRING
    assert (
        campo_alvo.GetOptions().Extensions[croqui_pb2.formato_na_ui]
        == croqui_pb2.CampoFormatoUi.INVISIVEL
    )


def test_croqui_unificado_ordem_ergonomica_opcoes_e_submensagens() -> None:
    """Valida ordem ergonômica na raiz de Croqui, opções avancado/INVISIVEL e nomes (aresta.mensagem)."""
    desc_croqui = croqui_pb2.Croqui.DESCRIPTOR

    visiveis_principais = [
        f.name
        for f in desc_croqui.fields
        if f.GetOptions().Extensions[croqui_pb2.formato_na_ui]
        != croqui_pb2.CampoFormatoUi.INVISIVEL
        and not f.GetOptions().Extensions[croqui_pb2.avancado]
    ]
    assert visiveis_principais == [
        "nome",
        "cidade",
        "estado",
        "resumo",
        "localizacao",
        "url_google_maps",
        "caminho_thumbnail",
        "creditos",
        "publicar_croqui",
        "idioma_original",
        "paginas",
        "mapas_gerais",
        "mapa_navegacao",
        "setores_ou_grupos",
    ]

    avancados = {
        f.name for f in desc_croqui.fields if f.GetOptions().Extensions[croqui_pb2.avancado]
    }
    assert avancados == {
        "id",
        "nome_associacao",
        "url_filiacao_associacao",
        "chave_pix_manutencao",
        "patrocinadores",
        "revisado_manualmente",
        "revisado_bounding_circle",
        "status_desenho_extraivel",
    }

    invisiveis = {
        f.name
        for f in desc_croqui.fields
        if f.GetOptions().Extensions[croqui_pb2.formato_na_ui]
        == croqui_pb2.CampoFormatoUi.INVISIVEL
    }
    assert {
        "uid",
        "precomputados",
        "malha_estrada",
        "curadoria_betas",
        "arquivos_externos",
        "ultima_migracao",
        "descricao",
        "picos",
        "botoes",
    }.issubset(invisiveis)

    assert (
        croqui_pb2.ArquivoMapaNavegacao.DESCRIPTOR.fields_by_name["caminho"]
        .GetOptions()
        .Extensions[croqui_pb2.mensagem]
        == "aresta.MapaNavegacao"
    )
    assert (
        croqui_pb2.ArquivoMalhaEstrada.DESCRIPTOR.fields_by_name["caminho"]
        .GetOptions()
        .Extensions[croqui_pb2.mensagem]
        == "aresta.MalhaEstrada"
    )

    desc_resumo = indice_pb2.ResumoCroqui.DESCRIPTOR
    assert desc_resumo.fields_by_name.get("descricao") is None
    assert desc_resumo.fields_by_name.get("resumo") is None
    assert desc_resumo.fields_by_number.get(3) is None
    assert desc_resumo.fields_by_number.get(13) is None
    for nome_campo, tag in (("cidade", 14), ("estado", 15)):
        f_res = desc_resumo.fields_by_name.get(nome_campo)
        assert f_res is not None
        assert f_res.number == tag

    # Valida UIDs das 4 novas entidades traduzíveis e contrato de PacoteTraducaoCroqui
    for msg_cls, tag_uid in (
        (croqui_pb2.TrechoNavegacao, 7),
        (croqui_pb2.Estacionamento, 6),
        (croqui_pb2.MarcoNavegacao, 7),
        (croqui_pb2.Patrocinador, 5),
    ):
        f_uid = msg_cls.DESCRIPTOR.fields_by_name.get("uid")
        assert f_uid is not None
        assert f_uid.number == tag_uid
        assert (
            f_uid.GetOptions().Extensions[croqui_pb2.formato_na_ui]
            == croqui_pb2.CampoFormatoUi.INVISIVEL
        )

    from aresta_api.proto.generated import traducao_croqui_pb2

    assert (
        croqui_pb2.PrecomputadosCroqui.DESCRIPTOR.fields_by_name[
            "idiomas_traducao_disponiveis"
        ].number
        == 9
    )
    assert "PacoteTraducaoCroqui" not in croqui_pb2.DESCRIPTOR.message_types_by_name
    for nome_msg in (
        "OrigemTraducaoPacote",
        "PrecomputadosTraducaoCroqui",
        "TraducaoEntidade",
        "PacoteTraducaoCroqui",
    ):
        assert nome_msg in traducao_croqui_pb2.DESCRIPTOR.message_types_by_name


def test_versao_serving_sincronizada_com_aresta_api() -> None:
    """Contrato fail-fast: get_db_version() deve coincidir exatamente com VERSAO_SERVING_ATUAL do aresta_api."""
    from aresta_api.openapi.generated.python.versao_serving import VERSAO_SERVING_ATUAL
    from serving.update_serving import get_db_version

    assert get_db_version() == VERSAO_SERVING_ATUAL


def test_picos_parceiros_protobuf_schema_e_roundtrip() -> None:
    """Valida contrato e serialização binária de PicoParceiro e CatalogoPicosParceiros (PMA-0068)."""
    from aresta_api.proto.generated import picos_parceiros_pb2

    catalogo = picos_parceiros_pb2.CatalogoPicosParceiros(gerado_em="2027-01-02T12:00:00Z")
    pico = catalogo.picos.add(
        uid="V1StGXR80Z5jdH",
        nome="Pedra do Baú",
        cidade="São Bento do Sapucaí",
        estado="SP",
        pais_iso2="BR",
        latitude=-22.6881,
        longitude=-45.6594,
        altitude_m=1950.0,
        origem="dapraescalar",
    )
    assert pico.uid == "V1StGXR80Z5jdH"

    lido = picos_parceiros_pb2.CatalogoPicosParceiros()
    lido.ParseFromString(catalogo.SerializeToString())
    assert lido.gerado_em == "2027-01-02T12:00:00Z"
    assert len(lido.picos) == 1
    assert lido.picos[0].uid == "V1StGXR80Z5jdH"
    assert lido.picos[0].pais_iso2 == "BR"
    assert lido.picos[0].origem == "dapraescalar"

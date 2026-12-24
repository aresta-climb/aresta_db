# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from aresta_api.proto.generated import beta_pb2, croqui_pb2
from editor.core.avaliador_nota_qualidade import (
    avaliar_nota_qualidade_croqui,
)
from editor.models.croqui_model import CroquiModel
from scripts.gerar_malha_estrada_lib import VERSAO_ATUAL_MALHA_ESTRADA


def _criar_croqui_etapa1_completa_setor_unico() -> croqui_pb2.Croqui:
    """Cria um croqui Protobuf que cumpre todas as 8 tarefas da Etapa 1 com setor único."""
    croqui = croqui_pb2.Croqui(
        id="br_mg_teste_qualidade",
        uid="uid_croqui_0001",
        nome="Serra da Qualidade",
        cidade="Jaboticatubas",
        estado="MG",
        resumo="Croqui completo de teste para validação da nota de qualidade.",
        caminho_thumbnail="imagens/thumbnail.webp",
        url_google_maps="https://maps.google.com/?q=-19.5,-43.5",
    )
    croqui.localizacao.latitude = -195000000
    croqui.localizacao.longitude = -435000000

    pagina_acesso = croqui.paginas.explorar.subpaginas.add(
        uid="uid_pagina_00001", titulo="Como Chegar"
    )
    pagina_acesso.conteudo.conteudo = (
        "Acesso pela rodovia MG-010, estacionamento ao lado da portaria."
    )

    croqui.malha_estrada.conteudo.latitude_referencia_e7 = -195000000
    croqui.malha_estrada.conteudo.longitude_referencia_e7 = -435000000
    croqui.malha_estrada.conteudo.versao = VERSAO_ATUAL_MALHA_ESTRADA
    no_malha = croqui.malha_estrada.conteudo.nos.add()
    no_malha.no_osm_id = 1001
    no_malha.latitude_e7 = -195000000
    no_malha.longitude_e7 = -435000000
    no_malha.distancia_metros = 0
    no_malha.duracao_minutos = 0

    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "uid_setor_00001"
    setor.nome = "Setor Principal"

    mapa = setor.mapas.add(
        caminho_imagem_mapa="imagens/mapa_setor.webp",
        largura_mapa=1000,
        altura_mapa=800,
    )
    ponto = mapa.pontos_de_interesse.add(uid="uid_ponto_00001", rotulo="1")
    ponto.circulo.x = 100
    ponto.circulo.y = 200
    ponto.circulo.raio = 20

    esc = setor.escaladas.add(uid="uid_esc_0000001")
    esc.via_esportiva.nome = "Via Clássica"
    esc.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_6SUP

    ref = mapa.referencias.add(alvo_uid="uid_esc_0000001")
    ref.pontos_uids.append("uid_ponto_00001")

    return croqui


def test_croqui_vazio_retorna_nota_zero_e_nao_pronto_para_publicar() -> None:
    """Dado um croqui recém-criado sem dados, quando avaliado, então nota_qualidade é 0 e não está pronto."""
    croqui = croqui_pb2.Croqui()

    resultado = avaliar_nota_qualidade_croqui(croqui)

    assert resultado.nota_qualidade == 0
    assert resultado.nota_maxima == 9080
    assert resultado.pronto_para_publicar is False
    assert resultado.publicado is False
    assert len(resultado.etapas) == 3
    assert resultado.etapas[0].numero_etapa == 1
    assert resultado.etapas[0].pontos_obtidos == 0
    assert resultado.etapas[0].pontos_maximos == 8000
    assert resultado.etapas[0].concluida is False
    assert resultado.etapas[0].tarefas[0].ganho_potencial == 1000
    ids_etapa1 = [t.id_tarefa for t in resultado.etapas[0].tarefas]
    assert ids_etapa1 == [
        "etapa1_identidade_capa",
        "etapa1_localizacao_croqui",
        "etapa1_malha_estrada_croqui",
        "etapa1_instrucoes_acesso",
        "etapa1_mapa_geral",
        "etapa1_setores_com_mapa",
        "etapa1_escaladas_no_mapa",
        "etapa1_grau_dificuldade",
    ]


def test_calculo_aditivo_entre_as_tres_etapas_por_ordens_de_grandeza() -> None:
    """
    Dado um croqui que cumpre 6 tarefas de 1000 pts na Etapa 1,
    3 tarefas de 100 pts na Etapa 2 e 4 tarefas de 10 pts na Etapa 3,
    quando avaliado, então a nota_qualidade total deve ser exatamente 6340.
    """
    croqui = _criar_croqui_etapa1_completa_setor_unico()
    # Deixa 2 tarefas da Etapa 1 pendentes (remove url_google_maps e coordenadas -> invalida localizacao e malha_estrada -> 6 de 8 completas = 6000)
    croqui.ClearField("localizacao")
    croqui.url_google_maps = ""

    # Etapa 2: cumpre exatamente 3 tarefas de 100 pts (300 pts):
    # 1) coordenadas_setores (estacionamento + destino em mapa_navegacao), 2) destaques_setores, 3) fotos_capa_setores
    setor = croqui.setores_ou_grupos[0].setor.conteudo
    nav = croqui.mapa_navegacao.conteudo
    est = nav.estacionamentos.add(nome="Estacionamento")
    est.localizacao.latitude = -195000000
    est.localizacao.longitude = -435000000
    dest = nav.destinos.add(alvo_uid="uid_setor_00001")
    dest.localizacao.latitude = -195001000
    dest.localizacao.longitude = -435001000
    setor.caminho_imagem_capa = "imagens/capa_setor.webp"
    setor.escaladas[0].via_esportiva.destaque = True

    # Etapa 3: cumpre exatamente 4 tarefas de 10 pts (40 pts):
    # 1) creditos, 2) conquistadores_datas, 3) tipo_parede_exposicao, 4) revisao_final
    croqui.creditos.append("Autor Teste")
    croqui.revisado_manualmente = True
    croqui.revisado_bounding_circle = True
    setor.escaladas[0].via_esportiva.conquistadores.append("Conquistador A")
    setor.escaladas[0].via_esportiva.tipo_parede = croqui_pb2.TipoParede.VERTICAL

    resultado = avaliar_nota_qualidade_croqui(croqui)

    assert resultado.etapas[0].pontos_obtidos == 6000
    assert resultado.etapas[1].pontos_obtidos == 300
    assert resultado.etapas[2].pontos_obtidos == 40
    assert resultado.nota_qualidade == 6340
    assert resultado.pronto_para_publicar is False


def test_pontuacao_parcial_proporcional_com_meta_de_90_porcento() -> None:
    """
    Dado um croqui com 20 escaladas onde 9 (45%) possuem grau de dificuldade,
    quando avaliado na tarefa de grau (meta 90%, peso 1000),
    então concede 500 pontos parciais; e ao atingir 19/20 (95%), concede 1000 pontos e conclui.
    """
    croqui = _criar_croqui_etapa1_completa_setor_unico()
    setor = croqui.setores_ou_grupos[0].setor.conteudo
    setor.ClearField("escaladas")

    for i in range(20):
        esc = setor.escaladas.add(uid=f"uid_esc_{i:07d}")
        esc.via_esportiva.nome = f"Via {i + 1}"
        if i < 9:
            esc.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_5

    resultado_parcial = avaliar_nota_qualidade_croqui(croqui)
    tarefas_e1 = {t.id_tarefa: t for t in resultado_parcial.etapas[0].tarefas}
    tarefa_grau = tarefas_e1["etapa1_grau_dificuldade"]

    assert tarefa_grau.pontos_obtidos == 500
    assert tarefa_grau.pontos_maximos == 1000
    assert tarefa_grau.ganho_potencial == 500
    assert tarefa_grau.concluida is False
    assert tarefa_grau.progresso_atual == 9
    assert tarefa_grau.progresso_total == 20
    assert len(tarefa_grau.acoes) > 0

    # Agora preenche até 19 de 20 (95% >= 90%)
    for i in range(9, 19):
        setor.escaladas[i].via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_6

    resultado_completo = avaliar_nota_qualidade_croqui(croqui)
    tarefa_grau_completa = {t.id_tarefa: t for t in resultado_completo.etapas[0].tarefas}[
        "etapa1_grau_dificuldade"
    ]

    assert tarefa_grau_completa.pontos_obtidos == 1000
    assert tarefa_grau_completa.ganho_potencial == 0
    assert tarefa_grau_completa.concluida is True


def test_aplicabilidade_automatica_mapa_geral_setor_unico_e_multiplos_setores() -> None:
    """
    Dado um croqui com apenas 1 setor e sem Mapa Geral,
    então a tarefa de Mapa Geral concede 1000 pontos automaticamente.
    Quando um 2º setor é adicionado sem Mapa Geral, a tarefa passa a exigir o Mapa Geral (0 pontos).
    """
    croqui = _criar_croqui_etapa1_completa_setor_unico()
    resultado_1_setor = avaliar_nota_qualidade_croqui(croqui)
    tarefas_1 = {t.id_tarefa: t for t in resultado_1_setor.etapas[0].tarefas}

    assert tarefas_1["etapa1_mapa_geral"].pontos_obtidos == 1000
    assert tarefas_1["etapa1_mapa_geral"].concluida is True
    assert resultado_1_setor.pronto_para_publicar is True

    # Adiciona 2º setor sem Mapa Geral no croqui
    sg2 = croqui.setores_ou_grupos.add()
    sg2.setor.conteudo.uid = "uid_setor_00002"
    sg2.setor.conteudo.nome = "Setor Secundário"

    resultado_2_setores = avaliar_nota_qualidade_croqui(croqui)
    tarefas_2 = {t.id_tarefa: t for t in resultado_2_setores.etapas[0].tarefas}
    assert tarefas_2["etapa1_mapa_geral"].pontos_obtidos == 0
    assert tarefas_2["etapa1_mapa_geral"].concluida is False

    # Referencia ambos os setores no Mapa Geral da raiz
    mg = croqui.mapas_gerais.conteudo.mapas.add(
        caminho_imagem_mapa="imagens/mapa_geral.webp",
        largura_mapa=1200,
        altura_mapa=900,
    )
    p1 = mg.pontos_de_interesse.add(uid="p_mg_1")
    p1.circulo.x, p1.circulo.y, p1.circulo.raio = 100, 100, 30
    p2 = mg.pontos_de_interesse.add(uid="p_mg_2")
    p2.circulo.x, p2.circulo.y, p2.circulo.raio = 300, 300, 30

    r1 = mg.referencias.add(alvo_uid="uid_setor_00001")
    r1.pontos_uids.append("p_mg_1")
    r2 = mg.referencias.add(alvo_uid="uid_setor_00002")
    r2.pontos_uids.append("p_mg_2")

    resultado_mg_ok = avaliar_nota_qualidade_croqui(croqui)
    tarefas_mg_ok = {t.id_tarefa: t for t in resultado_mg_ok.etapas[0].tarefas}
    assert tarefas_mg_ok["etapa1_mapa_geral"].pontos_obtidos == 1000
    assert tarefas_mg_ok["etapa1_mapa_geral"].concluida is True


def test_aplicabilidade_automatica_boulder_dispensa_extensao_protecoes_e_aceita_grau_projeto() -> (
    None
):
    """
    Dado um croqui exclusivo de Boulders classificados como PROJETO,
    quando avaliado, então GrauBoulder.PROJETO conta como grau válido na Etapa 1
    e a tarefa de extensão/proteções de vias na Etapa 2 concede 100 pontos automaticamente.
    """
    croqui = _criar_croqui_etapa1_completa_setor_unico()
    setor = croqui.setores_ou_grupos[0].setor.conteudo
    setor.ClearField("escaladas")

    esc_boulder = setor.escaladas.add(uid="uid_esc_0000001")
    esc_boulder.boulder.nome = "Bloco do Projeto"
    esc_boulder.boulder.dificuldade = croqui_pb2.GrauBoulder.PROJETO

    resultado = avaliar_nota_qualidade_croqui(CroquiModel(croqui))

    tarefas_e1 = {t.id_tarefa: t for t in resultado.etapas[0].tarefas}
    assert tarefas_e1["etapa1_grau_dificuldade"].pontos_obtidos == 1000
    assert tarefas_e1["etapa1_grau_dificuldade"].concluida is True

    tarefas_e2 = {t.id_tarefa: t for t in resultado.etapas[1].tarefas}
    assert tarefas_e2["etapa2_extensao_protecoes_vias"].pontos_obtidos == 100
    assert tarefas_e2["etapa2_extensao_protecoes_vias"].concluida is True


def test_avaliacao_completa_todas_etapas_e_suporte_a_dicionario_e_disco(tmp_path: Path) -> None:
    """
    Dado um croqui que cumpre todos os critérios das Etapas 1, 2 e 3 (tanto via Protobuf
    quanto via dicionário YAML + arquivos .md no disco), então atinge a nota máxima 9080.
    """
    croqui = _criar_croqui_etapa1_completa_setor_unico()
    croqui.publicar_croqui = True
    croqui.revisado_manualmente = True
    croqui.revisado_bounding_circle = True
    croqui.status_desenho_extraivel = croqui_pb2.Croqui.StatusDesenhoExtraivel.DESENHO_EXTRAIDO
    croqui.creditos.append("Equipe Aresta")
    croqui.paginas.explorar.conteudo.conteudo = (
        "![Capa](imagens/thumbnail.webp)\nBem-vindo à Serra!"
    )
    croqui.paginas.regras.conteudo.conteudo = "Leve todo o seu lixo de volta."
    croqui.paginas.comunidade.conteudo.conteudo = "Guias locais e pousadas da região."

    croqui.nome_associacao = "Associação Mineira de Escalada"
    croqui.url_filiacao_associacao = "https://associacao.org.br"
    croqui.chave_pix_manutencao = "manutencao@associacao.org.br"

    setor = croqui.setores_ou_grupos[0].setor.conteudo
    setor.caminho_imagem_capa = "imagens/capa.webp"
    setor.sinal_de_celular = True
    setor.amigavel_a_criancas = True
    setor.amigavel_a_bebes = False
    nav_p = croqui.mapa_navegacao.conteudo
    est_p = nav_p.estacionamentos.add(nome="Estacionamento")
    est_p.localizacao.latitude = -195000000
    est_p.localizacao.longitude = -435000000
    dest_p = nav_p.destinos.add(alvo_uid="uid_setor_00001")
    dest_p.localizacao.latitude = -195001000
    dest_p.localizacao.longitude = -435001000
    trilha = nav_p.trechos.add(
        nome="Trilha Principal",
        modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_FACIL,
    )
    trilha.pontos.add(latitude=-195000000, longitude=-435000000)
    trilha.pontos.add(latitude=-195001000, longitude=-435001000)

    # Ponto com LinhaTrajeto no mapa do setor
    ponto_mapa = setor.mapas[0].pontos_de_interesse[0]
    ponto_mapa.ClearField("circulo")
    no1 = ponto_mapa.linha.conteudo.nos.add(
        x=100, y=500, tipo=croqui_pb2.NoTrajeto.CIRCULO_IDENTIFICADOR
    )
    no1.rotulo = "1"
    ponto_mapa.linha.conteudo.nos.add(x=100, y=100, tipo=croqui_pb2.NoTrajeto.TOP_PARADA)

    via = setor.escaladas[0].via_esportiva
    via.destaque = True
    via.extensao = 22
    via.quantidade_protecoes_intermediarias = 9
    via.quantidade_protecoes_parada = 2
    via.conquistadores.append("Conquistador Histórico")
    via.data_abertura = "2010-05"
    via.tipo_parede = croqui_pb2.TipoParede.NEGATIVO
    via.descricao = "Saída atlética em agarras boas seguida de crux técnico."
    beta = setor.escaladas[0].betas.add()
    beta.fonte = beta_pb2.FonteMidia.YOUTUBE
    beta.url = "https://youtube.com/watch?v=dQw4w9WgXcQ"

    from editor.core.traducoes_croqui import (
        EntradaTraducao,
        SidecarTraducao,
        extrair_campos_traduziveis_croqui,
        idiomas_alvo_para,
        salvar_sidecar_traducao,
    )

    croqui.idioma_original = "pt"
    campos_proto = extrair_campos_traduziveis_croqui(croqui)
    sidecars_proto = {
        loc: SidecarTraducao(
            idioma=loc,
            entidades={c.uid: {} for c in campos_proto},
        )
        for loc in idiomas_alvo_para("pt")
    }
    for loc, sc in sidecars_proto.items():
        for c in campos_proto:
            sc.entidades[c.uid][c.campo] = EntradaTraducao(
                texto=f"[{loc}] {c.texto_original}",
                hash_origem=c.hash_origem,
                origem="humano",
            )

    resultado_proto = avaliar_nota_qualidade_croqui(croqui, traducoes_em_memoria=sidecars_proto)
    assert resultado_proto.nota_qualidade == 9080
    assert resultado_proto.nota_maxima == 9080
    assert resultado_proto.pronto_para_publicar is True
    assert resultado_proto.publicado is True
    assert all(etapa.concluida for etapa in resultado_proto.etapas)

    # Também valida leitura descompilada via dicionário + arquivo malha_estrada.yaml no disco + cache_md
    (tmp_path / "malha_estrada.yaml").write_text(
        f"""latitude_referencia_e7: -195000000
longitude_referencia_e7: -435000000
versao: {VERSAO_ATUAL_MALHA_ESTRADA}
nos:
  - no_osm_id: 1001
    latitude_e7: -195000000
    longitude_e7: -435000000
    distancia_metros: 0
    duracao_minutos: 0
""",
        encoding="utf-8",
    )
    dados_yaml = {
        "id": "br_mg_teste_disco",
        "nome": "Serra da Qualidade",
        "cidade": "Jaboticatubas",
        "estado": "MG",
        "resumo": "Resumo curto.",
        "caminho_thumbnail": "imagens/thumbnail.webp",
        "publicar_croqui": True,
        "revisado_manualmente": True,
        "revisado_bounding_circle": True,
        "status_desenho_extraivel": "DESENHO_EXTRAIDO",
        "creditos": ["Equipe Aresta"],
        "paginas": {
            "regras": {
                "subpaginas": [
                    {
                        "uid": "uid_regras_0001",
                        "titulo": "Regras",
                        "conteudo": {"caminho": "regras.md"},
                    }
                ]
            },
            "explorar": {
                "conteudo": {"caminho": "capa.md"},
                "subpaginas": [
                    {
                        "uid": "uid_expl_000001",
                        "titulo": "Acesso",
                        "conteudo": {"conteudo": "Acesso fácil."},
                    }
                ],
            },
            "comunidade": {
                "subpaginas": [
                    {
                        "uid": "uid_com_0000001",
                        "titulo": "Comunidade",
                        "conteudo": {"caminho": "comunidade.md"},
                    }
                ]
            },
        },
        "url_google_maps": "https://maps.google.com/?q=-19.5,-43.5",
        "localizacao": {"latitude": -195000000, "longitude": -435000000},
        "malha_estrada": {"caminho": "malha_estrada.yaml"},
        "mapa_navegacao": {"caminho": "mapa_navegacao.yaml"},
        "chave_pix_manutencao": "pix@aresta.org",
        "setores_ou_grupos": [
            {
                "grupo": {
                    "caminho": "grupo_vale.md",
                }
            }
        ],
    }
    cache_md = {
        "capa.md": (None, "Bem-vindo ao pico!"),
        "regras.md": (None, "Respeite as regras locais."),
        "comunidade.md": (None, "Guias e pousadas parceiras."),
        "mapa_navegacao.yaml": (
            {
                "estacionamentos": [
                    {
                        "nome": "Estacionamento",
                        "localizacao": {"latitude": -195000000, "longitude": -435000000},
                    }
                ],
                "destinos": [
                    {
                        "alvo_uid": "uid_grupo_01",
                        "localizacao": {"latitude": -195001000, "longitude": -435001000},
                    }
                ],
                "trechos": [
                    {
                        "nome": "Trilha",
                        "modalidade": "TRILHA_FACIL",
                        "pontos": [
                            {"latitude": -195000000, "longitude": -435000000},
                            {"latitude": -195001000, "longitude": -435001000},
                        ],
                    }
                ],
            },
            "",
        ),
        "grupo_vale.md": (
            {
                "uid": "uid_grupo_01",
                "nome": "Vale Principal",
                "caminho_imagem_capa": "imagens/grupo.webp",
                "setores": ["setor_unico.md"],
            },
            "Descrição do grupo.",
        ),
        "setor_unico.md": (
            {
                "uid": "uid_setor_01",
                "nome": "Setor Único",
                "caminho_imagem_capa": "imagens/setor.webp",
                "sinal_de_celular": True,
                "mapas": [
                    {
                        "caminho_imagem_mapa": "imagens/mapa.webp",
                        "pontos_de_interesse": [
                            {
                                "uid": "pt1",
                                "linha": {
                                    "conteudo": {
                                        "nos": [{"x": 10, "y": 20}, {"x": 10, "y": 50}],
                                    }
                                },
                            }
                        ],
                        "referencias": [
                            {
                                "alvo_uid": "esc1",
                                "setor": "Setor Único",
                                "grupo": "Vale Principal",
                                "escalada": "Fenda Clássica",
                                "pontos_uids": ["pt1"],
                            }
                        ],
                    }
                ],
                "escaladas": [
                    {
                        "uid": "esc1",
                        "betas": [{"url": "https://youtube.com/watch?v=1"}],
                        "via_movel": {
                            "nome": "Fenda Clássica",
                            "destaque": True,
                            "dificuldade": "PROJETO",
                            "extensao": 30,
                            "protecoes_moveis": "Jogo de Camalots #0.5 a #3",
                            "conquistadores": ["Fulano"],
                            "exposicao": "E2",
                            "descricao": "Fenda perfeita.",
                        },
                    }
                ],
            },
            "Descrição do setor.",
        ),
    }

    dados_yaml["idioma_original"] = "pt"
    campos_yaml = extrair_campos_traduziveis_croqui(
        dados_yaml, croqui_path=tmp_path, cache_md=cache_md
    )
    for loc in idiomas_alvo_para("pt"):
        ent_loc: dict[str, dict[str, EntradaTraducao]] = {}
        for c in campos_yaml:
            ent_loc.setdefault(c.uid, {})[c.campo] = EntradaTraducao(
                texto=f"[{loc}] {c.texto_original}",
                hash_origem=c.hash_origem,
                origem="ia",
            )
        salvar_sidecar_traducao(
            tmp_path / "i18n" / f"{loc}.yaml",
            SidecarTraducao(idioma=loc, entidades=ent_loc),
        )

    resultado_dict = avaliar_nota_qualidade_croqui(
        dados_yaml, croqui_path=tmp_path, cache_md=cache_md
    )
    assert resultado_dict.nota_qualidade == 9080
    assert resultado_dict.pronto_para_publicar is True

    # Se malha_estrada.yaml tiver nó com distancia_metros > 0 sem duracao_minutos > 0, considera desatualizada
    (tmp_path / "malha_estrada.yaml").write_text(
        """latitude_referencia_e7: -195000000
longitude_referencia_e7: -435000000
nos:
  - no_osm_id: 1001
    latitude_e7: -195000000
    longitude_e7: -435000000
    distancia_metros: 0
    duracao_minutos: 0
  - no_osm_id: 1002
    latitude_e7: -195300000
    longitude_e7: -435000000
    distancia_metros: 3500
    duracao_minutos: 0
""",
        encoding="utf-8",
    )
    resultado_sem_minutos = avaliar_nota_qualidade_croqui(
        dados_yaml, croqui_path=tmp_path, cache_md=cache_md
    )
    tarefas_sem_min = {t.id_tarefa: t for t in resultado_sem_minutos.etapas[0].tarefas}
    assert tarefas_sem_min["etapa1_malha_estrada_croqui"].concluida is False
    assert resultado_sem_minutos.pronto_para_publicar is False


def test_modalidades_multiplas_enfiadas_highline_e_leitura_direta_do_disco(
    tmp_path: Path,
) -> None:
    """
    Dado um croqui em disco (croqui.yaml e .md sem cache_md prévio) contendo
    ViaMultiplasEnfiadas e Highline e pendências em setores/escaladas,
    quando avaliado passando apenas croqui_path, então lê do disco e diagnostica as ações.
    """
    (tmp_path / "croqui.yaml").write_text(
        """
id: br_rj_teste
nome: Morro da Urca
localizacao:
  latitude: -229500000
  longitude: -431600000
setores_ou_grupos:
  - setor:
      caminho: setor_urca.md
  - setor:
      caminho: setor_inexistente.md
  - setor: {}
  - null
""",
        encoding="utf-8",
    )
    (tmp_path / "setor_urca.md").write_text(
        """---
uid: s_urca
nome: Face Leste
escaladas:
  - uid: e_multi
    mapas:
      - caminho_imagem_mapa: imagens/m.webp
        pontos_de_interesse:
          - uid: p1
            circulo: {x: 1, y: 2, raio: 3}
        referencias:
          - alvo_uid: e_multi
    via_multiplas_enfiadas:
      nome: Italianos
      dificuldade_media: BR_5SUP
      comprimento_total: 260
      equipamento_recomendado: Costuras e Camalots
  - uid: e_multi_incompleta
    via_multiplas_enfiadas:
      nome: Via Sem Dados
  - uid: e_high
    highline:
      nome: Linha das Nuvens
      distancia: 80
  - uid: e_sem_mod
---
Corpo do setor na Urca.
""",
        encoding="utf-8",
    )

    resultado = avaliar_nota_qualidade_croqui(None, croqui_path=tmp_path)

    tarefas_e1 = {t.id_tarefa: t for t in resultado.etapas[0].tarefas}
    # 2 de 4 escaladas possuem grau (Italianos e Linha das Nuvens)
    assert tarefas_e1["etapa1_grau_dificuldade"].progresso_atual == 2
    assert tarefas_e1["etapa1_grau_dificuldade"].progresso_total == 4
    assert tarefas_e1["etapa1_malha_estrada_croqui"].pontos_obtidos == 0
    assert tarefas_e1["etapa1_malha_estrada_croqui"].acoes[0].rotulo == "Gerar mapa de pontos"
    assert (
        tarefas_e1["etapa1_malha_estrada_croqui"].acoes[0].uri_contexto
        == "page:dados/node:root/node:Croqui/campo:malha_estrada"
    )

    tarefas_e2 = {t.id_tarefa: t for t in resultado.etapas[1].tarefas}
    # 1 de 2 vias encordadas completa (Italianos completa, Via Sem Dados incompleta)
    assert tarefas_e2["etapa2_extensao_protecoes_vias"].progresso_atual == 1
    assert tarefas_e2["etapa2_extensao_protecoes_vias"].progresso_total == 2
    assert [
        (a.rotulo, a.uri_contexto) for a in tarefas_e2["etapa2_extensao_protecoes_vias"].acoes
    ] == [
        (
            "Adicionar extensão (Via Sem Dados)",
            "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:escaladas/item:1/campo:comprimento_total",
        ),
        (
            "Adicionar proteções (Via Sem Dados)",
            "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:escaladas/item:1/campo:tipo_via_multiplas_enfiadas",
        ),
    ]


def test_acoes_diretas_desmembradas_por_campo_na_raiz_do_croqui(
    tmp_path: Path,
) -> None:
    """
    Valida que as 22 tarefas geram rótulos imperativos diretos e URIs com /campo:<nome_campo>
    diretamente sob a raiz de Croqui (sem nível intermediário de picos).
    """
    croqui = croqui_pb2.Croqui(id="teste_acoes_diretas")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "uid_setor_1"
    setor.nome = "Setor Museu"
    esc = setor.escaladas.add(uid="uid_esc_1")
    esc.via_esportiva.nome = "Via 1"

    setor2 = croqui.setores_ou_grupos.add().setor.conteudo
    setor2.uid = "uid_setor_2"
    setor2.nome = "Setor Lagoa"

    (tmp_path / "betas_pendentes.binarypb").write_bytes(b"pendente")

    res = avaliar_nota_qualidade_croqui(croqui, croqui_path=tmp_path)
    t_e1 = {t.id_tarefa: t for t in res.etapas[0].tarefas}
    t_e2 = {t.id_tarefa: t for t in res.etapas[1].tarefas}
    t_e3 = {t.id_tarefa: t for t in res.etapas[2].tarefas}

    # 1.1 Identidade: 5 ações desmembradas (nome, cidade, estado, resumo, caminho_thumbnail)
    assert [(a.rotulo, a.uri_contexto) for a in t_e1["etapa1_identidade_capa"].acoes] == [
        ("Definir nome do croqui", "page:dados/node:root/node:Croqui/campo:nome"),
        ("Informar cidade", "page:dados/node:root/node:Croqui/campo:cidade"),
        ("Informar estado", "page:dados/node:root/node:Croqui/campo:estado"),
        ("Adicionar resumo do croqui", "page:dados/node:root/node:Croqui/campo:resumo"),
        ("Adicionar imagem de capa", "page:dados/node:root/node:Croqui/campo:caminho_thumbnail"),
    ]

    # 1.2 Localização e Google Maps na raiz do croqui
    assert [(a.rotulo, a.uri_contexto) for a in t_e1["etapa1_localizacao_croqui"].acoes] == [
        (
            "Adicionar localização",
            "page:dados/node:root/node:Croqui/campo:localizacao",
        ),
        (
            "Adicionar link Google Maps",
            "page:dados/node:root/node:Croqui/campo:url_google_maps",
        ),
    ]

    # 1.4 Acesso em páginas Explorar na raiz do croqui
    assert [(a.rotulo, a.uri_contexto) for a in t_e1["etapa1_instrucoes_acesso"].acoes] == [
        (
            "Adicionar instruções de acesso",
            "page:dados/node:root/node:Croqui/node:explorar",
        ),
    ]
    assert "aresta_criar_pagina_croqui" in t_e1["etapa1_instrucoes_acesso"].ferramentas_mcp
    assert t_e1["etapa1_instrucoes_acesso"].pendencias[0].alvo_mcp == "paginas.explorar"
    assert t_e1["etapa1_instrucoes_acesso"].pendencias[0].campos_faltantes == (
        "conteudo",
        "subpaginas",
    )

    # 1.5 Mapa Geral (sem mapa geral -> Adicionar Mapa Geral no campo:mapas_gerais)
    assert [(a.rotulo, a.uri_contexto) for a in t_e1["etapa1_mapa_geral"].acoes] == [
        (
            "Adicionar Mapa Geral",
            "page:dados/node:root/node:Croqui/campo:mapas_gerais",
        ),
    ]

    # 1.6 Mapas nos setores -> campo:mapas
    assert t_e1["etapa1_setores_com_mapa"].acoes[0] == (
        t_e1["etapa1_setores_com_mapa"]
        .acoes[0]
        .__class__(
            "Adicionar mapa em Setor Museu",
            "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/campo:mapas",
        )
    )

    # 1.7 Escaladas no mapa (quando o setor ainda não tem mapa -> Adicionar mapa em ...)
    assert t_e1["etapa1_escaladas_no_mapa"].acoes[0].rotulo == "Adicionar mapa em Setor Museu"
    assert t_e1["etapa1_escaladas_no_mapa"].acoes[0].uri_contexto.endswith("/campo:mapas")

    # 1.8 Grau de dificuldade -> Definir grau de Via 1 (/campo:dificuldade)
    assert [(a.rotulo, a.uri_contexto) for a in t_e1["etapa1_grau_dificuldade"].acoes] == [
        (
            "Definir grau de Via 1",
            "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:escaladas/item:0/campo:dificuldade",
        ),
    ]

    # 1.3 Malha de estrada quando não há localização -> Adicionar localização (/campo:localizacao)
    assert [(a.rotulo, a.uri_contexto) for a in t_e1["etapa1_malha_estrada_croqui"].acoes] == [
        (
            "Adicionar localização",
            "page:dados/node:root/node:Croqui/campo:localizacao",
        ),
    ]

    # 2.1 Estacionamentos e destinos de setores na aba Navegação -> page:navegacao
    assert [(a.rotulo, a.uri_contexto) for a in t_e2["etapa2_coordenadas_setores"].acoes] == [
        ("Adicionar estacionamento", "page:navegacao"),
        ("Mapear destinos de setores", "page:navegacao"),
    ]

    # 2.2 Malha de trilhas conectada e sem conflitos -> page:navegacao
    assert [(a.rotulo, a.uri_contexto) for a in t_e2["etapa2_trilhas_aproximacao"].acoes] == [
        ("Conectar trilhas na navegação", "page:navegacao"),
    ]

    # 2.3 Página de regras em SecaoPaginas -> node:regras
    assert [(a.rotulo, a.uri_contexto) for a in t_e2["etapa2_pagina_regras"].acoes] == [
        (
            "Adicionar página de regras",
            "page:dados/node:root/node:Croqui/node:regras",
        ),
    ]
    assert "aresta_criar_pagina_croqui" in t_e2["etapa2_pagina_regras"].ferramentas_mcp
    assert t_e2["etapa2_pagina_regras"].pendencias[0].alvo_mcp == "paginas.regras"
    assert t_e2["etapa2_pagina_regras"].pendencias[0].campos_faltantes == (
        "conteudo",
        "subpaginas",
    )

    # 2.3 Extensão e proteções (via esportiva)
    assert [(a.rotulo, a.uri_contexto) for a in t_e2["etapa2_extensao_protecoes_vias"].acoes] == [
        (
            "Adicionar extensão (Via 1)",
            "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:escaladas/item:0/campo:extensao",
        ),
        (
            "Adicionar proteções (Via 1)",
            "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:escaladas/item:0/campo:quantidade_protecoes_intermediarias",
        ),
    ]

    # 2.4 Traçados vetoriais -> Desenhar linhas em Setor Museu
    assert t_e2["etapa2_tracados_vetoriais"].acoes[0].rotulo == "Desenhar linhas em Setor Museu"

    # 2.5 Destaques nos setores -> Escolher destaque em Setor Museu (1ª escalada /campo:destaque)
    assert [(a.rotulo, a.uri_contexto) for a in t_e2["etapa2_destaques_setores"].acoes] == [
        (
            "Escolher destaque em Setor Museu",
            "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:escaladas/item:0/campo:destaque",
        ),
    ]

    # 2.6 Descrições nas escaladas -> Adicionar descrição (Via 1) (/campo:descricao)
    assert [(a.rotulo, a.uri_contexto) for a in t_e2["etapa2_descricoes_escaladas"].acoes] == [
        (
            "Adicionar descrição (Via 1)",
            "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:escaladas/item:0/campo:descricao",
        ),
    ]

    # 2.7 Fotos de capa -> Adicionar foto de capa (Setor Museu) (/campo:caminho_imagem_capa)
    assert (
        t_e2["etapa2_fotos_capa_setores"].acoes[0].rotulo == "Adicionar foto de capa (Setor Museu)"
    )
    assert (
        t_e2["etapa2_fotos_capa_setores"]
        .acoes[0]
        .uri_contexto.endswith("/campo:caminho_imagem_capa")
    )

    # 3.1 Créditos -> Adicionar créditos (/campo:creditos)
    assert [(a.rotulo, a.uri_contexto) for a in t_e3["etapa3_creditos"].acoes] == [
        ("Adicionar créditos", "page:dados/node:root/node:Croqui/campo:creditos"),
    ]

    # 3.2 Apresentação base em Explorar -> /node:explorar/campo:conteudo
    assert [(a.rotulo, a.uri_contexto) for a in t_e3["etapa3_capa_explorar"].acoes] == [
        (
            "Editar apresentação em Explorar",
            "page:dados/node:root/node:Croqui/node:explorar/campo:conteudo",
        ),
    ]
    assert "aresta_criar_pagina_croqui" in t_e3["etapa3_capa_explorar"].ferramentas_mcp
    assert t_e3["etapa3_capa_explorar"].pendencias[0].campos_faltantes == ("conteudo",)

    # 3.3 Comunidade -> /node:comunidade
    assert [(a.rotulo, a.uri_contexto) for a in t_e3["etapa3_paginas_comunidade"].acoes] == [
        (
            "Adicionar conteúdo em Comunidade",
            "page:dados/node:root/node:Croqui/node:comunidade",
        ),
    ]
    assert "aresta_criar_pagina_croqui" in t_e3["etapa3_paginas_comunidade"].ferramentas_mcp
    assert t_e3["etapa3_paginas_comunidade"].pendencias[0].campos_faltantes == (
        "conteudo",
        "subpaginas",
    )

    # 3.2 Conquistadores -> Adicionar conquistadores (Via 1) (/campo:conquistadores)
    assert [(a.rotulo, a.uri_contexto) for a in t_e3["etapa3_conquistadores_datas"].acoes] == [
        (
            "Adicionar conquistadores (Via 1)",
            "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:escaladas/item:0/campo:conquistadores",
        ),
    ]

    # 3.3 Tipo de parede -> Definir tipo de parede (Via 1) (/campo:tipo_parede)
    assert [(a.rotulo, a.uri_contexto) for a in t_e3["etapa3_tipo_parede_exposicao"].acoes] == [
        (
            "Definir tipo de parede (Via 1)",
            "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:escaladas/item:0/campo:tipo_parede",
        ),
    ]

    # 3.4 Indicadores -> Preencher indicadores (Setor Museu) (/campo:sinal_de_celular)
    assert t_e3["etapa3_indicadores_familia_celular"].acoes[0].rotulo == (
        "Preencher indicadores (Setor Museu)"
    )
    assert (
        t_e3["etapa3_indicadores_familia_celular"]
        .acoes[0]
        .uri_contexto.endswith("/campo:sinal_de_celular")
    )

    # 2.8 Betas pendentes -> Revisar betas pendentes (page:betas) na Etapa 2 (100 pts)
    assert [(a.rotulo, a.uri_contexto) for a in t_e2["etapa2_videos_betas"].acoes] == [
        ("Revisar betas pendentes", "page:betas"),
    ]
    assert t_e2["etapa2_videos_betas"].pontos_maximos == 100

    # 3.5 Associação/Pix na raiz do croqui
    assert [(a.rotulo, a.uri_contexto) for a in t_e3["etapa3_associacao_pix"].acoes] == [
        (
            "Adicionar associação",
            "page:dados/node:root/node:Croqui/campo:nome_associacao",
        ),
        (
            "Adicionar chave Pix",
            "page:dados/node:root/node:Croqui/campo:chave_pix_manutencao",
        ),
    ]

    # 3.6 Revisão final desmembrada
    assert [(a.rotulo, a.uri_contexto) for a in t_e3["etapa3_revisao_final"].acoes] == [
        (
            "Marcar revisão manual",
            "page:dados/node:root/node:Croqui/campo:revisado_manualmente",
        ),
        (
            "Marcar revisão de bounding circle",
            "page:dados/node:root/node:Croqui/campo:revisado_bounding_circle",
        ),
    ]

    # Adiciona mapa geral e mapa no setor para validar transição das ações para page:mapas
    (tmp_path / "betas_pendentes.binarypb").unlink()
    croqui.mapas_gerais.conteudo.mapas.add(caminho_imagem_mapa="imagens/mg.webp")
    setor.mapas.add(caminho_imagem_mapa="imagens/ms.webp")

    res_com_mapas = avaliar_nota_qualidade_croqui(croqui, croqui_path=tmp_path)
    t_e1_m = {t.id_tarefa: t for t in res_com_mapas.etapas[0].tarefas}
    t_e2_m = {t.id_tarefa: t for t in res_com_mapas.etapas[1].tarefas}

    assert [(a.rotulo, a.uri_contexto) for a in t_e1_m["etapa1_mapa_geral"].acoes] == [
        (
            "Mapear setores no Mapa Geral",
            "page:mapas/node:root/node:Croqui/node:mapas_gerais/expando:mapas/item:0",
        )
    ]
    assert t_e1_m["etapa1_escaladas_no_mapa"].acoes[0].rotulo == "Mapear escaladas em Setor Museu"
    assert (
        t_e1_m["etapa1_escaladas_no_mapa"].acoes[0].uri_contexto
        == "page:mapas/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:mapas/item:0"
    )
    assert t_e2_m["etapa2_videos_betas"].acoes[0].rotulo == "Adicionar vídeo de beta"

    # Quando há conflito de waypoint aberto na malha conectada, etapa2_trilhas_aproximacao fica pendente
    nav_conf = croqui.mapa_navegacao.conteudo
    e_c = nav_conf.estacionamentos.add(nome="Est")
    e_c.localizacao.latitude, e_c.localizacao.longitude = -195000000, -435000000
    d_c1 = nav_conf.destinos.add(alvo_uid="uid_setor_1")
    d_c1.localizacao.latitude, d_c1.localizacao.longitude = -195001000, -435001000
    d_c2 = nav_conf.destinos.add(alvo_uid="uid_setor_2")
    d_c2.localizacao.latitude, d_c2.localizacao.longitude = -195001000, -435001000
    tr_c = nav_conf.trechos.add(nome="T")
    tr_c.pontos.add(latitude=-195000000, longitude=-435000000)
    tr_c.pontos.add(latitude=-195001000, longitude=-435001000)
    m_c = nav_conf.marcos.add(titulo="Bif")
    m_c.localizacao.latitude, m_c.localizacao.longitude = -195000500, -435000500
    m_c.variantes_conflito.add(arquivo_origem="1.gpx", titulo="A")
    res_conf = avaliar_nota_qualidade_croqui(croqui)
    t_tr_conf = {t.id_tarefa: t for t in res_conf.etapas[1].tarefas}["etapa2_trilhas_aproximacao"]
    assert t_tr_conf.concluida is False
    assert [(a.rotulo, a.uri_contexto) for a in t_tr_conf.acoes] == [
        ("Resolver conflitos de waypoints", "page:navegacao")
    ]


def test_etapa2_videos_betas_detecta_pendencias_em_curadoria_betas_e_vale_100_pontos() -> None:
    """
    Dado um croqui que possui vídeo aprovado em escalada.betas e candidatos pendentes em
    curadoria_betas, quando avaliado em 3 camadas:
    - mídia aprovada + nao_scorados + nao_revisados -> 50/100 pts (1/3);
    - mídia aprovada + apenas nao_revisados (amarelo 30..79) -> 75/100 pts (2/3);
    - mídia aprovada + apenas nao_scorados -> 75/100 pts (2/3);
    - mídia aprovada + filas pendentes vazias -> 100/100 pts (3/3, concluida=True).
    """
    croqui = _criar_croqui_etapa1_completa_setor_unico()
    esc = croqui.setores_ou_grupos[0].setor.conteudo.escaladas[0]
    esc.betas.add(
        url="https://youtube.com/watch?v=aprovado",
        titulo="Beta Aprovado",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )

    cur_esc = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid=esc.uid)
    cand_ns = cur_esc.betas_nao_scorados.add()
    cand_ns.midia.url = "https://youtube.com/watch?v=nao_scorado"
    cand_nr = cur_esc.betas_nao_revisados.add()
    cand_nr.midia.url = "https://youtube.com/watch?v=pendente_revisao"
    cand_nr.resultado_llm.llm_confidence_score = 75

    # 1. Ambas as filas com pendentes -> 50/100 pts
    res_50 = avaliar_nota_qualidade_croqui(croqui)
    t_50 = {t.id_tarefa: t for t in res_50.etapas[1].tarefas}["etapa2_videos_betas"]
    assert t_50.etapa == 2
    assert t_50.pontos_maximos == 100
    assert t_50.pontos_obtidos == 50
    assert t_50.progresso_atual == 1
    assert t_50.progresso_total == 3
    assert t_50.concluida is False
    assert t_50.detalhes["total_betas_aprovados"] == 1
    assert t_50.detalhes["total_betas_nao_scorados"] == 1
    assert t_50.detalhes["total_betas_nao_revisados"] == 1
    assert [(a.rotulo, a.uri_contexto) for a in t_50.acoes] == [
        ("Revisar betas pendentes", "page:betas")
    ]

    # 2. Apenas betas_nao_revisados (amarelo 30..79) -> 75/100 pts (não cai para 0!)
    cur_esc.ClearField("betas_nao_scorados")
    res_75_nr = avaliar_nota_qualidade_croqui(croqui)
    t_75_nr = {t.id_tarefa: t for t in res_75_nr.etapas[1].tarefas}["etapa2_videos_betas"]
    assert t_75_nr.pontos_obtidos == 75
    assert t_75_nr.progresso_atual == 2
    assert t_75_nr.concluida is False
    assert t_75_nr.ganho_potencial == 25

    # 3. Apenas betas_nao_scorados -> 75/100 pts
    cur_esc.ClearField("betas_nao_revisados")
    cur_esc.betas_nao_scorados.add().midia.url = "https://youtube.com/watch?v=so_ns"
    res_75_ns = avaliar_nota_qualidade_croqui(croqui)
    t_75_ns = {t.id_tarefa: t for t in res_75_ns.etapas[1].tarefas}["etapa2_videos_betas"]
    assert t_75_ns.pontos_obtidos == 75
    assert t_75_ns.progresso_atual == 2
    assert t_75_ns.concluida is False

    # 4. Zerando ambas as filas (restando apenas aprovados e rejeitados) -> 100/100 pts
    cur_esc.ClearField("betas_nao_scorados")
    cur_esc.betas_rejeitados.add(url="https://youtube.com/watch?v=pendente_revisao")

    res_em_dia = avaliar_nota_qualidade_croqui(croqui)
    t_betas_ok = {t.id_tarefa: t for t in res_em_dia.etapas[1].tarefas}["etapa2_videos_betas"]
    assert t_betas_ok.pontos_obtidos == 100
    assert t_betas_ok.progresso_atual == 3
    assert t_betas_ok.concluida is True
    assert t_betas_ok.acoes == ()
    assert t_betas_ok.pendencias == ()


def test_malha_estrada_versao_antiga_concede_700_pontos_e_exibe_acao_atualizar() -> None:
    """
    Dado um croqui que possui malha_estrada sincronizada com duracao_minutos válida,
    porém com versao < VERSAO_ATUAL_MALHA_ESTRADA, quando avaliado, então etapa1_malha_estrada_croqui
    concede 700 de 1000 pontos, fica com concluida=False (bloqueando pronto_para_publicar)
    e emite a ação 'Atualizar mapa de pontos'.
    """
    croqui = _criar_croqui_etapa1_completa_setor_unico()
    croqui.malha_estrada.conteudo.versao = 1

    resultado = avaliar_nota_qualidade_croqui(croqui)
    tarefas_e1 = {t.id_tarefa: t for t in resultado.etapas[0].tarefas}
    t_malha = tarefas_e1["etapa1_malha_estrada_croqui"]

    assert t_malha.pontos_obtidos == 700
    assert t_malha.pontos_maximos == 1000
    assert t_malha.ganho_potencial == 300
    assert t_malha.concluida is False
    assert resultado.etapas[0].pontos_obtidos == 7700
    assert resultado.etapas[0].concluida is False
    assert resultado.pronto_para_publicar is False
    assert [(a.rotulo, a.uri_contexto) for a in t_malha.acoes] == [
        (
            "Atualizar mapa de pontos",
            "page:dados/node:root/node:Croqui/campo:malha_estrada",
        )
    ]

    # Quando atualizado para VERSAO_ATUAL_MALHA_ESTRADA, passa a conceder 1000 pontos e conclui a Etapa 1
    croqui.malha_estrada.conteudo.versao = VERSAO_ATUAL_MALHA_ESTRADA
    resultado_atual = avaliar_nota_qualidade_croqui(croqui)
    t_malha_atual = {t.id_tarefa: t for t in resultado_atual.etapas[0].tarefas}[
        "etapa1_malha_estrada_croqui"
    ]
    assert t_malha_atual.pontos_obtidos == 1000
    assert t_malha_atual.concluida is True
    assert resultado_atual.pronto_para_publicar is True


def test_catalogo_declarativo_pendencias_completas_por_uid_e_detalhes_hillclimb() -> None:
    """
    Valida a Fonte Única de Verdade (`CATALOGO_ESPECIFICACOES_TAREFAS`), o resumo dinâmico da
    escala (`obter_resumo_escala_qualidade`), métricas de ROI (`minimo_para_concluir`,
    `faltam_para_concluir`, `ganho_por_item_aprox`), `detalhes` por sub-critério e a lista
    integral sem truncamento de `pendencias` acionáveis por UID.
    """
    from editor.core.avaliador_nota_qualidade import (
        CATALOGO_ESPECIFICACOES_TAREFAS,
        obter_resumo_escala_qualidade,
    )

    resumo_escala = obter_resumo_escala_qualidade()
    assert resumo_escala["nota_maxima"] == sum(
        e.pontos_maximos for e in CATALOGO_ESPECIFICACOES_TAREFAS
    )
    assert resumo_escala["total_tarefas"] == len(CATALOGO_ESPECIFICACOES_TAREFAS)
    assert str(resumo_escala["nota_maxima"]) in resumo_escala["texto_resumo"]

    croqui = _criar_croqui_etapa1_completa_setor_unico()
    setor = croqui.setores_ou_grupos[0].setor.conteudo
    setor.ClearField("escaladas")
    # 10 escaladas sem grau, sem extensão, sem proteções, sem descrição e sem conquistadores
    for i in range(10):
        esc = setor.escaladas.add(uid=f"uid_hill_{i:02d}")
        esc.via_esportiva.nome = f"Via Hill {i + 1}"
        if i == 0:
            esc.via_esportiva.extensao = 25  # tem extensão, falta só proteções

    # Navegação: destino válido no setor, mas SEM estacionamento -> detalhes deve expor tem_estacionamento=False
    dest = croqui.mapa_navegacao.conteudo.destinos.add(alvo_uid=setor.uid)
    dest.localizacao.latitude = -195001000
    dest.localizacao.longitude = -435001000
    # Conflito aberto no destino para exercitar teto de conflito nos detalhes
    var = dest.variantes_conflito.add()
    var.titulo = "Nome Conflitante"

    resultado = avaliar_nota_qualidade_croqui(croqui)
    todas_tarefas = {t.id_tarefa: t for e in resultado.etapas for t in e.tarefas}
    assert set(todas_tarefas.keys()) == {e.id_tarefa for e in CATALOGO_ESPECIFICACOES_TAREFAS}

    # 1. Pendências sem truncamento em 3: todas as 10 vias sem grau aparecem com UID e alvo_mcp
    t_grau = todas_tarefas["etapa1_grau_dificuldade"]
    assert len(t_grau.pendencias) == 10
    assert [p.uid for p in t_grau.pendencias] == [f"uid_hill_{i:02d}" for i in range(10)]
    assert t_grau.pendencias[0].alvo_mcp == "uid_hill_00"
    assert t_grau.pendencias[0].campos_faltantes == ("dificuldade",)
    assert t_grau.meta_proporcao == 0.90
    assert t_grau.minimo_para_concluir == 9
    assert t_grau.faltam_para_concluir == 9
    assert t_grau.ganho_por_item_aprox > 0
    assert "aresta_alterar_em_lote" in t_grau.ferramentas_mcp

    # 2. Sub-critério extensão vs proteções detalha o campo exato faltante por via
    t_ext = todas_tarefas["etapa2_extensao_protecoes_vias"]
    assert t_ext.detalhes["vias_sem_extensao"] == 9
    assert t_ext.detalhes["vias_sem_protecoes"] == 10
    assert len(t_ext.pendencias) == 10
    assert t_ext.pendencias[0].campos_faltantes == ("quantidade_protecoes_intermediarias",)
    assert t_ext.pendencias[1].campos_faltantes == (
        "extensao",
        "quantidade_protecoes_intermediarias",
    )

    # 3. Estacionamento ausente claramente exposto nos detalhes de navegação
    t_coord_set = todas_tarefas["etapa2_coordenadas_setores"]
    assert t_coord_set.detalhes["tem_estacionamento"] is False
    assert t_coord_set.detalhes["setores_com_destino"] == 1
    assert any(p.tipo_entidade == "Estacionamento" for p in t_coord_set.pendencias)

    # 4. Conflito de navegação exposto nos detalhes
    t_trilhas = todas_tarefas["etapa2_trilhas_aproximacao"]
    assert t_trilhas.detalhes["conflitos_abertos"] == 1
    assert t_trilhas.detalhes["teto_ativo_por_conflito"] is True

    # 5. Revisão final sinalizada como requer_humano
    t_rev = todas_tarefas["etapa3_revisao_final"]
    assert t_rev.autonomia_ia == "requer_humano"
    assert "NUNCA" in t_rev.orientacao_handoff_humano


def test_etapa2_traducoes_croqui_pontuacao_proporcional_desatualizadas_e_zero_io_memoria(
    tmp_path: Path,
) -> None:
    """Valida a tarefa etapa2_traducoes_croqui (100 pts, 100% meta, desatualizada=0, memória sem disco)."""
    from editor.core.traducoes_croqui import (
        EntradaTraducao,
        SidecarTraducao,
        calcular_hash_origem,
    )

    croqui = croqui_pb2.Croqui(
        uid="CrqQualTrad001",
        id="br_mg_qt",
        nome="Serra QT",
        idioma_original="pt",
        resumo="Resumo original.",
    )
    h_ok = calcular_hash_origem("Resumo original.")

    # 1. Sem traduções -> 0 pts, 8 pendentes (8 idiomas x 1 campo)
    res0 = avaliar_nota_qualidade_croqui(croqui, traducoes_em_memoria={})
    t0 = {t.id_tarefa: t for t in res0.etapas[1].tarefas}["etapa2_traducoes_croqui"]
    assert t0.pontos_obtidos == 0
    assert t0.concluida is False
    assert t0.progresso_atual == 0
    assert t0.progresso_total == 8
    assert t0.autonomia_ia == "autonoma"
    assert t0.acoes[0].uri_contexto == "page:traducoes"

    # 2. Metade atualizada (4/8) + 1 desatualizada (não conta) -> 50 pts
    sidecars_parciais = {
        loc: SidecarTraducao(
            idioma=loc,
            entidades={
                "CrqQualTrad001": {
                    "resumo": EntradaTraducao(texto=f"Ok {loc}", hash_origem=h_ok, origem="ia")
                }
            },
        )
        for loc in ("en", "es", "fr", "de")
    }
    sidecars_parciais["it"] = SidecarTraducao(
        idioma="it",
        entidades={
            "CrqQualTrad001": {
                "resumo": EntradaTraducao(
                    texto="Vecchio", hash_origem="0000000000000000", origem="ia"
                )
            }
        },
    )
    res50 = avaliar_nota_qualidade_croqui(croqui, traducoes_em_memoria=sidecars_parciais)
    t50 = {t.id_tarefa: t for t in res50.etapas[1].tarefas}["etapa2_traducoes_croqui"]
    assert t50.pontos_obtidos == 50
    assert t50.concluida is False
    assert t50.detalhes["desatualizadas"] == 1
    assert t50.detalhes["faltando"] == 3

    # 3. 100% traduzido em memória (mesmo sem nenhum arquivo em tmp_path/i18n/) -> 100 pts e concluída
    for loc in ("it", "nl", "ja", "ar"):
        sidecars_parciais[loc] = SidecarTraducao(
            idioma=loc,
            entidades={
                "CrqQualTrad001": {
                    "resumo": EntradaTraducao(texto=f"Ok {loc}", hash_origem=h_ok, origem="humano")
                }
            },
        )
    res100 = avaliar_nota_qualidade_croqui(
        croqui, croqui_path=tmp_path, traducoes_em_memoria=sidecars_parciais
    )
    t100 = {t.id_tarefa: t for t in res100.etapas[1].tarefas}["etapa2_traducoes_croqui"]
    assert t100.pontos_obtidos == 100
    assert t100.concluida is True
    assert t100.pendencias == ()


def test_avaliador_omite_tarefas_navegacao_e_traducoes_conforme_flags_e_preserva_malha_estrada() -> (
    None
):
    """Permite omitir tarefas de Navegação e/ou Traduções ajustando nota máxima e título da Etapa 2."""
    from editor.core.avaliador_nota_qualidade import obter_resumo_escala_qualidade

    croqui = {"uid": "CrqFlags001", "id": "br_mg_flags", "nome": "Pico Flags", "resumo": "Texto"}

    # Padrão (deploy/scripts): mantém tudo ativo (9080 pts, 26 tarefas)
    escala_completa = obter_resumo_escala_qualidade()
    res_completo = avaliar_nota_qualidade_croqui(croqui)
    assert escala_completa["nota_maxima"] == 9080
    assert res_completo.nota_maxima == 9080
    assert res_completo.etapas[1].titulo == "Etapa 2: Qualidade, Navegação Offline e Segurança"
    ids_e2_completo = {t.id_tarefa for t in res_completo.etapas[1].tarefas}
    assert {
        "etapa2_coordenadas_setores",
        "etapa2_trilhas_aproximacao",
        "etapa2_traducoes_croqui",
    }.issubset(ids_e2_completo)

    # Ambas desabilitadas (padrão do Editor/MCP): omite 3 tarefas da Etapa 2 e mantém malha_estrada na Etapa 1
    escala_sem_exp = obter_resumo_escala_qualidade(incluir_navegacao=False, incluir_traducoes=False)
    res_sem_exp = avaliar_nota_qualidade_croqui(
        croqui, incluir_navegacao=False, incluir_traducoes=False
    )
    assert escala_sem_exp["nota_maxima"] == 8780
    assert escala_sem_exp["total_tarefas"] == 23
    assert res_sem_exp.nota_maxima == 8780
    assert res_sem_exp.etapas[1].titulo == "Etapa 2: Qualidade e Segurança"
    assert res_sem_exp.etapas[1].total_tarefas == 7
    assert res_sem_exp.etapas[1].pontos_maximos == 700
    ids_e1_sem_exp = {t.id_tarefa for t in res_sem_exp.etapas[0].tarefas}
    ids_e2_sem_exp = {t.id_tarefa for t in res_sem_exp.etapas[1].tarefas}
    assert "etapa1_malha_estrada_croqui" in ids_e1_sem_exp
    assert "etapa2_coordenadas_setores" not in ids_e2_sem_exp
    assert "etapa2_trilhas_aproximacao" not in ids_e2_sem_exp
    assert "etapa2_traducoes_croqui" not in ids_e2_sem_exp

    # Apenas Navegação habilitada
    res_nav = avaliar_nota_qualidade_croqui(croqui, incluir_navegacao=True, incluir_traducoes=False)
    assert res_nav.nota_maxima == 8980
    assert res_nav.etapas[1].titulo == "Etapa 2: Qualidade, Navegação Offline e Segurança"
    ids_e2_nav = {t.id_tarefa for t in res_nav.etapas[1].tarefas}
    assert {"etapa2_coordenadas_setores", "etapa2_trilhas_aproximacao"}.issubset(ids_e2_nav)
    assert "etapa2_traducoes_croqui" not in ids_e2_nav

    # Apenas Traduções habilitadas
    res_trad = avaliar_nota_qualidade_croqui(
        croqui, incluir_navegacao=False, incluir_traducoes=True
    )
    assert res_trad.nota_maxima == 8880
    assert res_trad.etapas[1].titulo == "Etapa 2: Qualidade e Segurança"
    ids_e2_trad = {t.id_tarefa for t in res_trad.etapas[1].tarefas}
    assert "etapa2_traducoes_croqui" in ids_e2_trad
    assert "etapa2_coordenadas_setores" not in ids_e2_trad
    assert "etapa2_trilhas_aproximacao" not in ids_e2_trad

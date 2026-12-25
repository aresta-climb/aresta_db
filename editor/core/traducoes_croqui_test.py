# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

from pathlib import Path

import pytest

from aresta_api.proto.generated import croqui_pb2, traducao_croqui_pb2
from editor.core.traducoes_croqui import (
    IDIOMAS_SUPORTADOS,
    NOMES_AUTONIMOS_IDIOMAS,
    TAMANHO_HASH_ORIGEM,
    EntradaTraducao,
    ErroValidacaoTraducao,
    SidecarTraducao,
    calcular_hash_origem,
    carregar_sidecar_traducao,
    carregar_todos_sidecars_disco,
    compilar_pacote_traducao,
    diagnosticar_traducoes_croqui,
    extrair_campos_traduziveis_croqui,
    extrair_uids_de_mensagem,
    idiomas_alvo_para,
    normalizar_tag_bcp47,
    obter_traducoes_orfas_ao_remover,
    podar_sidecar_traducao,
    podar_traducoes_orfas_disco,
    resolver_idioma_suportado,
    rotulo_idioma,
    salvar_sidecar_traducao,
    serializar_sidecar_traducao_yaml,
    validar_idioma_original,
    validar_integridade_markdown,
)


def _construir_croqui_completo_em_disco(tmp_path: Path) -> tuple[Path, dict]:
    """Cria um croqui real com arquivos Markdown e YAMLs externos cobrindo todas as 10 entidades."""
    croqui_dir = tmp_path / "br_mg_teste"
    croqui_dir.mkdir(parents=True)

    (croqui_dir / "regras.md").write_text(
        "---\n# SPDX-License-Identifier: ODbL-1.0\ntitulo: Regras\n---\n"
        "# Regras\n\nVeja ![Croqui da parede](imagens/parede.webp) e [Guia](https://arestaclimb.com/guia).\n",
        encoding="utf-8",
    )
    (croqui_dir / "sub_etica.md").write_text(
        "Leve seu lixo de volta.",
        encoding="utf-8",
    )
    (croqui_dir / "mapa_navegacao.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "estacionamentos:\n"
        "  - uid: EstUid00000001\n"
        "    nome: Estacionamento Principal\n"
        "    descricao: Vagas sob as árvores.\n"
        "    url_google_maps: https://maps.google.com/?q=-19,-43\n"
        "trechos:\n"
        "  - uid: TrcUid00000001\n"
        "    nome: Trilha da Crista\n"
        "  - uid: TrcUid00000002\n"
        "    nome: ''\n"
        "marcos:\n"
        "  - uid: MrcUid00000001\n"
        "    titulo: Bifurcação da Figueira\n"
        "    descricao: Pegar o ramal à esquerda.\n",
        encoding="utf-8",
    )
    (croqui_dir / "setor_ext.md").write_text(
        "---\n"
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "uid: SetUid00000001\n"
        "nome: Setor Principal\n"
        "mapas:\n"
        "  - caminho_imagem_mapa: imagens/mapa_setor.webp\n"
        "    pontos_de_interesse:\n"
        "      - uid: PoiUid00000001\n"
        "        rotulo: '1'\n"
        "        texto_visivel: Saída em reglete\n"
        "      - uid: PoiUid00000002\n"
        "        rotulo: '2'\n"
        "        texto_visivel: ''\n"
        "escaladas:\n"
        "  - uid: ViaUid00000001\n"
        "    via_esportiva:\n"
        "      nome: Rapa Nui\n"
        "      conquistadores: [Fulano]\n"
        "      descricao: Crux no teto.\n"
        "      tipo_ancoragem: Parabolt duplo\n"
        "  - uid: MovUid00000001\n"
        "    via_movel:\n"
        "      nome: Fissura Azul\n"
        "      descricao: Fissura de mãos.\n"
        "      protecoes_moveis: Camalots #0.5 a #3\n"
        "      equipamento_recomendado: 2 cordas de 60m\n"
        "      tipo_ancoragem: Móvel em platô\n"
        "  - uid: BldUid00000001\n"
        "    boulder:\n"
        "      nome: Bloco Solar\n"
        "      descricao: Sit start técnico.\n"
        "  - uid: MulUid00000001\n"
        "    via_multiplas_enfiadas:\n"
        "      nome: Paredão Sul\n"
        "      descricao: Clássica de parede.\n"
        "      protecoes_moveis: Jogo completo de nuts\n"
        "      equipamento_recomendado: 12 costuras\n"
        "      tipo_ancoragem: Duplo com corrente\n"
        "      enfiadas:\n"
        "        - uid: EnfUid00000001\n"
        "          via_esportiva:\n"
        "            nome: E1\n"
        "            descricao: Diedro inicial.\n"
        "  - uid: HglUid00000001\n"
        "    highline:\n"
        "      nome: Linha do Abismo\n"
        "      descricao: Exposição incrível.\n"
        "      descricao_acesso: Trilha curta pelo cume.\n"
        "      descricao_ancoragem: 4 chapeletas por lado.\n"
        "---\n"
        "Parede de calcário ![Setor](imagens/setor.webp)\n",
        encoding="utf-8",
    )

    dados = {
        "uid": "CrqUid00000001",
        "id": "br_mg_teste",
        "nome": "Serra Teste",
        "cidade": "Pains",
        "estado": "MG",
        "idioma_original": "pt-BR",
        "resumo": "Calcário clássico de Minas Gerais.",
        "paginas": {
            "regras": {
                "conteudo": {"caminho": "regras.md"},
                "subpaginas": [
                    {
                        "uid": "PagUid00000001",
                        "titulo": "Ética Local",
                        "subtitulo": "Mínimo impacto",
                        "conteudo": {"caminho": "sub_etica.md"},
                    }
                ],
            },
            "explorar": {
                "conteudo": {"conteudo": "Acesso pela MG-170."},
            },
            "comunidade": {
                "conteudo": {"conteudo": "Mantido pela associação local."},
            },
        },
        "mapas_gerais": {
            "conteudo": {
                "mapas": [
                    {
                        "pontos_de_interesse": [
                            {
                                "uid": "PoiGer00000001",
                                "rotulo": "A",
                                "texto_visivel": "Mirante Norte",
                            }
                        ]
                    }
                ]
            }
        },
        "mapa_navegacao": {"caminho": "mapa_navegacao.yaml"},
        "setores_ou_grupos": [
            {
                "grupo": {
                    "conteudo": {
                        "uid": "GrpUid00000001",
                        "nome": "Vale Principal",
                        "descricao": "Grupo sombreado à tarde.",
                        "setores": [
                            {"caminho": "setor_ext.md"},
                        ],
                    }
                }
            }
        ],
        "patrocinadores": [
            {
                "uid": "PatUid00000001",
                "nome": "Loja Rocha",
                "mensagem": "Apoiando a escalada sustentável.",
                "url_link": "https://lojarocha.com",
            },
            {
                "uid": "PatUid00000002",
                "nome": "Sem Mensagem",
                "mensagem": "",
            },
        ],
    }
    return croqui_dir, dados


def test_catalogo_idiomas_e_hash_origem_deterministico() -> None:
    """Valida catálogo BCP 47 de 9 idiomas, negociação hierárquica e determinismo do hash_origem entre CRLF e LF."""
    assert IDIOMAS_SUPORTADOS == ("pt-BR", "en", "es", "fr", "de", "it", "nl", "ja", "ar")
    assert set(NOMES_AUTONIMOS_IDIOMAS.keys()) == set(IDIOMAS_SUPORTADOS)
    assert rotulo_idioma("pt-BR") == "PT · Português"
    assert rotulo_idioma("ja") == "JA · 日本語"
    assert rotulo_idioma("ar") == "AR · العربية"
    assert rotulo_idioma("ca") == "CA · ca"
    assert normalizar_tag_bcp47("pt_br") == "pt-BR"
    assert normalizar_tag_bcp47("zh_hans_cn") == "zh-Hans-CN"
    assert normalizar_tag_bcp47("es-419") == "es-419"
    assert normalizar_tag_bcp47("de-DE-1996") == "de-DE-1996"
    assert normalizar_tag_bcp47("invalido!") == ""
    assert resolver_idioma_suportado("pt-BR") == "pt-BR"
    assert resolver_idioma_suportado("pt-PT") == "pt-BR"
    assert resolver_idioma_suportado("pt") == "pt-BR"
    assert resolver_idioma_suportado("en-US") == "en"
    assert resolver_idioma_suportado("ca") is None
    assert resolver_idioma_suportado("") is None

    assert idiomas_alvo_para("pt-BR") == ("en", "es", "fr", "de", "it", "nl", "ja", "ar")
    assert idiomas_alvo_para("pt-PT") == ("en", "es", "fr", "de", "it", "nl", "ja", "ar")
    assert idiomas_alvo_para("en-US") == ("pt-BR", "es", "fr", "de", "it", "nl", "ja", "ar")
    assert idiomas_alvo_para("ca") == IDIOMAS_SUPORTADOS
    assert validar_idioma_original("JA") == "ja"
    assert validar_idioma_original("pt_br") == "pt-BR"
    assert validar_idioma_original("zh-hans") == "zh-Hans"

    with pytest.raises(ErroValidacaoTraducao, match="Idioma original inválido"):
        validar_idioma_original("123_invalido")

    h_lf = calcular_hash_origem("Linha 1\nLinha 2\n")
    h_crlf = calcular_hash_origem("  Linha 1  \r\nLinha 2   \r\n  ")
    assert len(h_lf) == TAMANHO_HASH_ORIGEM == 16
    assert h_lf == h_crlf


def test_extrair_campos_traduziveis_cobre_matriz_canonica_e_preserva_nomes_proprios(
    tmp_path: Path,
) -> None:
    """Valida extração de todas as 10 entidades da matriz canônica, excluindo nomes próprios/vazios."""
    croqui_dir, dados = _construir_croqui_completo_em_disco(tmp_path)
    campos = extrair_campos_traduziveis_croqui(dados, croqui_path=croqui_dir)
    chaves = {(c.uid, c.campo): c for c in campos}

    # Croqui
    assert ("CrqUid00000001", "resumo") in chaves
    assert ("CrqUid00000001", "paginas.regras.conteudo") in chaves
    assert ("CrqUid00000001", "paginas.explorar.conteudo") in chaves
    assert ("CrqUid00000001", "paginas.comunidade.conteudo") in chaves
    assert chaves[("CrqUid00000001", "paginas.regras.conteudo")].aplica_tabela_imagens is True
    assert (
        "titulo: Regras" not in chaves[("CrqUid00000001", "paginas.regras.conteudo")].texto_original
    )
    # Nomes próprios preservados
    assert ("CrqUid00000001", "nome") not in chaves
    assert ("GrpUid00000001", "nome") not in chaves
    assert ("SetUid00000001", "nome") not in chaves
    assert ("ViaUid00000001", "nome") not in chaves
    assert ("PatUid00000001", "nome") not in chaves

    # PaginaTexto, Grupo, Setor
    assert ("PagUid00000001", "titulo") in chaves
    assert ("PagUid00000001", "subtitulo") in chaves
    assert ("PagUid00000001", "conteudo") in chaves
    assert chaves[("PagUid00000001", "conteudo")].aplica_tabela_imagens is True
    assert ("GrpUid00000001", "descricao") in chaves
    assert chaves[("GrpUid00000001", "descricao")].aplica_tabela_imagens is True
    assert ("SetUid00000001", "descricao") in chaves
    assert chaves[("SetUid00000001", "descricao")].aplica_tabela_imagens is True

    # Escaladas + enfiadas
    assert ("ViaUid00000001", "descricao") in chaves
    assert ("ViaUid00000001", "tipo_ancoragem") in chaves
    assert ("MovUid00000001", "protecoes_moveis") in chaves
    assert ("MovUid00000001", "equipamento_recomendado") in chaves
    assert ("BldUid00000001", "descricao") in chaves
    assert ("MulUid00000001", "descricao") in chaves
    assert ("EnfUid00000001", "descricao") in chaves
    assert ("HglUid00000001", "descricao_acesso") in chaves
    assert ("HglUid00000001", "descricao_ancoragem") in chaves

    # POIs, Navegação e Patrocinador (somente não vazios)
    assert ("PoiGer00000001", "texto_visivel") in chaves
    assert ("PoiUid00000001", "texto_visivel") in chaves
    assert ("PoiUid00000002", "texto_visivel") not in chaves
    assert ("EstUid00000001", "nome") in chaves
    assert ("EstUid00000001", "descricao") in chaves
    assert ("TrcUid00000001", "nome") in chaves
    assert ("TrcUid00000002", "nome") not in chaves
    assert ("MrcUid00000001", "titulo") in chaves
    assert ("MrcUid00000001", "descricao") in chaves
    assert ("PatUid00000001", "mensagem") in chaves
    assert ("PatUid00000002", "mensagem") not in chaves


def test_extrair_campos_traduziveis_aceita_protobuf_croqui_direto(tmp_path: Path) -> None:
    """Valida a projeção Protobuf direta (sem MessageToDict) cobrindo todas as 10 entidades e ReadOnlyProxy."""
    from editor.models.readonly_proxy import ReadOnlyProxy

    croqui = croqui_pb2.Croqui(
        uid="CrqPb000000001",
        nome="Pico Direto",
        idioma_original="pt-BR",
        resumo="Resumo via Protobuf.",
    )
    # Páginas: conteudo, caminho e vazio
    croqui.paginas.regras.conteudo.conteudo = "Regras base."
    sub1 = croqui.paginas.regras.subpaginas.add(
        uid="PagPb000000001", titulo="Sub 1", subtitulo="Subt 1"
    )
    sub1.conteudo.caminho = "sub1.md"
    croqui.paginas.explorar.conteudo.Clear()
    croqui.paginas.comunidade.subpaginas.add(uid="PagPb000000002", titulo="Sub sem conteudo")
    (tmp_path / "sub1.md").write_text("Conteudo sub1.", encoding="utf-8")

    # Mapas gerais (conteudo e caminho em outro croqui)
    mg_poi = croqui.mapas_gerais.conteudo.mapas.add().pontos_de_interesse.add(
        uid="PoiMgPb0000001", texto_visivel="Acesso Norte"
    )
    assert mg_poi.uid == "PoiMgPb0000001"

    # Grupo + Setor + 5 modalidades + enfiada + mapa de escalada
    sg_g = croqui.setores_ou_grupos.add()
    g = sg_g.grupo.conteudo
    g.uid = "GrpPb000000001"
    g.nome = "Grupo PB"
    g.descricao = "Desc grupo."
    s_filho = g.setores.add().conteudo
    s_filho.uid = "SetPb000000001"
    s_filho.nome = "Setor PB"
    s_filho.descricao = "Desc setor."

    e1 = s_filho.escaladas.add(uid="ViaPb000000001")
    e1.via_esportiva.nome = "Esportiva PB"
    e1.via_esportiva.descricao = "Desc esp"
    e1.via_esportiva.tipo_ancoragem = "Duplo"
    e1.mapas.add().pontos_de_interesse.add(uid="PoiEscPb000001", texto_visivel="Crux")

    e2 = s_filho.escaladas.add(uid="MovPb000000001")
    e2.via_movel.nome = "Movel PB"
    e2.via_movel.protecoes_moveis = "Friends"

    e3 = s_filho.escaladas.add(uid="BldPb000000001")
    e3.boulder.nome = "Boulder PB"
    e3.boulder.descricao = "Sit start"

    e4 = s_filho.escaladas.add(uid="MulPb000000001")
    e4.via_multiplas_enfiadas.nome = "Multi PB"
    e4.via_multiplas_enfiadas.equipamento_recomendado = "2 cordas"
    enf = e4.via_multiplas_enfiadas.enfiadas.add(uid="EnfPb000000001")
    enf.via_esportiva.nome = "E1"
    enf.via_esportiva.descricao = "Diedro"

    e5 = s_filho.escaladas.add(uid="HglPb000000001")
    e5.highline.nome = "High PB"
    e5.highline.descricao_acesso = "Trilha curta"

    # Setor vazio e caminho externo
    sg_s_cam = croqui.setores_ou_grupos.add()
    sg_s_cam.setor.caminho = "setor_ext_pb.md"
    (tmp_path / "setor_ext_pb.md").write_text(
        "---\nuid: SetExtPb000001\nnome: Ext\n---\nCorpo ext.", encoding="utf-8"
    )
    sg_s_vazio = croqui.setores_ou_grupos.add()
    sg_s_vazio.setor.Clear()
    sg_g_cam = croqui.setores_ou_grupos.add()
    sg_g_cam.grupo.caminho = "grupo_ext_pb.md"
    (tmp_path / "grupo_ext_pb.md").write_text(
        "---\nuid: GrpExtPb000001\nnome: GExt\n---\nCorpo gext.", encoding="utf-8"
    )

    # Navegação (conteudo) e patrocinador
    croqui.mapa_navegacao.conteudo.estacionamentos.add(
        uid="EstPb000000001", nome="Est PB", descricao="Vagas"
    )
    croqui.mapa_navegacao.conteudo.trechos.add(uid="TrcPb000000001", nome="Trilha PB")
    croqui.mapa_navegacao.conteudo.marcos.add(uid="MrcPb000000001", titulo="Água", descricao="Bica")
    croqui.patrocinadores.add(uid="PatPb000000001", nome="Apoiador", mensagem="Obrigado!")

    campos = extrair_campos_traduziveis_croqui(ReadOnlyProxy(croqui), croqui_path=tmp_path)
    chaves = {(c.uid, c.campo) for c in campos}
    assert ("CrqPb000000001", "resumo") in chaves
    assert ("CrqPb000000001", "paginas.regras.conteudo") in chaves
    assert ("PagPb000000001", "conteudo") in chaves
    assert ("PagPb000000002", "titulo") in chaves
    assert ("PoiMgPb0000001", "texto_visivel") in chaves
    assert ("GrpPb000000001", "descricao") in chaves
    assert ("SetPb000000001", "descricao") in chaves
    assert ("ViaPb000000001", "tipo_ancoragem") in chaves
    assert ("PoiEscPb000001", "texto_visivel") in chaves
    assert ("MovPb000000001", "protecoes_moveis") in chaves
    assert ("BldPb000000001", "descricao") in chaves
    assert ("MulPb000000001", "equipamento_recomendado") in chaves
    assert ("EnfPb000000001", "descricao") in chaves
    assert ("HglPb000000001", "descricao_acesso") in chaves
    assert ("SetExtPb000001", "descricao") in chaves
    assert ("GrpExtPb000001", "descricao") in chaves
    assert ("EstPb000000001", "nome") in chaves
    assert ("TrcPb000000001", "nome") in chaves
    assert ("MrcPb000000001", "descricao") in chaves
    assert ("PatPb000000001", "mensagem") in chaves

    # Também cobre mapas_gerais e mapa_navegacao via `caminho` em Protobuf
    croqui_cam = croqui_pb2.Croqui(uid="CrqCam00000001", idioma_original="pt-BR")
    croqui_cam.mapas_gerais.caminho = "mg_cam.md"
    croqui_cam.mapa_navegacao.caminho = "nav_cam.yaml"
    (tmp_path / "mg_cam.md").write_text(
        "---\nmapas:\n  - pontos_de_interesse:\n      - uid: PoiCam00000001\n        texto_visivel: Sul\n---\n",
        encoding="utf-8",
    )
    (tmp_path / "nav_cam.yaml").write_text(
        "trechos:\n  - uid: TrcCam00000001\n    nome: Atalho\n",
        encoding="utf-8",
    )
    campos_cam = extrair_campos_traduziveis_croqui(croqui_cam, croqui_path=tmp_path)
    assert {(c.uid, c.campo) for c in campos_cam} == {
        ("PoiCam00000001", "texto_visivel"),
        ("TrcCam00000001", "nome"),
    }


def test_validar_integridade_markdown_detecta_links_imagens_e_ignora_blocos_codigo() -> None:
    """Valida preservação estrita de imagens/URLs (inclusive com parênteses balanceados) ignorando código."""
    orig = (
        "Veja ![Legenda PT](imagens/parede.webp) e "
        '[Wiki](https://en.wikipedia.org/wiki/Rock_(climbing) "Titulo").\n'
        "Ignorar `[fake](https://ignorado.com)` e:\n"
        "```\n![fake](imagens/code.webp)\n```\n"
    )
    trad_ok = (
        "See ![Caption EN](imagens/parede.webp) and "
        '[Wiki EN](https://en.wikipedia.org/wiki/Rock_(climbing) "Title").\n'
        "Keep `[x](https://outro-codigo.com)`.\n"
    )
    validar_integridade_markdown(orig, trad_ok)

    # Imagem alterada pela IA -> erro fail-fast
    with pytest.raises(ErroValidacaoTraducao, match="imagens"):
        validar_integridade_markdown(
            orig,
            "See ![Caption EN](imagens/alterada.webp) and "
            "[Wiki](https://en.wikipedia.org/wiki/Rock_(climbing)).",
        )

    # Link omitido pela IA -> erro fail-fast
    with pytest.raises(ErroValidacaoTraducao, match="links"):
        validar_integridade_markdown(
            orig,
            "See ![Caption EN](imagens/parede.webp) without link.",
        )


def test_sidecar_yaml_salvar_carregar_spdx_e_validacoes_fail_fast(tmp_path: Path) -> None:
    """Valida round-trip YAML com cabeçalho SPDX ODbL-1.0 e rejeições fail-fast de schema inválido."""
    h_resumo = calcular_hash_origem("Resumo original")
    sidecar = SidecarTraducao(
        idioma="ja",
        entidades={
            "CrqUid00000001": {
                "resumo": EntradaTraducao(
                    texto="日本語の要約",
                    hash_origem=h_resumo,
                    origem="humano",
                )
            }
        },
    )
    arq = tmp_path / "i18n" / "ja.yaml"
    salvar_sidecar_traducao(arq, sidecar)

    conteudo = arq.read_text(encoding="utf-8")
    assert conteudo.startswith("# SPDX-License-Identifier: ODbL-1.0\n")
    assert conteudo == serializar_sidecar_traducao_yaml(sidecar)

    carregado = carregar_sidecar_traducao(arq, idioma_esperado="ja", idioma_original="pt-BR")
    assert carregado == sidecar

    # Erros fail-fast de schema
    casos_invalidos = [
        ("yaml malformado", "idioma: [nao_fecha\n", "ja", "pt-BR"),
        ("nao dict", "- item\n", "ja", "pt-BR"),
        ("chave desconhecida", "idioma: ja\nextra: 1\nentidades: {}\n", "ja", "pt-BR"),
        ("idioma invalido", "idioma: zz\nentidades: {}\n", None, "pt-BR"),
        ("idioma diverge do arquivo", "idioma: en\nentidades: {}\n", "ja", "pt-BR"),
        ("idioma igual original", "idioma: pt-BR\nentidades: {}\n", "pt-BR", "pt-BR"),
        ("idioma equivalente original", "idioma: pt-BR\nentidades: {}\n", "pt-BR", "pt-PT"),
        ("entidades nao dict", "idioma: ja\nentidades: []\n", "ja", "pt-BR"),
        ("uid campos nao dict", "idioma: ja\nentidades:\n  U1: texto\n", "ja", "pt-BR"),
        ("entrada nao dict", "idioma: ja\nentidades:\n  U1:\n    resumo: x\n", "ja", "pt-BR"),
        (
            "chave extra entrada",
            f"idioma: ja\nentidades:\n  U1:\n    resumo:\n      texto: ok\n      hash_origem: '{h_resumo}'\n      origem: ia\n      extra: 1\n",
            "ja",
            "pt-BR",
        ),
        (
            "texto vazio",
            f"idioma: ja\nentidades:\n  U1:\n    resumo:\n      texto: '   '\n      hash_origem: '{h_resumo}'\n      origem: ia\n",
            "ja",
            "pt-BR",
        ),
        (
            "origem invalida",
            f"idioma: ja\nentidades:\n  U1:\n    resumo:\n      texto: ok\n      hash_origem: '{h_resumo}'\n      origem: robo\n",
            "ja",
            "pt-BR",
        ),
        (
            "hash invalido",
            "idioma: ja\nentidades:\n  U1:\n    resumo:\n      texto: ok\n      hash_origem: 'zzz'\n      origem: ia\n",
            "ja",
            "pt-BR",
        ),
    ]
    for nome_caso, raw_yaml, id_esp, id_orig in casos_invalidos:
        arq_inv = tmp_path / f"inv_{nome_caso.replace(' ', '_')}.yaml"
        arq_inv.write_text(raw_yaml, encoding="utf-8")
        with pytest.raises(ErroValidacaoTraducao):
            carregar_sidecar_traducao(arq_inv, idioma_esperado=id_esp, idioma_original=id_orig)

    # Carregamento de pasta i18n do disco rejeita nome de arquivo fora do catálogo
    (tmp_path / "i18n" / "xx.yaml").write_text("idioma: xx\nentidades: {}\n", encoding="utf-8")
    with pytest.raises(ErroValidacaoTraducao, match="não suportado"):
        carregar_todos_sidecars_disco(tmp_path, idioma_original="pt-BR")


def test_compilar_pacote_traducao_aplica_tabela_imagens_marca_desatualizada_e_ignora_orfaos(
    tmp_path: Path,
) -> None:
    """Valida compilação para PacoteTraducaoCroqui (com tabela de imagens, desatualizada e poda de órfãos)."""
    croqui_dir, dados = _construir_croqui_completo_em_disco(tmp_path)
    campos = extrair_campos_traduziveis_croqui(dados, croqui_path=croqui_dir)
    por_chave = {(c.uid, c.campo): c for c in campos}

    campo_regras = por_chave[("CrqUid00000001", "paginas.regras.conteudo")]
    campo_resumo = por_chave[("CrqUid00000001", "resumo")]

    sidecar = SidecarTraducao(
        idioma="en",
        entidades={
            "CrqUid00000001": {
                "paginas.regras.conteudo": EntradaTraducao(
                    texto="# Rules\n\nSee ![Wall topo](imagens/parede.webp) and [Guide](https://arestaclimb.com/guia).",
                    hash_origem=campo_regras.hash_origem,
                    origem="humano",
                ),
                "resumo": EntradaTraducao(
                    texto="Old English summary.",
                    hash_origem="0000000000000000",
                    origem="ia",
                ),
            }
        },
    )

    pacote = compilar_pacote_traducao(
        croqui_uid="CrqUid00000001",
        idioma_original="pt-BR",
        campos_originais=campos,
        sidecar=sidecar,
    )
    assert pacote.croqui_uid == "CrqUid00000001"
    assert pacote.idioma == "en"
    assert pacote.idioma_original == "pt-BR"
    assert (
        pacote.precomputados.origem_geral
        == traducao_croqui_pb2.OrigemTraducaoPacote.MISTA_IA_E_HUMANA
    )
    assert pacote.precomputados.contem_traducao_desatualizada is True
    assert pacote.precomputados.total_campos_traduzidos == 2
    assert pacote.precomputados.total_campos_desatualizados == 1

    c_regras = pacote.entidades["CrqUid00000001"].campos["paginas.regras.conteudo"]
    # Legenda traduzida convertida em tabela Markdown igual ao compilar_croqui
    assert "| ![Wall topo](imagens/parede.webp) |" in c_regras
    assert "| *Wall topo* |" in c_regras

    c_resumo = pacote.entidades["CrqUid00000001"].campos["resumo"]
    assert c_resumo == "Old English summary."

    # Pacote 100% humano e em dia
    pacote_hum = compilar_pacote_traducao(
        croqui_uid="CrqUid00000001",
        idioma_original="pt-BR",
        campos_originais=campos,
        sidecar=SidecarTraducao(
            idioma="en",
            entidades={
                "CrqUid00000001": {
                    "resumo": EntradaTraducao(
                        texto="Human summary.",
                        hash_origem=campo_resumo.hash_origem,
                        origem="humano",
                    )
                }
            },
        ),
    )
    assert (
        pacote_hum.precomputados.origem_geral
        == traducao_croqui_pb2.OrigemTraducaoPacote.TOTALMENTE_HUMANA
    )
    assert pacote_hum.precomputados.contem_traducao_desatualizada is False

    # Pacote 100% IA e em dia
    pacote_ia = compilar_pacote_traducao(
        croqui_uid="CrqUid00000001",
        idioma_original="pt-BR",
        campos_originais=campos,
        sidecar=SidecarTraducao(
            idioma="en",
            entidades={
                "CrqUid00000001": {
                    "resumo": EntradaTraducao(
                        texto="AI summary.",
                        hash_origem=campo_resumo.hash_origem,
                        origem="ia",
                    )
                }
            },
        ),
    )
    assert (
        pacote_ia.precomputados.origem_geral
        == traducao_croqui_pb2.OrigemTraducaoPacote.TOTALMENTE_IA
    )

    # Pacote vazio (INDEFINIDO)
    pacote_vazio = compilar_pacote_traducao(
        croqui_uid="CrqUid00000001",
        idioma_original="pt-BR",
        campos_originais=campos,
        sidecar=SidecarTraducao(idioma="en", entidades={}),
    )
    assert (
        pacote_vazio.precomputados.origem_geral
        == traducao_croqui_pb2.OrigemTraducaoPacote.INDEFINIDO
    )
    assert pacote_vazio.precomputados.total_campos_traduzidos == 0

    # Entradas órfãs são ignoradas silenciosamente no build sem falhar a compilação
    sidecar_orfao = SidecarTraducao(
        idioma="en",
        entidades={
            "UidInexistente": {
                "descricao": EntradaTraducao(
                    texto="Orphan", hash_origem=campo_resumo.hash_origem, origem="ia"
                )
            }
        },
    )
    pacote_so_orfao = compilar_pacote_traducao(
        croqui_uid="CrqUid00000001",
        idioma_original="pt-BR",
        campos_originais=campos,
        sidecar=sidecar_orfao,
    )
    assert len(pacote_so_orfao.entidades) == 0
    assert pacote_so_orfao.precomputados.total_campos_traduzidos == 0
    assert (
        pacote_so_orfao.precomputados.origem_geral
        == traducao_croqui_pb2.OrigemTraducaoPacote.INDEFINIDO
    )


def test_diagnosticar_traducoes_croqui_em_memoria_e_orfas(tmp_path: Path) -> None:
    """Valida diagnóstico unificado: em dia, desatualizada (com referência anterior), faltando e órfãs."""
    dados = {
        "uid": "CrqDiag0000001",
        "idioma_original": "pt-BR",
        "resumo": "Texto atualizado.",
    }
    h_atual = calcular_hash_origem("Texto atualizado.")
    sidecars_mem = {
        "en": SidecarTraducao(
            idioma="en",
            entidades={
                "CrqDiag0000001": {
                    "resumo": EntradaTraducao(
                        texto="Updated text.", hash_origem=h_atual, origem="humano"
                    )
                },
                "UidOrfao000001": {
                    "descricao": EntradaTraducao(texto="Orphan", hash_origem=h_atual, origem="ia")
                },
            },
        ),
        "ja": SidecarTraducao(
            idioma="ja",
            entidades={
                "CrqDiag0000001": {
                    "resumo": EntradaTraducao(
                        texto="古い翻訳", hash_origem="1111111111111111", origem="humano"
                    )
                }
            },
        ),
    }

    rel = diagnosticar_traducoes_croqui(dados, traducoes_em_memoria=sidecars_mem)
    assert rel.idioma_original == "pt-BR"
    assert rel.total_campos == 1
    assert rel.total_esperado == 8
    assert rel.atualizados == 1
    assert rel.desatualizados == 1
    assert rel.faltando == 6
    assert rel.chaves_orfas == (("en", "UidOrfao000001", "descricao"),)

    por_idioma = {item.idioma: item for item in rel.itens}
    assert por_idioma["en"].status == "humano"
    assert por_idioma["ja"].status == "desatualizada"
    assert por_idioma["ja"].traducao_anterior == "古い翻訳"
    assert por_idioma["ja"].origem_anterior == "humano"
    assert por_idioma["ar"].status == "faltando"
    assert por_idioma["ar"].traducao_anterior == ""


def test_casos_borda_cache_md_markdown_tabela_orfaos_e_leitura_disco(tmp_path: Path) -> None:
    """Cobre cache_md (tupla e string), ângulo <url>, imagem já em tabela, órfãos opcionais e leitura do disco."""
    # Markdown com [colchete solto], (parêntese não fechado) e <https://...>
    orig_md = "Nota [solta] e [quebrado](https://sem-fechar e [ok](<https://arestaclimb.com>)."
    validar_integridade_markdown(
        orig_md, "Note [loose] and [broken](https://x and [ok](<https://arestaclimb.com>)."
    )

    # Extração usando cache_md (tupla CacheMd e string bruta), seção ausente, setor raiz e arquivos edge-case
    (tmp_path / "setor_sem_fm.md").write_text("Sem frontmatter válido", encoding="utf-8")
    (tmp_path / "yaml_lista.yaml").write_text("- item1\n- item2\n", encoding="utf-8")
    dados_cache = {
        "uid": "CrqCache000001",
        "idioma_original": "pt-BR",
        "paginas": {
            "regras": {
                "conteudo": {"caminho": "a.md"},
                "subpaginas": [
                    {"uid": "SubSemConteudo", "titulo": "Sem corpo"},
                    {"uid": "SubFaltante", "conteudo": {"caminho": "inexistente.md"}},
                ],
            },
            "explorar": {"conteudo": {"caminho": "b.md"}},
        },
        "mapas_gerais": {"caminho": "nao_existe.yaml"},
        "mapa_navegacao": {"caminho": "yaml_lista.yaml"},
        "setores_ou_grupos": [
            {"setor": {"caminho": "setor_cache_tupla.md"}},
            {"setor": {"caminho": "setor_cache_str.md"}},
            {"setor": {"caminho": "setor_sem_fm.md"}},
            {"setor": {"caminho": ""}},
        ],
    }
    campos = extrair_campos_traduziveis_croqui(
        dados_cache,
        croqui_path=tmp_path,
        cache_md={
            "a.md": (None, "| ![Já em tabela](imagens/t.webp) |"),
            "b.md": "---\ntitulo: B\n---\nCorpo B",
            "setor_cache_tupla.md": (
                {"uid": "SetCache100001", "nome": "Setor Cache 1"},
                "Corpo tupla",
            ),
            "setor_cache_str.md": "---\nuid: SetCache200001\nnome: Setor Cache 2\n---\nCorpo str",
        },
    )
    por_chave = {(c.uid, c.campo): c for c in campos}
    assert (
        por_chave[("CrqCache000001", "paginas.regras.conteudo")].texto_original
        == "| ![Já em tabela](imagens/t.webp) |"
    )
    assert por_chave[("CrqCache000001", "paginas.explorar.conteudo")].texto_original == "Corpo B"
    assert por_chave[("SetCache100001", "descricao")].texto_original == "Corpo tupla"
    assert por_chave[("SetCache200001", "descricao")].texto_original == "Corpo str"
    assert ("CrqCache000001", "paginas.comunidade.conteudo") not in por_chave

    # Sem croqui_path e sem cache_md para arquivo externo retorna vazio sem falhar
    assert (
        extrair_campos_traduziveis_croqui(
            {"uid": "CrqSemPath0001", "setores_ou_grupos": [{"setor": {"caminho": "x.md"}}]}
        )
        == []
    )

    # Compilação preservando imagem já envolta em tabela e ignorando órfão automaticamente
    sidecar_en = SidecarTraducao(
        idioma="en",
        entidades={
            "CrqCache000001": {
                "paginas.regras.conteudo": EntradaTraducao(
                    texto="| ![Already tabled](imagens/t.webp) |",
                    hash_origem=por_chave[
                        ("CrqCache000001", "paginas.regras.conteudo")
                    ].hash_origem,
                    origem="humano",
                )
            },
            "VazioUid": {},
            "OrfaoUid": {
                "resumo": EntradaTraducao(
                    texto="Ignorado",
                    hash_origem=por_chave[
                        ("CrqCache000001", "paginas.regras.conteudo")
                    ].hash_origem,
                    origem="ia",
                )
            },
        },
    )
    assert "VazioUid" not in serializar_sidecar_traducao_yaml(sidecar_en)

    pacote = compilar_pacote_traducao(
        croqui_uid="CrqCache000001",
        idioma_original="pt-BR",
        campos_originais=campos,
        sidecar=sidecar_en,
    )
    assert (
        pacote.entidades["CrqCache000001"].campos["paginas.regras.conteudo"]
        == "| ![Already tabled](imagens/t.webp) |"
    )
    assert "OrfaoUid" not in pacote.entidades

    with pytest.raises(ErroValidacaoTraducao, match="não pode coincidir"):
        compilar_pacote_traducao(
            croqui_uid="CrqCache000001",
            idioma_original="pt-BR",
            campos_originais=campos,
            sidecar=SidecarTraducao(idioma="pt-BR", entidades={}),
        )

    # Pasta sem i18n/ e diagnóstico lendo direto do disco
    assert carregar_todos_sidecars_disco(tmp_path, idioma_original="pt-BR") == {}
    salvar_sidecar_traducao(tmp_path / "i18n" / "en.yaml", sidecar_en)
    rel_disco = diagnosticar_traducoes_croqui(
        dados_cache,
        croqui_path=tmp_path,
        cache_md={
            "a.md": (None, "| ![Já em tabela](imagens/t.webp) |"),
            "b.md": "---\ntitulo: B\n---\nCorpo B",
        },
    )
    assert rel_disco.atualizados == 1
    assert ("en", "OrfaoUid", "resumo") in rel_disco.chaves_orfas

    # Diagnóstico sem disco e sem memória
    rel_vazio = diagnosticar_traducoes_croqui({"uid": "CrqSem00000001", "resumo": "Oi"})
    assert rel_vazio.faltando == 8


def test_extrair_uids_de_mensagem_e_obter_traducoes_orfas_ao_remover() -> None:
    """Valida extração recursiva de UIDs e cálculo de traduções órfãs com e sem substituto."""
    from editor.models.readonly_proxy import ReadOnlyProxy

    croqui = croqui_pb2.Croqui(uid="CrqRaiz0000001", idioma_original="pt-BR", resumo="Resumo")
    elem = croqui.setores_ou_grupos.add()
    setor = elem.setor.conteudo
    setor.uid = "SetorA00000001"
    setor.nome = "Setor A"
    esc = setor.escaladas.add()
    esc.uid = "EscMulti000001"
    esc.via_multiplas_enfiadas.nome = "Via Longa"
    enf1 = esc.via_multiplas_enfiadas.enfiadas.add()
    enf1.uid = "Enf01000000001"
    enf1.via_esportiva.descricao = "Primeira enfiada"
    enf2 = esc.via_multiplas_enfiadas.enfiadas.add()
    enf2.uid = "   "

    est = croqui.mapa_navegacao.conteudo.estacionamentos.add()
    est.uid = "Estac000000001"
    est.nome = "Estacionamento"
    marco = croqui.mapa_navegacao.conteudo.marcos.add()
    marco.uid = "Marco000000001"
    marco.titulo = "Bifurcação"

    # Extração recursiva incluindo ReadOnlyProxy, None e objeto não-Protobuf
    assert extrair_uids_de_mensagem(None) == []
    assert extrair_uids_de_mensagem("texto_simples") == []
    uids_raiz = extrair_uids_de_mensagem(ReadOnlyProxy(croqui))
    assert sorted(uids_raiz) == sorted(
        [
            "CrqRaiz0000001",
            "SetorA00000001",
            "EscMulti000001",
            "Enf01000000001",
            "Estac000000001",
            "Marco000000001",
        ]
    )

    h = calcular_hash_origem("x")
    traducoes_mem = {
        "en": SidecarTraducao(
            idioma="en",
            entidades={
                "CrqRaiz0000001": {
                    "resumo": EntradaTraducao(texto="Summary", hash_origem=h, origem="humano")
                },
                "SetorA00000001": {
                    "descricao": EntradaTraducao(texto="Sector A", hash_origem=h, origem="ia")
                },
                "Enf01000000001": {
                    "descricao": EntradaTraducao(texto="Pitch 1", hash_origem=h, origem="humano")
                },
                "Estac000000001": {
                    "nome": EntradaTraducao(texto="Parking", hash_origem=h, origem="ia")
                },
                "Marco000000001": {
                    "titulo": EntradaTraducao(texto="Fork", hash_origem=h, origem="ia")
                },
            },
        ),
        "es": SidecarTraducao(
            idioma="es",
            entidades={
                "SetorA00000001": {
                    "descricao": EntradaTraducao(texto="Sector A es", hash_origem=h, origem="ia")
                }
            },
        ),
    }

    # Entradas vazias/nulas ou item sem UID retornam dicionário vazio
    assert obter_traducoes_orfas_ao_remover(None, elem, traducoes_mem) == {}
    assert obter_traducoes_orfas_ao_remover(croqui, None, traducoes_mem) == {}
    assert obter_traducoes_orfas_ao_remover(croqui, elem, {}) == {}
    assert obter_traducoes_orfas_ao_remover(croqui, croqui_pb2.Escalada(), traducoes_mem) == {}

    # Remover o setor captura suas traduções e da enfiada filha em todos os idiomas, preservando raiz
    orfas_setor = obter_traducoes_orfas_ao_remover(ReadOnlyProxy(croqui), elem, traducoes_mem)
    assert orfas_setor == {
        "en": {
            "Enf01000000001": {
                "descricao": {"texto": "Pitch 1", "hash_origem": h, "origem": "humano"}
            },
            "SetorA00000001": {
                "descricao": {"texto": "Sector A", "hash_origem": h, "origem": "ia"}
            },
        },
        "es": {
            "SetorA00000001": {
                "descricao": {"texto": "Sector A es", "hash_origem": h, "origem": "ia"}
            }
        },
    }

    # Substituir mapa_navegacao preservando Estac000000001 poda apenas Marco000000001
    mapa_substituto = croqui_pb2.ArquivoMapaNavegacao()
    est_keep = mapa_substituto.conteudo.estacionamentos.add()
    est_keep.uid = "Estac000000001"
    orfas_mapa = obter_traducoes_orfas_ao_remover(
        croqui,
        croqui.mapa_navegacao,
        traducoes_mem,
        item_substituto=mapa_substituto,
    )
    assert orfas_mapa == {
        "en": {"Marco000000001": {"titulo": {"texto": "Fork", "hash_origem": h, "origem": "ia"}}}
    }

    # Item cujos UIDs todos continuam presentes (ou sem tradução) retorna vazio
    orfas_preservadas = obter_traducoes_orfas_ao_remover(
        croqui,
        croqui.mapa_navegacao,
        traducoes_mem,
        item_substituto=croqui.mapa_navegacao,
    )
    assert orfas_preservadas == {}

    esc_sem_trad = croqui_pb2.Escalada(uid="EscSemTrad0001")
    assert obter_traducoes_orfas_ao_remover(croqui, esc_sem_trad, traducoes_mem) == {}


def test_podar_sidecar_traducao_e_podar_traducoes_orfas_disco(tmp_path: Path) -> None:
    """Valida poda pura em memória e poda idempotente em disco (incluindo remoção de arquivo/pasta vazia e modo RAM)."""
    h = calcular_hash_origem("Resumo válido")
    sidecar_misto = SidecarTraducao(
        idioma="en",
        entidades={
            "Crq00000000001": {
                "resumo": EntradaTraducao(texto="Valid summary", hash_origem=h, origem="humano"),
                "campo_orfao": EntradaTraducao(texto="Drop field", hash_origem=h, origem="ia"),
            },
            "UidOrfao000001": {
                "descricao": EntradaTraducao(texto="Drop entity", hash_origem=h, origem="ia")
            },
        },
    )
    podado, qtd = podar_sidecar_traducao(sidecar_misto, [("Crq00000000001", "resumo")])
    assert qtd == 2
    assert podado is not None
    assert list(podado.entidades.keys()) == ["Crq00000000001"]
    assert list(podado.entidades["Crq00000000001"].keys()) == ["resumo"]

    podado_vazio, qtd_vazio = podar_sidecar_traducao(sidecar_misto, set())
    assert podado_vazio is None
    assert qtd_vazio == 3

    # Sem pasta i18n/ ou com pasta i18n/ vazia retorna False
    campos_orig = extrair_campos_traduziveis_croqui(
        {"uid": "Crq00000000001", "idioma_original": "pt-BR", "resumo": "Resumo válido"}
    )
    assert podar_traducoes_orfas_disco(tmp_path, campos_orig, idioma_original="pt-BR") is False
    (tmp_path / "i18n").mkdir()
    assert podar_traducoes_orfas_disco(tmp_path, campos_orig, idioma_original="pt-BR") is False

    # Modo RAM (persistir_no_disco=False) sinaliza True sem alterar disco
    arq_en = tmp_path / "i18n" / "en.yaml"
    arq_fr = tmp_path / "i18n" / "fr.yaml"
    arq_es = tmp_path / "i18n" / "es.yaml"
    salvar_sidecar_traducao(arq_en, sidecar_misto)
    salvar_sidecar_traducao(
        arq_fr,
        SidecarTraducao(
            idioma="fr",
            entidades={
                "UidOrfao000001": {
                    "descricao": EntradaTraducao(texto="Orphelin", hash_origem=h, origem="ia")
                }
            },
        ),
    )
    salvar_sidecar_traducao(
        arq_es,
        SidecarTraducao(
            idioma="es",
            entidades={
                "Crq00000000001": {
                    "resumo": EntradaTraducao(
                        texto="Resumen válido", hash_origem=h, origem="humano"
                    )
                }
            },
        ),
    )
    conteudo_en_antes = arq_en.read_text(encoding="utf-8")
    assert (
        podar_traducoes_orfas_disco(
            tmp_path, campos_orig, idioma_original="pt-BR", persistir_no_disco=False
        )
        is True
    )
    assert arq_en.read_text(encoding="utf-8") == conteudo_en_antes
    assert arq_fr.exists()

    # Modo disco poda en.yaml, exclui fr.yaml (ficou vazio) e mantém es.yaml intacto; 2ª rodada é idempotente
    assert (
        podar_traducoes_orfas_disco(
            tmp_path, campos_orig, idioma_original="pt-BR", persistir_no_disco=True
        )
        is True
    )
    assert not arq_fr.exists()
    assert arq_en.exists()
    assert arq_es.exists()
    en_recarregado = carregar_sidecar_traducao(
        arq_en, idioma_esperado="en", idioma_original="pt-BR"
    )
    assert list(en_recarregado.entidades.keys()) == ["Crq00000000001"]
    assert list(en_recarregado.entidades["Crq00000000001"].keys()) == ["resumo"]
    assert (
        podar_traducoes_orfas_disco(
            tmp_path, campos_orig, idioma_original="pt-BR", persistir_no_disco=True
        )
        is False
    )

    # Quando todos os idiomas ficam sem entradas válidas após poda, a própria pasta i18n/ é removida
    assert (
        podar_traducoes_orfas_disco(tmp_path, [], idioma_original="pt-BR", persistir_no_disco=True)
        is True
    )
    assert not (tmp_path / "i18n").exists()


def test_diagnosticar_idioma_resumir_progresso_e_conflitos_idioma_original() -> None:
    """
    Valida diagnóstico isolado de um único idioma, resumo leve de progresso por idioma
    e detecção de traduções conflitantes ao alterar `idioma_original` (incluindo negociação BCP 47).
    """
    from editor.core.traducoes_croqui import (
        ResumoIdiomaTraducao,
        diagnosticar_idioma_traducoes,
        obter_traducoes_conflitantes_idioma_original,
        resumir_progresso_idiomas,
    )

    dados = {
        "uid": "CrqInc00000001",
        "nome": "Serra Incremental",
        "idioma_original": "pt-BR",
        "resumo": "Resumo original",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "uid": "SetInc00000001",
                        "nome": "Setor A",
                        "descricao": "Descrição original",
                    }
                }
            },
            {
                "setor": {
                    "conteudo": {
                        "uid": "SetInc00000002",
                        "nome": "Setor B",
                        "descricao": "Descrição B",
                    }
                }
            },
        ],
    }
    campos = extrair_campos_traduziveis_croqui(dados)
    assert len(campos) == 3

    sidecars = {
        "en": SidecarTraducao(
            idioma="en",
            entidades={
                "CrqInc00000001": {
                    "resumo": EntradaTraducao(
                        texto="Original summary",
                        hash_origem=campos[0].hash_origem,
                        origem="humano",
                    )
                },
                "SetInc00000001": {
                    "descricao": EntradaTraducao(
                        texto="Old sector A",
                        hash_origem="0000000000000000",
                        origem="humano",
                    )
                },
            },
        ),
        "es": SidecarTraducao(
            idioma="es",
            entidades={
                "CrqInc00000001": {
                    "resumo": EntradaTraducao(
                        texto="Resumen",
                        hash_origem=campos[0].hash_origem,
                        origem="ia",
                    )
                },
                "SetInc00000001": {
                    "descricao": EntradaTraducao(
                        texto="Descripción A",
                        hash_origem=campos[1].hash_origem,
                        origem="ia",
                    )
                },
                "SetInc00000002": {
                    "descricao": EntradaTraducao(
                        texto="Descripción B",
                        hash_origem=campos[2].hash_origem,
                        origem="humano",
                    )
                },
            },
        ),
    }

    # 1. Diagnóstico de um único idioma preserva status e origem_anterior
    itens_en = diagnosticar_idioma_traducoes(campos, sidecars["en"], "en")
    assert [i.status for i in itens_en] == ["humano", "desatualizada", "faltando"]
    assert itens_en[0].traducao_atual == "Original summary"
    assert itens_en[1].traducao_anterior == "Old sector A"
    assert itens_en[1].origem_anterior == "humano"
    assert itens_en[2].traducao_atual == ""

    itens_ar = diagnosticar_idioma_traducoes(campos, None, "ar")
    assert all(i.status == "faltando" and i.idioma == "ar" for i in itens_ar)
    assert len(itens_ar) == 3

    # 2. Resumo leve por idioma retorna contagens exatas para cada idioma-alvo
    alvos = idiomas_alvo_para("pt-BR")
    resumos = resumir_progresso_idiomas(campos, sidecars, alvos)
    assert resumos["en"] == ResumoIdiomaTraducao(
        idioma="en", total=3, atualizados=1, desatualizados=1, faltando=1
    )
    assert resumos["es"] == ResumoIdiomaTraducao(
        idioma="es", total=3, atualizados=3, desatualizados=0, faltando=0
    )
    assert resumos["ar"] == ResumoIdiomaTraducao(
        idioma="ar", total=3, atualizados=0, desatualizados=0, faltando=3
    )

    # 3. Detecção de conflito ao alterar idioma_original (exato, hierárquico BCP 47 e casos sem conflito)
    conflito_en = obter_traducoes_conflitantes_idioma_original("en", sidecars)
    assert list(conflito_en.keys()) == ["en"]
    assert conflito_en["en"]["CrqInc00000001"]["resumo"]["texto"] == "Original summary"
    assert conflito_en["en"]["SetInc00000001"]["descricao"]["origem"] == "humano"

    conflito_en_us = obter_traducoes_conflitantes_idioma_original("en-US", sidecars)
    assert conflito_en_us == conflito_en

    assert obter_traducoes_conflitantes_idioma_original("fr", sidecars) == {}
    assert obter_traducoes_conflitantes_idioma_original("ca", sidecars) == {}
    assert obter_traducoes_conflitantes_idioma_original("", sidecars) == {}
    assert obter_traducoes_conflitantes_idioma_original("en", None) == {}
    assert obter_traducoes_conflitantes_idioma_original("en", {}) == {}

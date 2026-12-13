# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Teste de contrato da ponte de retrocompatibilidade dual-write v4 (unificação Pico -> Croqui).

Garante por introspecção dinâmica do descritor `Pico.DESCRIPTOR` que todos os campos
promovidos para a raiz de `Croqui` são espelhados em `croqui.picos[0]` no último instante
da compilação, que `descricao == resumo` em `Croqui` e `ResumoCroqui`, que `compilado.yaml`
mantém paridade 1:1 determinística com `compilado.binarypb`, e que a versão de serving
permanece `"v4"`.
"""

from pathlib import Path
from typing import Any

from google.protobuf import json_format
from google.protobuf.descriptor import FieldDescriptor
from PIL import Image

from aresta_api.proto.generated import croqui_pb2, indice_pb2
from editor.core.serializacao_util import carregar_yaml, serializar_yaml
from scripts import deploy_generated
from scripts.gerar_malha_estrada_lib import VERSAO_ATUAL_MALHA_ESTRADA
from scripts.migrador import obter_ultima_versao_migracao
from scripts.preparar_submissao_lib import compilar_croqui
from serving.update_serving import get_db_version


def _criar_imagem_webp(caminho: Path, largura: int = 320, altura: int = 240) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (largura, altura), color=(40, 100, 160))
    img.save(caminho, format="WEBP")


def _montar_croqui_unificado_completo(pasta_croqui: Path) -> None:
    """Cria em disco um croqui unificado exercitando todos os campos promovidos de Pico."""
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    _criar_imagem_webp(pasta_croqui / "imagens" / "capa.webp", 640, 480)
    _criar_imagem_webp(pasta_croqui / "imagens" / "mapa_geral.webp", 800, 600)
    _criar_imagem_webp(pasta_croqui / "imagens" / "mapa_setor.webp", 500, 400)

    (pasta_croqui / "sobre_o_local.md").write_text(
        "# Sobre o Local\n\nHistórico completo de conquistas e preservação ambiental.\n",
        encoding="utf-8",
    )

    mapas_gerais_fm = serializar_yaml(
        {
            "mapas": [
                {
                    "caminho_imagem_mapa": "imagens/mapa_geral.webp",
                    "pontos_de_interesse": [
                        {
                            "uid": "PoiMgSetor0001",
                            "rotulo": "S1",
                            "circulo": {"x": 200, "y": 150, "raio": 24},
                        }
                    ],
                    "referencias": [
                        {
                            "alvo_uid": "SetContrato001",
                            "pontos_uids": ["PoiMgSetor0001"],
                        }
                    ],
                }
            ]
        },
        incluir_cabecalho_spdx=True,
    )
    (pasta_croqui / "mapas_gerais.md").write_text(
        f"---\n{mapas_gerais_fm}---\n",
        encoding="utf-8",
    )

    (pasta_croqui / "malha_estrada.yaml").write_text(
        serializar_yaml(
            {
                "versao": VERSAO_ATUAL_MALHA_ESTRADA,
                "latitude_referencia_e7": -200123456,
                "longitude_referencia_e7": -443210987,
                "nos": [
                    {
                        "no_osm_id": 9001,
                        "latitude_e7": -200120000,
                        "longitude_e7": -443210000,
                        "distancia_metros": 450,
                        "duracao_minutos": 2,
                    }
                ],
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    (pasta_croqui / "base_navegacao.yaml").write_text(
        serializar_yaml(
            {
                "versao": 1,
                "envelope": {
                    "min_latitude_e7": -200200000,
                    "min_longitude_e7": -443300000,
                    "max_latitude_e7": -200000000,
                    "max_longitude_e7": -443100000,
                },
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    (pasta_croqui / "mapa_navegacao.yaml").write_text(
        serializar_yaml(
            {
                "estacionamentos": [
                    {
                        "nome": "Estacionamento Principal",
                        "descricao": "Vagas para 8 carros.",
                        "localizacao": {"latitude": -200123456, "longitude": -443210987},
                    }
                ],
                "destinos": [
                    {
                        "alvo_uid": "SetContrato001",
                        "localizacao": {"latitude": -200130000, "longitude": -443220000},
                    }
                ],
                "trechos": [
                    {
                        "nome": "Trilha do Mirante",
                        "modalidade": "TRILHA_FACIL",
                        "pontos": [
                            {"latitude": -200123456, "longitude": -443210987},
                            {"latitude": -200130000, "longitude": -443220000},
                        ],
                    }
                ],
                "base_vetorial": {"caminho": "base_navegacao.yaml"},
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    setor_fm = serializar_yaml(
        {
            "uid": "SetContrato001",
            "nome": "Setor Mirante",
            "mapas": [
                {
                    "caminho_imagem_mapa": "imagens/mapa_setor.webp",
                    "pontos_de_interesse": [
                        {
                            "uid": "PoiViaLinha001",
                            "rotulo": "1",
                            "linha": {
                                "estilo": "SOLIDO",
                                "espessura": 4,
                                "conteudo": {
                                    "nos": [
                                        {
                                            "x": 120,
                                            "y": 340,
                                            "tipo": "CIRCULO_IDENTIFICADOR",
                                            "rotulo": "1",
                                        },
                                        {"x": 135, "y": 210, "tipo": "PROTECAO_FIXA"},
                                        {"x": 150, "y": 80, "tipo": "TOP_PARADA"},
                                    ]
                                },
                            },
                        }
                    ],
                    "referencias": [
                        {
                            "alvo_uid": "EscContrato001",
                            "pontos_uids": ["PoiViaLinha001"],
                        }
                    ],
                }
            ],
            "escaladas": [
                {
                    "uid": "EscContrato001",
                    "via_esportiva": {
                        "nome": "Aresta Solar",
                        "dificuldade": "BR_7A",
                        "extensao": 25,
                    },
                }
            ],
        },
        incluir_cabecalho_spdx=True,
    )
    (pasta_croqui / "setor_mirante.md").write_text(
        f"---\n{setor_fm}---\nParede vertical de quartzito firme.\n",
        encoding="utf-8",
    )

    (pasta_croqui / "curadoria_betas.yaml").write_text(
        serializar_yaml(
            {
                "escaladas": [
                    {
                        "escalada_uid": "EscContrato001",
                        "betas_nao_revisados": [
                            {
                                "midia": {
                                    "url": "https://www.youtube.com/watch?v=contrato01",
                                    "titulo": "Beta Aresta Solar",
                                    "fonte": "YOUTUBE",
                                }
                            }
                        ],
                    }
                ]
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    croqui_dict: dict[str, Any] = {
        "uid": "CrqContrato001",
        "id": "br_mg_igarape_contrato_v4",
        "nome": "Serra do Contrato Unificado",
        "cidade": "Igarapé",
        "estado": "MG",
        "resumo": "Falésia clássica de quartzito com acesso rápido e visual panorâmico.",
        "localizacao": {"latitude": -200123456, "longitude": -443210987},
        "url_google_maps": "https://maps.google.com/?q=-20.0123456,-44.3210987",
        "caminho_thumbnail": "imagens/capa.webp",
        "creditos": ["Associação Mineira de Escalada"],
        "publicar_croqui": True,
        "paginas": {
            "explorar": [
                {
                    "uid": "PagContrato001",
                    "titulo": "Sobre o Local",
                    "conteudo": {"caminho": "sobre_o_local.md"},
                }
            ]
        },
        "mapas_gerais": {"caminho": "mapas_gerais.md"},
        "mapa_navegacao": {"caminho": "mapa_navegacao.yaml"},
        "malha_estrada": {"caminho": "malha_estrada.yaml"},
        "setores_ou_grupos": [{"setor": {"caminho": "setor_mirante.md"}}],
        "nome_associacao": "Associação Local de Escalada",
        "url_filiacao_associacao": "https://associacao.exemplo.org/filiacao",
        "chave_pix_manutencao": "manutencao@associacao.exemplo.org",
        "patrocinadores": [
            {
                "nome": "Café da Montanha",
                "mensagem": "Apoio aos conquistadores locais",
                "url_logo": "https://cafedamontanha.exemplo.org/logo.webp",
                "url_link": "https://cafedamontanha.exemplo.org",
            }
        ],
        "curadoria_betas": {"caminho": "curadoria_betas.yaml"},
        "ultima_migracao": obter_ultima_versao_migracao(),
    }
    (pasta_croqui / "croqui.yaml").write_text(
        serializar_yaml(croqui_dict, incluir_cabecalho_spdx=True),
        encoding="utf-8",
    )


def _campo_esta_preenchido(msg: Any, campo: FieldDescriptor) -> bool:
    valor = getattr(msg, campo.name)
    if campo.is_repeated:
        return len(valor) > 0
    if campo.cpp_type == FieldDescriptor.CPPTYPE_MESSAGE:
        return bool(msg.HasField(campo.name))
    return bool(valor)


def test_contrato_espelhamento_integral_pico_v4_e_paridade_yaml_binarypb(tmp_path: Path) -> None:
    """
    Dado um croqui unificado sem `picos` nem `descricao` em `croqui.yaml` com todos os campos preenchidos,
    quando compilado por `compilar_croqui()`,
    então `compilado.binarypb` e `compilado.yaml` espelham 100% dos campos de `Pico.DESCRIPTOR` (exceto
    `descricao`) em `picos[0]`, espelham `resumo` em `Croqui.descricao`, removem `curadoria_betas` e
    produzem bytes determinísticos idênticos.
    """
    pasta_croqui = tmp_path / "database" / "br_mg_igarape_contrato_v4"
    _montar_croqui_unificado_completo(pasta_croqui)

    destino_yaml = tmp_path / "out" / "compilado.yaml"
    destino_binarypb = tmp_path / "out" / "compilado.binarypb"
    compilar_croqui(pasta_croqui, destino_yaml, destino_binarypb)

    croqui_bin = croqui_pb2.Croqui()
    croqui_bin.ParseFromString(destino_binarypb.read_bytes())

    # 1. Espelhamento de resumo -> descricao na raiz de Croqui e remoção de curadoria_betas
    assert croqui_bin.resumo == (
        "Falésia clássica de quartzito com acesso rápido e visual panorâmico."
    )
    assert croqui_bin.descricao == croqui_bin.resumo
    assert not croqui_bin.HasField("curadoria_betas")

    # 2. Introspecção completa sobre Pico.DESCRIPTOR.fields
    assert len(croqui_bin.picos) == 1
    pico_espelhado = croqui_bin.picos[0]
    assert pico_espelhado.descricao == ""

    campos_raiz_croqui = croqui_pb2.Croqui.DESCRIPTOR.fields_by_name
    for campo_pico in croqui_pb2.Pico.DESCRIPTOR.fields:
        if campo_pico.name == "descricao":
            continue
        assert campo_pico.name in campos_raiz_croqui, (
            f"O campo '{campo_pico.name}' de Pico deve existir na raiz de Croqui."
        )
        assert _campo_esta_preenchido(croqui_bin, campos_raiz_croqui[campo_pico.name]), (
            f"O fixture de contrato deve popular o campo '{campo_pico.name}' para evitar validação vacua."
        )
        valor_raiz = getattr(croqui_bin, campo_pico.name)
        valor_espelhado = getattr(pico_espelhado, campo_pico.name)
        assert valor_espelhado == valor_raiz, (
            f"Divergência de dual-write v4 no campo '{campo_pico.name}' entre Croqui e picos[0]."
        )

    # 3. Confirma que splines SVG e precomputados foram calculados antes do espelhamento
    poi_raiz = croqui_bin.setores_ou_grupos[0].setor.conteudo.mapas[0].pontos_de_interesse[0]
    poi_pico = pico_espelhado.setores_ou_grupos[0].setor.conteudo.mapas[0].pontos_de_interesse[0]
    assert poi_raiz.linha.HasField("compilado")
    assert not poi_raiz.linha.HasField("conteudo")
    assert poi_raiz.linha.compilado.caminho_svg != ""
    assert poi_pico.linha.compilado == poi_raiz.linha.compilado
    assert croqui_bin.precomputados.total_escaladas == 1
    assert pico_espelhado.precomputados == croqui_bin.precomputados

    # 4. Paridade 1:1 exata entre compilado.yaml e compilado.binarypb
    dados_compilado_yaml = carregar_yaml(destino_yaml.read_text(encoding="utf-8"))
    assert "curadoria_betas" not in dados_compilado_yaml
    croqui_de_yaml = croqui_pb2.Croqui()
    json_format.ParseDict(dados_compilado_yaml, croqui_de_yaml, ignore_unknown_fields=False)

    assert croqui_de_yaml == croqui_bin
    assert croqui_de_yaml.SerializeToString(deterministic=True) == croqui_bin.SerializeToString(
        deterministic=True
    )


def test_contrato_deploy_indice_resumo_croqui_dual_write_e_versao_serving_v4(
    tmp_path: Path,
) -> None:
    """
    Dado um diretório `database/` contendo um croqui unificado publicado,
    quando o pipeline `deploy()` gera `generated/indice.binarypb` e `generated/indice.yaml`,
    então `ResumoCroqui` popula `resumo`, `cidade`, `estado`, espelha `descricao == resumo`,
    mantém paridade entre `indice.yaml` e `indice.binarypb` e preserva `get_db_version() == "v4"`.
    """
    assert get_db_version() == "v4"

    pasta_db = tmp_path / "database"
    pasta_croqui = pasta_db / "br_mg_igarape_contrato_v4"
    _montar_croqui_unificado_completo(pasta_croqui)
    pasta_out = tmp_path / "generated"

    deploy_generated.deploy(
        output_dir=pasta_out,
        database_dir=pasta_db,
        gerar_arquivos_de_debug=True,
        is_producao=True,
        force=True,
    )

    indice_bin = indice_pb2.Indice()
    indice_bin.ParseFromString((pasta_out / "indice.binarypb").read_bytes())
    assert len(indice_bin.croquis) == 1

    resumo_pb = indice_bin.croquis[0]
    assert resumo_pb.id == "br_mg_igarape_contrato_v4"
    assert resumo_pb.croqui_uid == "CrqContrato001"
    assert resumo_pb.nome == "Serra do Contrato Unificado"
    assert resumo_pb.cidade == "Igarapé"
    assert resumo_pb.estado == "MG"
    assert resumo_pb.resumo == (
        "Falésia clássica de quartzito com acesso rápido e visual panorâmico."
    )
    assert resumo_pb.descricao == resumo_pb.resumo

    dados_indice_yaml = carregar_yaml((pasta_out / "indice.yaml").read_text(encoding="utf-8"))
    indice_de_yaml = indice_pb2.Indice()
    json_format.ParseDict(dados_indice_yaml, indice_de_yaml, ignore_unknown_fields=False)
    assert len(indice_de_yaml.croquis) == 1
    assert indice_de_yaml.croquis[0].resumo == resumo_pb.resumo
    assert indice_de_yaml.croquis[0].descricao == resumo_pb.descricao
    assert indice_de_yaml.croquis[0].cidade == "Igarapé"
    assert indice_de_yaml.croquis[0].estado == "MG"

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import os
import sys
from pathlib import Path

import pytest

from aresta_api.proto.generated import croqui_pb2

ROOT_PATH = Path(__file__).resolve().parent.parent
if str(ROOT_PATH) not in sys.path:
    sys.path.append(str(ROOT_PATH))

from PIL import Image

from editor.core.serializacao_util import carregar_yaml, serializar_yaml
from scripts.gerenciar_uids_lib import gerar_uid, validar_uid
from scripts.preparar_submissao_lib import (
    compilar_croqui,
    corrigir_database,
    expandir_arquivo_generico,
    expandir_setores_ou_grupos_recursivo,
    parse_md_com_frontmatter,
    precompilar_linhas_mapas_recursivo,
    validar_pontos_de_interesse_recursivo,
    validar_referencias_mapa,
)


def test_validar_poi_sem_id_lanca_erro():
    obj = {"pontos_de_interesse": [{"circulo": {"x": 10, "y": 20, "raio": 5}}]}
    with pytest.raises(ValueError, match="campo obrigatório 'uid'"):
        validar_pontos_de_interesse_recursivo(obj)


def test_validar_poi_com_id_em_branco_lanca_erro():
    obj = {"pontos_de_interesse": [{"id": "   ", "circulo": {"x": 10, "y": 20, "raio": 5}}]}
    with pytest.raises(ValueError, match="campo obrigatório 'uid'"):
        validar_pontos_de_interesse_recursivo(obj)


def test_validar_circulo_valido():
    obj = {"pontos_de_interesse": [{"id": "1", "circulo": {"x": 10, "y": 20, "raio": 5}}]}
    # Não deve subir exceção
    validar_pontos_de_interesse_recursivo(obj)


def test_validar_circulo_valido_com_apenas_uid():
    obj = {
        "pontos_de_interesse": [
            {"uid": "a1b2c3d4e5f6g7", "rotulo": "10", "circulo": {"x": 10, "y": 20, "raio": 5}}
        ]
    }
    # Não deve subir exceção
    validar_pontos_de_interesse_recursivo(obj)


def test_validar_circulo_invalido():
    obj = {
        "pontos_de_interesse": [
            {"id": "1", "circulo": {"x": 10, "raio": 5}}  # faltando y
        ]
    }
    with pytest.raises(ValueError, match="Círculo faltando campo 'y'"):
        validar_pontos_de_interesse_recursivo(obj)


def test_validar_retangulo_valido():
    obj = {
        "pontos_de_interesse": [
            {
                "id": "1",
                "retangulo": {
                    "x": 0,
                    "y": 0,
                    "comprimento": 100,
                    "largura": 50,
                    "angulo_graus_x100": 4500,
                },
            }
        ]
    }
    validar_pontos_de_interesse_recursivo(obj)


def test_validar_retangulo_angulo_valido_negativo():
    obj = {
        "pontos_de_interesse": [
            {
                "id": "1",
                "retangulo": {
                    "x": 0,
                    "y": 0,
                    "comprimento": 100,
                    "largura": 50,
                    "angulo_graus_x100": -4500,
                },
            }
        ]
    }
    validar_pontos_de_interesse_recursivo(obj)


def test_validar_retangulo_angulo_invalido():
    obj = {
        "pontos_de_interesse": [
            {
                "id": "1",
                "retangulo": {
                    "x": 0,
                    "y": 0,
                    "comprimento": 100,
                    "largura": 50,
                    "angulo_graus_x100": 40000,
                },
            }
        ]
    }
    with pytest.raises(ValueError, match="angulo_graus_x100 .* deve estar entre -36000 e 36000"):
        validar_pontos_de_interesse_recursivo(obj)


def test_validar_quadrado_valido():
    obj = {
        "pontos_de_interesse": [
            {"id": "1", "quadrado": {"x": 0, "y": 0, "lado": 100, "angulo_graus_x100": 4500}}
        ]
    }
    validar_pontos_de_interesse_recursivo(obj)


def test_validar_poligono_valido():
    obj = {
        "pontos_de_interesse": [
            {"id": "1", "poligono": {"coordenadas": [0, 0, 10, 0, 10, 10, 0, 10]}}
        ]
    }
    validar_pontos_de_interesse_recursivo(obj)


def test_validar_poligono_impar():
    obj = {"pontos_de_interesse": [{"id": "1", "poligono": {"coordenadas": [0, 0, 10, 0, 10]}}]}
    with pytest.raises(ValueError, match="número par de coordenadas"):
        validar_pontos_de_interesse_recursivo(obj)


def test_validar_tipo_invalido():
    obj = {
        "pontos_de_interesse": [
            {"id": "1", "box_legada": {"xmin": 0, "ymin": 0, "xmax": 10, "ymax": 10}}
        ]
    }
    with pytest.raises(ValueError, match="Tipo de área não especificado ou inválido"):
        validar_pontos_de_interesse_recursivo(obj)


def test_validar_recursivo():
    obj = {
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "pontos_de_interesse": [
                            {"id": "erro", "circulo": {"x": 10}}  # Faltando campos
                        ]
                    }
                }
            }
        ]
    }
    with pytest.raises(ValueError, match="Círculo faltando campo 'y'"):
        validar_pontos_de_interesse_recursivo(obj)


def test_validar_referencias_mapa_valido():
    croqui = {
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [{"referencias": [{"escalada": "Via 1", "ids": ["A"]}]}],
                        "escaladas": [{"via_esportiva": {"nome": "Via 1"}}],
                    }
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    assert not erros


def test_validar_referencias_mapa_com_uids_e_alvo_uid():
    """Garante que escaladas contendo UID na primeira posição e referências com alvo_uid são validadas sem falsos erros."""
    croqui = {
        "nome": "Croqui Ferros",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "uid": "setor_12345678",
                        "nome": "Cachoeira",
                        "mapas": [
                            {
                                "referencias": [
                                    {
                                        "alvo_uid": "via_1234567890",
                                        "escalada": "Pé na Chapa",
                                        "ids": ["p1"],
                                    }
                                ]
                            }
                        ],
                        "escaladas": [
                            {
                                "uid": "via_1234567890",
                                "via_esportiva": {"nome": "Pé na Chapa"},
                            }
                        ],
                    }
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    assert not erros


def test_validar_referencias_mapa_alvo_uid_inexistente():
    """Garante que alvo_uid inexistente gera erro claro de validação."""
    croqui = {
        "nome": "Croqui Ferros",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Cachoeira",
                        "mapas": [
                            {
                                "referencias": [
                                    {
                                        "alvo_uid": "via_fantasma_12",
                                        "escalada": "Via Fantasma",
                                        "ids": ["p1"],
                                    }
                                ]
                            }
                        ],
                        "escaladas": [
                            {
                                "uid": "via_real_1234567",
                                "via_esportiva": {"nome": "Pé na Chapa"},
                            }
                        ],
                    }
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    assert len(erros) == 1
    assert "via_fantasma_12" in erros[0]


def test_validar_referencias_mapa_entidade_inexistente():
    croqui = {
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [
                            {
                                "referencias": [
                                    {"escalada": "Via Inexistente", "ids": ["A"]},
                                    {"setor": "Setor Inexistente", "ids": ["B"]},
                                    {"grupo": "Grupo Inexistente", "ids": ["C"]},
                                ]
                            }
                        ],
                        "escaladas": [{"via_esportiva": {"nome": "Via 1"}}],
                    }
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    assert len(erros) == 3
    assert any("Via Inexistente" in e for e in erros)
    assert any("Setor Inexistente" in e for e in erros)
    assert any("Grupo Inexistente" in e for e in erros)


def test_validar_referencias_mapa_id_duplicado_na_mesma_referencia():
    croqui = {
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [
                            {
                                "referencias": [
                                    {"escalada": "Via 1", "ids": ["A", "A"]},
                                    {"escalada": "Via 2", "ids": ["B"]},
                                ]
                            }
                        ],
                        "escaladas": [
                            {"via_esportiva": {"nome": "Via 1"}},
                            {"via_esportiva": {"nome": "Via 2"}},
                        ],
                    }
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    assert any("O ID 'A' está duplicado na referência 'Via 1'" in e for e in erros)


def test_validar_referencias_mapa_multiplas_enfiadas():
    croqui = {
        "nome": "Croqui 1",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [{"referencias": [{"escalada": "Enfiada 1", "ids": ["ENF1"]}]}],
                        "escaladas": [
                            {
                                "via_multiplas_enfiadas": {
                                    "nome": "Paredao",
                                    "enfiadas": [{"via_esportiva": {"nome": "Enfiada 1"}}],
                                }
                            }
                        ],
                    }
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    assert not erros


def test_validar_referencias_mapa_poi_sem_referencia():
    croqui = {
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [
                            {
                                "referencias": [{"escalada": "Via 1", "ids": ["01"]}],
                                "pontos_de_interesse": [
                                    {
                                        "id": "01",
                                        "label": "01",
                                        "circulo": {"x": 10, "y": 10, "raio": 5},
                                    },
                                    {
                                        "id": "d",
                                        "linha": {
                                            "compilado": {
                                                "caminho_svg": "M 0 0 L 10 10",
                                                "marcadores": [{"rotulo": "1"}],
                                            }
                                        },
                                    },
                                ],
                            }
                        ],
                        "escaladas": [{"via_esportiva": {"nome": "Via 1"}}],
                    }
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    assert len(erros) == 1
    assert "Ponto de Interesse [Linha] com ID 'd' (rótulo: '1')" in erros[0]
    assert "não possui nenhuma referência associada" in erros[0]


def test_validar_referencias_mapa_referencia_aponta_id_inexistente():
    croqui = {
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [
                            {
                                "referencias": [{"escalada": "Via 1", "ids": ["99"]}],
                                "pontos_de_interesse": [
                                    {"id": "01", "circulo": {"x": 10, "y": 10, "raio": 5}}
                                ],
                            }
                        ],
                        "escaladas": [{"via_esportiva": {"nome": "Via 1"}}],
                    }
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    assert any("aponta para o ID '99', mas esse ID não existe" in e for e in erros)
    assert any("Ponto de Interesse [Círculo] com ID '01'" in e for e in erros)


def test_validar_referencias_mapa_sem_label_ou_circulo_identificador():
    """Valida emissão de aviso para referências cujos POIs não possuem label nem nós de círculo identificador com rótulo."""
    croqui = {
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "escaladas": [
                            {"via_esportiva": {"nome": "Via Sem Label"}},
                            {"via_esportiva": {"nome": "Via Com Label"}},
                            {"via_esportiva": {"nome": "Via Linha Sem Circulo"}},
                            {"via_esportiva": {"nome": "Via Linha Com Circulo"}},
                            {"via_esportiva": {"nome": "Via Linha Sit Start"}},
                            {"via_esportiva": {"nome": "Via Linha Top"}},
                            {"via_esportiva": {"nome": "Via Linha Circulo Vazio"}},
                            {"via_esportiva": {"nome": "Via Linha Compilada"}},
                        ],
                        "mapas": [
                            {
                                "pontos_de_interesse": [
                                    {
                                        "id": "poi_sem_label",
                                        "label": "",
                                        "circulo": {"x": 10, "y": 10, "raio": 5},
                                    },
                                    {
                                        "id": "poi_com_label",
                                        "label": "12",
                                        "circulo": {"x": 20, "y": 20, "raio": 5},
                                    },
                                    {
                                        "id": "linha_sem_circulo",
                                        "linha": {
                                            "conteudo": {
                                                "nos": [
                                                    {
                                                        "x": 10,
                                                        "y": 10,
                                                        "tipo": 0,
                                                        "rotulo": "",
                                                    },
                                                    {
                                                        "x": 20,
                                                        "y": 20,
                                                        "tipo": 0,
                                                        "rotulo": "",
                                                    },
                                                ]
                                            }
                                        },
                                    },
                                    {
                                        "id": "linha_com_circulo",
                                        "linha": {
                                            "conteudo": {
                                                "nos": [
                                                    {
                                                        "x": 10,
                                                        "y": 10,
                                                        "tipo": 1,
                                                        "rotulo": "5",
                                                    },
                                                    {
                                                        "x": 20,
                                                        "y": 20,
                                                        "tipo": 0,
                                                        "rotulo": "",
                                                    },
                                                ]
                                            }
                                        },
                                    },
                                    {
                                        "id": "linha_sit_start",
                                        "linha": {
                                            "conteudo": {
                                                "nos": [
                                                    {
                                                        "x": 10,
                                                        "y": 10,
                                                        "tipo": 2,
                                                        "rotulo": "SS",
                                                    },
                                                    {
                                                        "x": 20,
                                                        "y": 20,
                                                        "tipo": 0,
                                                        "rotulo": "",
                                                    },
                                                ]
                                            }
                                        },
                                    },
                                    {
                                        "id": "linha_top",
                                        "linha": {
                                            "conteudo": {
                                                "nos": [
                                                    {
                                                        "x": 10,
                                                        "y": 10,
                                                        "tipo": 0,
                                                        "rotulo": "",
                                                    },
                                                    {
                                                        "x": 20,
                                                        "y": 20,
                                                        "tipo": 11,
                                                        "rotulo": "C",
                                                    },
                                                ]
                                            }
                                        },
                                    },
                                    {
                                        "id": "linha_circulo_vazio",
                                        "linha": {
                                            "conteudo": {
                                                "nos": [
                                                    {
                                                        "x": 10,
                                                        "y": 10,
                                                        "tipo": 1,
                                                        "rotulo": "  ",
                                                    },
                                                    {
                                                        "x": 20,
                                                        "y": 20,
                                                        "tipo": 0,
                                                        "rotulo": "",
                                                    },
                                                ]
                                            }
                                        },
                                    },
                                    {
                                        "id": "linha_compilada",
                                        "linha": {
                                            "compilado": {
                                                "marcadores": [
                                                    {
                                                        "x": 10,
                                                        "y": 10,
                                                        "tipo": 1,
                                                        "rotulo": "10",
                                                    }
                                                ]
                                            }
                                        },
                                    },
                                ],
                                "referencias": [
                                    {"escalada": "Via Sem Label", "ids": ["poi_sem_label"]},
                                    {"escalada": "Via Com Label", "ids": ["poi_com_label"]},
                                    {
                                        "escalada": "Via Linha Sem Circulo",
                                        "ids": ["linha_sem_circulo"],
                                    },
                                    {
                                        "escalada": "Via Linha Com Circulo",
                                        "ids": ["linha_com_circulo"],
                                    },
                                    {
                                        "escalada": "Via Linha Sit Start",
                                        "ids": ["linha_sit_start"],
                                    },
                                    {"escalada": "Via Linha Top", "ids": ["linha_top"]},
                                    {
                                        "escalada": "Via Linha Circulo Vazio",
                                        "ids": ["linha_circulo_vazio"],
                                    },
                                    {
                                        "escalada": "Via Linha Compilada",
                                        "ids": ["linha_compilada"],
                                    },
                                ],
                            }
                        ],
                    }
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    frase_aviso = "não possui label ou rótulo em círculo identificador e não exibirá identificador no mapa do aplicativo"

    # Devem gerar aviso
    assert any("Via Sem Label" in e and frase_aviso in e for e in erros)
    assert any("Via Linha Sem Circulo" in e and frase_aviso in e for e in erros)
    assert any("Via Linha Circulo Vazio" in e and frase_aviso in e for e in erros)

    # NÃO devem gerar aviso
    assert not any("Via Com Label" in e for e in erros)
    assert not any("Via Linha Com Circulo" in e for e in erros)
    assert not any("Via Linha Sit Start" in e for e in erros)
    assert not any("Via Linha Top" in e for e in erros)
    assert not any("Via Linha Compilada" in e for e in erros)


def test_compilar_croqui_emite_avisos_em_vez_de_erro(tmp_path: Path, capsys):
    """Verifica se compilar_croqui emite avisos no stdout mas NÃO lança exceção em caso de referências de mapa inconsistentes."""
    pico_dir = tmp_path / "croqui_aviso"
    pico_dir.mkdir()

    setor_md = pico_dir / "setor_1.md"
    setor_md.write_text(
        "---\n"
        "uid: '1234567890abc1'\n"
        "nome: Setor Aviso\n"
        "mapas:\n"
        "  - caminho_imagem_mapa: imagens/mapa.webp\n"
        "    largura_mapa: 100\n"
        "    altura_mapa: 100\n"
        "    referencias:\n"
        "      - escalada: Via Inexistente\n"
        "        ids:\n"
        "          - p1\n"
        "---\n",
        encoding="utf-8",
    )

    croqui_yaml = pico_dir / "croqui.yaml"
    croqui_yaml.write_text(
        "id: test_aviso\n"
        "uid: '1234567890abcd'\n"
        "nome: Teste Aviso\n"
        "setores_ou_grupos:\n"
        "  - setor:\n"
        "      caminho: setor_1.md\n",
        encoding="utf-8",
    )

    compilar_croqui(pico_dir, None, tmp_path / "compilado.binarypb")

    captured = capsys.readouterr()
    assert "AVISO: Inconsistência nas referências de mapa:" in captured.out
    assert "Via Inexistente" in captured.out


def test_validar_referencias_mapa_ignora_se_nao_houver_referencias_em_lugar_nenhum():
    # Se não houver referências, ele nem faz a validação pesada
    croqui = {
        "nome": "Croqui 1",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [{"pontos_de_interesse": [{"id": "A"}]}],  # POI mas sem referência
                        "escaladas": [{"via_esportiva": {"nome": "Via 1"}}],
                    }
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    assert not erros


from scripts.helpers_migracao import configurar_croqui_teste


def test_corrigir_database_chama_aplicar_migracoes(tmp_path):
    from scripts.migrador import obter_ultima_versao_migracao

    yaml_content = """
    id: test_corrigir
    uid: '1234567890abcd'
    nome: Teste Corrigir
    """
    croqui_dir = configurar_croqui_teste(tmp_path, yaml_content=yaml_content)

    corrigir_database(croqui_dir)

    dados = carregar_yaml((croqui_dir / "croqui.yaml").read_text(encoding="utf-8"))
    assert dados.get("ultima_migracao") == obter_ultima_versao_migracao()


def test_corrigir_database_retorna_false_quando_nada_modificado(tmp_path):
    from scripts.migrador import obter_ultima_versao_migracao

    versao_atual = obter_ultima_versao_migracao()
    yaml_content = f"""# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
id: test_sem_modificacao
uid: '1234567890abcd'
nome: Teste Sem Modificacao
ultima_migracao: {versao_atual}
"""
    croqui_dir = configurar_croqui_teste(tmp_path, yaml_content=yaml_content)
    (croqui_dir / "imagens").mkdir(exist_ok=True)

    modificou = corrigir_database(croqui_dir)
    assert modificou is False


def test_corrigir_database_retorna_true_quando_limpa_orfaos(tmp_path):
    from scripts.migrador import obter_ultima_versao_migracao

    versao_atual = obter_ultima_versao_migracao()
    yaml_content = f"""# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
id: test_com_modificacao
uid: '1234567890abcd'
nome: Teste Com Modificacao
ultima_migracao: {versao_atual}
"""
    croqui_dir = configurar_croqui_teste(tmp_path, yaml_content=yaml_content)
    pasta_img = croqui_dir / "imagens"
    pasta_img.mkdir(exist_ok=True)
    (pasta_img / "orfa.webp").write_bytes(b"dummy")

    modificou = corrigir_database(croqui_dir)
    assert modificou is True


def test_corrigir_database_atualiza_ultima_migracao_quando_zerada_ou_ausente(tmp_path):
    """Garante que corrigir_database define ultima_migracao como versao maxima se for menor ou ausente."""
    from scripts.migrador import obter_ultima_versao_migracao

    versao_maxima = obter_ultima_versao_migracao()
    yaml_content = """# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
id: test_migracao_desatualizada
uid: '1234567890abcd'
nome: Teste Migracao
ultima_migracao: 0
"""
    croqui_dir = configurar_croqui_teste(tmp_path, yaml_content=yaml_content)
    (croqui_dir / "imagens").mkdir(exist_ok=True)

    modificou = corrigir_database(croqui_dir)
    assert modificou is True

    with open(croqui_dir / "croqui.yaml", encoding="utf-8") as f:
        dados = carregar_yaml(f)
    assert dados.get("ultima_migracao") == versao_maxima


def test_corrigir_database_preserva_ultima_migracao_quando_ja_atualizada(tmp_path):
    """Garante que se ultima_migracao ja estiver na versao maxima, nao marca modificacao por isso."""
    from scripts.migrador import obter_ultima_versao_migracao

    versao_maxima = obter_ultima_versao_migracao()
    yaml_content = f"""# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
id: test_migracao_atualizada
uid: '1234567890abcd'
nome: Teste Migracao
ultima_migracao: {versao_maxima}
"""
    croqui_dir = configurar_croqui_teste(tmp_path, yaml_content=yaml_content)
    (croqui_dir / "imagens").mkdir(exist_ok=True)

    modificou = corrigir_database(croqui_dir)
    assert modificou is False


from scripts.preparar_submissao_lib import limpar_arquivos_nao_utilizados


def test_limpar_arquivos_nao_utilizados_deleta_imagens_e_mds(tmp_path):
    # Setup de arquivos falsos no tmp_path
    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir()

    img_usada = pasta_img / "usada.jpg"
    img_usada.write_text("dummy")
    img_orfam = pasta_img / "orfam.png"
    img_orfam.write_text("dummy")

    md_usado = tmp_path / "usado.md"
    md_usado.write_text("dummy")
    md_orfao = tmp_path / "orfao.md"
    md_orfao.write_text("dummy")

    ignorado = tmp_path / "nao_deleta.txt"
    ignorado.write_text("dummy")

    croqui_data = {
        "paginas": {"explorar": [{"conteudo": {"caminho": "usado.md"}}]},
        "caminho_thumbnail": "imagens/usada.jpg",
    }

    limpar_arquivos_nao_utilizados(tmp_path, croqui_data)

    assert img_usada.exists(), "Imagem usada não deve ser deletada"
    assert md_usado.exists(), "MD usado não deve ser deletado"
    assert ignorado.exists(), "Arquivos com extensões ignoradas não devem ser deletados"
    assert not img_orfam.exists(), "Imagem órfã deve ser deletada"
    assert not md_orfao.exists(), "MD órfão deve ser deletado"


def test_limpar_arquivos_preserva_mapas_gerais(tmp_path):
    # Setup de arquivos falsos no tmp_path
    mapa_geral_md = tmp_path / "mapas_gerais.md"
    mapa_geral_md.write_text("dummy")

    croqui_data = {"mapas_gerais": {"caminho": "mapas_gerais.md"}}

    limpar_arquivos_nao_utilizados(tmp_path, croqui_data)

    assert mapa_geral_md.exists(), (
        "mapas_gerais.md não deve ser deletado se referenciado na raiz do croqui"
    )


def test_coletar_referencias_arquivos_inclui_anexos(tmp_path: Path) -> None:
    from scripts.preparar_submissao_lib import coletar_referencias_arquivos

    md_path = tmp_path / "secao.md"
    md_path.write_text(
        "---\n"
        "titulo: Seção de Acesso\n"
        "---\n"
        "Texto com anexo: [Termo](anexos/termo_no_md.pdf), [Link Web](https://aresta.app), "
        "[Email](mailto:info@aresta.app) e [Vazio]() e [Foto](imagens/foto.webp)\n",
        encoding="utf-8",
    )

    croqui_data = {
        "resumo": "Croqui com botão [Ficha](anexos/ficha_croqui.pdf) e [Site](http://exemplo.com)",
        "paginas": {
            "explorar": [
                {
                    "conteudo": {"caminho": "secao.md"},
                    "caminho_anexo": "formulario.pdf",
                },
                {
                    "caminho_anexo": "",
                },
                {
                    "caminho_anexo": "https://externo.com/doc.pdf",
                },
            ]
        },
    }

    refs = coletar_referencias_arquivos(tmp_path, croqui_data)
    assert "anexos/ficha_croqui.pdf" in refs
    assert "anexos/termo_no_md.pdf" in refs
    assert "anexos/formulario.pdf" in refs
    assert "imagens/foto.webp" in refs
    assert "secao.md" in refs
    assert not any("http" in ref for ref in refs)
    assert not any("mailto" in ref for ref in refs)


def test_coletar_referencias_arquivos_inclui_caminho_imagem_capa(tmp_path: Path) -> None:
    from scripts.preparar_submissao_lib import coletar_referencias_arquivos

    croqui_data = {
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor Com Capa",
                        "caminho_imagem_capa": "imagens/capa_setor.webp",
                    }
                }
            },
            {
                "grupo": {
                    "conteudo": {
                        "nome": "Grupo Com Capa",
                        "caminho_imagem_capa": "imagens/capa_grupo.webp",
                    }
                }
            },
        ]
    }

    refs = coletar_referencias_arquivos(tmp_path, croqui_data)
    assert "imagens/capa_setor.webp" in refs
    assert "imagens/capa_grupo.webp" in refs


def test_limpar_arquivos_nao_utilizados_deleta_anexos_orfaos(tmp_path: Path) -> None:
    pasta_anexos = tmp_path / "anexos"
    pasta_anexos.mkdir()

    anexo_usado = pasta_anexos / "termo_usado.pdf"
    anexo_usado.write_bytes(b"%PDF-1.4 Usado")
    anexo_orfao = pasta_anexos / "termo_orfao.pdf"
    anexo_orfao.write_bytes(b"%PDF-1.4 Orfao")

    croqui_data = {"resumo": "Baixe o [Termo](anexos/termo_usado.pdf)"}

    limpar_arquivos_nao_utilizados(tmp_path, croqui_data)

    assert anexo_usado.exists(), "Anexo usado não deve ser deletado"
    assert not anexo_orfao.exists(), "Anexo órfão deve ser deletado fisicamente do disco"


def test_limpar_arquivos_nao_utilizados_remove_pasta_anexos_quando_vazia(tmp_path: Path) -> None:
    pasta_anexos = tmp_path / "anexos"
    pasta_anexos.mkdir()

    anexo_orfao = pasta_anexos / "termo_orfao.pdf"
    anexo_orfao.write_bytes(b"%PDF-1.4 Orfao")

    croqui_data = {"resumo": "Croqui sem anexos"}

    limpar_arquivos_nao_utilizados(tmp_path, croqui_data)

    assert not anexo_orfao.exists(), "Anexo órfão deve ser deletado"
    assert not pasta_anexos.exists(), "Pasta anexos deve ser removida quando vazia"


def test_compilar_croqui_faz_inline_de_mapas_gerais(tmp_path):

    from scripts.preparar_submissao_lib import compilar_croqui

    # 1. Cria a estrutura do croqui fake
    pico_path = tmp_path / "br_mg_fake"
    pico_path.mkdir()

    # 2. Cria mapas_gerais.md
    mapas_md = pico_path / "mapas_gerais.md"
    mapas_md.write_text(
        "---\nmapas:\n  - caminho_imagem_mapa: img1.jpg\n---\nCorpo vazio\n", encoding="utf-8"
    )

    # 3. Cria croqui.yaml unificado
    croqui_yaml = pico_path / "croqui.yaml"
    croqui_data_in = {"nome": "Fake", "mapas_gerais": {"caminho": "mapas_gerais.md"}}
    with open(croqui_yaml, "w", encoding="utf-8") as f:
        serializar_yaml(croqui_data_in, f)

    # 4. Destinos
    dest_yaml = tmp_path / "compilado.yaml"
    dest_binarypb = tmp_path / "compilado.binarypb"

    # 5. Roda compilar_croqui
    compilado = compilar_croqui(pico_path, dest_yaml, dest_binarypb)

    assert dest_yaml.exists()
    assert dest_binarypb.exists()

    mapas_gerais = compilado["mapas_gerais"]
    assert "mapas" in mapas_gerais["conteudo"]
    assert mapas_gerais["conteudo"]["mapas"][0]["caminho_imagem_mapa"] == "img1.jpg"
    assert (
        compilado["picos"][0]["mapas_gerais"]["conteudo"]["mapas"][0]["caminho_imagem_mapa"]
        == "img1.jpg"
    )


def test_yaml_dump_preserva_aspas_em_strings_numericas():

    dados = {"id": "08", "label": "09", "normal": "texto", "octal_valido": "07"}
    yaml_gerado = serializar_yaml(dados, sort_keys=False)

    assert "'08'" in yaml_gerado or '"08"' in yaml_gerado, (
        f"YAML não preservou aspas em '08':\n{yaml_gerado}"
    )
    assert "'09'" in yaml_gerado or '"09"' in yaml_gerado, (
        f"YAML não preservou aspas em '09':\n{yaml_gerado}"
    )


from scripts.preparar_submissao_lib import garantir_comentarios_licenca


def test_yaml_sem_spdx(tmp_path):
    p = tmp_path / "croqui_sem_spdx.yaml"
    p.write_text("id: teste\nnome: Sem SPDX\n", encoding="utf-8")
    garantir_comentarios_licenca(p)
    with open(p, encoding="utf-8") as f:
        linhas = f.readlines()
    assert linhas[0].strip() == "# SPDX-License-Identifier: ODbL-1.0"
    assert linhas[1].strip() == "# Copyright (C) 2026 Aresta Climb Contributors"
    assert "id: teste" in "".join(linhas)


def test_yaml_com_spdx(tmp_path):
    p = tmp_path / "croqui_com_spdx.yaml"
    p.write_text(
        "# SPDX-License-Identifier: ODbL-1.0\nid: teste2\nnome: Com SPDX\n", encoding="utf-8"
    )
    garantir_comentarios_licenca(p)
    with open(p, encoding="utf-8") as f:
        texto = f.read()
    assert texto.count("SPDX-License-Identifier") == 1


def test_md_sem_spdx(tmp_path):
    p = tmp_path / "pico_sem_spdx.md"
    p.write_text("---\nnome: Pico\n---\n\nTexto\n", encoding="utf-8")
    garantir_comentarios_licenca(p)
    with open(p, encoding="utf-8") as f:
        linhas = f.readlines()
    assert linhas[0].strip() == "---"
    assert linhas[1].strip() == "# SPDX-License-Identifier: ODbL-1.0"
    assert linhas[2].strip() == "# Copyright (C) 2026 Aresta Climb Contributors"


def test_md_com_spdx(tmp_path):
    p = tmp_path / "pico_com_spdx.md"
    p.write_text(
        "---\n# SPDX-License-Identifier: ODbL-1.0\nnome: Pico 2\n---\n\nTexto\n", encoding="utf-8"
    )
    garantir_comentarios_licenca(p)
    with open(p, encoding="utf-8") as f:
        texto = f.read()
    assert texto.count("SPDX-License-Identifier") == 1


def test_md_sem_frontmatter(tmp_path):
    p = tmp_path / "pico_sem_frontmatter.md"
    p.write_text("# Titulo\n\nTexto\n", encoding="utf-8")
    garantir_comentarios_licenca(p)
    with open(p, encoding="utf-8") as f:
        texto = f.read()
    assert "SPDX-License-Identifier" not in texto


def test_yaml_corrige_spdx_errado_ou_incompleto(tmp_path):
    p = tmp_path / "croqui_corrige.yaml"
    p.write_text(
        "# Meu comentário\n# SPDX-License-Identifier: CC-BY\nid: corrige\n", encoding="utf-8"
    )
    garantir_comentarios_licenca(p)
    with open(p, encoding="utf-8") as f:
        linhas = f.readlines()
    assert linhas[0].strip() == "# SPDX-License-Identifier: ODbL-1.0"
    assert linhas[1].strip() == "# Copyright (C) 2026 Aresta Climb Contributors"
    assert linhas[2].strip() == "# Meu comentário"
    assert "id: corrige" in "".join(linhas)


def test_md_corrige_spdx_errado_ou_incompleto(tmp_path):
    p = tmp_path / "pico_corrige.md"
    conteudo = "---\n# copyright do ze\n# SPDX-License-Identifier: Outra-Coisa\n# spdx-license-identifier: duplicado\nnome: Pico\n---\nCorpo\n"
    p.write_text(conteudo, encoding="utf-8")
    garantir_comentarios_licenca(p)
    with open(p, encoding="utf-8") as f:
        linhas = f.readlines()
    assert linhas[0].strip() == "---"
    assert linhas[1].strip() == "# SPDX-License-Identifier: ODbL-1.0"
    assert linhas[2].strip() == "# Copyright (C) 2026 Aresta Climb Contributors"
    assert linhas[3].strip() == "nome: Pico"
    assert "copyright do ze" not in "".join(linhas).lower()


def test_limpar_arquivos_preserva_imagens_em_descricoes_markdown(tmp_path):
    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir()

    img_croqui = pasta_img / "croqui_desc.webp"
    img_croqui.write_text("dummy")
    img_sobre = pasta_img / "sobre_desc.webp"
    img_sobre.write_text("dummy")
    img_via = pasta_img / "via_desc.webp"
    img_via.write_text("dummy")
    img_trilha = pasta_img / "trilha_desc.webp"
    img_trilha.write_text("dummy")
    img_ponto = pasta_img / "ponto_desc.webp"
    img_ponto.write_text("dummy")
    img_sem_prefixo = pasta_img / "sem_prefixo.webp"
    img_sem_prefixo.write_text("dummy")
    img_md = pasta_img / "md_foto.webp"
    img_md.write_text("dummy")
    img_fm = pasta_img / "fm_foto.webp"
    img_fm.write_text("dummy")
    img_orfa = pasta_img / "orfam_real.webp"
    img_orfa.write_text("dummy")

    setor_md = tmp_path / "setor.md"
    setor_md.write_text(
        "---\nmapas:\n  - caminho_imagem_mapa: imagens/fm_foto.webp\n---\nTexto com ![Foto](imagens/md_foto.webp)\n",
        encoding="utf-8",
    )
    sobre_md = tmp_path / "sobre_o_local.md"
    sobre_md.write_text(
        "---\n---\nDetalhes do local: ![Local](imagens/sobre_desc.webp)\n",
        encoding="utf-8",
    )

    croqui_data = {
        "resumo": "Visão geral do croqui: ![Croqui](imagens/croqui_desc.webp) e tag vazia ![]()",
        "caminho_thumbnail": "sem_prefixo.webp",
        "paginas": {"explorar": [{"conteudo": {"caminho": "sobre_o_local.md"}}]},
        "setores_ou_grupos": [
            {"setor": {"caminho": "setor.md"}},
            {"setor": {"caminho": "setor.md"}},
            {
                "setor": {
                    "nome": "Setor 1",
                    "conteudo": {
                        "escaladas": [
                            {
                                "via_esportiva": {
                                    "nome": "Via 1",
                                    "descricao": "Crux do teto ![Crux](imagens/via_desc.webp)",
                                }
                            }
                        ],
                        "trilhas": [
                            {
                                "nome": "Caminho",
                                "descricao": "Subida íngreme ![Trilha](imagens/trilha_desc.webp)",
                            }
                        ],
                        "pontos_de_interesse": [
                            {
                                "nome": "Bica",
                                "descricao": "Água fresca ![Bica](imagens/ponto_desc.webp)",
                            }
                        ],
                    },
                }
            },
        ],
    }

    limpar_arquivos_nao_utilizados(tmp_path, croqui_data)

    assert img_croqui.exists(), "Imagem do resumo do croqui não deve ser deletada"
    assert img_sobre.exists(), "Imagem do botão sobre_o_local não deve ser deletada"
    assert img_via.exists(), "Imagem da descrição de via não deve ser deletada"
    assert img_trilha.exists(), "Imagem da descrição de trilha não deve ser deletada"
    assert img_ponto.exists(), "Imagem da descrição de ponto de interesse não deve ser deletada"
    assert img_sem_prefixo.exists(), (
        "Imagem referenciada sem prefixo imagens/ não deve ser deletada"
    )
    assert img_md.exists(), "Imagem dentro do corpo do .md não deve ser deletada"
    assert img_fm.exists(), "Imagem dentro do frontmatter do .md não deve ser deletada"
    assert not img_orfa.exists(), "Imagem órfã real deve ser deletada"


from scripts.preparar_submissao_lib import (
    computar_precomputados_croqui,
    computar_precomputados_grupo,
    computar_precomputados_setor,
    injetar_precomputados,
)


def test_computar_precomputados_setor():
    setor = {
        "escaladas": [
            {"via_esportiva": {"nome": "Via 1"}},
            {"via_multiplas_enfiadas": {"nome": "Paredao", "enfiadas": [{}]}},
            {"boulder": {"nome": "B1"}},
            {"tradicional": {"nome": "Movel"}},
            {"highline": {"nome": "Highline 1"}},
        ]
    }
    computar_precomputados_setor(setor)
    assert setor["precomputados"]["total_escaladas"] == 5
    assert setor["precomputados"]["total_esportivas"] == 1
    assert setor["precomputados"]["total_multiplas_enfiadas"] == 1
    assert setor["precomputados"]["total_boulders"] == 1
    assert setor["precomputados"]["total_moveis"] == 1
    assert setor["precomputados"]["total_highlines"] == 1


def test_computar_precomputados_vazio():
    setor = {"escaladas": []}
    computar_precomputados_setor(setor)
    assert len(setor["precomputados"]) == 0


def test_computar_precomputados_grupo():
    grupo = {
        "setores": [
            {
                "conteudo": {
                    "precomputados": {
                        "total_escaladas": 2,
                        "total_esportivas": 2,
                        "total_moveis": 0,
                        "total_boulders": 0,
                        "total_multiplas_enfiadas": 0,
                        "total_highlines": 0,
                    }
                }
            },
            {
                "conteudo": {
                    "precomputados": {
                        "total_escaladas": 3,
                        "total_esportivas": 1,
                        "total_moveis": 1,
                        "total_boulders": 1,
                        "total_multiplas_enfiadas": 0,
                        "total_highlines": 0,
                    }
                }
            },
        ]
    }
    computar_precomputados_grupo(grupo)
    assert grupo["precomputados"]["total_escaladas"] == 5
    assert grupo["precomputados"]["total_esportivas"] == 3
    assert grupo["precomputados"]["total_moveis"] == 1
    assert grupo["precomputados"]["total_boulders"] == 1
    assert "total_multiplas_enfiadas" not in grupo["precomputados"]
    assert "total_highlines" not in grupo["precomputados"]


def test_computar_precomputados_croqui():
    croqui = {
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "precomputados": {
                            "total_escaladas": 2,
                            "total_esportivas": 2,
                            "total_moveis": 0,
                            "total_boulders": 0,
                            "total_multiplas_enfiadas": 0,
                            "total_highlines": 0,
                        }
                    }
                }
            },
            {
                "grupo": {
                    "conteudo": {
                        "precomputados": {
                            "total_escaladas": 3,
                            "total_esportivas": 1,
                            "total_moveis": 1,
                            "total_boulders": 1,
                            "total_multiplas_enfiadas": 0,
                            "total_highlines": 0,
                        },
                        "setores": [{}, {}],
                    }
                }
            },
            {
                "setor": {
                    "conteudo": {
                        "precomputados": {
                            "total_escaladas": 1,
                            "total_esportivas": 0,
                            "total_moveis": 0,
                            "total_boulders": 0,
                            "total_multiplas_enfiadas": 1,
                            "total_highlines": 0,
                        }
                    }
                }
            },
        ]
    }
    computar_precomputados_croqui(croqui)
    assert croqui["precomputados"]["total_escaladas"] == 6
    assert croqui["precomputados"]["total_setores"] == 4  # 2 standalone + 2 in grupo
    assert croqui["precomputados"]["total_grupos"] == 1
    assert croqui["precomputados"]["total_esportivas"] == 3
    assert croqui["precomputados"]["total_moveis"] == 1
    assert croqui["precomputados"]["total_boulders"] == 1
    assert croqui["precomputados"]["total_multiplas_enfiadas"] == 1
    assert "total_highlines" not in croqui["precomputados"]


def test_injetar_precomputados():
    croqui = {
        "setores_ou_grupos": [
            {"setor": {"conteudo": {"escaladas": [{"via_esportiva": {}}, {"via_esportiva": {}}]}}},
            {"grupo": {"conteudo": {"setores": [{"conteudo": {"escaladas": [{"boulder": {}}]}}]}}},
        ]
    }
    injetar_precomputados(croqui)
    assert (
        croqui["setores_ou_grupos"][0]["setor"]["conteudo"]["precomputados"]["total_escaladas"] == 2
    )
    assert (
        croqui["setores_ou_grupos"][0]["setor"]["conteudo"]["precomputados"]["total_esportivas"]
        == 2
    )
    assert (
        croqui["setores_ou_grupos"][1]["grupo"]["conteudo"]["setores"][0]["conteudo"][
            "precomputados"
        ]["total_escaladas"]
        == 1
    )
    assert (
        croqui["setores_ou_grupos"][1]["grupo"]["conteudo"]["setores"][0]["conteudo"][
            "precomputados"
        ]["total_boulders"]
        == 1
    )
    assert (
        croqui["setores_ou_grupos"][1]["grupo"]["conteudo"]["precomputados"]["total_escaladas"] == 1
    )
    assert croqui["precomputados"]["total_escaladas"] == 3
    assert croqui["precomputados"]["total_setores"] == 2
    assert croqui["precomputados"]["total_grupos"] == 1
    assert croqui["precomputados"]["total_esportivas"] == 2
    assert croqui["precomputados"]["total_boulders"] == 1


def test_compilar_croqui_com_betas(tmp_path, capsys):
    """
    Testa se o compilador de croqui serializa corretamente o bloco betas limpo de uma escalada
    (incluindo FonteMidia.BLOG), emite AVISO quando há betas pendentes em curadoria_betas.md
    e omite curadoria_betas do compilado.binarypb e compilado.yaml.
    """

    from aresta_api.proto.generated import beta_pb2, croqui_pb2
    from scripts.preparar_submissao_lib import carregar_yaml, compilar_croqui

    pico_dir = tmp_path / "pico_teste"
    pico_dir.mkdir()

    # Cria setor com escalada contendo betas aprovados limpos
    setor_md = pico_dir / "setor_1.md"
    setor_conteudo = """---
nome: Setor Teste
escaladas:
  - uid: esc-1
    via_esportiva:
      nome: Via dos Betas
    betas:
      - url: https://www.youtube.com/watch?v=xyz123
        titulo: Beta Completo YouTube
        fonte: YOUTUBE
      - url: https://blogescalada.com/via-dos-betas
        titulo: Relato no Blog
        fonte: BLOG
---
Descrição do setor de teste.
"""
    setor_md.write_text(setor_conteudo, encoding="utf-8")

    # Cria curadoria_betas.md com itens não scorados, não revisados e rejeitados
    curadoria_md = pico_dir / "curadoria_betas.md"
    curadoria_conteudo = """---
escaladas:
  - escalada_uid: esc-1
    betas_nao_scorados:
      - midia:
          url: https://www.instagram.com/reel/abc/
          titulo: Reel Pendente
          fonte: INSTAGRAM
        snippets:
          - Subindo a Via dos Betas
    betas_nao_revisados:
      - midia:
          url: https://www.youtube.com/watch?v=def456
          titulo: Vídeo Avaliado pelo LLM
          fonte: YOUTUBE
        resultado_llm:
          llm_confidence_score: 92
          llm_reasoning: Vídeo mostra a via completa.
    betas_rejeitados:
      - url: https://www.youtube.com/watch?v=ruido999
        titulo: Vídeo Ruído
        fonte: YOUTUBE
---
"""
    curadoria_md.write_text(curadoria_conteudo, encoding="utf-8")

    # Cria croqui.yaml referenciando curadoria_betas.md
    croqui_yaml = pico_dir / "croqui.yaml"
    croqui_data = {
        "nome": "Croqui Teste Betas",
        "curadoria_betas": {"caminho": "curadoria_betas.md"},
        "setores_ou_grupos": [{"setor": {"caminho": "setor_1.md"}}],
    }
    with open(croqui_yaml, "w", encoding="utf-8") as f:
        serializar_yaml(croqui_data, f)

    destino_yaml = tmp_path / "compilado.yaml"
    destino_binarypb = tmp_path / "compilado.binarypb"

    compilar_croqui(pico_dir, destino_yaml, destino_binarypb)

    capturado = capsys.readouterr().out
    assert "AVISO" in capturado
    assert "2 beta(s) pendente(s)" in capturado

    # Verifica que curadoria_betas foi omitido do compilado.yaml
    yaml_compilado = carregar_yaml(destino_yaml.read_text(encoding="utf-8"))
    assert "curadoria_betas" not in yaml_compilado

    # Lê o binarypb gerado e valida o bloco betas e a omissão de curadoria_betas
    croqui_msg = croqui_pb2.Croqui()
    with open(destino_binarypb, "rb") as f:
        croqui_msg.ParseFromString(f.read())

    assert not croqui_msg.HasField("curadoria_betas")

    setor = croqui_msg.setores_ou_grupos[0].setor.conteudo
    assert len(setor.escaladas) == 1
    escalada = setor.escaladas[0]
    assert escalada.via_esportiva.nome == "Via dos Betas"
    assert len(escalada.betas) == 2

    beta_yt = escalada.betas[0]
    assert beta_yt.url == "https://www.youtube.com/watch?v=xyz123"
    assert beta_yt.titulo == "Beta Completo YouTube"
    assert beta_yt.fonte == beta_pb2.FonteMidia.YOUTUBE

    beta_blog = escalada.betas[1]
    assert beta_blog.url == "https://blogescalada.com/via-dos-betas"
    assert beta_blog.titulo == "Relato no Blog"
    assert beta_blog.fonte == beta_pb2.FonteMidia.BLOG


def test_precompilar_linhas_mapas_recursivo_valida_protobuf():
    """Testa que precompilar_linhas_mapas_recursivo gera campos compatíveis com o schema Protobuf."""
    from google.protobuf import json_format

    from aresta_api.proto.generated import croqui_pb2
    from scripts.preparar_submissao_lib import precompilar_linhas_mapas_recursivo

    croqui_data = {
        "id": "teste_croqui",
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [
                            {
                                "pontos_de_interesse": [
                                    {
                                        "id": "linha_1",
                                        "linha": {
                                            "conteudo": {
                                                "nos": [
                                                    {
                                                        "x": 10,
                                                        "y": 20,
                                                        "tipo": 1,
                                                        "rotulo": "1",
                                                    },
                                                    {"x": 50, "y": 80, "tipo": 3},
                                                    {"x": 90, "y": 120, "tipo": 5},
                                                ]
                                            }
                                        },
                                    }
                                ]
                            }
                        ],
                    }
                }
            }
        ],
    }

    precompilar_linhas_mapas_recursivo(croqui_data)

    pt = croqui_data["setores_ou_grupos"][0]["setor"]["conteudo"]["mapas"][0][
        "pontos_de_interesse"
    ][0]
    assert "compilado" in pt["linha"]
    assert "conteudo" not in pt["linha"]

    # Verifica marcadores
    marcadores = pt["linha"]["compilado"]["marcadores"]
    assert len(marcadores) == 3
    # O campo no schema é angulo_graus_x100
    assert "angulo_graus_x100" in marcadores[0]
    assert "angulo_tangente_graus_x100" not in marcadores[0]

    # Valida no Protobuf
    msg = croqui_pb2.Croqui()
    json_format.ParseDict(croqui_data, msg, ignore_unknown_fields=False)


def test_precompilar_linhas_mapas_ignora_nos_passagem_em_marcadores():
    """Testa que nós de PASSAGEM (tipo 0, 'PASSAGEM' ou omitido) não geram marcadores compilados."""
    from google.protobuf import json_format

    from aresta_api.proto.generated import croqui_pb2
    from scripts.preparar_submissao_lib import precompilar_linhas_mapas_recursivo

    croqui_data = {
        "id": "teste_passagem",
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [
                            {
                                "pontos_de_interesse": [
                                    {
                                        "id": "linha_com_passagens",
                                        "linha": {
                                            "conteudo": {
                                                "nos": [
                                                    {
                                                        "x": 10,
                                                        "y": 20,
                                                        "tipo": 1,
                                                        "rotulo": "1",
                                                    },
                                                    {"x": 30, "y": 40, "tipo": 0},
                                                    {"x": 50, "y": 60, "tipo": "PASSAGEM"},
                                                    {"x": 70, "y": 80},
                                                    {"x": 90, "y": 100, "tipo": 3},
                                                    {"x": 110, "y": 120, "tipo": 5},
                                                ]
                                            }
                                        },
                                    }
                                ]
                            }
                        ],
                    }
                }
            }
        ],
    }

    precompilar_linhas_mapas_recursivo(croqui_data)

    pt = croqui_data["setores_ou_grupos"][0]["setor"]["conteudo"]["mapas"][0][
        "pontos_de_interesse"
    ][0]
    compilado = pt["linha"]["compilado"]

    # O caminho SVG ainda contém todos os 6 pontos
    assert "caminho_svg" in compilado
    assert len(compilado["caminho_svg"]) > 0

    # Apenas os 3 nós semânticos (1, 3, 5) geram marcadores
    marcadores = compilado["marcadores"]
    assert len(marcadores) == 3
    tipos = [m["tipo"] for m in marcadores]
    assert tipos == [1, 3, 5]

    # Validação rigorosa no Protobuf
    msg = croqui_pb2.Croqui()
    json_format.ParseDict(croqui_data, msg, ignore_unknown_fields=False)


def test_precompilar_linhas_mapas_propaga_raio_e_tamanho_fonte_nos_marcadores():
    from google.protobuf import json_format

    from aresta_api.proto.generated import croqui_pb2

    croqui_data = {
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "mapas": [
                            {
                                "pontos_de_interesse": [
                                    {
                                        "id": "via_1",
                                        "linha": {
                                            "conteudo": {
                                                "nos": [
                                                    {
                                                        "x": 10,
                                                        "y": 20,
                                                        "tipo": 1,
                                                        "rotulo": "1",
                                                        "raio": 20,
                                                        "tamanho_fonte": 12,
                                                    },
                                                    {"x": 90, "y": 100, "tipo": 5},
                                                ]
                                            }
                                        },
                                    }
                                ]
                            }
                        ]
                    }
                }
            }
        ]
    }

    precompilar_linhas_mapas_recursivo(croqui_data)
    pt = croqui_data["setores_ou_grupos"][0]["setor"]["conteudo"]["mapas"][0][
        "pontos_de_interesse"
    ][0]
    marcadores = pt["linha"]["compilado"]["marcadores"]
    assert len(marcadores) == 2
    assert marcadores[0]["raio"] == 20
    assert marcadores[0]["tamanho_fonte"] == 12

    # Validação rigorosa no Protobuf
    msg = croqui_pb2.Croqui()
    json_format.ParseDict(croqui_data, msg, ignore_unknown_fields=False)


def test_precompilar_linhas_mapas_seta_direcional():
    """Testa que nós do tipo SETA_DIRECIONAL geram marcadores compilados com tipo e ângulo calculados."""
    from google.protobuf import json_format

    from aresta_api.proto.generated import croqui_pb2
    from scripts.preparar_submissao_lib import precompilar_linhas_mapas_recursivo

    croqui_data = {
        "id": "teste_seta",
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [
                            {
                                "pontos_de_interesse": [
                                    {
                                        "id": "linha_seta",
                                        "linha": {
                                            "conteudo": {
                                                "nos": [
                                                    {
                                                        "x": 0,
                                                        "y": 0,
                                                        "tipo": 1,
                                                        "rotulo": "1",
                                                    },
                                                    {
                                                        "x": 50,
                                                        "y": 50,
                                                        "tipo": 12,
                                                    },  # SETA_DIRECIONAL
                                                    {"x": 100, "y": 100, "tipo": 5},  # TOP
                                                ]
                                            }
                                        },
                                    }
                                ]
                            }
                        ],
                    }
                }
            }
        ],
    }

    precompilar_linhas_mapas_recursivo(croqui_data)

    pt = croqui_data["setores_ou_grupos"][0]["setor"]["conteudo"]["mapas"][0][
        "pontos_de_interesse"
    ][0]
    compilado = pt["linha"]["compilado"]
    marcadores = compilado["marcadores"]
    assert len(marcadores) == 3

    marcador_seta = marcadores[1]
    assert marcador_seta["tipo"] == 12
    assert marcador_seta["x"] == 50
    assert marcador_seta["y"] == 50
    # O ângulo de uma linha diagonal (0,0) -> (50,50) -> (100,100) deve ser próximo de 45 graus (4500 em x100)
    assert 4000 <= marcador_seta["angulo_graus_x100"] <= 5000

    # Validação rigorosa no Protobuf
    msg = croqui_pb2.Croqui()
    json_format.ParseDict(croqui_data, msg, ignore_unknown_fields=False)
    assert (
        msg.setores_ou_grupos[0]
        .setor.conteudo.mapas[0]
        .pontos_de_interesse[0]
        .linha.compilado.marcadores[1]
        .tipo
        == croqui_pb2.NoTrajeto.SETA_DIRECIONAL
    )

    # Valida serialização e desserialização binária (.binarypb)
    bin_bytes = msg.SerializeToString()
    msg_recuperado = croqui_pb2.Croqui()
    msg_recuperado.ParseFromString(bin_bytes)
    marcador_recuperado = (
        msg_recuperado.setores_ou_grupos[0]
        .setor.conteudo.mapas[0]
        .pontos_de_interesse[0]
        .linha.compilado.marcadores[1]
    )
    assert marcador_recuperado.tipo == croqui_pb2.NoTrajeto.SETA_DIRECIONAL
    assert marcador_recuperado.x == 50
    assert marcador_recuperado.y == 50
    assert marcador_recuperado.angulo_graus_x100 == marcador_seta["angulo_graus_x100"]


def test_precompilar_linhas_mapas_recursivo_propaga_cor_individual_no():
    """Valida que precompilar_linhas_mapas_recursivo propaga cor de NoTrajeto para MarcadorCompilado."""
    from google.protobuf import json_format

    from aresta_api.proto.generated import croqui_pb2

    croqui_data = {
        "id": "teste_croqui_cor_no",
        "nome": "Croqui Cor No",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Setor 1",
                        "mapas": [
                            {
                                "pontos_de_interesse": [
                                    {
                                        "uid": "lin_cor_123456",
                                        "cor": "#FFD600",
                                        "linha": {
                                            "conteudo": {
                                                "nos": [
                                                    {
                                                        "x": 10,
                                                        "y": 100,
                                                        "tipo": "CIRCULO_IDENTIFICADOR",
                                                        "rotulo": "1",
                                                    },
                                                    {
                                                        "x": 10,
                                                        "y": 10,
                                                        "tipo": "TOP_PARADA",
                                                        "cor": "#00E5FF",
                                                    },
                                                ]
                                            }
                                        },
                                    }
                                ]
                            }
                        ],
                    }
                }
            }
        ],
    }

    precompilar_linhas_mapas_recursivo(croqui_data)

    marcadores = croqui_data["setores_ou_grupos"][0]["setor"]["conteudo"]["mapas"][0][
        "pontos_de_interesse"
    ][0]["linha"]["compilado"]["marcadores"]
    assert len(marcadores) == 2
    assert "cor" not in marcadores[0]
    assert marcadores[1]["cor"] == "#00E5FF"

    msg = croqui_pb2.Croqui()
    json_format.ParseDict(croqui_data, msg, ignore_unknown_fields=False)
    m0, m1 = (
        msg.setores_ou_grupos[0]
        .setor.conteudo.mapas[0]
        .pontos_de_interesse[0]
        .linha.compilado.marcadores
    )
    assert not m0.HasField("cor")
    assert m1.HasField("cor")
    assert m1.cor == "#00E5FF"


def test_expandir_arquivo_generico_grupo_com_lista_setores_vazia(tmp_path):
    arquivo_grupo = tmp_path / "grupo_boulders.md"
    arquivo_grupo.write_text(
        "---\nnome: Bloco Central\nsetores: []\n---\nDescrição do grupo de boulders\n",
        encoding="utf-8",
    )

    # Quando o objeto de referência declara tipo 'grupo' ou o arquivo possui a chave setores
    obj_ref = {"caminho": "grupo_boulders.md"}
    tipo_out, dados = expandir_arquivo_generico(obj_ref, tmp_path, tipo_esperado="grupo")

    assert tipo_out == "grupo"
    assert dados["conteudo"]["nome"] == "Bloco Central"
    assert dados["conteudo"]["setores"] == []
    assert "setor" not in dados


def test_expandir_setores_ou_grupos_recursivo_preserva_grupo_vazio(tmp_path):
    arquivo_grupo = tmp_path / "grupo_boulders.md"
    arquivo_grupo.write_text("---\nnome: Boulders\nsetores: []\n---\n", encoding="utf-8")
    setores_ou_grupos_raw = [{"grupo": {"caminho": "grupo_boulders.md"}}]
    resultado = expandir_setores_ou_grupos_recursivo(setores_ou_grupos_raw, tmp_path)
    assert len(resultado) == 1
    assert "grupo" in resultado[0]
    assert "setor" not in resultado[0]
    assert resultado[0]["grupo"]["conteudo"]["setores"] == []


def test_salvar_md_com_frontmatter_grava_comentarios_spdx_e_copyright(tmp_path):
    from scripts.preparar_submissao_lib import salvar_md_com_frontmatter

    arquivo_md = tmp_path / "setor_teste.md"
    frontmatter = {"nome": "Setor Teste", "grau": "V3"}
    corpo = "Descricao do setor de teste\n"

    salvar_md_com_frontmatter(arquivo_md, frontmatter, corpo)

    linhas = arquivo_md.read_text(encoding="utf-8").splitlines()
    assert len(linhas) >= 3
    assert linhas[0].strip() == "---"
    assert linhas[1].strip() == "# SPDX-License-Identifier: ODbL-1.0"
    assert linhas[2].strip() == "# Copyright (C) 2026 Aresta Climb Contributors"
    assert "nome: Setor Teste" in arquivo_md.read_text(encoding="utf-8")
    assert "Descricao do setor de teste" in arquivo_md.read_text(encoding="utf-8")


def test_garantir_comentarios_licenca_yaml_ja_correto_nao_reescreve(tmp_path):
    from scripts.preparar_submissao_lib import garantir_comentarios_licenca

    arquivo_yaml = tmp_path / "correto.yaml"
    arquivo_yaml.write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "versao: 1\n",
        encoding="utf-8",
    )
    os.utime(arquivo_yaml, ns=(1_000_000_000, 1_000_000_000))

    garantir_comentarios_licenca(arquivo_yaml)

    assert arquivo_yaml.stat().st_mtime_ns == 1_000_000_000


def test_garantir_comentarios_licenca_md_ja_correto_nao_reescreve(tmp_path):
    from scripts.preparar_submissao_lib import garantir_comentarios_licenca

    arquivo_md = tmp_path / "correto.md"
    arquivo_md.write_text(
        "---\n"
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "nome: Setor\n"
        "---\n"
        "Descricao\n",
        encoding="utf-8",
    )
    os.utime(arquivo_md, ns=(1_000_000_000, 1_000_000_000))

    garantir_comentarios_licenca(arquivo_md)

    assert arquivo_md.stat().st_mtime_ns == 1_000_000_000


def test_garantir_comentarios_licenca_yaml_injeta_se_ausente(tmp_path):
    from scripts.preparar_submissao_lib import garantir_comentarios_licenca

    arquivo_yaml = tmp_path / "sem_licenca.yaml"
    arquivo_yaml.write_text("versao: 1\n", encoding="utf-8")

    garantir_comentarios_licenca(arquivo_yaml)

    linhas = arquivo_yaml.read_text(encoding="utf-8").splitlines()
    assert linhas[0].strip() == "# SPDX-License-Identifier: ODbL-1.0"
    assert linhas[1].strip() == "# Copyright (C) 2026 Aresta Climb Contributors"
    assert "versao: 1" in linhas[2]


def test_garantir_comentarios_licenca_trata_erro_de_leitura(tmp_path, capsys):
    from scripts.preparar_submissao_lib import garantir_comentarios_licenca

    arquivo_inexistente = tmp_path / "nao_existe.md"
    garantir_comentarios_licenca(arquivo_inexistente)

    captured = capsys.readouterr()
    assert "Erro ao ler" in captured.out


def test_garantir_comentarios_licenca_arquivo_vazio(tmp_path):
    from scripts.preparar_submissao_lib import garantir_comentarios_licenca

    arquivo_vazio = tmp_path / "vazio.md"
    arquivo_vazio.write_text("", encoding="utf-8")

    garantir_comentarios_licenca(arquivo_vazio)
    assert arquivo_vazio.read_text(encoding="utf-8") == ""


def test_garantir_comentarios_licenca_extensao_nao_suportada(tmp_path):
    from scripts.preparar_submissao_lib import garantir_comentarios_licenca

    arquivo_txt = tmp_path / "arquivo.txt"
    arquivo_txt.write_text("texto qualquer", encoding="utf-8")

    garantir_comentarios_licenca(arquivo_txt)
    assert arquivo_txt.read_text(encoding="utf-8") == "texto qualquer"


def test_garantir_comentarios_licenca_md_sem_frontmatter(tmp_path):
    from scripts.preparar_submissao_lib import garantir_comentarios_licenca

    arquivo_md = tmp_path / "sem_frontmatter.md"
    arquivo_md.write_text("# Apenas Markdown sem Frontmatter\n", encoding="utf-8")

    garantir_comentarios_licenca(arquivo_md)
    assert arquivo_md.read_text(encoding="utf-8") == "# Apenas Markdown sem Frontmatter\n"


def test_garantir_comentarios_licenca_substitui_comentarios_antigos_yaml(tmp_path):
    from scripts.preparar_submissao_lib import garantir_comentarios_licenca

    arquivo_yaml = tmp_path / "comentarios_antigos.yaml"
    arquivo_yaml.write_text(
        "# comentario qualquer\n"
        "# spdx-license-identifier: MIT\n"
        "# copyright (c) 2020 Antigo\n"
        "versao: 1\n",
        encoding="utf-8",
    )

    garantir_comentarios_licenca(arquivo_yaml)

    linhas = arquivo_yaml.read_text(encoding="utf-8").splitlines()
    assert linhas[0].strip() == "# SPDX-License-Identifier: ODbL-1.0"
    assert linhas[1].strip() == "# Copyright (C) 2026 Aresta Climb Contributors"
    assert not any("MIT" in l for l in linhas)
    assert not any("2020" in l for l in linhas)


def test_garantir_comentarios_licenca_substitui_comentarios_antigos_md(tmp_path):
    from scripts.preparar_submissao_lib import garantir_comentarios_licenca

    arquivo_md = tmp_path / "comentarios_antigos.md"
    arquivo_md.write_text(
        "---\n"
        "# spdx-license-identifier: BSD-3-Clause\n"
        "# copyright (c) 2020 Antigo\n"
        "nome: Setor\n"
        "---\n"
        "Descricao\n",
        encoding="utf-8",
    )

    garantir_comentarios_licenca(arquivo_md)

    linhas = arquivo_md.read_text(encoding="utf-8").splitlines()
    assert linhas[0].strip() == "---"
    assert linhas[1].strip() == "# SPDX-License-Identifier: ODbL-1.0"
    assert linhas[2].strip() == "# Copyright (C) 2026 Aresta Climb Contributors"
    assert not any("BSD-3-Clause" in l for l in linhas)


def test_corrigir_markdowns_com_mapas_em_escaladas(tmp_path):
    from PIL import Image

    from scripts.preparar_submissao_lib import corrigir_setores_ou_grupos_recursivo

    # Cria imagem em raw_pdf_contents/imagens/bloco_1/foto_boulder.webp
    pasta_raw = tmp_path / "raw_pdf_contents" / "imagens" / "bloco_1"
    pasta_raw.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (300, 200), color=(10, 20, 30))
    img_path = pasta_raw / "foto_boulder.webp"
    img.save(img_path, format="WEBP")

    md_path = tmp_path / "setor.md"
    conteudo_md = (
        "---\n"
        "nome: Bloco Central\n"
        "escaladas:\n"
        "  - boulder:\n"
        "      nome: Sit Start\n"
        "    mapas:\n"
        "      - caminho_imagem_mapa: raw_pdf_contents/imagens/bloco_1/foto_boulder.webp\n"
        "---\n"
        "Descricao do bloco\n"
    )
    md_path.write_text(conteudo_md, encoding="utf-8")

    setores_ou_grupos = [{"setor": {"caminho": "setor.md"}}]

    corrigir_setores_ou_grupos_recursivo(setores_ou_grupos, tmp_path)

    novo_conteudo = md_path.read_text(encoding="utf-8")
    assert "imagens/bloco_1_foto_boulder.webp" in novo_conteudo
    assert (tmp_path / "imagens" / "bloco_1_foto_boulder.webp").exists()


def test_validar_referencias_mapas_em_escalada():
    from scripts.preparar_submissao_lib import validar_referencias_mapa

    croqui_data = {
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "nome": "Bloco 1",
                        "escaladas": [
                            {
                                "boulder": {"nome": "Saída"},
                                "mapas": [
                                    {
                                        "pontos_de_interesse": [{"id": "p1", "label": "Agarra 1"}],
                                        "referencias": [
                                            {
                                                "ids": ["p1", "p1"]
                                            }  # ID duplicado na mesma referência
                                        ],
                                    }
                                ],
                            }
                        ],
                    }
                }
            }
        ],
    }

    erros = validar_referencias_mapa(croqui_data)
    assert len(erros) >= 1
    assert any("p1" in e and "duplicado" in e for e in erros)


def test_migracao_imagens_redimensiona_por_tipo_entidade(tmp_path):
    """
    Valida que imagens migradas de raw_pdf_contents/ para imagens/ são comprimidas
    e redimensionadas respeitando o perfil da entidade:
    - 2.5 MP @ Q85 para mapas de setor/grupo
    - 1.0 MP @ Q85 para mapas de escalada
    """
    from PIL import Image

    from scripts.preparar_submissao_lib import corrigir_setores_ou_grupos_recursivo

    pasta_raw = tmp_path / "raw_pdf_contents" / "imagens" / "bloco"
    pasta_raw.mkdir(parents=True, exist_ok=True)

    # Imagem de 3.0 MP (2000 x 1500 = 3.000.000 > 2.5 MP e > 1.0 MP)
    img_setor_path = pasta_raw / "foto_setor.webp"
    img_esc_path = pasta_raw / "foto_escalada.webp"

    img_grande = Image.new("RGB", (2000, 1500), color=(100, 120, 140))
    img_grande.save(img_setor_path, format="WEBP")
    img_grande.save(img_esc_path, format="WEBP")

    md_path = tmp_path / "setor.md"
    conteudo_md = (
        "---\n"
        "nome: Setor Teste\n"
        "mapas:\n"
        "  - caminho_imagem_mapa: raw_pdf_contents/imagens/bloco/foto_setor.webp\n"
        "escaladas:\n"
        "  - boulder:\n"
        "      nome: Boulder Teste\n"
        "    mapas:\n"
        "      - caminho_imagem_mapa: raw_pdf_contents/imagens/bloco/foto_escalada.webp\n"
        "---\n"
        "Descricao do setor\n"
    )
    md_path.write_text(conteudo_md, encoding="utf-8")

    setores_ou_grupos = [{"setor": {"caminho": "setor.md"}}]

    corrigir_setores_ou_grupos_recursivo(setores_ou_grupos, tmp_path)

    img_setor_dest = tmp_path / "imagens" / "bloco_foto_setor.webp"
    img_esc_dest = tmp_path / "imagens" / "bloco_foto_escalada.webp"

    assert img_setor_dest.exists()
    assert img_esc_dest.exists()

    with Image.open(img_setor_dest) as img_s:
        area_s = img_s.width * img_s.height
        assert area_s <= 2_500_000
        assert abs((img_s.width / img_s.height) - (2000 / 1500)) < 0.05

    with Image.open(img_esc_dest) as img_e:
        area_e = img_e.width * img_e.height
        assert area_e <= 1_000_000
        assert abs((img_e.width / img_e.height) - (2000 / 1500)) < 0.05


def test_compilar_croqui_com_mapas_gerais_e_mapas_de_escaladas(tmp_path):
    """
    Testa se o compilador de croqui compila e serializa para Protobuf (binarypb e yaml)
    com sucesso um croqui contendo mapas gerais (no pico), mapas de setor e
    mapas específicos dentro de escaladas individuais com pontos de interesse.
    """

    from aresta_api.proto.generated import croqui_pb2
    from scripts.preparar_submissao_lib import compilar_croqui

    pico_dir = tmp_path / "pico_completo"
    pico_dir.mkdir()

    # 1. Mapas gerais
    mapas_gerais_md = pico_dir / "mapas_gerais.md"
    mapas_gerais_md.write_text(
        "---\n"
        "mapas:\n"
        "  - caminho_imagem_mapa: imagens/mapa_geral.webp\n"
        "    largura_mapa: 1920\n"
        "    altura_mapa: 1080\n"
        "---\n",
        encoding="utf-8",
    )

    # 2. Setor com mapa de setor e escalada com mapa próprio
    setor_md = pico_dir / "setor_1.md"
    setor_conteudo = (
        "---\n"
        "nome: Setor Falésia Alta\n"
        "mapas:\n"
        "  - caminho_imagem_mapa: imagens/mapa_setor.webp\n"
        "    largura_mapa: 2000\n"
        "    altura_mapa: 1200\n"
        "    referencias:\n"
        "      - escalada: Super Via\n"
        "        ids:\n"
        "          - '01'\n"
        "escaladas:\n"
        "  - via_esportiva:\n"
        "      nome: Super Via\n"
        "      dificuldade: BR_7A\n"
        "      descricao: Croqui detalhado da via\n"
        "    mapas:\n"
        "      - caminho_imagem_mapa: imagens/croqui_super_via.webp\n"
        "        largura_mapa: 800\n"
        "        altura_mapa: 1200\n"
        "        pontos_de_interesse:\n"
        "          - uid: start\n"
        "            rotulo: Start\n"
        "            circulo:\n"
        "              x: 400\n"
        "              y: 1100\n"
        "              raio: 20\n"
        "          - uid: crux\n"
        "            rotulo: Crux\n"
        "            circulo:\n"
        "              x: 420\n"
        "              y: 600\n"
        "              raio: 15\n"
        "          - uid: top\n"
        "            rotulo: Top\n"
        "            quadrado:\n"
        "              x: 410\n"
        "              y: 100\n"
        "              lado: 30\n"
        "---\n"
        "Descrição da Falésia Alta.\n"
    )
    setor_md.write_text(setor_conteudo, encoding="utf-8")

    # 3. croqui.yaml unificado
    croqui_yaml = pico_dir / "croqui.yaml"
    croqui_data = {
        "nome": "Croqui Teste Completo",
        "mapas_gerais": {"caminho": "mapas_gerais.md"},
        "setores_ou_grupos": [{"setor": {"caminho": "setor_1.md"}}],
    }
    with open(croqui_yaml, "w", encoding="utf-8") as f:
        serializar_yaml(croqui_data, f)

    destino_yaml = tmp_path / "compilado.yaml"
    destino_binarypb = tmp_path / "compilado.binarypb"

    compilar_croqui(pico_dir, destino_yaml, destino_binarypb)

    assert destino_yaml.exists()
    assert destino_binarypb.exists()

    # Validação no modelo Protobuf (raiz e espelho dual-write v4)
    croqui_msg = croqui_pb2.Croqui()
    with open(destino_binarypb, "rb") as f:
        croqui_msg.ParseFromString(f.read())

    assert len(croqui_msg.mapas_gerais.conteudo.mapas) == 1
    assert (
        croqui_msg.mapas_gerais.conteudo.mapas[0].caminho_imagem_mapa == "imagens/mapa_geral.webp"
    )
    assert croqui_msg.picos[0].mapas_gerais == croqui_msg.mapas_gerais

    setor = croqui_msg.setores_ou_grupos[0].setor.conteudo
    assert len(setor.mapas) == 1
    assert setor.mapas[0].caminho_imagem_mapa == "imagens/mapa_setor.webp"

    assert len(setor.escaladas) == 1
    escalada = setor.escaladas[0]
    assert escalada.via_esportiva.nome == "Super Via"
    assert escalada.via_esportiva.descricao == "Croqui detalhado da via"
    assert len(escalada.mapas) == 1
    mapa_esc = escalada.mapas[0]
    assert mapa_esc.caminho_imagem_mapa == "imagens/croqui_super_via.webp"
    assert mapa_esc.largura_mapa == 800
    assert mapa_esc.altura_mapa == 1200
    assert len(mapa_esc.pontos_de_interesse) == 3
    uids_pois = [poi.uid for poi in mapa_esc.pontos_de_interesse]
    assert "start" in uids_pois
    assert "crux" in uids_pois
    assert "top" in uids_pois


def test_corrigir_database_migra_mapas_gerais_de_raw_pdf_contents(tmp_path):
    """
    Testa se corrigir_database move e comprime imagens de mapas gerais de
    raw_pdf_contents/imagens/mapas_gerais/p0_i3.webp para imagens/mapas_gerais_p0_i3.webp,
    atualizando o arquivo mapas_gerais.md e preservando-o contra a limpeza de órfãos.
    """
    from PIL import Image

    from scripts.preparar_submissao_lib import corrigir_database, parse_md_com_frontmatter

    # 1. Cria a pasta e imagem em raw_pdf_contents
    raw_mapas_dir = tmp_path / "raw_pdf_contents" / "imagens" / "mapas_gerais"
    raw_mapas_dir.mkdir(parents=True, exist_ok=True)
    img_orig = raw_mapas_dir / "p0_i3.webp"
    img = Image.new("RGB", (800, 600), color=(50, 100, 150))
    img.save(img_orig, format="WEBP")

    # 2. Cria mapas_gerais.md apontando para raw_pdf_contents
    mapas_gerais_md = tmp_path / "mapas_gerais.md"
    conteudo_md = (
        "---\n"
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "mapas:\n"
        "  - caminho_imagem_mapa: raw_pdf_contents/imagens/mapas_gerais/p0_i3.webp\n"
        "    largura_mapa: 800\n"
        "    altura_mapa: 600\n"
        "    pontos_de_interesse:\n"
        "      - id: Ponto_1\n"
        "        label: Ponto 1\n"
        "        circulo:\n"
        "          x: 100\n"
        "          y: 200\n"
        "          raio: 15\n"
        "---\n"
    )
    mapas_gerais_md.write_text(conteudo_md, encoding="utf-8")

    # 3. Cria croqui.yaml
    croqui_yaml = tmp_path / "croqui.yaml"
    croqui_data = {
        "id": "teste_croqui_lenheiro",
        "nome": "Croqui Teste Lenheiro",
        "ultima_migracao": 7,
        "mapas_gerais": {"caminho": "mapas_gerais.md"},
    }
    with open(croqui_yaml, "w", encoding="utf-8") as f:
        serializar_yaml(croqui_data, f)

    # Executa corrigir_database
    corrigir_database(tmp_path)

    # Verifica se a imagem foi movida e comprimida no diretório imagens/
    img_esperada = tmp_path / "imagens" / "mapas_gerais_p0_i3.webp"
    assert img_esperada.exists(), f"A imagem {img_esperada} não foi criada em imagens/"

    # Verifica se o arquivo mapas_gerais.md foi atualizado
    fm, _ = parse_md_com_frontmatter(mapas_gerais_md)
    assert fm is not None
    assert "mapas" in fm
    assert fm["mapas"][0]["caminho_imagem_mapa"] == "imagens/mapas_gerais_p0_i3.webp"


def test_corrigir_database_migra_mapas_gerais_inline_no_yaml(tmp_path):
    """
    Testa se corrigir_database processa mapas gerais estruturados inline no croqui.yaml,
    movendo imagens de raw_pdf_contents e salvando o croqui.yaml com o caminho corrigido.
    """
    from PIL import Image

    from scripts.preparar_submissao_lib import corrigir_database

    raw_mapas_dir = tmp_path / "raw_pdf_contents" / "imagens" / "mapas_gerais"
    raw_mapas_dir.mkdir(parents=True, exist_ok=True)
    img_orig = raw_mapas_dir / "p0_i3.webp"
    img = Image.new("RGB", (400, 300), color=(20, 40, 60))
    img.save(img_orig, format="WEBP")

    croqui_yaml = tmp_path / "croqui.yaml"
    croqui_data = {
        "id": "teste_inline",
        "nome": "Croqui Inline",
        "ultima_migracao": 7,
        "mapas_gerais": {
            "conteudo": {
                "mapas": [
                    {
                        "caminho_imagem_mapa": "raw_pdf_contents/imagens/mapas_gerais/p0_i3.webp",
                        "largura_mapa": 400,
                        "altura_mapa": 300,
                    }
                ]
            }
        },
    }
    with open(croqui_yaml, "w", encoding="utf-8") as f:
        serializar_yaml(croqui_data, f)

    corrigir_database(tmp_path)

    img_esperada = tmp_path / "imagens" / "mapas_gerais_p0_i3.webp"
    assert img_esperada.exists()

    with open(croqui_yaml, encoding="utf-8") as f:
        dados_atualizados = carregar_yaml(f)

    assert (
        dados_atualizados["mapas_gerais"]["conteudo"]["mapas"][0]["caminho_imagem_mapa"]
        == "imagens/mapas_gerais_p0_i3.webp"
    )


def test_corrigir_mapas_gerais_casos_borda(tmp_path):
    """Testa entradas inválidas e arquivo MD sem frontmatter em corrigir_mapas_gerais."""
    from scripts.preparar_submissao_lib import corrigir_mapas_gerais

    # Entradas inválidas retornam False
    assert not corrigir_mapas_gerais(None, tmp_path)
    assert not corrigir_mapas_gerais("invalido", tmp_path)
    assert not corrigir_mapas_gerais({}, tmp_path)

    # Arquivo MD sem frontmatter
    md_sem_fm = tmp_path / "mapas_sem_fm.md"
    md_sem_fm.write_text("Apenas texto sem cabecalho frontmatter", encoding="utf-8")
    assert not corrigir_mapas_gerais({"caminho": "mapas_sem_fm.md"}, tmp_path)


def test_corrigir_mapas_gerais_com_metadados_json_e_coordenadas(tmp_path):
    """Testa integração de JSON de metadados e conversão para E7 em mapas gerais (MD e inline)."""
    import json

    from PIL import Image

    from scripts.preparar_submissao_lib import corrigir_mapas_gerais, parse_md_com_frontmatter

    raw_dir = tmp_path / "raw_pdf_contents" / "imagens" / "mapas_gerais"
    raw_dir.mkdir(parents=True, exist_ok=True)
    img_raw = raw_dir / "p0_i3.webp"
    Image.new("RGB", (100, 100)).save(img_raw, format="WEBP")

    json_raw = raw_dir / "p0_i3.json"
    json_raw.write_text(
        json.dumps(
            {
                "dimensoes_imagem": {"largura": 500, "altura": 400},
                "pontos_de_interesse": [{"id": "poi_1", "label": "Ponto Extraido"}],
            }
        ),
        encoding="utf-8",
    )

    # 1. Teste via arquivo .md
    md_path = tmp_path / "mapas_gerais_meta.md"
    md_path.write_text(
        "---\n"
        "mapas:\n"
        "  - caminho_imagem_mapa: raw_pdf_contents/imagens/mapas_gerais/p0_i3.webp\n"
        "    latitude: -20.123456\n"
        "    longitude: -44.654321\n"
        "---\n",
        encoding="utf-8",
    )

    corrigir_mapas_gerais({"caminho": "mapas_gerais_meta.md"}, tmp_path)

    fm, _ = parse_md_com_frontmatter(md_path)
    assert fm["mapas"][0]["largura_mapa"] == 500
    assert fm["mapas"][0]["altura_mapa"] == 400
    assert fm["mapas"][0]["latitude"] == -201234560
    assert fm["mapas"][0]["pontos_de_interesse"][0]["id"] == "poi_1"

    # 2. Teste via YAML inline
    inline_raw = {
        "conteudo": {
            "mapas": [
                {
                    "caminho_imagem_mapa": "raw_pdf_contents/imagens/mapas_gerais/p0_i3.webp",
                    "latitude": -21.0,
                    "longitude": -43.0,
                }
            ]
        }
    }
    modificado = corrigir_mapas_gerais(inline_raw, tmp_path)
    assert modificado is True
    mapa_inline = inline_raw["conteudo"]["mapas"][0]
    assert mapa_inline["caminho_imagem_mapa"] == "imagens/mapas_gerais_p0_i3.webp"
    assert mapa_inline["largura_mapa"] == 500
    assert mapa_inline["latitude"] == -210000000


def test_desduplicar_referencias_ignora_escaladas(tmp_path: Path):
    from scripts.preparar_submissao_lib import (
        desduplicar_referencias_no_md,
        parse_md_com_frontmatter,
        salvar_md_com_frontmatter,
    )

    # Prepara pasta de imagens e imagem fictícia
    img_dir = tmp_path / "imagens"
    img_dir.mkdir(parents=True, exist_ok=True)
    img_file = img_dir / "parede.webp"
    img_file.write_bytes(b"dummy image")

    md_path = tmp_path / "setor_teste.md"
    frontmatter = {
        "nome": "Setor Teste",
        "mapas": [{"caminho_imagem_mapa": "imagens/parede.webp"}],
        "escaladas": [
            {"nome": "Via 1", "mapas": [{"caminho_imagem_mapa": "imagens/parede.webp"}]},
            {"nome": "Via 2", "mapas": [{"caminho_imagem_mapa": "imagens/parede.webp"}]},
        ],
    }
    salvar_md_com_frontmatter(md_path, frontmatter, "Texto descritivo")

    desduplicar_referencias_no_md(md_path, tmp_path)

    fm_atualizado, _ = parse_md_com_frontmatter(md_path)
    # A imagem do mapa geral deve continuar sendo imagens/parede.webp
    assert fm_atualizado["mapas"][0]["caminho_imagem_mapa"] == "imagens/parede.webp"
    # As escaladas devem continuar apontando para a mesma imagem original sem criar _2.webp ou _3.webp
    assert fm_atualizado["escaladas"][0]["mapas"][0]["caminho_imagem_mapa"] == "imagens/parede.webp"
    assert fm_atualizado["escaladas"][1]["mapas"][0]["caminho_imagem_mapa"] == "imagens/parede.webp"
    # Nenhuma imagem duplicada deve ter sido criada no disco
    assert not (img_dir / "parede_2.webp").exists()
    assert not (img_dir / "parede_3.webp").exists()


def test_corrigir_setores_remove_poi_de_escaladas(tmp_path: Path):
    from scripts.preparar_submissao_lib import (
        corrigir_setores_ou_grupos_recursivo,
        parse_md_com_frontmatter,
        salvar_md_com_frontmatter,
    )

    md_path = tmp_path / "setor_pois.md"
    frontmatter = {
        "nome": "Setor POIs",
        "escaladas": [
            {
                "nome": "Via com POI",
                "mapas": [
                    {
                        "caminho_imagem_mapa": "imagens/parede.webp",
                        "pontos_de_interesse": [
                            {"id": "1", "circulo": {"x": 10, "y": 10, "raio": 5}}
                        ],
                    }
                ],
            }
        ],
    }
    salvar_md_com_frontmatter(md_path, frontmatter, "Texto")

    setores_raw = [{"setor": {"caminho": "setor_pois.md"}}]
    corrigir_setores_ou_grupos_recursivo(setores_raw, tmp_path)

    fm_atualizado, _ = parse_md_com_frontmatter(md_path)
    mapa_esc = fm_atualizado["escaladas"][0]["mapas"][0]
    # Pontos de interesse não devem existir em mapas de escaladas
    assert "pontos_de_interesse" not in mapa_esc


def test_validar_referencias_mapa_aviso_mapa_duplicado():
    from scripts.preparar_submissao_lib import validar_referencias_mapa

    croqui = {
        "nome": "Croqui Teste",
        "setores_ou_grupos": [
            {
                "setor": {
                    "nome": "Setor 1",
                    "mapas": [{"caminho_imagem_mapa": "imagens/parede.webp"}],
                    "escaladas": [
                        {
                            "nome": "Via 1",
                            "mapas": [{"caminho_imagem_mapa": "imagens/parede.webp"}],
                        }
                    ],
                }
            }
        ],
    }
    erros = validar_referencias_mapa(croqui)
    assert any(
        "A imagem de mapa 'imagens/parede.webp' no croqui 'Croqui Teste' está sendo exibida em mais de um local"
        in e
        for e in erros
    )
    assert any("duplicação indevida de informação" in e for e in erros)


def test_corrigir_database_audita_uids_sucesso(tmp_path: Path):

    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.preparar_submissao_lib import corrigir_database

    croqui_uid = gerar_uid()
    setor_uid = gerar_uid()
    esc_uid = gerar_uid()
    poi_uid = gerar_uid()

    md_content = f"""---
uid: '{setor_uid}'
nome: Setor Teste
mapas:
  - caminho_imagem_mapa: imagens/mapa.webp
    pontos_de_interesse:
      - uid: '{poi_uid}'
        id: '1'
        rotulo: '1'
        circulo:
          x: 10
          y: 20
          raio: 5
    referencias:
      - alvo_uid: '{esc_uid}'
        pontos_uids:
          - '{poi_uid}'
escaladas:
  - uid: '{esc_uid}'
    via_esportiva:
      nome: Via Teste
---
Descrição do setor
"""
    (tmp_path / "setor.md").write_text(md_content, encoding="utf-8")
    (tmp_path / "imagens").mkdir(exist_ok=True)
    (tmp_path / "imagens" / "mapa.webp").write_bytes(b"dummy")

    croqui_yaml = {
        "id": "croqui_teste",
        "uid": croqui_uid,
        "nome": "Croqui Teste",
        "ultima_migracao": 9,
        "paginas": {
            "explorar": {
                "conteudo": {"caminho": "capa.md"},
                "subpaginas": [
                    {
                        "uid": gerar_uid(),
                        "titulo": "Como Chegar",
                        "conteudo": {"caminho": "como_chegar.md"},
                    }
                ],
            },
        },
        "setores_ou_grupos": [{"setor": {"caminho": "setor.md"}}],
    }
    (tmp_path / "capa.md").write_text("# Capa", encoding="utf-8")
    (tmp_path / "como_chegar.md").write_text("# Acesso", encoding="utf-8")
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    # Não deve lançar erro
    corrigir_database(tmp_path)


def test_corrigir_database_pagina_com_uid_invalido_lanca_erro(tmp_path: Path):

    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.preparar_submissao_lib import corrigir_database

    croqui_yaml = {
        "id": "croqui_teste",
        "uid": gerar_uid(),
        "nome": "Croqui Teste",
        "ultima_migracao": 9,
        "paginas": {
            "regras": {
                "subpaginas": [
                    {
                        "titulo": "Avisos",
                        "uid": "invalido",
                        "conteudo": {"caminho": "avisos.md"},
                    }
                ]
            }
        },
    }
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    with pytest.raises(
        ValueError, match="Página 'Avisos' \\(regras\\) no croqui .* possui UID ausente ou inválido"
    ):
        corrigir_database(tmp_path)


def test_corrigir_database_croqui_com_uid_invalido_lanca_erro(tmp_path: Path):

    from scripts.preparar_submissao_lib import corrigir_database

    croqui_yaml = {
        "id": "croqui_teste",
        "uid": "uid_invalido_curto",
        "nome": "Croqui Teste",
        "ultima_migracao": 7,
    }
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    with pytest.raises(ValueError, match="UID ausente ou inválido"):
        corrigir_database(tmp_path)


def test_corrigir_database_setor_com_uid_invalido_lanca_erro(tmp_path: Path):

    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.preparar_submissao_lib import corrigir_database

    md_content = """---
uid: 'invalido'
nome: Setor Teste
---
Desc
"""
    (tmp_path / "setor.md").write_text(md_content, encoding="utf-8")

    croqui_yaml = {
        "id": "croqui_teste",
        "uid": gerar_uid(),
        "nome": "Croqui Teste",
        "ultima_migracao": 7,
        "setores_ou_grupos": [{"setor": {"caminho": "setor.md"}}],
    }
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    with pytest.raises(ValueError, match="UID ausente ou inválido"):
        corrigir_database(tmp_path)


def test_corrigir_database_escalada_com_uid_invalido_lanca_erro(tmp_path: Path):

    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.preparar_submissao_lib import corrigir_database

    md_content = """---
uid: '1234567890abcd'
nome: Setor Teste
escaladas:
  - uid: 'invalido'
    via_esportiva:
      nome: Via 1
---
Desc
"""
    (tmp_path / "setor.md").write_text(md_content, encoding="utf-8")

    croqui_yaml = {
        "id": "croqui_teste",
        "uid": gerar_uid(),
        "nome": "Croqui Teste",
        "ultima_migracao": 7,
        "setores_ou_grupos": [{"setor": {"caminho": "setor.md"}}],
    }
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    with pytest.raises(ValueError, match="UID ausente ou inválido"):
        corrigir_database(tmp_path)


def test_corrigir_database_poi_com_uid_invalido_lanca_erro(tmp_path: Path):

    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.preparar_submissao_lib import corrigir_database

    md_content = """---
uid: '1234567890abcd'
nome: Setor Teste
mapas:
  - caminho_imagem_mapa: imagens/mapa.webp
    pontos_de_interesse:
      - uid: 'curto'
        id: '1'
        rotulo: '1'
        circulo:
          x: 10
          y: 20
          raio: 5
---
Desc
"""
    (tmp_path / "setor.md").write_text(md_content, encoding="utf-8")
    (tmp_path / "imagens").mkdir(exist_ok=True)
    (tmp_path / "imagens" / "mapa.webp").write_bytes(b"dummy")

    croqui_yaml = {
        "id": "croqui_teste",
        "uid": gerar_uid(),
        "nome": "Croqui Teste",
        "ultima_migracao": 7,
        "setores_ou_grupos": [{"setor": {"caminho": "setor.md"}}],
    }
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    with pytest.raises(ValueError, match="UID ausente ou inválido"):
        corrigir_database(tmp_path)


def test_compilar_croqui_injeta_uids_e_preenche_retrocompatibilidade(tmp_path: Path):
    from PIL import Image

    from aresta_api.proto.generated import croqui_pb2
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.preparar_submissao_lib import compilar_croqui

    croqui_uid = gerar_uid()
    botao_uid = gerar_uid()
    setor_uid = gerar_uid()
    esc_uid = gerar_uid()
    poi_uid = gerar_uid()

    # Cria imagem de mapa válida
    (tmp_path / "imagens").mkdir(exist_ok=True)
    img_mapa = tmp_path / "imagens" / "mapa.webp"
    Image.new("RGB", (100, 100), color="blue").save(img_mapa, "WEBP")

    md_content = f"""---
uid: '{setor_uid}'
nome: Setor Central
mapas:
  - caminho_imagem_mapa: imagens/mapa.webp
    pontos_de_interesse:
      - uid: '{poi_uid}'
        id: '1'
        rotulo: '12A'
        circulo:
          x: 10
          y: 20
          raio: 5
    referencias:
      - alvo_uid: '{esc_uid}'
        pontos_uids:
          - '{poi_uid}'
escaladas:
  - uid: '{esc_uid}'
    via_esportiva:
      nome: Fissura de Teste
---
Descrição do setor
"""
    (tmp_path / "setor.md").write_text(md_content, encoding="utf-8")
    (tmp_path / "capa.md").write_text("# Capa de Teste", encoding="utf-8")
    (tmp_path / "regras.md").write_text("# Regras de Teste", encoding="utf-8")

    croqui_yaml = {
        "id": "croqui_teste",
        "uid": croqui_uid,
        "nome": "Croqui Teste",
        "ultima_migracao": 9,
        "paginas": {
            "explorar": {"conteudo": {"caminho": "capa.md"}},
            "regras": {
                "subpaginas": [
                    {
                        "uid": botao_uid,
                        "titulo": "Regras",
                        "subtitulo": "Conduta local",
                        "conteudo": {"caminho": "regras.md"},
                    }
                ]
            },
        },
        "setores_ou_grupos": [{"setor": {"caminho": "setor.md"}}],
    }
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    destino_yaml = tmp_path / "compilado.yaml"
    destino_pb = tmp_path / "compilado.binarypb"

    compilar_croqui(tmp_path, destino_yaml, destino_pb)

    # Lê o proto compilado
    croqui_proto = croqui_pb2.Croqui()
    croqui_proto.ParseFromString(destino_pb.read_bytes())

    # Validações dos novos UIDs e dual-write v4 em botoes
    assert croqui_proto.uid == croqui_uid
    assert croqui_proto.paginas.explorar.conteudo.conteudo == "# Capa de Teste"
    assert len(croqui_proto.paginas.regras.subpaginas) == 1
    assert croqui_proto.paginas.regras.subpaginas[0].uid == botao_uid
    assert croqui_proto.paginas.regras.subpaginas[0].titulo == "Regras"
    assert croqui_proto.paginas.regras.subpaginas[0].subtitulo == "Conduta local"
    assert croqui_proto.paginas.regras.subpaginas[0].conteudo.conteudo == "# Regras de Teste"
    # Dual-write v4 sintetizado
    assert len(croqui_proto.botoes) == 2
    assert croqui_proto.botoes[0].texto == "Capa"
    assert croqui_proto.botoes[0].destino.secao_textual.conteudo == "# Capa de Teste"
    assert croqui_proto.botoes[1].uid == botao_uid
    assert croqui_proto.botoes[1].texto == "Regras"
    assert croqui_proto.botoes[1].destino.secao_textual.conteudo == "# Regras de Teste"
    setor_conteudo = croqui_proto.setores_ou_grupos[0].setor.conteudo
    assert setor_conteudo.uid == setor_uid
    assert setor_conteudo.escaladas[0].uid == esc_uid

    poi = setor_conteudo.mapas[0].pontos_de_interesse[0]
    assert poi.uid == poi_uid
    assert poi.rotulo == "12A"
    # Retrocompatibilidade com label
    assert getattr(poi, "label") == "12A"

    ref = setor_conteudo.mapas[0].referencias[0]
    assert ref.alvo_uid == esc_uid
    assert list(ref.pontos_uids) == [poi_uid]
    # Retrocompatibilidade com campos legados
    assert getattr(ref, "escalada") == "Fissura de Teste"
    assert getattr(ref, "setor") == "Setor Central"
    assert getattr(ref, "grupo") == ""
    assert list(getattr(ref, "ids")) == ["1"]


def test_compilar_croqui_retrocompatibilidade_em_memoria_sem_id_e_sem_ids(tmp_path: Path):
    """Garante que um croqui sem 'id' em POIs e sem 'ids' em Referências tem esses campos preenchidos no compilado."""
    croqui_uid = gerar_uid()
    setor_uid = gerar_uid()
    esc_uid = gerar_uid()
    poi_uid = gerar_uid()

    md_content = f"""\
---
uid: {setor_uid}
nome: Setor Puro NanoID
mapas:
  - caminho_imagem_mapa: mapa.webp
    pontos_de_interesse:
      - uid: {poi_uid}
        rotulo: "1"
        circulo:
          x: 10
          y: 20
          raio: 5
    referencias:
      - alvo_uid: {esc_uid}
        pontos_uids:
          - {poi_uid}
escaladas:
  - uid: {esc_uid}
    via_esportiva:
      nome: Via dos Sonhos
---
Descrição do setor
"""
    (tmp_path / "setor.md").write_text(md_content, encoding="utf-8")

    croqui_yaml = {
        "id": "croqui_puro",
        "uid": croqui_uid,
        "nome": "Croqui Puro",
        "ultima_migracao": 7,
        "setores_ou_grupos": [{"setor": {"caminho": "setor.md"}}],
    }
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    destino_yaml = tmp_path / "compilado.yaml"
    destino_pb = tmp_path / "compilado.binarypb"

    compilar_croqui(tmp_path, destino_yaml, destino_pb)

    croqui_proto = croqui_pb2.Croqui()
    croqui_proto.ParseFromString(destino_pb.read_bytes())

    setor_conteudo = croqui_proto.setores_ou_grupos[0].setor.conteudo
    poi = setor_conteudo.mapas[0].pontos_de_interesse[0]
    assert poi.uid == poi_uid
    assert poi.rotulo == "1"
    # Preenchimento em memória para retrocompatibilidade
    assert getattr(poi, "id") == poi_uid
    assert getattr(poi, "label") == "1"

    ref = setor_conteudo.mapas[0].referencias[0]
    assert ref.alvo_uid == esc_uid
    assert list(ref.pontos_uids) == [poi_uid]
    # Preenchimento em memória para retrocompatibilidade
    assert getattr(ref, "escalada") == "Via dos Sonhos"
    assert getattr(ref, "setor") == "Setor Puro NanoID"
    assert getattr(ref, "grupo") == ""
    assert list(getattr(ref, "ids")) == [poi_uid]


def test_compilar_croqui_retrocompatibilidade_cross_sector_e_grupo(tmp_path: Path):
    """Garante que referências cross-sector e em mapas de grupo preenchem setor e grupo para binários legados."""
    from PIL import Image

    from aresta_api.proto.generated import croqui_pb2
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.preparar_submissao_lib import compilar_croqui

    croqui_uid = gerar_uid()
    grupo_uid = gerar_uid()
    setor1_uid = gerar_uid()
    setor2_uid = gerar_uid()
    esc1_uid = gerar_uid()
    esc2_uid = gerar_uid()
    poi1_uid = gerar_uid()
    poi2_uid = gerar_uid()
    poi_grupo_uid = gerar_uid()

    (tmp_path / "imagens").mkdir(exist_ok=True)
    Image.new("RGB", (100, 100), color="red").save(tmp_path / "imagens" / "mapa1.webp", "WEBP")
    Image.new("RGB", (100, 100), color="green").save(tmp_path / "imagens" / "mapa2.webp", "WEBP")
    Image.new("RGB", (100, 100), color="blue").save(
        tmp_path / "imagens" / "mapa_grupo.webp", "WEBP"
    )

    # Setor 1 tem um mapa com referência cross-sector para esc2_uid (que pertence ao Setor 2)
    md_setor1 = f"""---
uid: {setor1_uid}
nome: Setor Alfa
mapas:
  - caminho_imagem_mapa: imagens/mapa1.webp
    pontos_de_interesse:
      - uid: {poi1_uid}
        rotulo: "01"
        circulo:
          x: 10
          y: 20
          raio: 5
    referencias:
      - alvo_uid: {esc2_uid}
        pontos_uids:
          - {poi1_uid}
escaladas:
  - uid: {esc1_uid}
    via_esportiva:
      nome: Via de Alfa
---
"""
    (tmp_path / "setor1.md").write_text(md_setor1, encoding="utf-8")

    # Setor 2 contém a Via de Beta
    md_setor2 = f"""---
uid: {setor2_uid}
nome: Setor Beta
mapas:
  - caminho_imagem_mapa: imagens/mapa2.webp
    pontos_de_interesse:
      - uid: {poi2_uid}
        rotulo: "02"
        circulo:
          x: 15
          y: 25
          raio: 5
    referencias:
      - alvo_uid: {esc2_uid}
        pontos_uids:
          - {poi2_uid}
escaladas:
  - uid: {esc2_uid}
    via_esportiva:
      nome: Via de Beta
---
"""
    (tmp_path / "setor2.md").write_text(md_setor2, encoding="utf-8")

    # Grupo contendo Setor 1 e Setor 2, com um mapa de grupo apontando para esc1_uid
    md_grupo = f"""---
uid: {grupo_uid}
nome: Grupo Montanha
mapas:
  - caminho_imagem_mapa: imagens/mapa_grupo.webp
    pontos_de_interesse:
      - uid: {poi_grupo_uid}
        rotulo: "G1"
        circulo:
          x: 50
          y: 50
          raio: 10
    referencias:
      - alvo_uid: {esc1_uid}
        pontos_uids:
          - {poi_grupo_uid}
setores:
  - caminho: setor1.md
  - caminho: setor2.md
---
"""
    (tmp_path / "grupo.md").write_text(md_grupo, encoding="utf-8")

    croqui_yaml = {
        "id": "croqui_cross_sector",
        "uid": croqui_uid,
        "nome": "Croqui Cross Sector",
        "ultima_migracao": 7,
        "setores_ou_grupos": [{"grupo": {"caminho": "grupo.md"}}],
    }
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    destino_yaml = tmp_path / "compilado.yaml"
    destino_pb = tmp_path / "compilado.binarypb"

    compilar_croqui(tmp_path, destino_yaml, destino_pb)

    croqui_proto = croqui_pb2.Croqui()
    croqui_proto.ParseFromString(destino_pb.read_bytes())

    grupo_conteudo = croqui_proto.setores_ou_grupos[0].grupo.conteudo

    # 1. Mapa de Grupo apontando para Via de Alfa (Setor Alfa no Grupo Montanha)
    ref_grupo = grupo_conteudo.mapas[0].referencias[0]
    assert ref_grupo.alvo_uid == esc1_uid
    assert getattr(ref_grupo, "escalada") == "Via de Alfa"
    assert getattr(ref_grupo, "setor") == "Setor Alfa"
    assert getattr(ref_grupo, "grupo") == "Grupo Montanha"

    # 2. Mapa do Setor 1 com referência cross-sector apontando para Via de Beta (Setor Beta no Grupo Montanha)
    setor1_conteudo = grupo_conteudo.setores[0].conteudo
    ref_cross = setor1_conteudo.mapas[0].referencias[0]
    assert ref_cross.alvo_uid == esc2_uid
    assert getattr(ref_cross, "escalada") == "Via de Beta"
    assert getattr(ref_cross, "setor") == "Setor Beta"
    assert getattr(ref_cross, "grupo") == "Grupo Montanha"


def test_corrigir_database_saneia_uids_em_novo_croqui(tmp_path: Path):
    """Garante que corrigir_database saneia e injeta UIDs automaticamente em croquis novos rascunhados sem UIDs."""
    md_content = """\
---
nome: Setor Rascunho
mapas:
  - caminho_imagem_mapa: imagens/mapa.webp
    pontos_de_interesse:
      - id: "01"
        label: "01"
        circulo:
          x: 100
          y: 200
          raio: 15
    referencias:
      - escalada: Via Rascunho
        ids:
          - "01"
escaladas:
  - via_esportiva:
      nome: Via Rascunho
      dificuldade: BR_6SUP
---
Descrição do setor rascunho
"""
    (tmp_path / "setor_rascunho.md").write_text(md_content, encoding="utf-8")
    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)
    # Cria uma imagem webp dummy mínima para o mapa
    img = Image.new("RGB", (300, 300), color="blue")
    img.save(pasta_imagens / "mapa.webp", "WEBP")

    croqui_yaml = {
        "id": "croqui_novo_rascunho",
        "nome": "Croqui Novo Rascunho",
        "ultima_migracao": 7,
        "setores_ou_grupos": [{"setor": {"caminho": "setor_rascunho.md"}}],
    }
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    modificado = corrigir_database(tmp_path)
    assert modificado is True

    # Verifica se croqui.yaml ganhou UID
    with open(tmp_path / "croqui.yaml", encoding="utf-8") as f:
        croqui_atualizado = carregar_yaml(f)
    assert validar_uid(croqui_atualizado.get("uid"))

    # Verifica se setor_rascunho.md ganhou UIDs e converteu referências
    fm_setor, _ = parse_md_com_frontmatter(tmp_path / "setor_rascunho.md")
    assert fm_setor is not None
    assert validar_uid(fm_setor.get("uid"))

    escaladas = fm_setor.get("escaladas", [])
    assert len(escaladas) == 1
    esc_uid = escaladas[0].get("uid")
    assert validar_uid(esc_uid)

    mapas = fm_setor.get("mapas", [])
    assert len(mapas) == 1
    pois = mapas[0].get("pontos_de_interesse", [])
    assert len(pois) == 1
    poi_uid = pois[0].get("uid")
    assert validar_uid(poi_uid)
    assert pois[0].get("rotulo") == "01"
    assert "label" not in pois[0]

    refs = mapas[0].get("referencias", [])
    assert len(refs) == 1
    assert refs[0].get("alvo_uid") == esc_uid
    assert refs[0].get("pontos_uids") == [poi_uid]
    assert "escalada" not in refs[0]
    assert "ids" not in refs[0]


def test_corrigir_database_saneamento_preserva_uids_existentes(tmp_path: Path):
    """Garante que o saneamento preserva UIDs existentes e só injeta nas entidades novas."""
    uid_croqui = gerar_uid()
    uid_setor = gerar_uid()
    uid_esc1 = gerar_uid()
    uid_poi1 = gerar_uid()

    md_content = f"""\
---
uid: {uid_setor}
nome: Setor Parcial
mapas:
  - caminho_imagem_mapa: imagens/mapa.webp
    pontos_de_interesse:
      - uid: {uid_poi1}
        rotulo: "01"
        circulo:
          x: 50
          y: 60
          raio: 10
      - id: "02"
        label: "02"
        circulo:
          x: 150
          y: 160
          raio: 10
    referencias:
      - alvo_uid: {uid_esc1}
        pontos_uids:
          - {uid_poi1}
      - escalada: Nova Via Adicionada
        ids:
          - "02"
escaladas:
  - uid: {uid_esc1}
    via_esportiva:
      nome: Via Antiga Existente
  - via_esportiva:
      nome: Nova Via Adicionada
---
Descrição do setor parcial
"""
    (tmp_path / "setor_parcial.md").write_text(md_content, encoding="utf-8")
    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (300, 300), color="red")
    img.save(pasta_imagens / "mapa.webp", "WEBP")

    croqui_yaml = {
        "id": "croqui_parcial",
        "uid": uid_croqui,
        "nome": "Croqui Parcial",
        "ultima_migracao": 7,
        "setores_ou_grupos": [{"setor": {"caminho": "setor_parcial.md"}}],
    }
    with open(tmp_path / "croqui.yaml", "w", encoding="utf-8") as f:
        serializar_yaml(croqui_yaml, f)

    corrigir_database(tmp_path)

    # Verifica se UID do croqui se manteve
    with open(tmp_path / "croqui.yaml", encoding="utf-8") as f:
        croqui_pos = carregar_yaml(f)
    assert croqui_pos.get("uid") == uid_croqui

    # Verifica preservação e novas adições no markdown
    fm_setor, _ = parse_md_com_frontmatter(tmp_path / "setor_parcial.md")
    assert fm_setor is not None
    assert fm_setor.get("uid") == uid_setor

    escaladas = fm_setor.get("escaladas", [])
    assert len(escaladas) == 2
    assert escaladas[0].get("uid") == uid_esc1
    nova_esc_uid = escaladas[1].get("uid")
    assert validar_uid(nova_esc_uid)
    assert nova_esc_uid != uid_esc1

    pois = fm_setor.get("mapas", [])[0].get("pontos_de_interesse", [])
    assert len(pois) == 2
    assert pois[0].get("uid") == uid_poi1
    novo_poi_uid = pois[1].get("uid")
    assert validar_uid(novo_poi_uid)
    assert novo_poi_uid != uid_poi1
    assert pois[1].get("rotulo") == "02"

    refs = fm_setor.get("mapas", [])[0].get("referencias", [])
    assert len(refs) == 2
    assert refs[0].get("alvo_uid") == uid_esc1
    assert refs[0].get("pontos_uids") == [uid_poi1]
    assert refs[1].get("alvo_uid") == nova_esc_uid
    assert refs[1].get("pontos_uids") == [novo_poi_uid]


def test_compilar_croqui_e_garantir_comentarios_licenca_escrevem_lf(
    tmp_path: Path,
):
    """Garante que garantir_comentarios_licenca e compilar_croqui escrevem exclusivamente LF em compilado.yaml."""
    from scripts.preparar_submissao_lib import compilar_croqui, garantir_comentarios_licenca

    pico_dir = tmp_path / "pico_lf"
    pico_dir.mkdir()
    setor_md = pico_dir / "setor_1.md"
    setor_md.write_text(
        "---\n"
        "nome: Setor LF\n"
        "escaladas:\n"
        "  - via_esportiva:\n"
        "      nome: Via Multilinha\n"
        "      descricao: |-\n"
        "        Linha 1\n\n"
        "        Linha 2\n"
        "---\n"
        "Corpo do setor.\n",
        encoding="utf-8",
    )

    croqui_yaml = pico_dir / "croqui.yaml"
    croqui_yaml.write_bytes(
        b"id: '08'\r\n"
        b"nome: Croqui LF\r\n"
        b"setores_ou_grupos:\r\n"
        b"  - setor:\r\n"
        b"      caminho: setor_1.md\r\n"
    )

    garantir_comentarios_licenca(croqui_yaml)
    assert b"\r\n" not in croqui_yaml.read_bytes()

    destino_yaml = tmp_path / "compilado.yaml"
    destino_binarypb = tmp_path / "compilado.binarypb"
    compilado = compilar_croqui(pico_dir, destino_yaml, destino_binarypb)

    assert destino_yaml.exists()
    assert destino_binarypb.exists()
    assert compilado["id"] == "08"

    bytes_compilado = destino_yaml.read_bytes()
    assert b"\r\n" not in bytes_compilado
    texto_compilado = bytes_compilado.decode("utf-8")
    assert "id: '08'" in texto_compilado
    assert "descricao: |-\n" in texto_compilado


def test_atualizar_dimensoes_mapas_vinculado_a_imagens_inalteradas_e_modificadas(
    tmp_path: Path,
):
    """
    Garante que atualizar_dimensoes_mapas:
    1. Pula Image.open quando a imagem está em imagens_inalteradas e largura/altura já são inteiros positivos.
    2. Abre a imagem e atualiza largura_mapa/altura_mapa quando a imagem NÃO está em imagens_inalteradas
       (foi modificada/copiada ou imagens_inalteradas=None), mesmo que largura/altura já fossem positivos.
    3. Com apenas_existentes=True, atualiza apenas mapas que já possuíam largura_mapa/altura_mapa declarados.
    """
    from scripts.preparar_submissao_lib import atualizar_dimensoes_mapas

    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir()
    # A imagem física no disco tem 64x32, mas os metadados declaram 1920x1080
    Image.new("RGB", (64, 32), color="blue").save(pasta_img / "mapa_com_dim.webp", "WEBP")
    Image.new("RGB", (120, 80), color="green").save(pasta_img / "mapa_sem_dim.webp", "WEBP")

    dados = {
        "mapas": [
            {
                "caminho_imagem_mapa": "imagens/mapa_com_dim.webp",
                "largura_mapa": 1920,
                "altura_mapa": 1080,
            },
            {
                "caminho_imagem_mapa": "imagens/mapa_sem_dim.webp",
            },
            {
                "caminho_imagem_mapa": "imagens/mapa_sem_dim.webp",
                "largura_mapa": 0,
                "altura_mapa": 0,
            },
        ]
    }

    # Caso 1: mapa_com_dim.webp está em imagens_inalteradas -> preserva 1920x1080 sem reabrir
    modificou_inalterada = atualizar_dimensoes_mapas(
        dados,
        tmp_path,
        imagens_inalteradas={"imagens/mapa_com_dim.webp", "imagens/mapa_sem_dim.webp"},
    )
    assert modificou_inalterada is True
    assert dados["mapas"][0]["largura_mapa"] == 1920
    assert dados["mapas"][0]["altura_mapa"] == 1080
    # Mapas sem dimensões ou com 0 abrem a imagem mesmo estando em imagens_inalteradas
    assert dados["mapas"][1]["largura_mapa"] == 120
    assert dados["mapas"][1]["altura_mapa"] == 80
    assert dados["mapas"][2]["largura_mapa"] == 120
    assert dados["mapas"][2]["altura_mapa"] == 80

    # Caso 2: Com apenas_existentes=True e imagem modificada (fora de imagens_inalteradas)
    dados_apenas_existentes = {
        "mapas": [
            {
                "caminho_imagem_mapa": "imagens/mapa_com_dim.webp",
                "largura_mapa": 1920,
                "altura_mapa": 1080,
            },
            {
                "caminho_imagem_mapa": "imagens/mapa_sem_dim.webp",
            },
        ]
    }
    modificou_existentes = atualizar_dimensoes_mapas(
        dados_apenas_existentes,
        tmp_path,
        imagens_inalteradas=set(),
        apenas_existentes=True,
    )
    assert modificou_existentes is True
    assert dados_apenas_existentes["mapas"][0]["largura_mapa"] == 64
    assert dados_apenas_existentes["mapas"][0]["altura_mapa"] == 32
    assert "largura_mapa" not in dados_apenas_existentes["mapas"][1]

    # Caso 3: mapa_com_dim.webp NÃO está em imagens_inalteradas (foi modificada) -> atualiza para 64x32
    modificou_modificada = atualizar_dimensoes_mapas(
        dados,
        tmp_path,
        imagens_inalteradas=set(),
    )
    assert modificou_modificada is True
    assert dados["mapas"][0]["largura_mapa"] == 64
    assert dados["mapas"][0]["altura_mapa"] == 32

    # Caso 4: Segunda chamada com dimensões já iguais às da imagem no disco -> retorna False
    assert atualizar_dimensoes_mapas(dados, tmp_path, imagens_inalteradas=set()) is False

    # Caso 5: sincronizar_dimensoes_mapas_database atualiza croqui.yaml e .md quando imagem foi modificada
    from scripts.preparar_submissao_lib import sincronizar_dimensoes_mapas_database

    croqui_yaml_path = tmp_path / "croqui.yaml"
    croqui_data_inline = {
        "id": "teste",
        "mapas_gerais": {
            "conteudo": {
                "mapas": [
                    {
                        "caminho_imagem_mapa": "imagens/mapa_com_dim.webp",
                        "largura_mapa": 999,
                        "altura_mapa": 888,
                    }
                ]
            }
        },
    }
    croqui_yaml_path.write_text(
        serializar_yaml(croqui_data_inline, incluir_cabecalho_spdx=True),
        encoding="utf-8",
    )
    setor_md_path = tmp_path / "setor.md"
    setor_md_path.write_text(
        "---\nnome: S\nmapas:\n  - caminho_imagem_mapa: imagens/mapa_com_dim.webp\n    largura_mapa: 555\n    altura_mapa: 444\n---\nCorpo\n",
        encoding="utf-8",
    )
    cache_md = {
        "setor.md": (
            {
                "nome": "S",
                "mapas": [
                    {
                        "caminho_imagem_mapa": "imagens/mapa_com_dim.webp",
                        "largura_mapa": 555,
                        "altura_mapa": 444,
                    }
                ],
            },
            "Corpo\n",
        )
    }
    assert (
        sincronizar_dimensoes_mapas_database(
            tmp_path,
            croqui_data_inline,
            cache_md,
            imagens_inalteradas=set(),
        )
        is True
    )
    assert croqui_data_inline["mapas_gerais"]["conteudo"]["mapas"][0]["largura_mapa"] == 64
    assert croqui_data_inline["mapas_gerais"]["conteudo"]["mapas"][0]["altura_mapa"] == 32
    assert cache_md["setor.md"][0]["mapas"][0]["largura_mapa"] == 64
    assert cache_md["setor.md"][0]["mapas"][0]["altura_mapa"] == 32


def test_sincronizar_dimensoes_mapas_database_propaga_largura_e_altura_ausentes_logo_apos_caminho_imagem(
    tmp_path: Path,
) -> None:
    """
    Garante que sincronizar_dimensoes_mapas_database preenche largura_mapa e altura_mapa
    nos arquivos .md originais quando esses campos estavam ausentes (mesmo com a imagem em
    imagens_inalteradas) e posiciona largura_mapa/altura_mapa imediatamente após caminho_imagem_mapa.
    """
    from scripts.preparar_submissao_lib import sincronizar_dimensoes_mapas_database

    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir()
    Image.new("RGB", (369, 276), color="red").save(pasta_img / "mapa_setor.webp", "WEBP")

    setor_md_path = tmp_path / "setor_sem_dim.md"
    setor_md_path.write_text(
        "---\n"
        "uid: k6xxkL2askccdr\n"
        "nome: Setor Sem Dim\n"
        "mapas:\n"
        "- caminho_imagem_mapa: imagens/mapa_setor.webp\n"
        "  pontos_de_interesse:\n"
        "  - uid: 8TWtxGbJHVaSf3\n"
        "    rotulo: '01'\n"
        "  referencias: []\n"
        "---\n"
        "Corpo do setor.\n",
        encoding="utf-8",
    )
    cache_md: dict = {
        "setor_sem_dim.md": (
            {
                "uid": "k6xxkL2askccdr",
                "nome": "Setor Sem Dim",
                "mapas": [
                    {
                        "caminho_imagem_mapa": "imagens/mapa_setor.webp",
                        "pontos_de_interesse": [{"uid": "8TWtxGbJHVaSf3", "rotulo": "01"}],
                        "referencias": [],
                    }
                ],
            },
            "Corpo do setor.",
        )
    }
    croqui_data = {"id": "croqui_sem_dim"}

    modificou = sincronizar_dimensoes_mapas_database(
        tmp_path,
        croqui_data,
        cache_md,
        imagens_inalteradas={"imagens/mapa_setor.webp"},
        persistir_no_disco=True,
    )

    assert modificou is True
    mapa_em_cache = cache_md["setor_sem_dim.md"][0]["mapas"][0]
    assert list(mapa_em_cache.keys()) == [
        "caminho_imagem_mapa",
        "largura_mapa",
        "altura_mapa",
        "pontos_de_interesse",
        "referencias",
    ]
    assert mapa_em_cache["largura_mapa"] == 369
    assert mapa_em_cache["altura_mapa"] == 276

    texto_salvo = setor_md_path.read_text(encoding="utf-8")
    pos_caminho = texto_salvo.index("caminho_imagem_mapa: imagens/mapa_setor.webp")
    pos_largura = texto_salvo.index("largura_mapa: 369")
    pos_altura = texto_salvo.index("altura_mapa: 276")
    pos_pois = texto_salvo.index("pontos_de_interesse:")
    assert pos_caminho < pos_largura < pos_altura < pos_pois


def test_corrigir_database_e_compilar_croqui_reutilizam_dados_em_memoria_sem_reler_disco(
    tmp_path: Path,
):
    """
    Garante que corrigir_database popula os caches em memória sem tocar arquivos já saneados,
    e compilar_croqui reutiliza esses dados em memória sem precisar reler croqui.yaml ou *.md do disco.
    """
    from scripts.migrador import obter_ultima_versao_migracao

    versao_maxima = obter_ultima_versao_migracao()
    croqui_uid = gerar_uid()
    setor_uid = gerar_uid()
    esc_uid = gerar_uid()
    poi_uid = gerar_uid()
    botao_uid = gerar_uid()

    pico_dir = tmp_path / "croqui_memoria"
    pico_dir.mkdir()
    (pico_dir / "imagens").mkdir()

    capa_md = pico_dir / "capa.md"
    capa_md.write_text("Texto da capa em memória.\n", encoding="utf-8")

    setor_md = pico_dir / "setor_1.md"
    setor_md.write_text(
        f"---\n"
        f"# SPDX-License-Identifier: ODbL-1.0\n"
        f"# Copyright (C) 2026 Aresta Climb Contributors\n"
        f"uid: {setor_uid}\n"
        f"nome: Setor Memória\n"
        f"mapas:\n"
        f"  - caminho_imagem_mapa: imagens/mapa.webp\n"
        f"    largura_mapa: 500\n"
        f"    altura_mapa: 400\n"
        f"    pontos_de_interesse:\n"
        f"      - uid: {poi_uid}\n"
        f"        rotulo: '01'\n"
        f"        circulo:\n"
        f"          x: 10\n"
        f"          y: 20\n"
        f"          raio: 5\n"
        f"    referencias:\n"
        f"      - alvo_uid: {esc_uid}\n"
        f"        pontos_uids:\n"
        f"          - {poi_uid}\n"
        f"escaladas:\n"
        f"  - uid: {esc_uid}\n"
        f"    via_esportiva:\n"
        f"      nome: Via Rápida\n"
        f"---\n"
        f"Descrição do setor em memória.\n",
        encoding="utf-8",
    )

    croqui_yaml = pico_dir / "croqui.yaml"
    croqui_yaml.write_text(
        f"# SPDX-License-Identifier: ODbL-1.0\n"
        f"# Copyright (C) 2026 Aresta Climb Contributors\n"
        f"uid: {croqui_uid}\n"
        f"id: croqui_memoria\n"
        f"nome: Croqui Memória\n"
        f"ultima_migracao: {versao_maxima}\n"
        f"paginas:\n"
        f"  capa:\n"
        f"    caminho: capa.md\n"
        f"  explorar:\n"
        f"    - uid: {botao_uid}\n"
        f"      titulo: Sobre\n"
        f"      conteudo:\n"
        f"        caminho: capa.md\n"
        f"setores_ou_grupos:\n"
        f"  - setor:\n"
        f"      caminho: setor_1.md\n",
        encoding="utf-8",
    )

    os.utime(croqui_yaml, ns=(1_000_000_000, 1_000_000_000))
    os.utime(setor_md, ns=(1_000_000_000, 1_000_000_000))
    os.utime(capa_md, ns=(1_000_000_000, 1_000_000_000))

    dados_memoria: dict = {}
    cache_md: dict = {}

    modificou = corrigir_database(
        pico_dir,
        dados_croqui_memoria=dados_memoria,
        cache_md_memoria=cache_md,
    )

    assert modificou is False
    assert croqui_yaml.stat().st_mtime_ns == 1_000_000_000
    assert setor_md.stat().st_mtime_ns == 1_000_000_000
    assert capa_md.stat().st_mtime_ns == 1_000_000_000
    assert dados_memoria["id"] == "croqui_memoria"
    assert "setor_1.md" in cache_md
    assert "capa.md" in cache_md

    # Remove os arquivos do disco para comprovar que compilar_croqui usa exclusivamente o estado em memória
    croqui_yaml.unlink()
    setor_md.unlink()
    capa_md.unlink()

    destino_pb = tmp_path / "compilado.binarypb"
    compilado = compilar_croqui(
        pico_dir,
        None,
        destino_pb,
        dados_croqui_memoria=dados_memoria,
        cache_md_memoria=cache_md,
    )

    assert destino_pb.exists()
    assert compilado["nome"] == "Croqui Memória"
    setor_comp = compilado["setores_ou_grupos"][0]["setor"]["conteudo"]
    assert setor_comp["nome"] == "Setor Memória"
    assert setor_comp["mapas"][0]["largura_mapa"] == 500
    assert setor_comp["mapas"][0]["altura_mapa"] == 400


def test_corrigir_database_sem_snapshot_rglob_e_modo_em_memoria(tmp_path: Path) -> None:
    """
    Garante que:
    1. _obter_snapshot_arquivos_croqui foi removido de scripts.preparar_submissao_lib.
    2. limpar_arquivos_nao_utilizados, garantir_comentarios_licenca e corrigir_setores_ou_grupos_recursivo
       retornam bool indicando se houve modificação.
    3. corrigir_database com persistir_no_disco=False atualiza croqui_data e cache_md em RAM sem gravar no disco.
    """
    import scripts.preparar_submissao_lib as prep_lib
    from scripts.migrador import obter_ultima_versao_migracao

    assert not hasattr(prep_lib, "_obter_snapshot_arquivos_croqui")

    versao_maxima = obter_ultima_versao_migracao()
    pico_dir = tmp_path / "croqui_sem_rglob"
    pico_dir.mkdir()
    (pico_dir / "imagens").mkdir()

    # 1. Testa garantir_comentarios_licenca retornando True na primeira vez e False na segunda
    arq_yaml_spdx = tmp_path / "teste_spdx.yaml"
    arq_yaml_spdx.write_text("id: teste\n", encoding="utf-8")
    assert prep_lib.garantir_comentarios_licenca(arq_yaml_spdx) is True
    assert prep_lib.garantir_comentarios_licenca(arq_yaml_spdx) is False

    # 2. Testa limpar_arquivos_nao_utilizados retornando False quando limpo e True quando remove órfão
    assert prep_lib.limpar_arquivos_nao_utilizados(pico_dir, {}) is False
    (pico_dir / "orfao_temp.md").write_text("orfao", encoding="utf-8")
    assert prep_lib.limpar_arquivos_nao_utilizados(pico_dir, {}) is True

    # 3. Testa corrigir_database em modo persistir_no_disco=False (opera 100% em RAM sem criar croqui.yaml ou setor.md no disco)
    croqui_data_ram = {
        "id": "croqui_ram",
        "uid": gerar_uid(),
        "nome": "Croqui RAM",
        "ultima_migracao": versao_maxima,
        "localizacao": {"latitude": -22.5, "longitude": -45.5},
        "setores_ou_grupos": [{"setor": {"caminho": "setor_1.md"}}],
    }
    cache_md_ram: dict = {
        "setor_1.md": (
            {
                "uid": gerar_uid(),
                "nome": "Setor RAM",
                "localizacao": {"latitude": -22.5, "longitude": -45.5},
            },
            "Corpo em RAM",
        )
    }

    modificou = corrigir_database(
        pico_dir,
        dados_croqui_memoria=croqui_data_ram,
        cache_md_memoria=cache_md_ram,
        persistir_no_disco=False,
    )
    assert modificou is True
    # Coordenadas convertidas para E7 em RAM:
    assert croqui_data_ram["localizacao"]["latitude"] == -225000000
    assert cache_md_ram["setor_1.md"][0]["localizacao"]["latitude"] == -225000000
    # Nenhum arquivo .yaml ou .md foi escrito no disco ainda:
    assert not (pico_dir / "croqui.yaml").exists()
    assert not (pico_dir / "setor_1.md").exists()

    # Segunda execução em RAM com dados já saneados -> retorna False
    modificou_segunda = corrigir_database(
        pico_dir,
        dados_croqui_memoria=croqui_data_ram,
        cache_md_memoria=cache_md_ram,
        persistir_no_disco=False,
    )
    assert modificou_segunda is False


def test_compilar_croqui_e_corrigir_database_com_malha_estrada_yaml(tmp_path: Path) -> None:
    """
    Valida que corrigir_database preserva malha_estrada.yaml referenciado, injeta SPDX nele,
    remove .yaml órfão não referenciado, e compilar_croqui expande malha_estrada.conteudo no binarypb.
    """
    from scripts.migrador import obter_ultima_versao_migracao

    pico_dir = tmp_path / "croqui_malha"
    pico_dir.mkdir()

    malha_yaml = pico_dir / "malha_estrada.yaml"
    malha_yaml.write_text(
        serializar_yaml(
            {
                "latitude_referencia_e7": -195622616,
                "longitude_referencia_e7": -439595684,
                "nos": [
                    {
                        "no_osm_id": 999888,
                        "latitude_e7": -195600000,
                        "longitude_e7": -439580000,
                        "distancia_metros": 320,
                        "na_borda": True,
                    }
                ],
            },
            incluir_cabecalho_spdx=False,
        ),
        encoding="utf-8",
    )
    orfao_yaml = pico_dir / "malha_antiga_orfa.yaml"
    orfao_yaml.write_text("nos: []\n", encoding="utf-8")

    croqui_yaml = pico_dir / "croqui.yaml"
    croqui_yaml.write_text(
        serializar_yaml(
            {
                "uid": gerar_uid(),
                "id": "croqui_malha",
                "nome": "Croqui Com Malha",
                "ultima_migracao": obter_ultima_versao_migracao(),
                "localizacao": {"latitude": -195622616, "longitude": -439595684},
                "malha_estrada": {"caminho": "malha_estrada.yaml"},
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    assert corrigir_database(pico_dir) is True
    assert malha_yaml.exists()
    assert not orfao_yaml.exists()
    assert malha_yaml.read_text(encoding="utf-8").startswith(
        "# SPDX-License-Identifier: ODbL-1.0\n"
    )

    destino_pb = tmp_path / "compilado.binarypb"
    compilado = compilar_croqui(pico_dir, None, destino_pb)
    assert compilado["malha_estrada"]["conteudo"]["latitude_referencia_e7"] == -195622616
    assert (
        compilado["picos"][0]["malha_estrada"]["conteudo"]["latitude_referencia_e7"] == -195622616
    )

    msg = croqui_pb2.Croqui()
    msg.ParseFromString(destino_pb.read_bytes())
    assert msg.malha_estrada.WhichOneof("arquivo") == "conteudo"
    assert len(msg.malha_estrada.conteudo.nos) == 1
    assert msg.malha_estrada.conteudo.nos[0].no_osm_id == 999888
    assert msg.malha_estrada.conteudo.nos[0].na_borda is True
    assert msg.picos[0].malha_estrada == msg.malha_estrada


def test_compilar_croqui_e_corrigir_database_com_curadoria_betas_yaml_sem_erro_uid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    Valida que corrigir_database preserva curadoria_betas.yaml sem injetar 'uid' nas entradas de escaladas,
    e compilar_croqui ignora chaves 'uid' espúrias legadas em CuradoriaBetasEscalada, emite aviso de pendências
    e remove curadoria_betas do artefato compilado final.
    """
    from scripts.migrador import obter_ultima_versao_migracao

    pico_dir = tmp_path / "croqui_curadoria_yaml"
    pico_dir.mkdir()

    curadoria_yaml = pico_dir / "curadoria_betas.yaml"
    curadoria_yaml.write_text(
        serializar_yaml(
            {
                "uid": "uid_espurio_raiz",
                "escaladas": [
                    {
                        "uid": "uid_espurio_item",
                        "escalada_uid": "esc_uid_123456",
                        "betas_nao_scorados": [
                            {
                                "midia": {
                                    "url": "https://www.instagram.com/reel/abc123/",
                                    "titulo": "Beta no Instagram",
                                    "fonte": "INSTAGRAM",
                                },
                                "match_nome_no_snippet": True,
                            }
                        ],
                    }
                ],
            },
            incluir_cabecalho_spdx=False,
        ),
        encoding="utf-8",
    )

    croqui_yaml = pico_dir / "croqui.yaml"
    croqui_yaml.write_text(
        serializar_yaml(
            {
                "uid": gerar_uid(),
                "id": "croqui_curadoria_yaml",
                "nome": "Croqui Curadoria YAML",
                "ultima_migracao": obter_ultima_versao_migracao(),
                "localizacao": {"latitude": -195622616, "longitude": -439595684},
                "curadoria_betas": {"caminho": "curadoria_betas.yaml"},
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    assert corrigir_database(pico_dir) is True
    assert curadoria_yaml.exists()
    assert curadoria_yaml.read_text(encoding="utf-8").startswith(
        "# SPDX-License-Identifier: ODbL-1.0\n"
    )

    destino_pb = tmp_path / "compilado.binarypb"
    compilado = compilar_croqui(pico_dir, None, destino_pb)
    saida = capsys.readouterr().out
    assert "possui 1 beta(s) pendente(s) de curadoria" in saida
    assert "curadoria_betas" not in compilado
    assert destino_pb.exists()


def test_corrigir_database_preserva_base_navegacao_aninhada_e_caminho_foto_em_multiplos_ciclos(
    tmp_path: Path,
) -> None:
    """
    Garante que corrigir_database varre recursivamente mapa_navegacao.yaml (em disco e em RAM)
    preservando base_navegacao.yaml e imagens referenciadas em caminho_foto de MarcoNavegacao
    ao longo de múltiplos salvamentos consecutivos, removendo apenas arquivos realmente órfãos.
    """
    from PIL import Image

    from scripts.migrador import obter_ultima_versao_migracao

    pico_dir = tmp_path / "croqui_nav_recursivo"
    (pico_dir / "imagens").mkdir(parents=True)

    Image.new("RGB", (32, 32), (20, 120, 60)).save(
        pico_dir / "imagens" / "marco_agua.webp", format="WEBP"
    )
    Image.new("RGB", (32, 32), (120, 20, 20)).save(
        pico_dir / "imagens" / "orfa.webp", format="WEBP"
    )

    (pico_dir / "base_navegacao.yaml").write_text(
        serializar_yaml(
            {
                "versao": 1,
                "curvas_nivel": [
                    {
                        "cota_metros": 1150,
                        "mestra": True,
                        "lat_inicial_e7": -200800000,
                        "lon_inicial_e7": -443200000,
                        "deltas_lat_lon_e7": [500, 500],
                    }
                ],
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )
    (pico_dir / "base_orfa_antiga.yaml").write_text("versao: 1\n", encoding="utf-8")

    (pico_dir / "mapa_navegacao.yaml").write_text(
        serializar_yaml(
            {
                "estacionamentos": [
                    {
                        "nome": "Estacionamento Base",
                        "localizacao": {"latitude": -200800000, "longitude": -443200000},
                    }
                ],
                "marcos": [
                    {
                        "titulo": "Fonte de Água",
                        "tipo": "AGUA",
                        "localizacao": {"latitude": -200800500, "longitude": -443200500},
                        "caminho_foto": "imagens/marco_agua.webp",
                    }
                ],
                "base_vetorial": {"caminho": "base_navegacao.yaml"},
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    (pico_dir / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "uid": gerar_uid(),
                "id": "br_mg_igarape_teste_nav",
                "nome": "Teste Nav Recursivo",
                "cidade": "Igarapé",
                "estado": "MG",
                "localizacao": {"latitude": -200800000, "longitude": -443200000},
                "mapa_navegacao": {"caminho": "mapa_navegacao.yaml"},
                "ultima_migracao": obter_ultima_versao_migracao(),
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    # 1º ciclo remove apenas os órfãos reais
    assert corrigir_database(pico_dir) is True
    assert not (pico_dir / "base_orfa_antiga.yaml").exists()
    assert not (pico_dir / "imagens" / "orfa.webp").exists()
    assert (pico_dir / "base_navegacao.yaml").is_file()
    assert (pico_dir / "imagens" / "marco_agua.webp").is_file()

    # 2º ciclo consecutivo (e modo RAM cache_md_memoria) preserva tudo intacto!
    assert corrigir_database(pico_dir) is False
    assert (pico_dir / "base_navegacao.yaml").is_file()
    assert (pico_dir / "imagens" / "marco_agua.webp").is_file()

    destino_pb = tmp_path / "compilado_nav.binarypb"
    compilar_croqui(pico_dir, None, destino_pb)
    msg = croqui_pb2.Croqui()
    msg.ParseFromString(destino_pb.read_bytes())
    assert msg.mapa_navegacao.conteudo.base_vetorial.WhichOneof("arquivo") == "conteudo"
    assert len(msg.mapa_navegacao.conteudo.base_vetorial.conteudo.curvas_nivel) == 1
    assert msg.picos[0].mapa_navegacao == msg.mapa_navegacao


def test_compilar_croqui_falha_rapido_quando_yaml_navegacao_ou_malha_ausente(
    tmp_path: Path,
) -> None:
    """Garante Fail-Fast explícito (FileNotFoundError) para caminhos .yaml inexistentes."""
    from scripts.migrador import obter_ultima_versao_migracao

    for cenario, campos_raiz, arquivos_extras in (
        (
            "malha_ausente",
            {"malha_estrada": {"caminho": "malha_fantasma.yaml"}},
            {},
        ),
        (
            "mapa_nav_ausente",
            {"mapa_navegacao": {"caminho": "mapa_fantasma.yaml"}},
            {},
        ),
        (
            "base_vetorial_ausente",
            {"mapa_navegacao": {"caminho": "mapa_navegacao.yaml"}},
            {"mapa_navegacao.yaml": "base_vetorial:\n  caminho: base_fantasma.yaml\n"},
        ),
    ):
        pdir = tmp_path / cenario
        pdir.mkdir()
        for nome_arq, conteudo_arq in arquivos_extras.items():
            (pdir / nome_arq).write_text(conteudo_arq, encoding="utf-8")
        (pdir / "croqui.yaml").write_text(
            serializar_yaml(
                {
                    "uid": gerar_uid(),
                    "id": f"br_mg_igarape_{cenario}",
                    "nome": cenario,
                    "ultima_migracao": obter_ultima_versao_migracao(),
                    **campos_raiz,
                },
                incluir_cabecalho_spdx=True,
            ),
            encoding="utf-8",
        )
        with pytest.raises(FileNotFoundError):
            compilar_croqui(pdir, None, pdir / "out.binarypb")


def test_compilar_croqui_sintetiza_dual_write_v4_no_ultimo_instante_com_paridade_yaml_binarypb(
    tmp_path: Path,
) -> None:
    """
    Garante que compilar_croqui processa expansões, dimensões, splines e PrecomputadosCroqui
    uma única vez na raiz de Croqui e sintetiza descricao + picos[0] no último instante,
    gravando compilado.yaml e compilado.binarypb estruturalmente idênticos 1:1.
    """
    from google.protobuf import json_format
    from PIL import Image

    from aresta_api.proto.generated import croqui_pb2
    from scripts.migrador import obter_ultima_versao_migracao
    from scripts.preparar_submissao_lib import carregar_yaml, compilar_croqui

    croqui_dir = tmp_path / "br_mg_igarape_pedra_grande"
    (croqui_dir / "imagens").mkdir(parents=True)
    Image.new("RGB", (640, 480), color=(30, 60, 90)).save(
        croqui_dir / "imagens" / "mapa_setor.webp", format="WEBP"
    )
    Image.new("RGB", (800, 600), color=(90, 60, 30)).save(
        croqui_dir / "imagens" / "mapa_geral.webp", format="WEBP"
    )

    setor_uid = gerar_uid()
    via_uid = gerar_uid()
    poi_uid = gerar_uid()
    poi_mg_uid = gerar_uid()

    (croqui_dir / "mapas_gerais.md").write_text(
        serializar_yaml(
            {
                "mapas": [
                    {
                        "caminho_imagem_mapa": "imagens/mapa_geral.webp",
                        "pontos_de_interesse": [
                            {
                                "uid": poi_mg_uid,
                                "rotulo": "S1",
                                "circulo": {"x": 100, "y": 100, "raio": 15},
                            }
                        ],
                        "referencias": [{"alvo_uid": setor_uid, "pontos_uids": [poi_mg_uid]}],
                    }
                ]
            },
            incluir_cabecalho_spdx=False,
        ).join(["---\n", "---\n"]),
        encoding="utf-8",
    )

    (croqui_dir / "setor_1.md").write_text(
        "---\n"
        + serializar_yaml(
            {
                "uid": setor_uid,
                "nome": "Setor Micos",
                "mapas": [
                    {
                        "caminho_imagem_mapa": "imagens/mapa_setor.webp",
                        "pontos_de_interesse": [
                            {
                                "uid": poi_uid,
                                "rotulo": "1",
                                "linha": {
                                    "conteudo": {
                                        "nos": [
                                            {"x": 10, "y": 20, "tipo": 1, "rotulo": "1"},
                                            {"x": 120, "y": 240, "tipo": 5},
                                        ]
                                    }
                                },
                            }
                        ],
                        "referencias": [{"alvo_uid": via_uid, "pontos_uids": [poi_uid]}],
                    }
                ],
                "escaladas": [
                    {
                        "uid": via_uid,
                        "via_esportiva": {"nome": "Via Clássica", "dificuldade": "BR_6SUP"},
                    }
                ],
            },
            incluir_cabecalho_spdx=False,
        )
        + "---\nDescrição do Setor Micos.\n",
        encoding="utf-8",
    )

    (croqui_dir / "malha_estrada.yaml").write_text(
        serializar_yaml(
            {
                "versao": 5,
                "latitude_referencia_e7": -200800000,
                "longitude_referencia_e7": -443200000,
                "nos": [
                    {
                        "no_osm_id": 12345,
                        "latitude_e7": -200790000,
                        "longitude_e7": -443190000,
                        "distancia_metros": 250,
                        "duracao_minutos": 2,
                        "na_borda": True,
                    }
                ],
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    (croqui_dir / "mapa_navegacao.yaml").write_text(
        serializar_yaml(
            {
                "estacionamentos": [
                    {
                        "nome": "Estacionamento Principal",
                        "localizacao": {"latitude": -200800000, "longitude": -443200000},
                    }
                ],
                "destinos": [
                    {
                        "alvo_uid": setor_uid,
                        "localizacao": {"latitude": -200805000, "longitude": -443205000},
                    }
                ],
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    (croqui_dir / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "uid": gerar_uid(),
                "nome": "Serra de Igarapé",
                "cidade": "Igarapé",
                "estado": "MG",
                "resumo": "Clássica falésia mineira de quartzito.",
                "localizacao": {"latitude": -200800000, "longitude": -443200000},
                "url_google_maps": "https://maps.google.com/?q=-20.08,-44.32",
                "mapas_gerais": {"caminho": "mapas_gerais.md"},
                "mapa_navegacao": {"caminho": "mapa_navegacao.yaml"},
                "setores_ou_grupos": [{"setor": {"caminho": "setor_1.md"}}],
                "id": "br_mg_igarape_pedra_grande",
                "nome_associacao": "AMEC",
                "url_filiacao_associacao": "https://amec.org.br",
                "chave_pix_manutencao": "pix@amec.org.br",
                "patrocinadores": [{"nome": "Loja Escalada", "url_link": "https://loja.com"}],
                "malha_estrada": {"caminho": "malha_estrada.yaml"},
                "ultima_migracao": obter_ultima_versao_migracao(),
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    destino_yaml = tmp_path / "compilado.yaml"
    destino_pb = tmp_path / "compilado.binarypb"
    compilar_croqui(croqui_dir, destino_yaml, destino_pb)

    msg_bin = croqui_pb2.Croqui()
    msg_bin.ParseFromString(destino_pb.read_bytes())

    # 1. Raiz populada e compilada (dimensões, spline SVG e precomputados)
    assert msg_bin.resumo == "Clássica falésia mineira de quartzito."
    assert msg_bin.descricao == msg_bin.resumo
    assert msg_bin.precomputados.total_escaladas == 1
    assert msg_bin.precomputados.total_setores == 1
    assert msg_bin.precomputados.total_esportivas == 1
    assert msg_bin.mapas_gerais.conteudo.mapas[0].largura_mapa == 800
    linha_comp = msg_bin.setores_ou_grupos[0].setor.conteudo.mapas[0].pontos_de_interesse[0].linha
    assert linha_comp.HasField("compilado")
    assert len(linha_comp.compilado.caminho_svg) > 0

    # 2. Espelhamento integral em picos[0] para todos os campos do descritor Pico (exceto descricao)
    assert len(msg_bin.picos) == 1
    pico_v4 = msg_bin.picos[0]
    for campo in croqui_pb2.Pico.DESCRIPTOR.fields:
        if campo.name == "descricao":
            continue
        assert getattr(pico_v4, campo.name) == getattr(msg_bin, campo.name), (
            f"Divergência no espelhamento dual-write v4 para campo '{campo.name}'"
        )

    # 3. Paridade exata 1:1 entre compilado.yaml e compilado.binarypb
    dados_yaml_compilado = carregar_yaml(destino_yaml.read_text(encoding="utf-8"))
    msg_from_yaml = croqui_pb2.Croqui()
    json_format.ParseDict(dados_yaml_compilado, msg_from_yaml, ignore_unknown_fields=False)
    assert msg_from_yaml == msg_bin


def test_erros_validacao_croqui_tipados_vs_erros_internos(tmp_path: Path) -> None:
    """Garante que apenas erros genuínos de validação de conteúdo/schema levantam ErroValidacaoCroqui."""
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao
    from scripts.preparar_submissao_lib import (
        ErroValidacaoCroqui,
        auditar_uids_database,
        compilar_croqui,
        corrigir_database,
        processar_caminho_imagem,
        validar_pontos_de_interesse_recursivo,
    )

    assert issubclass(ErroValidacaoCroqui, ValueError)

    # 1. Imagem PNG proibida (diretamente e via thumbnail em corrigir_database)
    with pytest.raises(ErroValidacaoCroqui, match="PNG"):
        processar_caminho_imagem("imagens/foto.png", tmp_path)

    croqui_png = tmp_path / "croqui_png"
    croqui_png.mkdir()
    (croqui_png / "croqui.yaml").write_text(
        f"uid: {gerar_uid()}\n"
        "id: croqui_png\n"
        "nome: Croqui PNG\n"
        "caminho_thumbnail: imagens/capa.png\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    with pytest.raises(ErroValidacaoCroqui, match="PNG"):
        corrigir_database(croqui_png)

    # 2. Auditoria de UID inválido
    with pytest.raises(ErroValidacaoCroqui, match="UID ausente ou inválido"):
        auditar_uids_database(tmp_path, {"uid": "invalido"})

    # 3. Ponto de interesse inválido
    with pytest.raises(ErroValidacaoCroqui, match="Tipo de área não especificado"):
        validar_pontos_de_interesse_recursivo(
            {"pontos_de_interesse": [{"uid": gerar_uid(), "rotulo": "P1"}]}
        )

    # 4. Campo desconhecido na validação Protobuf
    croqui_proto_invalido = tmp_path / "croqui_proto_invalido"
    croqui_proto_invalido.mkdir()
    (croqui_proto_invalido / "croqui.yaml").write_text(
        f"uid: {gerar_uid()}\n"
        "id: croqui_proto_invalido\n"
        "nome: Croqui Invalido\n"
        "campo_inexistente_proto: 123\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    with pytest.raises(ErroValidacaoCroqui, match="validação Protobuf"):
        compilar_croqui(
            croqui_proto_invalido,
            tmp_path / "out.yaml",
            tmp_path / "out.binarypb",
        )

    # 5. Recurso gerenciado ausente NÃO é ErroValidacaoCroqui
    croqui_sem_malha = tmp_path / "croqui_sem_malha"
    croqui_sem_malha.mkdir()
    (croqui_sem_malha / "croqui.yaml").write_text(
        f"uid: {gerar_uid()}\n"
        "id: croqui_sem_malha\n"
        "nome: Sem Malha\n"
        "malha_estrada:\n  caminho: malha_inexistente.yaml\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    with pytest.raises(FileNotFoundError) as exc_fnf:
        compilar_croqui(
            croqui_sem_malha,
            tmp_path / "out_fnf.yaml",
            tmp_path / "out_fnf.binarypb",
        )
    assert not isinstance(exc_fnf.value, ErroValidacaoCroqui)


def test_auditar_uids_database_novas_entidades_enfiadas_e_spdx_i18n(tmp_path: Path) -> None:
    """Valida auditoria de UIDs em patrocinadores, mapa_navegacao, enfiadas e SPDX ODbL-1.0 em i18n/*.yaml."""
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao
    from scripts.preparar_submissao_lib import (
        ErroValidacaoCroqui,
        auditar_uids_database,
        corrigir_database,
    )

    uid_c = gerar_uid()
    uid_s = gerar_uid()
    uid_e = gerar_uid()

    # 1. Enfiada sem UID -> ErroValidacaoCroqui
    with pytest.raises(ErroValidacaoCroqui, match="Enfiada"):
        auditar_uids_database(
            tmp_path,
            {
                "uid": uid_c,
                "setores_ou_grupos": [
                    {
                        "setor": {
                            "conteudo": {
                                "uid": uid_s,
                                "nome": "S1",
                                "escaladas": [
                                    {
                                        "uid": uid_e,
                                        "via_multiplas_enfiadas": {
                                            "nome": "Parede",
                                            "enfiadas": [{"via_esportiva": {"nome": "E1"}}],
                                        },
                                    }
                                ],
                            }
                        }
                    }
                ],
            },
        )

    # 2. Patrocinador sem UID -> ErroValidacaoCroqui
    with pytest.raises(ErroValidacaoCroqui, match="Patrocinador"):
        auditar_uids_database(tmp_path, {"uid": uid_c, "patrocinadores": [{"nome": "Loja"}]})

    # 3. Mapa de navegação inline e externo (disco e cache_md) sem UID -> ErroValidacaoCroqui
    with pytest.raises(ErroValidacaoCroqui, match="Estacionamento"):
        auditar_uids_database(
            tmp_path,
            {"uid": uid_c, "mapa_navegacao": {"conteudo": {"estacionamentos": [{"nome": "Est"}]}}},
        )

    (tmp_path / "mapa_navegacao.yaml").write_text(
        "trechos:\n  - nome: Trilha sem UID\n", encoding="utf-8"
    )
    with pytest.raises(ErroValidacaoCroqui, match="TrechoNavegacao"):
        auditar_uids_database(
            tmp_path,
            {"uid": uid_c, "mapa_navegacao": {"caminho": "mapa_navegacao.yaml"}},
        )

    cache_nav: dict[str, tuple[dict[str, object] | None, str]] = {
        "mapa_navegacao.yaml": ({"marcos": [{"titulo": "Marco sem UID"}]}, "")
    }
    with pytest.raises(ErroValidacaoCroqui, match="MarcoNavegacao"):
        auditar_uids_database(
            tmp_path,
            {"uid": uid_c, "mapa_navegacao": {"caminho": "mapa_navegacao.yaml"}},
            cache_md=cache_nav,
        )

    # 4. corrigir_database injeta cabeçalho SPDX ODbL-1.0 em i18n/*.yaml que estiver sem cabeçalho
    c_dir = tmp_path / "croqui_spdx_i18n"
    (c_dir / "i18n").mkdir(parents=True)
    (c_dir / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        f"uid: {uid_c}\n"
        "id: croqui_spdx_i18n\n"
        "nome: Croqui SPDX\n"
        "idioma_original: pt\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    arq_i18n = c_dir / "i18n" / "en.yaml"
    arq_i18n.write_text("idioma: en\nentidades: {}\n", encoding="utf-8")

    assert corrigir_database(c_dir) is True
    assert "SPDX-License-Identifier: ODbL-1.0" in arq_i18n.read_text(encoding="utf-8")


def test_corrigir_database_poda_traducoes_orfas_e_valida_idioma_original(tmp_path: Path) -> None:
    """Valida poda idempotente de traduções órfãs no disco e em modo RAM, mantendo fail-fast de idioma_original."""
    from editor.core.traducoes_croqui import (
        EntradaTraducao,
        ErroValidacaoTraducao,
        SidecarTraducao,
        calcular_hash_origem,
        carregar_sidecar_traducao,
        salvar_sidecar_traducao,
    )
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    uid_c = gerar_uid()
    c_dir = tmp_path / "croqui_poda_i18n"
    (c_dir / "i18n").mkdir(parents=True)
    (c_dir / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        f"uid: {uid_c}\n"
        "id: croqui_poda_i18n\n"
        "nome: Croqui Poda\n"
        "resumo: Resumo oficial\n"
        "idioma_original: pt-BR\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    h_resumo = calcular_hash_origem("Resumo oficial")
    arq_en = c_dir / "i18n" / "en.yaml"
    arq_fr = c_dir / "i18n" / "fr.yaml"
    salvar_sidecar_traducao(
        arq_en,
        SidecarTraducao(
            idioma="en",
            entidades={
                uid_c: {
                    "resumo": EntradaTraducao(
                        texto="Official summary", hash_origem=h_resumo, origem="humano"
                    ),
                    "campo_antigo": EntradaTraducao(
                        texto="Old field", hash_origem=h_resumo, origem="ia"
                    ),
                },
                "UidOrfao000001": {
                    "descricao": EntradaTraducao(
                        texto="Deleted sector", hash_origem=h_resumo, origem="ia"
                    )
                },
            },
        ),
    )
    salvar_sidecar_traducao(
        arq_fr,
        SidecarTraducao(
            idioma="fr",
            entidades={
                "UidOrfao000001": {
                    "descricao": EntradaTraducao(
                        texto="Secteur supprimé", hash_origem=h_resumo, origem="ia"
                    )
                }
            },
        ),
    )

    # 1. Em modo RAM (persistir_no_disco=False), detecta poda sem alterar disco
    conteudo_en_orig = arq_en.read_text(encoding="utf-8")
    assert corrigir_database(c_dir, persistir_no_disco=False) is True
    assert arq_en.read_text(encoding="utf-8") == conteudo_en_orig
    assert arq_fr.exists()

    # 2. Em modo disco, poda en.yaml, apaga fr.yaml (vazio) e 2ª execução é idempotente
    assert corrigir_database(c_dir, persistir_no_disco=True) is True
    assert not arq_fr.exists()
    en_podado = carregar_sidecar_traducao(arq_en, idioma_esperado="en", idioma_original="pt-BR")
    assert list(en_podado.entidades.keys()) == [uid_c]
    assert list(en_podado.entidades[uid_c].keys()) == ["resumo"]
    assert corrigir_database(c_dir, persistir_no_disco=True) is False

    # 3. Se o último campo traduzido deixar de existir, remove en.yaml e o diretório i18n/
    (c_dir / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        f"uid: {uid_c}\n"
        "id: croqui_poda_i18n\n"
        "nome: Croqui Poda\n"
        "idioma_original: pt-BR\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    assert corrigir_database(c_dir, persistir_no_disco=True) is True
    assert not (c_dir / "i18n").exists()

    # 4. Sidecar presente sem idioma_original continua falhando fail-fast
    c_sem_idioma = tmp_path / "croqui_sem_idioma_corrigir"
    (c_sem_idioma / "i18n").mkdir(parents=True)
    (c_sem_idioma / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        f"uid: {gerar_uid()}\n"
        "id: croqui_sem_idioma_corrigir\n"
        "nome: Sem Idioma\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    (c_sem_idioma / "i18n" / "en.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "idioma: en\n"
        "entidades: {}\n",
        encoding="utf-8",
    )
    with pytest.raises(ErroValidacaoTraducao, match="idioma_original"):
        corrigir_database(c_sem_idioma)

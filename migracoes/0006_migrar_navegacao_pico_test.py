# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais e de cobertura integral para a migração 0006."""

from __future__ import annotations

import importlib
from pathlib import Path

from editor.core.serializacao_util import carregar_yaml, serializar_yaml
from scripts.markdown_frontmatter_lib import parse_md_com_frontmatter, salvar_md_com_frontmatter
from scripts.migrador import aplicar_migracoes


def _carregar_modulo_0006():
    return importlib.import_module("migracoes.0006_migrar_navegacao_pico")


def test_conversao_setores_e_grupos_com_estacionamento_compartilhado_e_trilhas(
    tmp_path: Path,
) -> None:
    """
    Dado um croqui com setores e grupos contendo localizacao_estacionamento repetida,
    localizacao_escalada distintas (em E7 e float) e trilhas legadas com pontos,
    quando a migração 0006 é executada,
    então gera mapa_navegacao.yaml deduplicado com alvo_uid e limpa os arquivos .md.
    """
    mod = _carregar_modulo_0006()
    assert mod.AFETA_VERSAO_SERVING is False
    assert mod.MIGRATION_ID == 6

    croqui_dir = tmp_path / "br_mg_teste"
    croqui_dir.mkdir()

    salvar_md_com_frontmatter(
        croqui_dir / "setor_a.md",
        {
            "uid": "SetorA00000001",
            "nome": "Setor A",
            "localizacao_estacionamento": {"latitude": -200680000, "longitude": -443160000},
            "localizacao_escalada": {"latitude": -200650000, "longitude": -443150000},
            "trilhas": [
                {
                    "nome": "Trilha Principal",
                    "descricao": "Subida pela mata",
                    "tempo_aproximacao": "20min",
                    "pontos": [
                        {
                            "nome": "Início",
                            "localizacao": {"latitude": -200680000, "longitude": -443160000},
                        },
                        {
                            "nome": "Bifurcação da Pedra",
                            "descricao": "Virar à direita",
                            "localizacao": {"latitude": -200665000, "longitude": -443155000},
                        },
                        {
                            "localizacao": {"latitude": -200650000, "longitude": -443150000},
                        },
                    ],
                },
                {
                    "nome": "Trilha de Ponto Único",
                    "pontos": [
                        {
                            "nome": "Placa Isolada",
                            "descricao": "Apenas um marco",
                            "localizacao": {"latitude": -20.067, "longitude": -44.3158},
                        }
                    ],
                },
            ],
        },
        "Descrição do Setor A.",
    )

    salvar_md_com_frontmatter(
        croqui_dir / "setor_b.md",
        {
            "uid": "SetorB00000002",
            "nome": "Setor B",
            # Mesmo estacionamento em graus decimais float -> deve deduplicar!
            "localizacao_estacionamento": {"latitude": -20.068, "longitude": -44.316},
            "localizacao_escalada": {"latitude": -20.064, "longitude": -44.314},
        },
        "Descrição do Setor B.",
    )

    salvar_md_com_frontmatter(
        croqui_dir / "grupo_sul.md",
        {
            "uid": "GrupoS00000003",
            "nome": "Grupo Sul",
            "localizacao_estacionamento": {"latitude": -200700000, "longitude": -443200000},
            "localizacao_escalada": {"latitude": -200690000, "longitude": -443190000},
            "setores": [{"caminho": "setor_b.md"}],
        },
        "Descrição do Grupo Sul.",
    )

    croqui_yaml = {
        "uid": "Croqui00000000",
        "id": "br_mg_teste",
        "nome": "Croqui Teste",
        "ultima_migracao": 5,
        "picos": [
            {
                "nome": "Pico Principal",
                "setores_ou_grupos": [
                    {"setor": {"caminho": "setor_a.md"}},
                    {"grupo": {"caminho": "grupo_sul.md"}},
                    {
                        "setor": {
                            "conteudo": {
                                "uid": "SetorInline004",
                                "nome": "Setor Inline",
                                "localizacao_escalada": {
                                    "latitude": -200630000,
                                    "longitude": -443130000,
                                },
                            }
                        }
                    },
                ],
            }
        ],
    }
    (croqui_dir / "croqui.yaml").write_text(
        serializar_yaml(croqui_yaml, incluir_cabecalho_spdx=True), encoding="utf-8"
    )

    mod.migrar(croqui_dir)

    croqui_pos = carregar_yaml((croqui_dir / "croqui.yaml").read_text(encoding="utf-8"))
    pico_pos = croqui_pos["picos"][0]
    assert pico_pos["mapa_navegacao"] == {"caminho": "mapa_navegacao.yaml"}
    setor_inline_pos = pico_pos["setores_ou_grupos"][2]["setor"]["conteudo"]
    assert "localizacao_escalada" not in setor_inline_pos

    arq_nav = croqui_dir / "mapa_navegacao.yaml"
    assert arq_nav.is_file()
    texto_nav = arq_nav.read_text(encoding="utf-8")
    assert "SPDX-License-Identifier: ODbL-1.0" in texto_nav
    mapa_nav = carregar_yaml(texto_nav)

    # 2 estacionamentos únicos ((-200680000, -443160000) deduplicado + (-200700000, -443200000))
    assert len(mapa_nav["estacionamentos"]) == 2
    coords_est = {
        (e["localizacao"]["latitude"], e["localizacao"]["longitude"])
        for e in mapa_nav["estacionamentos"]
    }
    assert coords_est == {(-200680000, -443160000), (-200700000, -443200000)}

    # 4 destinos vinculados por alvo_uid (Setor A, Grupo Sul, Setor B, Setor Inline)
    alvos_dest = {d["alvo_uid"] for d in mapa_nav["destinos"]}
    assert alvos_dest == {
        "SetorA00000001",
        "SetorB00000002",
        "GrupoS00000003",
        "SetorInline004",
    }

    # 1 trecho com 3 pontos da Trilha Principal
    assert len(mapa_nav["trechos"]) == 1
    assert mapa_nav["trechos"][0]["nome"] == "Trilha Principal"
    assert len(mapa_nav["trechos"][0]["pontos"]) == 3

    # Marcos preservados dos pontos nomeados/descritos
    titulos_marcos = {m["titulo"] for m in mapa_nav["marcos"]}
    assert "Bifurcação da Pedra" in titulos_marcos
    assert "Placa Isolada" in titulos_marcos

    # Chaves legadas removidas dos arquivos .md
    for nome_md in ("setor_a.md", "setor_b.md", "grupo_sul.md"):
        fm, _ = parse_md_com_frontmatter(croqui_dir / nome_md)
        assert fm is not None
        assert "localizacao_estacionamento" not in fm
        assert "localizacao_escalada" not in fm
        assert "trilhas" not in fm


def test_idempotencia_em_croqui_sem_dados_legados_e_casos_borda(tmp_path: Path) -> None:
    """
    Garante que croqui sem coordenadas/trilhas legadas não cria mapa_navegacao.yaml,
    preserva arquivos intactos, ignora coordenadas zeradas/inválidas e mescla caso
    mapa_navegacao.yaml já exista previamente.
    """
    mod = _carregar_modulo_0006()

    # Diretório inexistente / sem croqui.yaml não falha
    mod.migrar(tmp_path / "pasta_sem_croqui")

    # Croqui limpo sem dados legados (com um .md sem frontmatter e outro com coords zeradas)
    croqui_limpo = tmp_path / "croqui_limpo"
    croqui_limpo.mkdir()
    (croqui_limpo / "aviso.md").write_text("# Apenas markdown puro\n", encoding="utf-8")
    salvar_md_com_frontmatter(
        croqui_limpo / "setor_vazio.md",
        {
            "uid": "SetorVazio0001",
            "nome": "Setor Vazio",
            "localizacao_estacionamento": {"latitude": 0, "longitude": 0},
            "localizacao_escalada": {"latitude": "invalido", "longitude": None},
            "trilhas": [],
        },
        "Corpo intacto.",
    )
    (croqui_limpo / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "uid": "CroquiLimpo001",
                "id": "br_mg_limpo",
                "nome": "Croqui Limpo",
                "ultima_migracao": 5,
                "picos": [
                    {
                        "nome": "Pico 1",
                        "setores_ou_grupos": [{"setor": {"caminho": "setor_vazio.md"}}],
                    },
                    {
                        "nome": "Pico 2 Com Mapa Previo",
                        "mapa_navegacao": {"caminho": "mapa_navegacao_2.yaml"},
                        "setores_ou_grupos": [
                            {
                                "grupo": {
                                    "conteudo": {
                                        "uid": "GrupoInline002",
                                        "nome": "Grupo Inline",
                                        "localizacao_escalada": {
                                            "latitude": -200100000,
                                            "longitude": -440100000,
                                        },
                                        "setores": [],
                                    }
                                }
                            }
                        ],
                    },
                ],
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )
    (croqui_limpo / "mapa_navegacao_2.yaml").write_text(
        serializar_yaml(
            {
                "estacionamentos": [
                    {
                        "nome": "Est Previo",
                        "localizacao": {"latitude": -200000000, "longitude": -440000000},
                    }
                ],
                "destinos": [
                    {
                        "alvo_uid": "GrupoInline002",
                        "localizacao": {"latitude": -200100000, "longitude": -440100000},
                    }
                ],
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    aplicar_migracoes(croqui_limpo)

    assert not (croqui_limpo / "mapa_navegacao.yaml").exists()
    fm_vazio, _ = parse_md_com_frontmatter(croqui_limpo / "setor_vazio.md")
    assert fm_vazio is not None
    assert "localizacao_estacionamento" not in fm_vazio
    assert "localizacao_escalada" not in fm_vazio
    assert "trilhas" not in fm_vazio

    mapa_2 = carregar_yaml((croqui_limpo / "mapa_navegacao_2.yaml").read_text(encoding="utf-8"))
    assert len(mapa_2["estacionamentos"]) == 1
    assert len(mapa_2["destinos"]) == 1


def test_saneamento_entradas_malformadas_grupo_inline_aninhado_e_md_orfao(tmp_path: Path) -> None:
    """
    Garante tolerância a trilhas/pontos malformados, limpeza de setores aninhados
    em grupos inline e remoção de chaves legadas em arquivos .md órfãos na pasta.
    """
    croqui_dir = tmp_path / "croqui_borda"
    croqui_dir.mkdir()

    salvar_md_com_frontmatter(
        croqui_dir / "orfao_antigo.md",
        {
            "uid": "Orfao000000001",
            "nome": "Setor Órfão",
            "localizacao_estacionamento": None,
        },
        "Órfão.",
    )

    (croqui_dir / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "uid": "CroquiBorda001",
                "id": "br_mg_borda",
                "nome": "Croqui Borda",
                "ultima_migracao": 5,
                "picos": [
                    {
                        "nome": "Pico Borda",
                        "setores_ou_grupos": [
                            {
                                "grupo": {
                                    "conteudo": {
                                        "uid": "GrupoPaiInline",
                                        "nome": "Grupo Pai",
                                        "setores": [
                                            {
                                                "conteudo": {
                                                    "uid": "SubInline00001",
                                                    "nome": "Sub Inline",
                                                    "localizacao_estacionamento": None,
                                                    "trilhas": [
                                                        "item_invalido",
                                                        {
                                                            "nome": "Trilha Suja",
                                                            "pontos": [
                                                                "pt_invalido",
                                                                {"nome": "Sem Coord"},
                                                            ],
                                                        },
                                                    ],
                                                }
                                            }
                                        ],
                                    }
                                }
                            }
                        ],
                    }
                ],
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )

    aplicar_migracoes(croqui_dir)

    fm_orfao, _ = parse_md_com_frontmatter(croqui_dir / "orfao_antigo.md")
    assert fm_orfao is not None
    assert "localizacao_estacionamento" not in fm_orfao

    # Casos adicionais de borda em trilhas/marcos/blocos
    mod = _carregar_modulo_0006()
    assert mod.normalizar_coordenada_e7("invalido") is None

    croqui_extra = tmp_path / "croqui_extra"
    croqui_extra.mkdir()
    (croqui_extra / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "uid": "CroquiExtra001",
                "id": "br_mg_extra",
                "nome": "Croqui Extra",
                "picos": [
                    {
                        "nome": "Pico Extra",
                        "setores_ou_grupos": [
                            {"desconhecido": {}},
                            {"setor": {"caminho": "ausente.md"}},
                            {
                                "setor": {
                                    "conteudo": {
                                        "uid": "SetorExtra0001",
                                        "nome": "Setor Extra",
                                        "trilhas": "nao_eh_lista",
                                    }
                                }
                            },
                            {
                                "setor": {
                                    "conteudo": {
                                        "uid": "SetorExtra0002",
                                        "nome": "Setor Extra 2",
                                        "trilhas": [
                                            {"nome": "Sem Pontos", "pontos": "invalido"},
                                            {
                                                "pontos": [
                                                    {
                                                        "localizacao": {
                                                            "latitude": -20.1,
                                                            "longitude": -44.1,
                                                        }
                                                    },
                                                    {
                                                        "descricao": "Só descrição",
                                                        "localizacao": {
                                                            "latitude": -20.2,
                                                            "longitude": -44.2,
                                                        },
                                                    },
                                                    {
                                                        "nome": "Só título",
                                                        "localizacao": {
                                                            "latitude": -20.25,
                                                            "longitude": -44.25,
                                                        },
                                                    },
                                                    {
                                                        "localizacao": {
                                                            "latitude": -20.3,
                                                            "longitude": -44.3,
                                                        }
                                                    },
                                                ]
                                            },
                                        ],
                                    }
                                }
                            },
                        ],
                    }
                ],
            },
            incluir_cabecalho_spdx=True,
        ),
        encoding="utf-8",
    )
    mod.migrar(croqui_extra)
    mapa_extra = carregar_yaml((croqui_extra / "mapa_navegacao.yaml").read_text(encoding="utf-8"))
    assert len(mapa_extra["trechos"]) == 1
    assert "nome" not in mapa_extra["trechos"][0]
    assert len(mapa_extra["marcos"]) == 2

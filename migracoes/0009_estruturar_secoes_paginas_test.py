# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

import importlib
from pathlib import Path

from editor.core.serializacao_util import carregar_yaml, serializar_yaml
from scripts.gerenciar_uids_lib import gerar_uid

migracao_0009 = importlib.import_module("migracoes.0009_estruturar_secoes_paginas")


def test_constantes_migracao_0009_nao_afetam_versao_serving() -> None:
    """Garante que a migração 0009 possui ID 9 e preserva o serving v4 sem breaking change."""
    assert migracao_0009.MIGRATION_ID == 9
    assert migracao_0009.AFETA_VERSAO_SERVING is False


def test_migrar_promove_capa_e_itens_unitarios_de_regras_e_comunidade(tmp_path: Path) -> None:
    """
    Dado um croqui.yaml no formato 0008 com capa, 1 regra, 1 comunidade e 2 páginas de explorar,
    Quando a migração 0009 é executada,
    Então capa vai para explorar.conteudo, os itens unitários de regras e comunidade são promovidos
    para conteudo base e as páginas de explorar permanecem em explorar.subpaginas preservando UIDs e .md.
    """
    uid_regra = gerar_uid()
    uid_exp1 = gerar_uid()
    uid_exp2 = gerar_uid()
    uid_com = gerar_uid()

    dados_iniciais = {
        "uid": gerar_uid(),
        "id": "br_mg_teste",
        "nome": "Pico Teste",
        "paginas": {
            "capa": {"caminho": "capa.md"},
            "regras": [
                {
                    "uid": uid_regra,
                    "titulo": "Regras de Visitação",
                    "conteudo": {"caminho": "regras.md"},
                }
            ],
            "explorar": [
                {
                    "uid": uid_exp1,
                    "titulo": "Como Chegar",
                    "conteudo": {"caminho": "como_chegar.md"},
                },
                {
                    "uid": uid_exp2,
                    "titulo": "História",
                    "subtitulo": "Origem do pico",
                    "conteudo": {"caminho": "historia.md"},
                },
            ],
            "comunidade": [
                {
                    "uid": uid_com,
                    "titulo": "Créditos",
                    "conteudo": {"caminho": "creditos.md"},
                }
            ],
        },
        "ultima_migracao": 8,
    }
    (tmp_path / "croqui.yaml").write_text(serializar_yaml(dados_iniciais), encoding="utf-8")

    migracao_0009.migrar(tmp_path)
    resultado = carregar_yaml((tmp_path / "croqui.yaml").read_text(encoding="utf-8"))

    assert resultado["ultima_migracao"] == 9
    paginas = resultado["paginas"]
    assert "capa" not in paginas
    assert paginas["regras"] == {"conteudo": {"caminho": "regras.md"}}
    assert paginas["explorar"] == {
        "conteudo": {"caminho": "capa.md"},
        "subpaginas": [
            {
                "uid": uid_exp1,
                "titulo": "Como Chegar",
                "conteudo": {"caminho": "como_chegar.md"},
            },
            {
                "uid": uid_exp2,
                "titulo": "História",
                "subtitulo": "Origem do pico",
                "conteudo": {"caminho": "historia.md"},
            },
        ],
    }
    assert paginas["comunidade"] == {"conteudo": {"caminho": "creditos.md"}}

    # Idempotência: executar novamente não altera nada
    texto_apos_primeira = (tmp_path / "croqui.yaml").read_text(encoding="utf-8")
    migracao_0009.migrar(tmp_path)
    assert (tmp_path / "croqui.yaml").read_text(encoding="utf-8") == texto_apos_primeira


def test_migrar_preserva_multiplas_paginas_em_regras_e_comunidade_como_subpaginas() -> None:
    """Quando regras ou comunidade possuem 2+ páginas, todas ficam em subpaginas na ordem original."""
    uid_r1, uid_r2 = gerar_uid(), gerar_uid()
    uid_c1, uid_c2 = gerar_uid(), gerar_uid()

    dados = {
        "uid": gerar_uid(),
        "id": "br_mg_multi",
        "nome": "Pico Multi",
        "campo_extra_preservado": "valor",
        "paginas": {
            "regras": [
                {"uid": uid_r1, "titulo": "Ética", "conteudo": {"caminho": "etica.md"}},
                {"uid": uid_r2, "titulo": "Avisos", "conteudo": {"caminho": "avisos.md"}},
                "item_nao_dict_ignorado",
            ],
            "comunidade": [
                {"uid": uid_c1, "titulo": "Créditos", "conteudo": {"caminho": "creditos.md"}},
                {"uid": uid_c2, "titulo": "Hospedagem", "conteudo": {"caminho": "hospedagem.md"}},
            ],
        },
        "ultima_migracao": 8,
    }

    migrado = migracao_0009.transformar_dados_croqui(dados)

    assert migrado["ultima_migracao"] == 9
    assert migrado["campo_extra_preservado"] == "valor"
    assert migrado["paginas"]["regras"] == {
        "subpaginas": [
            {"uid": uid_r1, "titulo": "Ética", "conteudo": {"caminho": "etica.md"}},
            {"uid": uid_r2, "titulo": "Avisos", "conteudo": {"caminho": "avisos.md"}},
        ]
    }
    assert migrado["paginas"]["comunidade"] == {
        "subpaginas": [
            {"uid": uid_c1, "titulo": "Créditos", "conteudo": {"caminho": "creditos.md"}},
            {"uid": uid_c2, "titulo": "Hospedagem", "conteudo": {"caminho": "hospedagem.md"}},
        ]
    }
    assert "explorar" not in migrado["paginas"]


def test_migrar_mantem_item_unico_sem_conteudo_como_subpagina_e_lida_com_capa_solitaria() -> None:
    """Item único sem campo conteudo não é perdido (fica em subpaginas); capa sem explorar vira explorar.conteudo."""
    uid_r = gerar_uid()
    dados = {
        "uid": gerar_uid(),
        "id": "br_mg_capa_so",
        "nome": "Pico Capa",
        "paginas": {
            "capa": {"caminho": "capa.md"},
            "regras": [{"uid": uid_r, "titulo": "Rascunho"}],
        },
        "ultima_migracao": 8,
    }

    migrado = migracao_0009.transformar_dados_croqui(dados)
    assert migrado["paginas"]["explorar"] == {"conteudo": {"caminho": "capa.md"}}
    assert migrado["paginas"]["regras"] == {"subpaginas": [{"uid": uid_r, "titulo": "Rascunho"}]}


def test_migrar_preserva_formato_ja_migrado_e_mescla_capa_se_ausente() -> None:
    """Se a seção já estiver no formato SecaoPaginas (dict), preserva conteudo e subpaginas."""
    uid_e = gerar_uid()
    dados = {
        "uid": gerar_uid(),
        "id": "br_mg_ja_migrado",
        "nome": "Pico Novo",
        "paginas": {
            "capa": {"caminho": "capa.md"},
            "explorar": {
                "subpaginas": [
                    {"uid": uid_e, "titulo": "Acesso", "conteudo": {"caminho": "acesso.md"}}
                ]
            },
            "regras": {"conteudo": {"caminho": "regras.md"}},
        },
        "ultima_migracao": 8,
    }

    migrado = migracao_0009.transformar_dados_croqui(dados)
    assert migrado["paginas"]["explorar"] == {
        "conteudo": {"caminho": "capa.md"},
        "subpaginas": [{"uid": uid_e, "titulo": "Acesso", "conteudo": {"caminho": "acesso.md"}}],
    }
    assert migrado["paginas"]["regras"] == {"conteudo": {"caminho": "regras.md"}}


def test_migrar_croqui_sem_paginas_ou_sem_arquivo_yaml(tmp_path: Path) -> None:
    """Croqui sem paginas remove chave vazia e grava ultima_migracao=9; diretório sem YAML não falha."""
    migracao_0009.migrar(tmp_path)  # diretório vazio: no-op silencioso

    dados_sem_paginas = {
        "uid": gerar_uid(),
        "id": "br_mg_vazio",
        "nome": "Pico Vazio",
        "paginas": {},
        "ultima_migracao": 8,
    }
    migrado = migracao_0009.transformar_dados_croqui(dados_sem_paginas)
    assert "paginas" not in migrado
    assert migrado["ultima_migracao"] == 9

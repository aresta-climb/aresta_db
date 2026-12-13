# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from importlib import import_module
from pathlib import Path
from typing import Any

from editor.core.serializacao_util import carregar_yaml, serializar_yaml
from scripts.gerenciar_uids_lib import validar_uid

mig = import_module("migracoes.0008_estruturar_paginas_croqui")


def test_metadados_migracao_0008_nao_quebram_serving_v4() -> None:
    """Garante que a migração 0008 preserva serving v4 e declara MIGRATION_ID = 8."""
    assert mig.AFETA_VERSAO_SERVING is False
    assert mig.MIGRATION_ID == 8


def test_migrar_classifica_todos_os_baldes_e_preserva_uids(tmp_path: Path) -> None:
    """Valida classificação completa em capa, regras, explorar e comunidade preservando UIDs e ordem."""
    croqui_inicial: dict[str, Any] = {
        "uid": "CroquiUid00001",
        "id": "br_mg_teste",
        "nome": "Pico Teste",
        "botoes": [
            {
                "uid": "CapaUid0000001",
                "texto": "Capa",
                "destino": {"secao_textual": {"caminho": "capa.md"}},
            },
            {
                "uid": "InfoCapaUid002",
                "texto": "Segunda Capa",
                "destino": {"secao_textual": {"caminho": "segunda_capa.md"}},
            },
            {
                "uid": "RegraUid000001",
                "texto": "Aviso",
                "destino": {"secao_textual": {"caminho": "aviso.md"}},
            },
            {
                "uid": "RegraUid000002",
                "texto": "Ética e Regras",
                "destino": {"secao_textual": {"caminho": "etica_regras.md"}},
            },
            {
                "uid": "ExplUid0000001",
                "texto": "Como Chegar",
                "destino": {"secao_textual": {"caminho": "como_chegar.md"}},
            },
            {
                "uid": "ExplUid0000002",
                "texto": "Contra Capa",
                "destino": {"secao_textual": {"caminho": "contra_capa.md"}},
            },
            {
                "uid": "ComUid00000001",
                "texto": "Onde Ficar",
                "destino": {"secao_textual": {"caminho": "onde_ficar.md"}},
            },
            {
                "uid": "ComUid00000002",
                "texto": "Telefones Úteis",
                "destino": {"secao_textual": {"caminho": "telefones_uteis.md"}},
            },
            {
                "uid": "ComUid00000003",
                "texto": "Créditos",
                "destino": {"secao_textual": {"caminho": "creditos.md"}},
            },
        ],
        "setores_ou_grupos": [],
        "ultima_migracao": 7,
    }
    croqui_yaml = tmp_path / "croqui.yaml"
    croqui_yaml.write_text(serializar_yaml(croqui_inicial), encoding="utf-8")

    mig.migrar(tmp_path)

    dados = carregar_yaml(croqui_yaml.read_text(encoding="utf-8"))
    assert "botoes" not in dados
    assert dados["ultima_migracao"] == 8

    paginas = dados["paginas"]
    assert paginas["capa"] == {"caminho": "capa.md"}

    assert [p["titulo"] for p in paginas["regras"]] == ["Aviso", "Ética e Regras"]
    assert [p["uid"] for p in paginas["regras"]] == ["RegraUid000001", "RegraUid000002"]
    assert paginas["regras"][0]["conteudo"] == {"caminho": "aviso.md"}

    assert [p["titulo"] for p in paginas["explorar"]] == [
        "Segunda Capa",
        "Como Chegar",
        "Contra Capa",
    ]
    assert [p["uid"] for p in paginas["explorar"]] == [
        "InfoCapaUid002",
        "ExplUid0000001",
        "ExplUid0000002",
    ]

    assert [p["titulo"] for p in paginas["comunidade"]] == [
        "Onde Ficar",
        "Telefones Úteis",
        "Créditos",
    ]
    assert [p["uid"] for p in paginas["comunidade"]] == [
        "ComUid00000001",
        "ComUid00000002",
        "ComUid00000003",
    ]

    # Ordem canônica das chaves na raiz: paginas antes de setores_ou_grupos
    chaves = list(dados.keys())
    assert chaves.index("paginas") < chaves.index("setores_ou_grupos")


def test_migrar_promove_informacoes_apontando_para_capa_md_como_capa(tmp_path: Path) -> None:
    """Botões titulados 'Informações' cujo arquivo é capa.md (ex: diamaboulder/veu) viram paginas.capa."""
    croqui_inicial: dict[str, Any] = {
        "uid": "CroquiUid00002",
        "nome": "Diamaboulder",
        "botoes": [
            {
                "uid": "UidCapaInfo001",
                "texto": "Informações",
                "destino": {"secao_textual": {"caminho": "capa.md"}},
            },
            {
                "texto": "Sobre o Local",
                "destino": {"secao_textual": {"conteudo": "# Sobre"}},
            },
        ],
        "ultima_migracao": 7,
    }
    croqui_yaml = tmp_path / "croqui.yaml"
    croqui_yaml.write_text(serializar_yaml(croqui_inicial), encoding="utf-8")

    mig.migrar(tmp_path)
    dados = carregar_yaml(croqui_yaml.read_text(encoding="utf-8"))

    assert dados["paginas"]["capa"] == {"caminho": "capa.md"}
    assert len(dados["paginas"]["explorar"]) == 1
    p_sobre = dados["paginas"]["explorar"][0]
    assert p_sobre["titulo"] == "Sobre o Local"
    assert validar_uid(p_sobre["uid"])
    assert p_sobre["conteudo"] == {"conteudo": "# Sobre"}


def test_migrar_idempotente_e_seguro_sem_croqui_ou_sem_botoes(tmp_path: Path) -> None:
    """Garante idempotência na reexecução, preservação de chaves extras e no-op sem croqui.yaml."""
    pasta_vazia = tmp_path / "vazia"
    pasta_vazia.mkdir()
    mig.migrar(pasta_vazia)
    assert not (pasta_vazia / "croqui.yaml").exists()

    pasta_croqui = tmp_path / "sem_botoes"
    pasta_croqui.mkdir()
    croqui_yaml = pasta_croqui / "croqui.yaml"
    croqui_yaml.write_text(
        serializar_yaml(
            {
                "uid": "CroquiUid00003",
                "nome": "Sem Botões",
                "campo_extra_custom": "preservado",
                "ultima_migracao": 7,
            }
        ),
        encoding="utf-8",
    )

    mig.migrar(pasta_croqui)
    conteudo_1 = croqui_yaml.read_text(encoding="utf-8")
    dados = carregar_yaml(conteudo_1)
    assert dados["ultima_migracao"] == 8
    assert dados["campo_extra_custom"] == "preservado"
    assert "paginas" not in dados

    # Reexecução idempotente
    mig.migrar(pasta_croqui)
    assert croqui_yaml.read_text(encoding="utf-8") == conteudo_1


def test_migrar_preserva_paginas_existentes_e_ignora_entradas_invalidas() -> None:
    """Preserva paginas já populadas, mescla botões residuais e ignora itens não-dict em botoes."""
    dados_entrada: dict[str, Any] = {
        "uid": "CroquiUid00004",
        "nome": "Parcial",
        "paginas": {
            "capa": {"caminho": "capa_existente.md"},
            "explorar": [
                {
                    "uid": "ExplExist00001",
                    "titulo": "Introdução",
                    "conteudo": {"caminho": "intro.md"},
                }
            ],
        },
        "botoes": [
            "entrada_invalida",
            {
                "uid": "RegraNova00001",
                "texto": "Conduta",
                "destino": {"secao_textual": {"caminho": "conduta.md"}},
            },
            {
                "uid": "SemDestino0001",
                "texto": "Sem destino",
            },
        ],
        "ultima_migracao": 7,
    }

    migrado = mig.transformar_dados_croqui(dados_entrada)
    assert "botoes" not in migrado
    assert migrado["ultima_migracao"] == 8
    assert migrado["paginas"]["capa"] == {"caminho": "capa_existente.md"}
    assert [p["titulo"] for p in migrado["paginas"]["explorar"]] == ["Introdução", "Sem destino"]
    assert [p["titulo"] for p in migrado["paginas"]["regras"]] == ["Conduta"]

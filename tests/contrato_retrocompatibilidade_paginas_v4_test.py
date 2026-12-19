# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Teste de contrato da ponte de retrocompatibilidade dual-write v4 (Croqui.paginas -> Croqui.botoes).

Garante que:
1. Um croqui sem `botoes` no YAML fonte, usando exclusivamente `paginas` (`capa`, `regras`,
   `explorar`, `comunidade`), compila para `compilado.binarypb` e `compilado.yaml` com paridade
   1:1 determinística, preservando `paginas` expandido inline e sintetizando `botoes` no instante
   final (entrada `"Capa"` seguida das páginas de `regras`, `explorar` e `comunidade` com UIDs
   preservados e `destino.secao_textual.conteudo == pagina.conteudo.conteudo`).
2. Quando `paginas` está ausente ou vazio, `botoes` é omitido dos artefatos compilados.
3. O pipeline `deploy()` indexa cada `PaginaTexto` em `catalogo.db` (`tipo='botao'`) e preserva
   `get_db_version() == "v4"`.
"""

import sqlite3
from pathlib import Path
from typing import Any

from google.protobuf import json_format
from PIL import Image

from aresta_api.proto.generated import croqui_pb2
from editor.core.serializacao_util import carregar_yaml, serializar_yaml
from scripts import deploy_generated
from scripts.migrador import obter_ultima_versao_migracao
from scripts.preparar_submissao_lib import compilar_croqui
from serving.update_serving import get_db_version


def _criar_imagem_webp(caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (320, 240), color=(30, 90, 140)).save(caminho, format="WEBP")


def _montar_croqui_com_paginas_estruturadas(pasta_croqui: Path) -> None:
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    _criar_imagem_webp(pasta_croqui / "imagens" / "capa.webp")

    (pasta_croqui / "capa.md").write_text(
        "![Capa](imagens/capa.webp)\n\nBem-vindo ao Pico Estruturado!\n",
        encoding="utf-8",
    )
    (pasta_croqui / "regras_base.md").write_text(
        "Regras gerais obrigatórias do parque.\n",
        encoding="utf-8",
    )
    (pasta_croqui / "regras_etica.md").write_text(
        "Respeite as trilhas e leve todo o lixo de volta.\n",
        encoding="utf-8",
    )
    (pasta_croqui / "avisos.md").write_text(
        "Atenção com pedras soltas no setor norte.\n",
        encoding="utf-8",
    )
    (pasta_croqui / "como_chegar.md").write_text(
        "Siga pela rodovia estadual até o km 42.\n",
        encoding="utf-8",
    )
    (pasta_croqui / "historia.md").write_text(
        "Primeiras conquistas realizadas em 1998.\n",
        encoding="utf-8",
    )
    (pasta_croqui / "comunidade_base.md").write_text(
        "Apresentação da comunidade local de escaladores.\n",
        encoding="utf-8",
    )
    (pasta_croqui / "hospedagem_e_creditos.md").write_text(
        "Pousadas locais, guias e agradecimentos à comunidade.\n",
        encoding="utf-8",
    )

    croqui_dict: dict[str, Any] = {
        "uid": "CrqPaginas0001",
        "id": "br_mg_contrato_paginas_v4",
        "nome": "Pico das Páginas Estruturadas",
        "cidade": "Ouro Preto",
        "estado": "MG",
        "resumo": "Croqui de contrato para validação do dual-write v4 de páginas.",
        "localizacao": {"latitude": -203850000, "longitude": -435030000},
        "caminho_thumbnail": "imagens/capa.webp",
        "publicar_croqui": True,
        "paginas": {
            "regras": {
                "conteudo": {"caminho": "regras_base.md"},
                "subpaginas": [
                    {
                        "uid": "PagRegra000001",
                        "titulo": "Regras e Ética",
                        "subtitulo": "Conduta no local",
                        "conteudo": {"caminho": "regras_etica.md"},
                    },
                    {
                        "uid": "PagRegra000002",
                        "titulo": "Avisos de Segurança",
                        "conteudo": {"caminho": "avisos.md"},
                    },
                ],
            },
            "explorar": {
                "conteudo": {"caminho": "capa.md"},
                "subpaginas": [
                    {
                        "uid": "PagExplo000001",
                        "titulo": "Como Chegar",
                        "subtitulo": "Acesso e estacionamento",
                        "conteudo": {"caminho": "como_chegar.md"},
                    },
                    {
                        "uid": "PagExplo000002",
                        "titulo": "História",
                        "conteudo": {"caminho": "historia.md"},
                    },
                ],
            },
            "comunidade": {
                "conteudo": {"caminho": "comunidade_base.md"},
                "subpaginas": [
                    {
                        "uid": "PagComun000001",
                        "titulo": "Hospedagem e Créditos",
                        "subtitulo": "Apoie a economia local",
                        "conteudo": {"caminho": "hospedagem_e_creditos.md"},
                    }
                ],
            },
        },
        "ultima_migracao": obter_ultima_versao_migracao(),
    }
    (pasta_croqui / "croqui.yaml").write_text(
        serializar_yaml(croqui_dict, incluir_cabecalho_spdx=True),
        encoding="utf-8",
    )


def test_contrato_dual_write_paginas_para_botoes_v4_paridade_yaml_e_binarypb(
    tmp_path: Path,
) -> None:
    """
    Dado um croqui em disco utilizando apenas `Croqui.paginas` (capa, regras, explorar, comunidade),
    quando compilado via `compilar_croqui()`,
    então `compilado.binarypb` e `compilado.yaml` contêm `paginas` expandido inline, sintetizam
    `botoes` na ordem canônica preservando UIDs e conteúdo Markdown, e mantêm paridade 1:1.
    """
    pasta_croqui = tmp_path / "database" / "br_mg_contrato_paginas_v4"
    _montar_croqui_com_paginas_estruturadas(pasta_croqui)

    destino_yaml = tmp_path / "out" / "compilado.yaml"
    destino_binarypb = tmp_path / "out" / "compilado.binarypb"
    compilar_croqui(pasta_croqui, destino_yaml, destino_binarypb)

    croqui_bin = croqui_pb2.Croqui()
    croqui_bin.ParseFromString(destino_binarypb.read_bytes())

    # 1. PaginasCroqui / SecaoPaginas integralmente expandido inline
    assert "Bem-vindo ao Pico Estruturado!" in croqui_bin.paginas.explorar.conteudo.conteudo
    assert "Regras gerais obrigatórias" in croqui_bin.paginas.regras.conteudo.conteudo
    assert "comunidade local" in croqui_bin.paginas.comunidade.conteudo.conteudo
    assert [p.uid for p in croqui_bin.paginas.regras.subpaginas] == [
        "PagRegra000001",
        "PagRegra000002",
    ]
    assert [p.titulo for p in croqui_bin.paginas.regras.subpaginas] == [
        "Regras e Ética",
        "Avisos de Segurança",
    ]
    assert croqui_bin.paginas.regras.subpaginas[0].subtitulo == "Conduta no local"
    assert [p.uid for p in croqui_bin.paginas.explorar.subpaginas] == [
        "PagExplo000001",
        "PagExplo000002",
    ]
    assert [p.uid for p in croqui_bin.paginas.comunidade.subpaginas] == ["PagComun000001"]

    # 2. Dual-write v4: botoes sintetizado em ordem canônica (Capa -> Regras + sub -> explorar sub -> Comunidade + sub)
    assert len(croqui_bin.botoes) == 8
    assert croqui_bin.botoes[0].texto == "Capa"
    assert (
        croqui_bin.botoes[0].destino.secao_textual.conteudo
        == croqui_bin.paginas.explorar.conteudo.conteudo
    )
    assert croqui_bin.botoes[1].texto == "Regras"
    assert (
        croqui_bin.botoes[1].destino.secao_textual.conteudo
        == croqui_bin.paginas.regras.conteudo.conteudo
    )
    assert croqui_bin.botoes[2].uid == "PagRegra000001"
    assert croqui_bin.botoes[3].uid == "PagRegra000002"
    assert croqui_bin.botoes[4].uid == "PagExplo000001"
    assert croqui_bin.botoes[5].uid == "PagExplo000002"
    assert croqui_bin.botoes[6].texto == "Comunidade"
    assert (
        croqui_bin.botoes[6].destino.secao_textual.conteudo
        == croqui_bin.paginas.comunidade.conteudo.conteudo
    )
    assert croqui_bin.botoes[7].uid == "PagComun000001"
    assert croqui_bin.botoes[7].texto == "Hospedagem e Créditos"

    # 3. Paridade 1:1 determinística entre compilado.yaml e compilado.binarypb
    dados_yaml = carregar_yaml(destino_yaml.read_text(encoding="utf-8"))
    croqui_de_yaml = croqui_pb2.Croqui()
    json_format.ParseDict(dados_yaml, croqui_de_yaml, ignore_unknown_fields=False)
    assert croqui_de_yaml == croqui_bin
    assert croqui_de_yaml.SerializeToString(deterministic=True) == croqui_bin.SerializeToString(
        deterministic=True
    )


def test_contrato_dual_write_omite_botoes_quando_paginas_ausente_ou_vazio(tmp_path: Path) -> None:
    """Quando `paginas` não possui capa nem seções preenchidas, `botoes` não deve ser emitido."""
    pasta_croqui = tmp_path / "database" / "br_mg_sem_paginas"
    pasta_croqui.mkdir(parents=True)
    croqui_dict: dict[str, Any] = {
        "uid": "CrqSemPag00001",
        "id": "br_mg_sem_paginas",
        "nome": "Pico Sem Páginas",
        "cidade": "Belo Horizonte",
        "estado": "MG",
        "paginas": {},
        "ultima_migracao": obter_ultima_versao_migracao(),
    }
    (pasta_croqui / "croqui.yaml").write_text(
        serializar_yaml(croqui_dict, incluir_cabecalho_spdx=True),
        encoding="utf-8",
    )

    destino_yaml = tmp_path / "out" / "compilado.yaml"
    destino_binarypb = tmp_path / "out" / "compilado.binarypb"
    compilar_croqui(pasta_croqui, destino_yaml, destino_binarypb)

    croqui_bin = croqui_pb2.Croqui()
    croqui_bin.ParseFromString(destino_binarypb.read_bytes())
    assert len(croqui_bin.botoes) == 0

    dados_yaml = carregar_yaml(destino_yaml.read_text(encoding="utf-8"))
    assert "botoes" not in dados_yaml


def test_contrato_deploy_indexa_paginas_no_catalogo_sqlite_e_mantem_versao_v4(
    tmp_path: Path,
) -> None:
    """O pipeline deploy() indexa todas as PaginaTexto no catalogo.db com tipo='botao' e mantém v4."""
    assert get_db_version() == "v4"

    pasta_db = tmp_path / "database"
    pasta_croqui = pasta_db / "br_mg_contrato_paginas_v4"
    _montar_croqui_com_paginas_estruturadas(pasta_croqui)
    pasta_out = tmp_path / "generated"

    deploy_generated.deploy(
        output_dir=pasta_out,
        database_dir=pasta_db,
        gerar_arquivos_de_debug=True,
        is_producao=True,
        force=True,
    )

    conn = sqlite3.connect(pasta_out / "catalogo.db")
    try:
        rows = conn.execute("SELECT uid, tipo, nome FROM catalogo_aresta ORDER BY uid").fetchall()
    finally:
        conn.close()

    assert rows == [
        ("PagComun000001", "botao", "Hospedagem e Créditos"),
        ("PagExplo000001", "botao", "Como Chegar"),
        ("PagExplo000002", "botao", "História"),
        ("PagRegra000001", "botao", "Regras e Ética"),
        ("PagRegra000002", "botao", "Avisos de Segurança"),
    ]

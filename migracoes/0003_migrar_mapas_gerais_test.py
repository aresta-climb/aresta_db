# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

import importlib.util

from editor.core.serializacao_util import carregar_yaml, serializar_yaml

spec = importlib.util.spec_from_file_location(
    "migracao_0003", str(Path(__file__).parent / "0003_migrar_mapas_gerais.py")
)
migracao_0003 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migracao_0003)


def test_migracao_0003(tmp_path):
    pico_path = tmp_path / "pico_teste"
    pico_path.mkdir()

    # Prepara o estado original
    croqui_data = {
        "botoes": [
            {"texto": "Mapas Gerais", "destino": {"secao_textual": {"caminho": "mapas_gerais.md"}}},
            {"texto": "Outra Secao", "destino": {"secao_textual": {"caminho": "outra_secao.md"}}},
        ],
        "picos": [{"nome": "Pico A"}],
    }
    croqui_yaml_path = pico_path / "croqui.yaml"
    with open(croqui_yaml_path, "w", encoding="utf-8") as f:
        serializar_yaml(croqui_data, f)

    md_file = pico_path / "mapas_gerais.md"
    md_content = """---
titulo: "Mapas"
---
![Acesso](imagens/mapas_gerais/p0.webp)
Algum texto extra
![Setores](imagens/mapas_gerais/p1.webp)
"""
    md_file.write_text(md_content, encoding="utf-8")

    # Executa a migração
    migracao_0003.migrar(pico_path)

    # Verifica UP no croqui.yaml
    with open(croqui_yaml_path, encoding="utf-8") as f:
        croqui_pos_up = carregar_yaml(f)

    assert len(croqui_pos_up["botoes"]) == 1
    assert croqui_pos_up["botoes"][0]["destino"]["secao_textual"]["caminho"] == "outra_secao.md"
    assert "mapas_gerais" in croqui_pos_up["picos"][0]
    assert croqui_pos_up["picos"][0]["mapas_gerais"]["caminho"] == "mapas_gerais.md"

    # Verifica UP no mapas_gerais.md
    with open(md_file, encoding="utf-8") as f:
        md_pos_up = f.read()

    assert "caminho_imagem_mapa: imagens/mapas_gerais/p0.webp" in md_pos_up
    assert "caminho_imagem_mapa: imagens/mapas_gerais/p1.webp" in md_pos_up
    assert "Algum texto extra" not in md_pos_up
    assert "![Acesso]" not in md_pos_up


def test_extrair_imagens_do_markdown():
    corpo = "Texto inicial\n\n![Mapa 1](imagens/mapa1.webp)\n\nTexto no meio\n![Mapa 2](imagens/mapa2.png)\nFim"
    imagens = migracao_0003.extrair_imagens_do_markdown(corpo)
    assert imagens == ["imagens/mapa1.webp", "imagens/mapa2.png"]


def test_extrair_imagens_vazio():
    assert migracao_0003.extrair_imagens_do_markdown("Texto sem imagens") == []


def test_converter_md_texto_para_mapas_sem_mapas_anteriores():
    frontmatter = {"titulo": "Mapas Gerais"}
    corpo = "![Mapa](imagens/mapa1.webp)"

    novo_frontmatter, novo_corpo = migracao_0003.converter_md_texto_para_mapas(frontmatter, corpo)

    assert novo_frontmatter["titulo"] == "Mapas Gerais"
    assert len(novo_frontmatter["mapas"]) == 1
    assert novo_frontmatter["mapas"][0]["caminho_imagem_mapa"] == "imagens/mapa1.webp"
    assert novo_corpo == corpo


def test_converter_md_texto_para_mapas_com_mapas_existentes():
    frontmatter = {"mapas": [{"caminho_imagem_mapa": "imagens/mapa1.webp"}]}
    corpo = "![Mapa 1](imagens/mapa1.webp)\n![Mapa 2](imagens/mapa2.webp)"

    novo_frontmatter, novo_corpo = migracao_0003.converter_md_texto_para_mapas(frontmatter, corpo)

    assert len(novo_frontmatter["mapas"]) == 2
    assert novo_frontmatter["mapas"][0]["caminho_imagem_mapa"] == "imagens/mapa1.webp"
    assert novo_frontmatter["mapas"][1]["caminho_imagem_mapa"] == "imagens/mapa2.webp"


def test_migracao_0003_casos_de_borda(tmp_path):
    # Sem croqui.yaml é no-op
    pasta_vazia = tmp_path / "sem_yaml"
    pasta_vazia.mkdir()
    migracao_0003.migrar(pasta_vazia)

    # converter_md_texto_para_mapas sem imagens nem mapas existentes mantém frontmatter limpo
    fm_sem_img, corpo_sem_img = migracao_0003.converter_md_texto_para_mapas(
        {"titulo": "X"}, "sem img"
    )
    assert "mapas" not in fm_sem_img
    assert corpo_sem_img == "sem img"

    # Botão único mapas_gerais sem arquivo MD existente e pico já contendo mapas_gerais
    pico_path = tmp_path / "pico_borda"
    pico_path.mkdir()
    croqui_yaml_path = pico_path / "croqui.yaml"
    with open(croqui_yaml_path, "w", encoding="utf-8") as f:
        serializar_yaml(
            {
                "botoes": [
                    {"texto": "Sem Caminho", "destino": {"secao_textual": {}}},
                    {"texto": "Outro", "destino": {"secao_textual": {"caminho": "outro.md"}}},
                ],
                "picos": [],
            },
            f,
        )
    migracao_0003.migrar(pico_path)
    dados_pos = carregar_yaml(croqui_yaml_path.read_text(encoding="utf-8"))
    assert len(dados_pos["botoes"]) == 2

    # Botão único mapas_gerais apaga lista botoes vazia, tolera picos vazio e md ausente
    pico_sem_picos = tmp_path / "pico_sem_picos"
    pico_sem_picos.mkdir()
    yaml_sem_picos = pico_sem_picos / "croqui.yaml"
    with open(yaml_sem_picos, "w", encoding="utf-8") as f:
        serializar_yaml(
            {
                "botoes": [
                    {
                        "texto": "Mapas Gerais",
                        "destino": {"secao_textual": {"caminho": "mapas_gerais.md"}},
                    }
                ],
                "picos": [],
            },
            f,
        )
    migracao_0003.migrar(pico_sem_picos)
    dados_sem_picos = carregar_yaml(yaml_sem_picos.read_text(encoding="utf-8"))
    assert "botoes" not in dados_sem_picos

    # Pico que já possui mapas_gerais não sobrescreve
    pico_ja_tem = tmp_path / "pico_ja_tem"
    pico_ja_tem.mkdir()
    yaml_ja_tem = pico_ja_tem / "croqui.yaml"
    with open(yaml_ja_tem, "w", encoding="utf-8") as f:
        serializar_yaml(
            {
                "botoes": [
                    {
                        "texto": "Mapas Gerais",
                        "destino": {"secao_textual": {"caminho": "mapas_gerais_novo.md"}},
                    }
                ],
                "picos": [{"nome": "P1", "mapas_gerais": {"caminho": "original.md"}}],
            },
            f,
        )
    migracao_0003.migrar(pico_ja_tem)
    dados_ja_tem = carregar_yaml(yaml_ja_tem.read_text(encoding="utf-8"))
    assert dados_ja_tem["picos"][0]["mapas_gerais"]["caminho"] == "original.md"

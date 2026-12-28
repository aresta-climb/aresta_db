# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import importlib.util
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from editor.core.serializacao_util import carregar_yaml

spec = importlib.util.spec_from_file_location(
    "migracao_0004", str(Path(__file__).parent / "0004_padronizar_geometrias_poi.py")
)
migracao_0004 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migracao_0004)
migrar = migracao_0004.migrar


def test_migracao_0004_padroniza_geometrias(tmp_path):
    pico_path = tmp_path / "br_teste"
    pico_path.mkdir()

    md_content = """---
mapas:
- caminho_imagem_mapa: imagens/mapa1.webp
  largura_mapa: 1000
  altura_mapa: 1000
  pontos_de_interesse:
  - id: '1'
    label: Via 1
    circular:
      x: 10
      y: 10
      raio: 5
  - id: '2'
    label: Via 2
    box:
      x: 20
      y: 20
      comprimento: 10
      largura: 10
  - id: '3'
    label: Via 3
    area_livre:
      coordenadas: [0, 0, 10, 0, 10, 10]
---
# Texto
"""

    md_file = pico_path / "mapa.md"
    md_file.write_text(md_content, encoding="utf-8")

    migrar(pico_path)

    novo_conteudo = md_file.read_text(encoding="utf-8")

    assert "circular:" not in novo_conteudo
    assert "box:" not in novo_conteudo
    assert "area_livre:" not in novo_conteudo

    assert "circulo:" in novo_conteudo
    assert "retangulo:" in novo_conteudo
    assert "poligono:" in novo_conteudo

    # Valida estrutura via YAML
    frontmatter_str = novo_conteudo.split("---")[1]
    parsed = carregar_yaml(frontmatter_str)

    pois = parsed["mapas"][0]["pontos_de_interesse"]
    assert "circulo" in pois[0]
    assert "retangulo" in pois[1]
    assert "poligono" in pois[2]


def test_migracao_0004_tolera_diretorios_arquivos_corrompidos_e_pois_ja_padronizados(tmp_path):
    pico_path = tmp_path / "br_borda"
    pico_path.mkdir()

    # Diretório terminando em .md é ignorado
    (pico_path / "subpasta.md").mkdir()

    # Arquivo com bytes UTF-8 inválidos dispara erro de leitura e é ignorado com aviso
    (pico_path / "corrompido.md").write_bytes(b"\xff\xfe\xfd")

    # Arquivo sem frontmatter
    (pico_path / "sem_fm.md").write_text("# Apenas texto\n", encoding="utf-8")

    # Arquivo com frontmatter mas sem lista mapas válida
    (pico_path / "sem_mapas.md").write_text("---\nnome: Sem Mapas\n---\nCorpo\n", encoding="utf-8")

    # Arquivo com mapas heterogêneos, POI já padronizado, POI não-dict e POI sem geometria válida
    md_misto = pico_path / "misto.md"
    conteudo_original = """---
mapas:
- mapa_string_invalida
- caminho_imagem_mapa: imagens/sem_pois.webp
- caminho_imagem_mapa: imagens/ja_padronizado.webp
  pontos_de_interesse:
  - poi_invalido_string
  - id: sem_geom
    label: Sem Geom
  - id: ok
    label: OK
    circulo:
      x: 5
      y: 5
      raio: 2
---
Texto preservado
"""
    md_misto.write_text(conteudo_original, encoding="utf-8")

    migrar(pico_path)

    # Como nenhum POI tinha chaves legadas (box/circular/area_livre), o arquivo não foi reescrito
    assert md_misto.read_text(encoding="utf-8") == conteudo_original

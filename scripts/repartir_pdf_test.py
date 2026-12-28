# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais com PDFs e imagens reais para `scripts/repartir_pdf.py`."""

import json
from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image

from scripts.repartir_pdf import (
    are_tiles,
    converter_para_webp,
    detectar_fatiamento_pagina,
    extrair_imagens_da_parte,
    group_rects,
    main,
    repartir_pdf,
    sao_fatias_adjacentes,
    translate_coordinates,
)


def _criar_png_bytes(
    largura: int = 80,
    altura: int = 60,
    cor: tuple[int, int, int] = (200, 80, 40),
) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (largura, altura), cor).save(buf, format="PNG")
    return buf.getvalue()


def test_converter_para_webp_preserva_imagem_pequena_e_redimensiona_imagem_gigante(
    tmp_path: Path,
) -> None:
    pasta_destino = tmp_path / "imagens"
    pasta_destino.mkdir()

    pequena = tmp_path / "pequena.png"
    Image.new("RGB", (400, 300), (20, 120, 220)).save(pequena, format="PNG")
    converter_para_webp(pasta_destino, pequena)

    webp_pequena = pasta_destino / "pequena.webp"
    assert webp_pequena.exists()
    with Image.open(webp_pequena) as img:
        assert img.format == "WEBP"
        assert img.size == (400, 300)

    grande = tmp_path / "grande.png"
    Image.new("RGB", (4000, 2000), (10, 200, 50)).save(grande, format="PNG")
    converter_para_webp(pasta_destino, grande)

    webp_grande = pasta_destino / "grande.webp"
    assert webp_grande.exists()
    with Image.open(webp_grande) as img_grande:
        assert img_grande.width * img_grande.height <= 2048 * 2048
        assert img_grande.size == (2896, 1448)


def test_repartir_pdf_divide_paginas_limpa_struct_tree_root_e_remove_temporario(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "croqui_original.pdf"
    doc = pymupdf.open()
    for i in range(3):
        pagina = doc.new_page(width=500, height=700)
        pagina.insert_text((40, 60), f"Pagina {i}")
        pagina.insert_image(pymupdf.Rect(50, 100, 200, 250), stream=_criar_png_bytes(150, 150))
    doc.xref_set_key(doc.pdf_catalog(), "StructTreeRoot", "<< /Type /StructTreeRoot >>")
    doc.save(pdf_path)
    doc.close()

    output_path = tmp_path / "output"
    output_path.mkdir()

    resultados = list(repartir_pdf(pdf_path, {"setor_a": [0], "setor_b": [1, 2]}, output_path))

    assert resultados == [output_path / "setor_a.pdf", output_path / "setor_b.pdf"]
    assert not (output_path / "temp_corrigido.pdf").exists()

    with pymupdf.open(output_path / "setor_a.pdf") as doc_a:
        assert len(doc_a) == 1
        assert doc_a.xref_get_key(doc_a.pdf_catalog(), "StructTreeRoot")[1] == "null"

    with pymupdf.open(output_path / "setor_b.pdf") as doc_b:
        assert len(doc_b) == 2

    assert (output_path / "imagens" / "setor_a" / "p0_i0.webp").exists()
    assert (output_path / "imagens" / "setor_a" / "p0_i0.json").exists()
    assert (output_path / "imagens" / "setor_b" / "p0_i0.webp").exists()
    assert (output_path / "imagens" / "setor_b" / "p1_i0.webp").exists()


def test_main_valida_entradas_limpa_saida_antiga_e_executa_reparticao(tmp_path: Path) -> None:
    assert main([str(tmp_path / "nao_existe")]) == 1

    db_folder = tmp_path / "db"
    db_folder.mkdir()
    assert main([str(db_folder)]) == 1

    pdf_dir = db_folder / "raw_original_pdf"
    pdf_dir.mkdir()
    doc = pymupdf.open()
    pagina = doc.new_page(width=400, height=400)
    pagina.insert_image(pymupdf.Rect(40, 40, 160, 160), stream=_criar_png_bytes(120, 120))
    doc.save(pdf_dir / "croqui_original.pdf")
    doc.close()
    assert main([str(db_folder)]) == 1

    (db_folder / "partes.json").write_text('{"parte_a": [0]}', encoding="utf-8")
    output_path = db_folder / "raw_pdf_contents"
    output_path.mkdir()
    (output_path / "obsoleto.txt").write_text("stale", encoding="utf-8")

    assert main([str(db_folder)]) == 0
    assert not (output_path / "obsoleto.txt").exists()
    assert (output_path / "parte_a.pdf").exists()
    assert (output_path / "imagens" / "parte_a" / "p0_i0.webp").exists()


def test_group_rects_e_are_tiles_agrupa_e_mescla_grupos_transitivos() -> None:
    r1 = pymupdf.Rect(0, 0, 100, 100)
    r2 = pymupdf.Rect(101, 0, 200, 100)
    r3 = pymupdf.Rect(0, 101, 100, 200)
    assert are_tiles(r1, r2, tolerance=5)
    assert are_tiles(r1, r3, tolerance=5)

    grupos = group_rects([(r1, {"id": 1}), (r2, {"id": 2}), (r3, {"id": 3})], tolerance=5)
    assert len(grupos) == 1

    # Retângulo distante forma segundo grupo
    r4 = pymupdf.Rect(500, 500, 600, 600)
    grupos_2 = group_rects(
        [(r1, {"id": 1}), (r2, {"id": 2}), (r3, {"id": 3}), (r4, {"id": 4})],
        tolerance=5,
    )
    assert len(grupos_2) == 2

    # Mesclagem transitiva: dois grupos inicialmente separados unidos por ponte intermediária
    esquerda = pymupdf.Rect(0, 0, 100, 100)
    direita = pymupdf.Rect(200, 0, 300, 100)
    ponte = pymupdf.Rect(100, 0, 200, 100)
    grupos_mesclados = group_rects(
        [(esquerda, {"id": "e"}), (direita, {"id": "d"}), (ponte, {"id": "p"})],
        tolerance=2,
    )
    assert len(grupos_mesclados) == 1
    assert grupos_mesclados[0]["union"] == pymupdf.Rect(0, 0, 300, 100)

    # Desalinhados não agrupam
    r5 = pymupdf.Rect(0, 0, 1000, 1000)
    r6 = pymupdf.Rect(200, 200, 400, 400)
    assert len(group_rects([(r5, {"id": 5}), (r6, {"id": 6})], tolerance=5)) == 2


def test_extrair_imagens_agrupamento_versus_apenas_extrair_e_metadados(tmp_path: Path) -> None:
    doc = pymupdf.open()
    pagina = doc.new_page(width=600, height=800)
    # 2 imagens adjacentes alinhadas cobrindo < 40% da página (tiles, sem disparar fatiamento total)
    pagina.insert_image(
        pymupdf.Rect(50, 50, 150, 150), stream=_criar_png_bytes(100, 100, (255, 0, 0))
    )
    pagina.insert_image(
        pymupdf.Rect(150, 50, 250, 150), stream=_criar_png_bytes(100, 100, (0, 255, 0))
    )
    pagina.draw_rect(pymupdf.Rect(60, 60, 120, 120), color=(0, 0, 1))
    pagina.insert_text((70, 90), "Via 1")

    saida_agrupada = tmp_path / "agrupado"
    extrair_imagens_da_parte(doc, [0], "setor_a", saida_agrupada)

    assert (saida_agrupada / "imagens" / "setor_a" / "p0_i0.webp").exists()
    assert not (saida_agrupada / "imagens" / "setor_a" / "p0_i1.webp").exists()
    assert (saida_agrupada / "raw_imagens" / "setor_a" / "raw_p0_i0_0.png").exists()
    assert (saida_agrupada / "raw_imagens" / "setor_a" / "raw_p0_i0_1.png").exists()

    metadados = json.loads(
        (saida_agrupada / "imagens" / "setor_a" / "p0_i0.json").read_text(encoding="utf-8")
    )
    assert metadados["id"] == "setor_a_p0_i0"
    assert len(metadados["desenhos"]) >= 1
    assert len(metadados["texto"]) >= 1

    saida_separada = tmp_path / "separado"
    extrair_imagens_da_parte(doc, [0], "setor_a", saida_separada, apenas_extrair=True)
    assert (saida_separada / "imagens" / "setor_a" / "p0_i0.webp").exists()
    assert (saida_separada / "imagens" / "setor_a" / "p0_i1.webp").exists()
    doc.close()


def test_extrair_imagens_full_page_limite_resolucao_e_bbox_fora_da_pagina(
    tmp_path: Path,
) -> None:
    doc = pymupdf.open()

    # Página 0: imagem de alta resolução (redimensionamento por área max 2048*2048 e zoom clamp 4000px)
    p0 = doc.new_page(width=1000, height=1000)
    p0.insert_image(
        pymupdf.Rect(50, 50, 950, 950),
        stream=_criar_png_bytes(5000, 3000, (40, 80, 120)),
    )

    # Página 1: sem imagens
    doc.new_page(width=500, height=700)

    # Página 2: imagem completamente fora da página visível + imagem minúscula (< 1pt)
    p2 = doc.new_page(width=500, height=700)
    p2.insert_image(pymupdf.Rect(800, 100, 900, 200), stream=_criar_png_bytes(80, 80))
    p2.insert_image(pymupdf.Rect(10, 10, 10.5, 10.5), stream=_criar_png_bytes(20, 20))

    saida = tmp_path / "saida_completa"
    extrair_imagens_da_parte(doc, [0, 1, 2], "setor_x", saida, extract_full_pages=True)
    doc.close()

    assert (saida / "imagens" / "setor_x" / "p0.webp").exists()
    assert (saida / "imagens" / "setor_x" / "p0_i0.webp").exists()
    with Image.open(saida / "imagens" / "setor_x" / "p0_i0.webp") as img:
        assert img.width * img.height <= 2048 * 2048

    assert (saida / "imagens" / "setor_x" / "p1.webp").exists()
    assert not (saida / "imagens" / "setor_x" / "p1_i0.webp").exists()
    assert not (saida / "imagens" / "setor_x" / "p2_i0.webp").exists()


def test_extrair_imagens_auto_detecta_fatiamento_e_suprime_recortes(tmp_path: Path) -> None:
    doc = pymupdf.open()
    pagina = doc.new_page(width=500, height=700)
    img_tile = _criar_png_bytes(100, 100, (120, 120, 200))
    for rect in (
        pymupdf.Rect(0, 0, 250, 350),
        pymupdf.Rect(250, 0, 500, 350),
        pymupdf.Rect(0, 350, 250, 700),
        pymupdf.Rect(250, 350, 500, 700),
    ):
        pagina.insert_image(rect, stream=img_tile)

    assert detectar_fatiamento_pagina(pagina) is True

    saida = tmp_path / "autodetect"
    extrair_imagens_da_parte(doc, [0], "setor_mosaico", saida, extract_full_pages=False)
    doc.close()

    assert (saida / "imagens" / "setor_mosaico" / "p0.webp").exists()
    assert not (saida / "imagens" / "setor_mosaico" / "p0_i0.webp").exists()


def test_detectar_fatiamento_pagina_casos_reais() -> None:
    img_bytes = _criar_png_bytes(60, 60)

    # Caso 1: menos de 2 imagens
    doc1 = pymupdf.open()
    p1 = doc1.new_page(width=500, height=700)
    p1.insert_image(pymupdf.Rect(0, 0, 200, 200), stream=img_bytes)
    assert detectar_fatiamento_pagina(p1) is False
    doc1.close()

    # Caso 2: ícones minúsculos (< 20pt)
    doc2 = pymupdf.open()
    p2 = doc2.new_page(width=500, height=700)
    p2.insert_image(pymupdf.Rect(0, 0, 10, 10), stream=img_bytes)
    p2.insert_image(pymupdf.Rect(10, 0, 20, 10), stream=img_bytes)
    assert detectar_fatiamento_pagina(p2) is False
    doc2.close()

    # Caso 3: imagens isoladas sem adjacência
    doc3 = pymupdf.open()
    p3 = doc3.new_page(width=500, height=700)
    p3.insert_image(pymupdf.Rect(50, 50, 200, 200), stream=img_bytes)
    p3.insert_image(pymupdf.Rect(50, 350, 200, 500), stream=img_bytes)
    assert detectar_fatiamento_pagina(p3) is False
    doc3.close()

    # Caso 4: 1 par adjacente cobrindo >= 40% da página
    doc4 = pymupdf.open()
    p4 = doc4.new_page(width=500, height=700)
    p4.insert_image(pymupdf.Rect(0, 0, 250, 700), stream=img_bytes, keep_proportion=False)
    p4.insert_image(pymupdf.Rect(250, 0, 500, 700), stream=img_bytes, keep_proportion=False)
    assert detectar_fatiamento_pagina(p4) is True
    doc4.close()

    # Caso 5: 1 par adjacente pequeno (< 40% da página)
    doc5 = pymupdf.open()
    p5 = doc5.new_page(width=500, height=700)
    p5.insert_image(pymupdf.Rect(0, 0, 50, 50), stream=img_bytes)
    p5.insert_image(pymupdf.Rect(50, 0, 100, 50), stream=img_bytes)
    assert detectar_fatiamento_pagina(p5) is False
    doc5.close()


def test_translate_coordinates_traduz_quad_rect_point_matrix_e_filtra_elementos() -> None:
    quad = pymupdf.Quad(
        pymupdf.Point(10, 10), pymupdf.Point(20, 10), pymupdf.Point(10, 20), pymupdf.Point(20, 20)
    )
    drawings = [
        {
            "rect": pymupdf.Rect(0, 0, 100, 100),
            "matrix": pymupdf.Matrix(1, 0, 0, 1, 0, 0),
            "items": [("qu", quad), ("l", pymupdf.Point(5, 5), pymupdf.Point(15, 15))],
        },
        {"rect": pymupdf.Rect(300, 300, 400, 400), "items": []},
    ]
    text_dict = {
        "blocks": [
            {"type": 1, "bbox": (0, 0, 10, 10)},
            {"type": 0, "bbox": (300, 300, 400, 400), "lines": []},
            {
                "type": 0,
                "bbox": (5, 5, 25, 25),
                "lines": [
                    {
                        "bbox": (5, 5, 25, 15),
                        "spans": [
                            {"bbox": (5, 5, 25, 15), "origin": (5, 12), "text": "Beta"},
                        ],
                    }
                ],
            },
        ]
    }
    img_bbox = pymupdf.Rect(0, 0, 50, 50)
    translated_draws, translated_text = translate_coordinates(
        drawings, text_dict, img_bbox, 1.0, (100, 100)
    )

    assert len(translated_draws) == 1
    assert translated_draws[0]["matrix"] == [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    assert translated_draws[0]["items"][0][1] == [
        [20.0, 20.0],
        [40.0, 20.0],
        [20.0, 40.0],
        [40.0, 40.0],
    ]
    assert translated_draws[0]["items"][1][1] == [10.0, 10.0]

    assert len(translated_text) == 1
    assert translated_text[0]["bbox"] == [10.0, 10.0, 50.0, 50.0]
    assert translated_text[0]["lines"][0]["spans"][0]["origin"] == [10.0, 24.0]


def test_sao_fatias_adjacentes_todas_relacoes_geometricas() -> None:
    assert sao_fatias_adjacentes(pymupdf.Rect(0, 0, 100, 200), pymupdf.Rect(100, 50, 200, 250))
    assert sao_fatias_adjacentes(pymupdf.Rect(100, 50, 200, 250), pymupdf.Rect(0, 0, 100, 200))
    assert sao_fatias_adjacentes(pymupdf.Rect(0, 0, 200, 100), pymupdf.Rect(50, 100, 250, 200))
    assert sao_fatias_adjacentes(pymupdf.Rect(50, 100, 250, 200), pymupdf.Rect(0, 0, 200, 100))
    assert not sao_fatias_adjacentes(pymupdf.Rect(0, 0, 100, 100), pymupdf.Rect(100, 200, 200, 300))
    assert not sao_fatias_adjacentes(pymupdf.Rect(0, 0, 100, 100), pymupdf.Rect(200, 100, 300, 200))
    assert not sao_fatias_adjacentes(pymupdf.Rect(0, 0, 100, 100), pymupdf.Rect(150, 150, 250, 250))

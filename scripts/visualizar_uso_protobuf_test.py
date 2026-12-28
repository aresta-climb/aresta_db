# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import sys
from pathlib import Path

# Garante que a raiz do projeto (onde a pasta scripts reside) está no PYTHONPATH
sys.path.insert(0, str(Path(__file__).parent.parent))

from aresta_api.proto.generated import croqui_pb2, indice_pb2
from scripts.visualizar_uso_protobuf import inject_instant_tooltips, main, render_graphviz


def test_inject_instant_tooltips(tmp_path):
    svg_file = tmp_path / "teste.svg"
    svg_content = """<?xml version="1.0"?>
<svg width="100" height="100" xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">
    <a xlink:title="Test Tooltip">
        <title>Test Tooltip</title>
        <rect width="10" height="10"/>
    </a>
</svg>
"""
    svg_file.write_text(svg_content, encoding="utf-8")

    inject_instant_tooltips(svg_file)

    content = svg_file.read_text(encoding="utf-8")
    assert '<script type="text/javascript">' in content
    assert "foreignObject" in content
    # O xlink:title foi estaticamente substituído
    assert 'data-tooltip="Test Tooltip"' in content
    assert "xlink:title" not in content

    # Valida a remoção total da tag <title> residual do SO
    assert "<title>" not in content

    # Valida a presença da lógica responsiva anti-clipping orientada ao SVG
    assert "getBoundingClientRect" in content
    assert "svgRect.width" in content
    assert "svgRect.height" in content


def test_render_graphviz(tmp_path: Path) -> None:
    dot_content = "digraph G { A -> B; }"

    def _renderizar_svg_fake(_dot: str, nome: str, diretorio: Path) -> Path:
        svg_dest = diretorio / f"{nome}.svg"
        svg_dest.write_text("<svg><title>Test</title></svg>", encoding="utf-8")
        return svg_dest

    render_graphviz(dot_content, "teste_render", tmp_path, renderizador_svg=_renderizar_svg_fake)

    svg_file = tmp_path / "teste_render.svg"
    dot_file = tmp_path / "teste_render.dot"

    assert svg_file.exists()
    assert dot_file.exists()
    assert dot_file.read_text(encoding="utf-8") == dot_content

    svg_content = svg_file.read_text(encoding="utf-8")
    assert '<script type="text/javascript">' in svg_content

    import graphviz

    def _falhar_executavel(_dot: str, _nome: str, _diretorio: Path) -> Path:
        raise graphviz.ExecutableNotFound(["dot"])

    render_graphviz(dot_content, "sem_dot", tmp_path, renderizador_svg=_falhar_executavel)
    assert (tmp_path / "sem_dot.dot").exists()
    assert not (tmp_path / "sem_dot.svg").exists()

    # Exercita também o renderizador padrão (sucesso se 'dot' estiver no PATH ou fallback sem erro)
    render_graphviz(dot_content, "padrao_dot", tmp_path)
    assert (tmp_path / "padrao_dot.dot").exists()


def test_main_gera_quatro_relatorios_dot_e_svg_em_diretorio_temporario(tmp_path: Path) -> None:
    generated_dir = tmp_path / "generated"
    generated_dir.mkdir(parents=True)

    # Arquivo solto e pasta sem compilado.binarypb são ignorados na varredura
    (generated_dir / "arquivos_serving.yaml").write_text("arquivos: []\n", encoding="utf-8")
    (generated_dir / "pasta_sem_pb").mkdir()

    croqui_dir = generated_dir / "br_mg_teste"
    croqui_dir.mkdir()
    croqui = croqui_pb2.Croqui(id="br_mg_teste", nome="Pico Teste", publicar_croqui=True)
    (croqui_dir / "compilado.binarypb").write_bytes(croqui.SerializeToString())

    indice = indice_pb2.Indice()
    resumo = indice.croquis.add()
    resumo.id = "br_mg_teste"
    resumo.nome = "Pico Teste"
    (generated_dir / "indice.binarypb").write_bytes(indice.SerializeToString())

    def _renderizar_fake(_dot: str, nome: str, diretorio: Path) -> Path:
        svg_dest = diretorio / f"{nome}.svg"
        svg_dest.write_text("<svg></svg>", encoding="utf-8")
        return svg_dest

    main([], root_dir=tmp_path, renderizador_svg=_renderizar_fake)

    reports_dir = tmp_path / "reports"
    for nome_rel in ("croqui_completo", "croqui_usado", "indice_completo", "indice_usado"):
        assert (reports_dir / f"{nome_rel}.dot").is_file()
        assert (reports_dir / f"{nome_rel}.svg").is_file()

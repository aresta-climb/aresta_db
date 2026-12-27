# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para o funil centralizado `editor/views/dialogos_sistema.py`."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor

from editor.views.dialogos_sistema import (
    ProvedorDialogosSistemaQt,
    abrir_url,
    definir_provedor_dialogos_sistema,
    obter_provedor_dialogos_sistema,
    obter_provedor_dialogos_sistema_customizado,
    selecionar_arquivo_abrir,
    selecionar_arquivos_abrir,
    selecionar_cor,
    solicitar_inteiro,
    solicitar_item,
    solicitar_texto,
)
from editor.views.dialogos_sistema_fake import ProvedorDialogosSistemaFake


def test_provedor_qt_delega_todas_operacoes_aos_callables_configurados() -> None:
    chamadas: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def _registrar(nome: str, retorno: Any) -> Any:
        def _fn(*args: Any, **kwargs: Any) -> Any:
            chamadas.append((nome, args, kwargs))
            return retorno

        return _fn

    provedor = ProvedorDialogosSistemaQt(
        fn_abrir_arquivo=_registrar("arquivo", ("/tmp/a.png", "PNG")),
        fn_abrir_arquivos=_registrar("arquivos", (["/tmp/a.gpx", "/tmp/b.gpx"], "GPX")),
        fn_escolher_cor=_registrar("cor", QColor("#FF0000")),
        fn_pedir_inteiro=_registrar("inteiro", (42, True)),
        fn_pedir_texto=_registrar("texto", ("Via Nova", True)),
        fn_pedir_item=_registrar("item", ("Boulder", True)),
        fn_abrir_url=_registrar("url", True),
    )

    assert provedor.selecionar_arquivo_abrir(None, "Abrir", "/tmp", "*.png") == (
        "/tmp/a.png",
        "PNG",
    )
    assert provedor.selecionar_arquivos_abrir(None, "Abrir GPX", "", "*.gpx") == (
        ["/tmp/a.gpx", "/tmp/b.gpx"],
        "GPX",
    )
    assert provedor.selecionar_cor(QColor("#00FF00"), None, "Cor") == QColor("#FF0000")
    assert provedor.solicitar_inteiro(None, "Num", "Valor", 10, 0, 100, 2) == (42, True)
    assert provedor.solicitar_texto(None, "Txt", "Rotulo", "abc") == ("Via Nova", True)
    assert provedor.solicitar_item(None, "Item", "Escolha", ["Via", "Boulder"], 1, False) == (
        "Boulder",
        True,
    )
    assert provedor.abrir_url("https://arestaclimb.com") is True
    assert provedor.abrir_url(QUrl("https://arestaclimb.com/guia")) is True

    nomes = [c[0] for c in chamadas]
    assert nomes == ["arquivo", "arquivos", "cor", "inteiro", "texto", "item", "url", "url"]
    assert isinstance(chamadas[6][1][0], QUrl)
    assert chamadas[6][1][0].toString() == "https://arestaclimb.com"


def test_funcoes_modulo_delegam_para_provedor_customizado_e_restauram_padrao() -> None:
    assert obter_provedor_dialogos_sistema_customizado() is None
    padrao = obter_provedor_dialogos_sistema()
    assert isinstance(padrao, ProvedorDialogosSistemaQt)

    fake = ProvedorDialogosSistemaFake()
    fake.enfileirar_arquivo_abrir("/tmp/foto.webp", "WebP")
    fake.enfileirar_arquivos_abrir(["/tmp/1.gpx"], "GPX")
    fake.enfileirar_cor("#112233")
    fake.enfileirar_inteiro(18, True)
    fake.enfileirar_texto("P1", True)
    fake.enfileirar_item("Setor", True)

    anterior = definir_provedor_dialogos_sistema(fake)
    assert anterior is None
    try:
        assert obter_provedor_dialogos_sistema_customizado() is fake
        assert obter_provedor_dialogos_sistema() is fake
        assert selecionar_arquivo_abrir(None, "Foto", "", "*.webp") == ("/tmp/foto.webp", "WebP")
        assert selecionar_arquivos_abrir(None, "GPX", "", "*.gpx") == (["/tmp/1.gpx"], "GPX")
        assert selecionar_cor(QColor("#000000"), None, "Cor") == QColor("#112233")
        assert solicitar_inteiro(None, "Raio", "Px", 10, 3, 100) == (18, True)
        assert solicitar_texto(None, "Rotulo", "Id", "") == ("P1", True)
        assert solicitar_item(None, "Tipo", "Opcao", ["Setor", "Grupo"], 0, False) == (
            "Setor",
            True,
        )
        assert abrir_url("https://maps.google.com/?q=0,0") is True
    finally:
        definir_provedor_dialogos_sistema(anterior)

    assert obter_provedor_dialogos_sistema_customizado() is None
    assert obter_provedor_dialogos_sistema() is padrao
    assert fake.urls_abertas == ["https://maps.google.com/?q=0,0"]

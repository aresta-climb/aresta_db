# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para `editor/views/dialogos_sistema_fake.py`."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor

from editor.views.dialogos_mensagem import (
    BotaoPadrao,
    confirmar_acao,
    exibir_aviso,
    exibir_erro,
    exibir_informacao,
)
from editor.views.dialogos_sistema import (
    abrir_url,
    obter_provedor_dialogos_sistema_customizado,
    selecionar_arquivo_abrir,
    selecionar_arquivos_abrir,
    selecionar_cor,
    solicitar_inteiro,
    solicitar_item,
    solicitar_texto,
)
from editor.views.dialogos_sistema_fake import (
    ProvedorDialogosSistemaFake,
    usar_dialogos_sistema_fake,
)


def test_fake_respostas_padrao_quando_filas_vazias_e_context_manager() -> None:
    assert obter_provedor_dialogos_sistema_customizado() is None
    with usar_dialogos_sistema_fake() as fake:
        assert selecionar_arquivo_abrir(None, "Abrir") == ("", "")
        assert selecionar_arquivos_abrir(None, "Abrir Vários") == ([], "")
        assert not selecionar_cor(QColor("#FFFFFF"), None, "Cor").isValid()
        assert solicitar_inteiro(None, "Int", "Rotulo", valor=7) == (7, False)
        assert solicitar_texto(None, "Txt", "Rotulo", texto="orig") == ("orig", False)
        assert solicitar_item(None, "Item", "Rotulo", ["A", "B"]) == ("", False)
        assert abrir_url(QUrl("https://arestaclimb.com")) is True
        assert (
            exibir_erro(None, "Erro", "Falhou", etapa="teste", ja_reportado=True) == BotaoPadrao.Ok
        )
        assert exibir_aviso(None, "Aviso", "Cuidado") == BotaoPadrao.Ok
        assert exibir_informacao(None, "Info", "Pronto") == BotaoPadrao.Ok
        assert confirmar_acao(None, "Confirma", "Seguir?") == BotaoPadrao.No

        assert len(fake.arquivos_solicitados) == 2
        assert fake.arquivos_solicitados[0].multiplo is False
        assert fake.arquivos_solicitados[1].multiplo is True
        assert len(fake.cores_solicitadas) == 1
        assert fake.inteiros_solicitados == [("Int", "Rotulo", 7, -2147483647, 2147483647)]
        assert fake.textos_solicitados == [("Txt", "Rotulo", "orig")]
        assert fake.itens_solicitados == [("Item", "Rotulo", ["A", "B"])]
        assert fake.urls_abertas == ["https://arestaclimb.com"]
        assert fake.erros[0].titulo == "Erro"
        assert fake.avisos[0].titulo == "Aviso"
        assert fake.informacoes[0].titulo == "Info"
        assert fake.confirmacoes[0].titulo == "Confirma"

    assert obter_provedor_dialogos_sistema_customizado() is None


def test_fake_respostas_enfileiradas_fifo_e_instancia_externa() -> None:
    externo = ProvedorDialogosSistemaFake()
    externo.enfileirar_arquivo_abrir("/a.png", "PNG")
    externo.enfileirar_arquivos_abrir(["/1.gpx", "/2.gpx"], "GPX")
    externo.enfileirar_cor(QColor("#ABCDEF"))
    externo.enfileirar_cor("#123456")
    externo.enfileirar_inteiro(99, True)
    externo.enfileirar_texto("ok", True)
    externo.enfileirar_item("B", True)
    externo.enfileirar_erro(BotaoPadrao.Abort)
    externo.enfileirar_aviso(BotaoPadrao.Cancel)
    externo.enfileirar_informacao(BotaoPadrao.Close)
    externo.enfileirar_confirmacao(BotaoPadrao.Yes)
    externo.configurar_retorno_abrir_url(False)

    with usar_dialogos_sistema_fake(externo) as ativo:
        assert ativo is externo
        assert selecionar_arquivo_abrir(None, "A") == ("/a.png", "PNG")
        assert selecionar_arquivos_abrir(None, "B") == (["/1.gpx", "/2.gpx"], "GPX")
        assert selecionar_cor(QColor("#000000"), None, "C1") == QColor("#ABCDEF")
        assert selecionar_cor(QColor("#000000"), None, "C2") == QColor("#123456")
        assert solicitar_inteiro(None, "I", "R") == (99, True)
        assert solicitar_texto(None, "T", "R") == ("ok", True)
        assert solicitar_item(None, "S", "R", ["A", "B"]) == ("B", True)
        assert abrir_url("https://example.com") is False
        assert exibir_erro(None, "E", "M", etapa="teste", ja_reportado=True) == BotaoPadrao.Abort
        assert exibir_aviso(None, "W", "M") == BotaoPadrao.Cancel
        assert exibir_informacao(None, "I", "M") == BotaoPadrao.Close
        assert confirmar_acao(None, "Q", "M") == BotaoPadrao.Yes

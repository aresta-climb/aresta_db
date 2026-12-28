# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais espelhados (100% cobertura) para `servico_loja_fake.py`,
garantindo aderência fiel aos contratos PyWinRT e Qt UI.
"""

from __future__ import annotations

import pytest

from editor.plataforma.windows.servico_loja_fake import (
    AssinaturaPacoteFake,
    AtualizacaoPacoteStoreFake,
    CarregadorModulosWinrtFake,
    ContextoLojaWinrtFake,
    EstadoUpdateStoreFake,
    IdPacoteFake,
    OperacaoAssincronaWinrtFake,
    PacoteWinrtFake,
    ProvedorUiLojaFake,
    ProvedorWinrtLojaFake,
    ResultadoInstalacaoStoreFake,
    StatusAsyncWinrtFake,
    VersaoPacoteFake,
)


def test_operacao_assincrona_winrt_fake_imediata_tardia_e_erro() -> None:
    """Valida conclusão imediata, conclusão tardia manual, erro explícito e erro por status."""
    eventos: list[StatusAsyncWinrtFake] = []
    op_ok = OperacaoAssincronaWinrtFake(resultado=["u1"])
    assert op_ok.status == StatusAsyncWinrtFake.COMPLETED
    op_ok.completed = lambda _op, st: eventos.append(st)
    assert op_ok.completed is not None
    assert eventos == [StatusAsyncWinrtFake.COMPLETED]
    assert op_ok.get_results() == ["u1"]

    op_pendente = OperacaoAssincronaWinrtFake(concluir_ao_registrar=False)
    assert op_pendente.status == StatusAsyncWinrtFake.STARTED
    op_pendente.concluir(resultado="sem_callback", status=StatusAsyncWinrtFake.COMPLETED)
    assert op_pendente.get_results() == "sem_callback"

    tardios: list[StatusAsyncWinrtFake] = []
    op_tardia = OperacaoAssincronaWinrtFake(concluir_ao_registrar=False)
    op_tardia.completed = lambda _op, st: tardios.append(st)
    assert tardios == []
    op_tardia.concluir(resultado="pronto", status=StatusAsyncWinrtFake.COMPLETED)
    assert tardios == [StatusAsyncWinrtFake.COMPLETED]
    assert op_tardia.get_results() == "pronto"

    op_erro_explicito = OperacaoAssincronaWinrtFake(
        status=StatusAsyncWinrtFake.ERROR, erro=RuntimeError("Falha de rede")
    )
    with pytest.raises(RuntimeError, match="Falha de rede"):
        op_erro_explicito.get_results()

    op_erro_status = OperacaoAssincronaWinrtFake(status=StatusAsyncWinrtFake.ERROR)
    with pytest.raises(OSError, match="Erro WinRT simulado"):
        op_erro_status.get_results()


def test_contexto_e_provedores_winrt_e_ui_fake() -> None:
    """Valida estruturas de pacote, métodos *_async, erros injetados e fronteira UI."""
    pacote = PacoteWinrtFake(
        id=IdPacoteFake(name="App", version=VersaoPacoteFake(2, 3, 4, 0)),
        signature_kind=AssinaturaPacoteFake.STORE,
    )
    upd = AtualizacaoPacoteStoreFake(package=pacote, mandatory=True)
    ctx = ContextoLojaWinrtFake(
        operacao_consulta=OperacaoAssincronaWinrtFake(resultado=[upd]),
        operacao_instalacao=OperacaoAssincronaWinrtFake(
            resultado=ResultadoInstalacaoStoreFake(overall_state=EstadoUpdateStoreFake.COMPLETED)
        ),
    )

    assert ctx.get_app_and_optional_store_package_updates_async().get_results() == [upd]
    assert ctx.consultas_realizadas == 1
    res_inst = ctx.request_download_and_install_store_package_updates_async([upd]).get_results()
    assert res_inst.overall_state == EstadoUpdateStoreFake.COMPLETED
    assert ctx.pacotes_solicitados == [[upd]]

    ctx_erros = ContextoLojaWinrtFake(
        erro_consulta=OSError("consulta falhou"),
        erro_instalacao=OSError("instalacao falhou"),
    )
    with pytest.raises(OSError, match="consulta falhou"):
        ctx_erros.get_app_and_optional_store_package_updates_async()
    with pytest.raises(OSError, match="instalacao falhou"):
        ctx_erros.request_download_and_install_store_package_updates_async([upd])

    provedor = ProvedorWinrtLojaFake(pacote_atual=pacote, contexto_loja=ctx)
    assert provedor.plataforma_eh_windows() is True
    assert provedor.obter_pacote_atual() == pacote
    assert provedor.obter_contexto_loja() is ctx
    provedor.inicializar_com_janela(ctx, 1234)
    assert provedor.janelas_inicializadas == [1234]
    assert ctx.hwnd_inicializado == 1234

    provedor.inicializar_com_janela(object(), 5678)
    assert provedor.janelas_inicializadas == [1234, 5678]

    provedor_nao_win = ProvedorWinrtLojaFake(eh_windows=False)
    assert provedor_nao_win.plataforma_eh_windows() is False
    with pytest.raises(OSError):
        provedor_nao_win.obter_pacote_atual()
    with pytest.raises(OSError):
        provedor_nao_win.obter_contexto_loja()

    with pytest.raises(OSError, match="sem identidade"):
        ProvedorWinrtLojaFake(erro_pacote=OSError(15700, "sem identidade")).obter_pacote_atual()
    with pytest.raises(OSError, match="sem contexto"):
        ProvedorWinrtLojaFake(erro_contexto=OSError(15700, "sem contexto")).obter_contexto_loja()
    with pytest.raises(OSError, match="hwnd inválido"):
        ProvedorWinrtLojaFake(
            erro_inicializar_janela=OSError(0x80070578, "hwnd inválido")
        ).inicializar_com_janela(ctx, 99)

    ui = ProvedorUiLojaFake(hwnd_ativo=777, retorno_abrir_url=True)
    assert ui.obter_hwnd_janela_ativa() == 777
    chamado: list[bool] = []
    ui.despachar_na_ui(lambda: chamado.append(True))
    assert ui.despachos_ui == 1 and chamado == [True]
    assert ui.abrir_url_loja("ms-windows-store://pdp/?ProductId=9N6CQNH78WN8") is True
    assert ui.urls_abertas == ["ms-windows-store://pdp/?ProductId=9N6CQNH78WN8"]
    ui.encerrar_aplicacao()
    assert ui.encerramentos == 1


def test_carregador_modulos_winrt_fake_contrato_completo() -> None:
    """Valida o carregador de módulos WinRT em memória para testes cross-platform."""
    pacote = PacoteWinrtFake()
    ctx = ContextoLojaWinrtFake()
    carregador = CarregadorModulosWinrtFake(pacote_atual=pacote, contexto_loja=ctx)
    assert carregador("winrt.windows.applicationmodel").Package.current is pacote
    assert carregador("winrt.windows.services.store").StoreContext.get_default() is ctx
    carregador("winrt.runtime.interop").initialize_with_window(ctx, 100)
    assert carregador.inicializacoes_janela == [(ctx, 100)]

    carregador_erro = CarregadorModulosWinrtFake(erro_pacote=OSError("sem msix"))
    with pytest.raises(OSError, match="sem msix"):
        _ = carregador_erro("winrt.windows.applicationmodel").Package.current

    with pytest.raises(ModuleNotFoundError):
        carregador("winrt.desconhecido")

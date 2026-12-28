# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais e de integração para `editor.plataforma.windows.servico_loja`
(TDD com 100% de cobertura, zero `MagicMock`/`patch`, utilizando `servico_loja_fake`).
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Any

import pytest
from PySide6.QtWidgets import QWidget

from editor.plataforma.contrato import ResultadoAtualizacao, StatusAtualizacao
from editor.plataforma.windows.servico_loja import (
    ServicoLoja,
    _ProvedorUiLojaQt,
    _ProvedorWinrtLojaSistema,
)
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


def _criar_relator_memoria() -> tuple[list[dict[str, Any]], Any]:
    eventos: list[dict[str, Any]] = []

    def _relatar(erro: BaseException, *, etapa: str, mensagem: str) -> None:
        eventos.append({"erro": erro, "etapa": etapa, "mensagem": mensagem})

    return eventos, _relatar


def test_id_produto_padrao_oficial_e_customizado() -> None:
    """Deve utilizar o Store ID oficial 9N6CQNH78WN8 por padrão e aceitar ID customizado."""
    servico_padrao = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(),
        provedor_ui=ProvedorUiLojaFake(),
    )
    assert servico_padrao.id_produto == "9N6CQNH78WN8"
    assert ServicoLoja.ID_PRODUTO_PADRAO == "9N6CQNH78WN8"

    servico_custom = ServicoLoja(
        id_produto="9TESTE123456",
        provedor_winrt=ProvedorWinrtLojaFake(),
        provedor_ui=ProvedorUiLojaFake(),
    )
    assert servico_custom.id_produto == "9TESTE123456"


def test_possui_identidade_pacote_exige_msix_assinado_pela_store() -> None:
    """Aceita apenas pacote MSIX com PackageSignatureKind.STORE, rejeitando Dev e canal Beta."""
    # 1. Pacote MSIX da Microsoft Store -> True
    svc_store = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            pacote_atual=PacoteWinrtFake(signature_kind=AssinaturaPacoteFake.STORE)
        ),
        provedor_ui=ProvedorUiLojaFake(),
    )
    assert svc_store.possui_identidade_pacote() is True

    # 2. Pacote MSIX Beta sideloaded via AppInstaller (DEVELOPER) -> False sem consultar Store
    ctx_beta = ContextoLojaWinrtFake()
    erros_beta, relatar_beta = _criar_relator_memoria()
    svc_beta = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            pacote_atual=PacoteWinrtFake(
                id=IdPacoteFake(name="ArestaClimbApps.EditorArestaClimb.Beta"),
                signature_kind=AssinaturaPacoteFake.DEVELOPER,
            ),
            contexto_loja=ctx_beta,
        ),
        provedor_ui=ProvedorUiLojaFake(),
        relator_erro=relatar_beta,
    )
    assert svc_beta.possui_identidade_pacote() is False
    res_beta = svc_beta.verificar_atualizacoes_disponiveis()
    assert res_beta.status == StatusAtualizacao.NAO_APLICAVEL
    assert ctx_beta.consultas_realizadas == 0
    assert erros_beta == []

    # 3. Sem nome no pacote ou pacote None -> False
    svc_vazio = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            pacote_atual=PacoteWinrtFake(id=IdPacoteFake(name=""))
        ),
        provedor_ui=ProvedorUiLojaFake(),
    )
    assert svc_vazio.possui_identidade_pacote() is False

    svc_none = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(pacote_atual=None),
        provedor_ui=ProvedorUiLojaFake(),
    )
    assert svc_none.possui_identidade_pacote() is False

    # 4. Ambiente dev / não-Windows (OSError 15700) -> False -> NAO_APLICAVEL
    svc_dev = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(erro_pacote=OSError(15700, "Sem identidade MSIX")),
        provedor_ui=ProvedorUiLojaFake(),
    )
    assert svc_dev.possui_identidade_pacote() is False
    assert svc_dev.verificar_atualizacoes_disponiveis().status == StatusAtualizacao.NAO_APLICAVEL


def test_verificar_atualizacoes_sem_updates_opcional_obrigatoria_e_sem_versao() -> None:
    """Aguarda IAsyncOperation, lê .mandatory real e extrai versão de PackageVersion."""
    # 1. Sem atualizações
    svc_vazio = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(
                operacao_consulta=OperacaoAssincronaWinrtFake(resultado=[])
            )
        ),
        provedor_ui=ProvedorUiLojaFake(),
    )
    res_vazio = svc_vazio.verificar_atualizacoes_disponiveis()
    assert res_vazio.status == StatusAtualizacao.SEM_ATUALIZACAO
    assert not res_vazio.tem_atualizacao

    # 2. Atualização opcional (mandatory=False)
    upd_opc = AtualizacaoPacoteStoreFake(
        package=PacoteWinrtFake(id=IdPacoteFake(version=VersaoPacoteFake(1, 2, 3, 0))),
        mandatory=False,
    )
    svc_opc = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(
                operacao_consulta=OperacaoAssincronaWinrtFake(resultado=[upd_opc])
            )
        ),
        provedor_ui=ProvedorUiLojaFake(),
    )
    res_opc = svc_opc.verificar_atualizacoes_disponiveis()
    assert res_opc.status == StatusAtualizacao.ATUALIZACAO_DISPONIVEL
    assert res_opc.tem_atualizacao is True
    assert res_opc.obrigatoria is False
    assert res_opc.versao_disponivel == "1.2.3.0"
    assert res_opc.pacotes_atualizacao == [upd_opc]

    # 3. Atualização obrigatória (mandatory=True)
    upd_obrig = AtualizacaoPacoteStoreFake(
        package=PacoteWinrtFake(id=IdPacoteFake(version=VersaoPacoteFake(2, 0, 1, 4))),
        mandatory=True,
    )
    svc_obrig = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(
                operacao_consulta=OperacaoAssincronaWinrtFake(resultado=[upd_opc, upd_obrig])
            )
        ),
        provedor_ui=ProvedorUiLojaFake(),
    )
    res_obrig = svc_obrig.verificar_atualizacoes_disponiveis()
    assert res_obrig.status == StatusAtualizacao.ATUALIZACAO_OBRIGATORIA
    assert res_obrig.obrigatoria is True

    # 4. Falha ao ler versão do pacote não impede detecção de atualização
    upd_sem_versao = AtualizacaoPacoteStoreFake(
        package=PacoteWinrtFake(id=IdPacoteFake(version=None)),
        mandatory=False,
    )
    svc_sem_ver = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(
                operacao_consulta=OperacaoAssincronaWinrtFake(resultado=[upd_sem_versao])
            )
        ),
        provedor_ui=ProvedorUiLojaFake(),
    )
    res_sem_ver = svc_sem_ver.verificar_atualizacoes_disponiveis()
    assert res_sem_ver.status == StatusAtualizacao.ATUALIZACAO_DISPONIVEL
    assert res_sem_ver.versao_disponivel is None


def test_verificar_atualizacoes_aguarda_callback_em_outra_thread_e_trata_timeout_e_erros() -> None:
    """Valida espera cross-thread via .completed, timeout, cancelamento e erro WinRT com reporte ao Sentry."""
    # 1. Conclusão assíncrona disparada de outra thread (simulando threadpool MTA do WinRT)
    upd = AtualizacaoPacoteStoreFake(
        package=PacoteWinrtFake(id=IdPacoteFake(version=VersaoPacoteFake(3, 1, 0, 0))),
        mandatory=False,
    )
    op_tardia = OperacaoAssincronaWinrtFake(concluir_ao_registrar=False)

    def _concluir_depois() -> None:
        time.sleep(0.02)
        op_tardia.concluir(resultado=[upd], status=StatusAsyncWinrtFake.COMPLETED)

    t = threading.Thread(target=_concluir_depois, daemon=True)
    t.start()
    svc_async = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(operacao_consulta=op_tardia)
        ),
        provedor_ui=ProvedorUiLojaFake(),
        timeout_consulta_segundos=2.0,
    )
    res_async = svc_async.verificar_atualizacoes_disponiveis()
    t.join(timeout=2.0)
    assert res_async.status == StatusAtualizacao.ATUALIZACAO_DISPONIVEL
    assert res_async.versao_disponivel == "3.1.0.0"

    # 2. Timeout quando operação nunca conclui -> ERRO_CHECAGEM + Sentry
    erros_to, relatar_to = _criar_relator_memoria()
    svc_timeout = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(
                operacao_consulta=OperacaoAssincronaWinrtFake(concluir_ao_registrar=False)
            )
        ),
        provedor_ui=ProvedorUiLojaFake(),
        relator_erro=relatar_to,
        timeout_consulta_segundos=0.02,
    )
    res_to = svc_timeout.verificar_atualizacoes_disponiveis()
    assert res_to.status == StatusAtualizacao.ERRO_CHECAGEM
    assert len(erros_to) == 1
    assert isinstance(erros_to[0]["erro"], TimeoutError)
    assert erros_to[0]["etapa"] == "microsoft_store_verificar_atualizacao"

    # 3. Operação cancelada -> ERRO_CHECAGEM + Sentry
    erros_canc, relatar_canc = _criar_relator_memoria()
    svc_canc = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(
                operacao_consulta=OperacaoAssincronaWinrtFake(status=StatusAsyncWinrtFake.CANCELED)
            )
        ),
        provedor_ui=ProvedorUiLojaFake(),
        relator_erro=relatar_canc,
    )
    assert svc_canc.verificar_atualizacoes_disponiveis().status == StatusAtualizacao.ERRO_CHECAGEM
    assert len(erros_canc) == 1

    # 4. Erro WinRT em get_results -> ERRO_CHECAGEM + Sentry
    erros_err, relatar_err = _criar_relator_memoria()
    svc_err = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(
                operacao_consulta=OperacaoAssincronaWinrtFake(
                    status=StatusAsyncWinrtFake.ERROR,
                    erro=OSError("Store connection timeout"),
                )
            )
        ),
        provedor_ui=ProvedorUiLojaFake(),
        relator_erro=relatar_err,
    )
    res_err = svc_err.verificar_atualizacoes_disponiveis()
    assert res_err.status == StatusAtualizacao.ERRO_CHECAGEM
    assert res_err.mensagem is not None and "Store connection timeout" in res_err.mensagem
    assert len(erros_err) == 1

    # 5. Relator padrão (telemetria real do editor) também trata falhas sem crashar
    svc_relator_padrao = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(erro_contexto=OSError("Falha com relator padrão")),
        provedor_ui=ProvedorUiLojaFake(),
    )
    assert (
        svc_relator_padrao.verificar_atualizacoes_disponiveis().status
        == StatusAtualizacao.ERRO_CHECAGEM
    )


def test_solicitar_instalacao_in_app_com_hwnd_retencao_e_cancelamento_usuario() -> None:
    """Valida inicialização com HWND, retenção da operação ativa, conclusão COMPLETED e CANCELED."""
    upd = AtualizacaoPacoteStoreFake()
    op_inst = OperacaoAssincronaWinrtFake(concluir_ao_registrar=False)
    ctx = ContextoLojaWinrtFake(operacao_instalacao=op_inst)
    prov = ProvedorWinrtLojaFake(contexto_loja=ctx)
    ui = ProvedorUiLojaFake(hwnd_ativo=9876)
    erros, relatar = _criar_relator_memoria()

    svc = ServicoLoja(provedor_winrt=prov, provedor_ui=ui, relator_erro=relatar)
    resultado = ResultadoAtualizacao(
        status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL, pacotes_atualizacao=[upd]
    )

    assert svc.solicitar_instalacao_atualizacao(resultado, parent_hwnd=5555) is True
    assert prov.janelas_inicializadas == [5555]
    assert ctx.hwnd_inicializado == 5555
    assert ctx.pacotes_solicitados == [[upd]]
    assert svc._operacao_instalacao_ativa is op_inst

    # Conclusão COMPLETED libera referência sem fallback nem Sentry
    op_inst.concluir(
        resultado=ResultadoInstalacaoStoreFake(overall_state=EstadoUpdateStoreFake.COMPLETED),
        status=StatusAsyncWinrtFake.COMPLETED,
    )
    assert svc._operacao_instalacao_ativa is None
    assert ui.despachos_ui == 1
    assert ui.urls_abertas == []
    assert ui.encerramentos == 0
    assert erros == []

    # Cancelamento voluntário pelo usuário (StorePackageUpdateState.CANCELED) mantém app aberto
    op_canc_state = OperacaoAssincronaWinrtFake(
        resultado=ResultadoInstalacaoStoreFake(overall_state=EstadoUpdateStoreFake.CANCELED),
        status=StatusAsyncWinrtFake.COMPLETED,
    )
    ctx_canc = ContextoLojaWinrtFake(operacao_instalacao=op_canc_state)
    prov_canc = ProvedorWinrtLojaFake(contexto_loja=ctx_canc)
    ui_canc = ProvedorUiLojaFake(hwnd_ativo=7777)
    svc_canc = ServicoLoja(provedor_winrt=prov_canc, provedor_ui=ui_canc, relator_erro=relatar)

    assert svc_canc.solicitar_instalacao_atualizacao(resultado) is True
    assert prov_canc.janelas_inicializadas == [7777]
    assert ui_canc.urls_abertas == []
    assert ui_canc.encerramentos == 0
    assert erros == []

    # Cancelamento via AsyncStatus.CANCELED também mantém app aberto sem erro
    op_canc_async = OperacaoAssincronaWinrtFake(status=StatusAsyncWinrtFake.CANCELED)
    svc_canc_async = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(operacao_instalacao=op_canc_async)
        ),
        provedor_ui=ProvedorUiLojaFake(hwnd_ativo=8888),
        relator_erro=relatar,
    )
    assert svc_canc_async.solicitar_instalacao_atualizacao(resultado) is True
    assert erros == []


def test_solicitar_instalacao_sem_resultado_busca_pacotes_ou_abre_loja() -> None:
    """Sem resultado prévio, consulta atualizações; se houver pacotes instala in-app, senão abre loja."""
    upd = AtualizacaoPacoteStoreFake()
    ctx_com = ContextoLojaWinrtFake(
        operacao_consulta=OperacaoAssincronaWinrtFake(resultado=[upd]),
        operacao_instalacao=OperacaoAssincronaWinrtFake(
            resultado=ResultadoInstalacaoStoreFake(overall_state=EstadoUpdateStoreFake.COMPLETED)
        ),
    )
    ui_com = ProvedorUiLojaFake(hwnd_ativo=1010)
    svc_com = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(contexto_loja=ctx_com),
        provedor_ui=ui_com,
    )
    assert svc_com.solicitar_instalacao_atualizacao(None) is True
    assert ctx_com.consultas_realizadas == 1
    assert ctx_com.pacotes_solicitados == [[upd]]
    assert ui_com.urls_abertas == []

    # Sem pacotes disponíveis -> fallback direto para página da Store (sem erro no Sentry)
    erros_sem, relatar_sem = _criar_relator_memoria()
    ui_sem = ProvedorUiLojaFake(hwnd_ativo=1010)
    svc_sem = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(
                operacao_consulta=OperacaoAssincronaWinrtFake(resultado=[])
            )
        ),
        provedor_ui=ui_sem,
        relator_erro=relatar_sem,
    )
    assert svc_sem.solicitar_instalacao_atualizacao(None) is True
    assert ui_sem.urls_abertas == ["ms-windows-store://pdp/?ProductId=9N6CQNH78WN8"]
    assert ui_sem.encerramentos == 1
    assert erros_sem == []


def test_solicitar_instalacao_falhas_sincrona_assincrona_e_sem_hwnd_reportam_sentry_e_fazem_fallback() -> (
    None
):
    """Falha sem HWND, erro em initialize_with_window ou erro assíncrono reportam ao Sentry e abrem Store."""
    upd = AtualizacaoPacoteStoreFake()
    resultado = ResultadoAtualizacao(
        status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL, pacotes_atualizacao=[upd]
    )

    # 1. Sem HWND válido
    erros_hwnd, relatar_hwnd = _criar_relator_memoria()
    ui_sem_hwnd = ProvedorUiLojaFake(hwnd_ativo=None)
    svc_sem_hwnd = ServicoLoja(
        id_produto="9FALLBACK01",
        provedor_winrt=ProvedorWinrtLojaFake(),
        provedor_ui=ui_sem_hwnd,
        relator_erro=relatar_hwnd,
    )
    assert svc_sem_hwnd.solicitar_instalacao_atualizacao(resultado) is True
    assert len(erros_hwnd) == 1
    assert erros_hwnd[0]["etapa"] == "microsoft_store_solicitar_instalacao"
    assert ui_sem_hwnd.urls_abertas == ["ms-windows-store://pdp/?ProductId=9FALLBACK01"]
    assert ui_sem_hwnd.encerramentos == 1

    # 2. Falha síncrona em initialize_with_window
    erros_init, relatar_init = _criar_relator_memoria()
    ui_init = ProvedorUiLojaFake(hwnd_ativo=3333)
    svc_init = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            erro_inicializar_janela=OSError(0x80070578, "ERROR_INVALID_WINDOW_HANDLE")
        ),
        provedor_ui=ui_init,
        relator_erro=relatar_init,
    )
    assert svc_init.solicitar_instalacao_atualizacao(resultado) is True
    assert len(erros_init) == 1
    assert ui_init.urls_abertas == ["ms-windows-store://pdp/?ProductId=9N6CQNH78WN8"]
    assert ui_init.encerramentos == 1

    # 3. Falha assíncrona: overall_state == OTHER_ERROR
    erros_estado, relatar_estado = _criar_relator_memoria()
    ui_estado = ProvedorUiLojaFake(hwnd_ativo=4444)
    svc_estado = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(
                operacao_instalacao=OperacaoAssincronaWinrtFake(
                    resultado=ResultadoInstalacaoStoreFake(
                        overall_state=EstadoUpdateStoreFake.OTHER_ERROR
                    ),
                    status=StatusAsyncWinrtFake.COMPLETED,
                )
            )
        ),
        provedor_ui=ui_estado,
        relator_erro=relatar_estado,
    )
    assert svc_estado.solicitar_instalacao_atualizacao(resultado) is True
    assert len(erros_estado) == 1
    assert erros_estado[0]["etapa"] == "microsoft_store_conclusao_instalacao"
    assert ui_estado.urls_abertas == ["ms-windows-store://pdp/?ProductId=9N6CQNH78WN8"]
    assert ui_estado.encerramentos == 1

    # 4. Falha assíncrona: AsyncStatus.ERROR (exceção ao chamar get_results)
    erros_op, relatar_op = _criar_relator_memoria()
    ui_op = ProvedorUiLojaFake(hwnd_ativo=4445)
    svc_op = ServicoLoja(
        provedor_winrt=ProvedorWinrtLojaFake(
            contexto_loja=ContextoLojaWinrtFake(
                operacao_instalacao=OperacaoAssincronaWinrtFake(
                    status=StatusAsyncWinrtFake.ERROR,
                    erro=OSError("Falha no download da Store"),
                )
            )
        ),
        provedor_ui=ui_op,
        relator_erro=relatar_op,
    )
    assert svc_op.solicitar_instalacao_atualizacao(resultado) is True
    assert len(erros_op) == 1
    assert "Falha no download da Store" in str(erros_op[0]["erro"])
    assert ui_op.encerramentos == 1


def test_abrir_pagina_na_loja_usa_id_customizado_ou_padrao() -> None:
    """Abre URI ms-windows-store:// correta e solicita encerramento da aplicação."""
    ui = ProvedorUiLojaFake(retorno_abrir_url=True)
    svc = ServicoLoja(provedor_winrt=ProvedorWinrtLojaFake(), provedor_ui=ui)

    assert svc.abrir_pagina_na_loja("9CUSTOM00001") is True
    assert svc.abrir_pagina_na_loja() is True
    assert ui.urls_abertas == [
        "ms-windows-store://pdp/?ProductId=9CUSTOM00001",
        "ms-windows-store://pdp/?ProductId=9N6CQNH78WN8",
    ]
    assert ui.encerramentos == 2


def test_provedores_reais_sistema_e_qt(qtbot) -> None:
    """Exercita `_ProvedorWinrtLojaSistema` (não-Windows e Windows real) e `_ProvedorUiLojaQt`."""
    prov_linux = _ProvedorWinrtLojaSistema(plataforma="linux")
    assert prov_linux.plataforma_eh_windows() is False
    with pytest.raises(OSError):
        prov_linux.obter_pacote_atual()
    with pytest.raises(OSError):
        prov_linux.obter_contexto_loja()
    with pytest.raises(OSError):
        prov_linux.inicializar_com_janela(object(), 123)

    # Caminho Windows determinístico cross-platform (roda tanto em Windows quanto em Ubuntu CI)
    pacote_cp = PacoteWinrtFake()
    ctx_cp = ContextoLojaWinrtFake()
    carregador_ok = CarregadorModulosWinrtFake(pacote_atual=pacote_cp, contexto_loja=ctx_cp)
    prov_cp = _ProvedorWinrtLojaSistema(plataforma="win32", carregador_modulo=carregador_ok)
    assert prov_cp.plataforma_eh_windows() is True
    assert prov_cp.obter_pacote_atual() is pacote_cp
    assert prov_cp.obter_contexto_loja() is ctx_cp
    prov_cp.inicializar_com_janela(ctx_cp, 321)
    assert carregador_ok.inicializacoes_janela == [(ctx_cp, 321)]

    carregador_erro = CarregadorModulosWinrtFake(erro_pacote=RuntimeError("sem pacote"))
    prov_cp_erro = _ProvedorWinrtLojaSistema(plataforma="win32", carregador_modulo=carregador_erro)
    with pytest.raises(OSError, match="Processo sem identidade de pacote"):
        prov_cp_erro.obter_pacote_atual()

    if sys.platform == "win32":
        prov_win = _ProvedorWinrtLojaSistema()
        assert prov_win.plataforma_eh_windows() is True
        # Fora de MSIX real, Package.current levanta OSError(15700, ...)
        with pytest.raises(OSError):
            prov_win.obter_pacote_atual()
        # StoreContext.get_default() ou retorna StoreContext válido ou levanta OSError
        try:
            ctx_real = prov_win.obter_contexto_loja()
            assert hasattr(ctx_real, "get_app_and_optional_store_package_updates_async")
            prov_win.inicializar_com_janela(ctx_real, 0)
        except OSError:
            pass

    urls: list[str] = []
    encerramentos: list[bool] = []
    ui_qt = _ProvedorUiLojaQt(
        abridor_url=lambda qurl: urls.append(qurl.toString()) or True,
        encerrador_app=lambda: encerramentos.append(True),
    )

    # Sem janela visível pode retornar None ou inteiro válido dependendo do estado do Qt
    hwnd_inicial = ui_qt.obter_hwnd_janela_ativa()
    assert hwnd_inicial is None or isinstance(hwnd_inicial, int)

    janela = QWidget()
    qtbot.addWidget(janela)
    janela.show()
    qtbot.waitExposed(janela)
    hwnd_visivel = ui_qt.obter_hwnd_janela_ativa()
    assert isinstance(hwnd_visivel, int) and hwnd_visivel > 0

    # Despacho cross-thread para a main thread do Qt
    na_main_thread: list[bool] = []
    concluido = threading.Event()

    def _disparar_de_worker() -> None:
        ui_qt.despachar_na_ui(
            lambda: (
                na_main_thread.append(threading.current_thread() is threading.main_thread()),
                concluido.set(),
            )
        )

    th = threading.Thread(target=_disparar_de_worker, daemon=True)
    th.start()
    qtbot.waitUntil(concluido.is_set, timeout=2000)
    th.join(timeout=2.0)
    assert na_main_thread == [True]

    assert ui_qt.abrir_url_loja("ms-windows-store://pdp/?ProductId=9N6CQNH78WN8") is True
    assert urls == ["ms-windows-store://pdp/?ProductId=9N6CQNH78WN8"]
    ui_qt.encerrar_aplicacao()
    assert encerramentos == [True]

    # Despacho direto quando não há instância QApplication ativa e busca de janela fallback
    ui_sem_app = _ProvedorUiLojaQt(
        obter_app=lambda: None,
        obter_janela_ativa=lambda: None,
        listar_janelas_topo=lambda: [QWidget()],
    )
    assert ui_sem_app.obter_hwnd_janela_ativa() is None
    ui_com_ativa = _ProvedorUiLojaQt(obter_janela_ativa=lambda: janela)
    assert ui_com_ativa.obter_hwnd_janela_ativa() == int(janela.winId())
    executado_direto: list[bool] = []
    ui_sem_app.despachar_na_ui(lambda: executado_direto.append(True))
    assert executado_direto == [True]

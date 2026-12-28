# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from PySide6.QtWidgets import QDialog, QLineEdit, QMessageBox, QPushButton, QTextEdit, QVBoxLayout

from editor.caos.motor_robo_caotico import (
    ConfiguracaoSessaoCaos,
    MotorRoboCaoticoQt,
)
from editor.caos.receita_crash_robo import PassoRobo, SeletorAlvoQt


def test_motor_robo_caotico_executa_fluxo_completo_ponderado_deterministico(
    tmp_path: Path,
) -> None:
    cfg_1 = ConfiguracaoSessaoCaos(
        seed=101,
        max_passos=25,
        dataset="toxico",
        escopo="aplicativo_completo",
        exigir_login_otp=True,
        atualizacao_disponivel=True,
    )
    motor_1 = MotorRoboCaoticoQt(tmp_path / "exec_1", cfg_1)
    resultado_1 = motor_1.executar_sessao()

    assert resultado_1.falha is None
    assert len(resultado_1.passos_executados) == 25

    tipos_1 = [p.tipo_acao for p in resultado_1.passos_executados]
    assert any(t.startswith("fase_a_") for t in tipos_1[:5])
    assert any(not t.startswith("fase_a_") for t in tipos_1[5:])

    # Segunda execução com a mesma seed deve gerar a mesma sequência de tipos e seletores
    motor_2 = MotorRoboCaoticoQt(tmp_path / "exec_2", cfg_1)
    resultado_2 = motor_2.executar_sessao()
    assert [p.para_dicionario() for p in resultado_2.passos_executados] == [
        p.para_dicionario() for p in resultado_1.passos_executados
    ]


def test_motor_robo_caotico_exercita_todas_as_abas_e_acoes_janela_principal(
    tmp_path: Path,
) -> None:
    cfg = ConfiguracaoSessaoCaos(
        seed=202,
        max_passos=45,
        dataset="normal",
        escopo="janela_principal",
    )
    motor = MotorRoboCaoticoQt(tmp_path / "exec_janela", cfg)
    resultado = motor.executar_sessao()
    assert resultado.falha is None
    assert len(resultado.passos_executados) == 45

    # Reproduzir a receita gerada deve funcionar deterministicamente (incluindo passo órfão no-op)
    passo_fase_a = PassoRobo(
        indice=1,
        tipo_acao="fase_a_solicitar_otp",
        seletor=SeletorAlvoQt(estrategia="campo_formulario", valor="edit_email"),
        mutou_estado=True,
    )
    passo_edicao = PassoRobo(
        indice=95,
        tipo_acao="editar_campo_linha",
        seletor=SeletorAlvoQt(estrategia="campo_formulario", valor="QLineEdit:0"),
        parametros={"pos": 0, "texto": "Novo Nome Replay"},
        mutou_estado=True,
    )
    passo_undo = PassoRobo(
        indice=96,
        tipo_acao="desfazer_ou_refazer",
        seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="undo"),
        parametros={"op": "undo"},
        mutou_estado=True,
    )
    passo_redo = PassoRobo(
        indice=97,
        tipo_acao="desfazer_ou_refazer",
        seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="redo"),
        parametros={"op": "redo"},
        mutou_estado=True,
    )
    passo_slider = PassoRobo(
        indice=98,
        tipo_acao="interagir_editor_mapas",
        seletor=SeletorAlvoQt(estrategia="cena_grafica", valor="mapa:slider_circ"),
        parametros={"sub_op": "slider_circ"},
        mutou_estado=True,
    )
    passo_betas = PassoRobo(
        indice=99,
        tipo_acao="interagir_painel_betas",
        seletor=SeletorAlvoQt(
            estrategia="objeto_ou_texto", valor="painel_betas", classe_widget="PainelCuradoria"
        ),
        mutou_estado=False,
    )
    passo_orfao = PassoRobo(
        indice=100,
        tipo_acao="clicar_botao_formulario",
        seletor=SeletorAlvoQt(estrategia="objeto_ou_texto", valor="botao_inexistente_xyz"),
        mutou_estado=False,
    )
    import os

    os.environ["ARESTA_DIRETORIO_DADOS"] = str(tmp_path / "anterior")
    try:
        falha_replay = motor.reproduzir_passos(
            [
                passo_fase_a,
                passo_edicao,
                passo_undo,
                passo_redo,
                passo_slider,
                passo_betas,
                passo_orfao,
            ]
        )
        assert os.environ.get("ARESTA_DIRETORIO_DADOS") == str(tmp_path / "anterior")
    finally:
        os.environ.pop("ARESTA_DIRETORIO_DADOS", None)
    assert falha_replay is None


def test_interceptador_modal_desbloqueia_qdialog_exec_automaticamente(
    tmp_path: Path,
) -> None:
    cfg = ConfiguracaoSessaoCaos(
        seed=303, max_passos=5, dataset="normal", escopo="janela_principal"
    )
    motor = MotorRoboCaoticoQt(tmp_path / "modal_test", cfg)

    dlg = QDialog()
    dlg.setWindowTitle("Diálogo Modal Bloqueante")
    layout = QVBoxLayout(dlg)
    edit = QLineEdit(dlg)
    txt = QTextEdit(dlg)
    btn_ok = QPushButton("Confirmar", dlg)
    btn_ok.clicked.connect(dlg.accept)
    layout.addWidget(edit)
    layout.addWidget(txt)
    layout.addWidget(btn_ok)

    msg = QMessageBox()
    msg.setWindowTitle("Aviso")
    msg.setText("Mensagem Modal")

    with motor.vigiar_dialogos_modais():
        codigo = dlg.exec()
        msg.exec()

    assert codigo in (QDialog.DialogCode.Accepted, QDialog.DialogCode.Rejected)


def test_campanha_por_tempo_captura_encolhe_deduplica_e_salva_receita(
    tmp_path: Path,
) -> None:
    import sentry_sdk as sdk_real

    from editor.core.telemetria import sanitizar_evento_sentry

    pasta_saida = tmp_path / "caminhos_regressao"
    eventos_callback: list[object] = []
    envelopes_sentry: list[tuple[dict, dict]] = []

    init_original = sdk_real.init

    def _init_interceptado(*args: object, **kwargs: object) -> None:
        kwargs_mod = dict(kwargs)
        kwargs_mod["dsn"] = "https://public@example.com/1"

        def _before_send_espiao(event: dict, hint: dict) -> None:
            limpo = sanitizar_evento_sentry(event, hint)
            if limpo is not None:
                envelopes_sentry.append((limpo, hint))
            return None

        kwargs_mod["before_send"] = _before_send_espiao
        init_original(*args, **kwargs_mod)

    sdk_real.init = _init_interceptado  # type: ignore[assignment]
    try:
        resumo = MotorRoboCaoticoQt.executar_campanha(
            raiz_tmp=tmp_path / "campanha",
            duracao_segundos=15.0,
            seed_inicial=1001,
            max_sementes=2,
            passos_por_semente=12,
            diretorio_receitas=pasta_saida,
            reportar_sentry=True,
            injetar_falha_no_passo=10,
            callback_reportar_sentry=eventos_callback.append,
        )
    finally:
        sdk_real.init = init_original  # type: ignore[assignment]

    assert resumo.sementes_executadas == 2
    assert resumo.falhas_totais == 2
    assert resumo.falhas_unicas == 1
    assert len(resumo.receitas_salvas) == 1
    assert resumo.receitas_salvas[0].is_file()
    assert len(eventos_callback) == 1

    assert len(envelopes_sentry) == 1
    evento_sentry, hint_sentry = envelopes_sentry[0]
    breadcrumbs = evento_sentry.get("breadcrumbs", {}).get("values", [])
    assert any(b.get("category") == "historico" for b in breadcrumbs)
    frames = evento_sentry["exception"]["values"][0]["stacktrace"]["frames"]
    assert len(frames) >= 1
    nomes_anexos = [a.filename for a in hint_sentry.get("attachments", [])]
    assert resumo.receitas_salvas[0].name in nomes_anexos

    # Segunda execução sobre o mesmo diretório de receitas deve deduplicar pelo hash existente no disco
    resumo_2 = MotorRoboCaoticoQt.executar_campanha(
        raiz_tmp=tmp_path / "campanha_2",
        duracao_segundos=15.0,
        seed_inicial=1001,
        max_sementes=1,
        passos_por_semente=12,
        diretorio_receitas=pasta_saida,
        reportar_sentry=False,
        injetar_falha_no_passo=10,
    )
    assert resumo_2.falhas_totais == 1
    assert resumo_2.falhas_unicas == 0
    assert len(resumo_2.receitas_salvas) == 0
    assert len(list(pasta_saida.glob("*.json"))) == 1


def test_motor_robo_caotico_ciclo_completo_mutacao_estrutural_salvar_recarregar_e_desfazer(
    tmp_path: Path,
) -> None:
    """
    Valida o ciclo completo no MotorRoboCaoticoQt:
    mutações estruturais (adicionar repeated, alternar oneof, remover repeated) ->
    salvar_croqui (consolida diario_salvo.bin) -> recarregar_sessao_croqui (reabre do disco) ->
    sequência de Undo e Redo auditada pelos 3 oráculos sem falhas nem logs ERROR.
    """
    cfg = ConfiguracaoSessaoCaos(
        seed=404,
        max_passos=12,
        dataset="normal",
        escopo="janela_principal",
    )
    motor = MotorRoboCaoticoQt(tmp_path / "ciclo_completo", cfg)

    passos = [
        PassoRobo(
            indice=1,
            tipo_acao="alterar_estrutura_arvore",
            seletor=SeletorAlvoQt(estrategia="caminho_no_arvore", valor="adicionar_escalada"),
            parametros={"op_estrutural": "adicionar_escalada"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=2,
            tipo_acao="alterar_estrutura_arvore",
            seletor=SeletorAlvoQt(estrategia="caminho_no_arvore", valor="alternar_oneof_escalada"),
            parametros={"op_estrutural": "alternar_oneof_escalada"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=3,
            tipo_acao="alterar_estrutura_arvore",
            seletor=SeletorAlvoQt(estrategia="caminho_no_arvore", valor="remover_escalada"),
            parametros={"op_estrutural": "remover_escalada"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=4,
            tipo_acao="salvar_croqui",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="Salvar"),
            mutou_estado=True,
        ),
        PassoRobo(
            indice=5,
            tipo_acao="recarregar_sessao_croqui",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="RecarregarSessao"),
            mutou_estado=True,
        ),
        PassoRobo(
            indice=6,
            tipo_acao="desfazer_ou_refazer",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="undo"),
            parametros={"op": "undo"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=7,
            tipo_acao="desfazer_ou_refazer",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="undo"),
            parametros={"op": "undo"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=8,
            tipo_acao="desfazer_ou_refazer",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="undo"),
            parametros={"op": "undo"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=9,
            tipo_acao="desfazer_ou_refazer",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="redo"),
            parametros={"op": "redo"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=10,
            tipo_acao="desfazer_ou_refazer",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="redo"),
            parametros={"op": "redo"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=11,
            tipo_acao="desfazer_ou_refazer",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="redo"),
            parametros={"op": "redo"},
            mutou_estado=True,
        ),
    ]

    # Garante que os passos novos existem e são realmente executados (não caem em noop_fallback)
    passos_executados, falha = motor.executar_sequencia_fase_b(passos)
    assert falha is None
    tipos_reais = [p.tipo_acao for p in passos_executados]
    assert "alterar_estrutura_arvore" in tipos_reais
    assert "recarregar_sessao_croqui" in tipos_reais
    assert "noop_fallback" not in tipos_reais


def test_motor_robo_caotico_exercita_aba_traducoes_rtl_undo_redo_e_diario(
    tmp_path: Path,
) -> None:
    """
    Valida a integração completa da aba Traduções no MotorRoboCaoticoQt:
    trocar_aba(7) -> interagir_editor_traducoes (trocar_idioma RTL 'ar', aprovar_revisao,
    editar com consolidação imediata, filtrar_buscar, proximo_pendente, limpar) ->
    salvar_croqui -> recarregar_sessao_croqui -> Undo/Redo auditados pelos 3 oráculos.
    """
    cfg = ConfiguracaoSessaoCaos(
        seed=505,
        max_passos=14,
        dataset="normal",
        escopo="janela_principal",
    )
    motor = MotorRoboCaoticoQt(tmp_path / "ciclo_traducoes", cfg)

    passos = [
        PassoRobo(
            indice=1,
            tipo_acao="trocar_aba",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="aba:7"),
            parametros={"aba": 7},
            mutou_estado=False,
        ),
        PassoRobo(
            indice=2,
            tipo_acao="interagir_editor_traducoes",
            seletor=SeletorAlvoQt(estrategia="objeto_ou_texto", valor="traducoes:trocar_idioma"),
            parametros={"sub_op": "trocar_idioma", "idioma": "ar"},
            mutou_estado=False,
        ),
        PassoRobo(
            indice=3,
            tipo_acao="interagir_editor_traducoes",
            seletor=SeletorAlvoQt(estrategia="objeto_ou_texto", valor="traducoes:aprovar_revisao"),
            parametros={"sub_op": "aprovar_revisao"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=4,
            tipo_acao="interagir_editor_traducoes",
            seletor=SeletorAlvoQt(estrategia="objeto_ou_texto", valor="traducoes:editar"),
            parametros={"sub_op": "editar", "texto": "وصف محدث باللغة العربية للاختبار."},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=5,
            tipo_acao="interagir_editor_traducoes",
            seletor=SeletorAlvoQt(estrategia="objeto_ou_texto", valor="traducoes:limpar"),
            parametros={"sub_op": "limpar"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=6,
            tipo_acao="desfazer_ou_refazer",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="undo"),
            parametros={"op": "undo"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=7,
            tipo_acao="desfazer_ou_refazer",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="redo"),
            parametros={"op": "redo"},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=8,
            tipo_acao="interagir_editor_traducoes",
            seletor=SeletorAlvoQt(estrategia="objeto_ou_texto", valor="traducoes:filtrar_buscar"),
            parametros={
                "sub_op": "filtrar_buscar",
                "busca": "termo_sem_match_xyz",
                "filtro_idx": 0,
            },
            mutou_estado=False,
        ),
        PassoRobo(
            indice=9,
            tipo_acao="interagir_editor_traducoes",
            seletor=SeletorAlvoQt(estrategia="objeto_ou_texto", valor="traducoes:editar"),
            parametros={"sub_op": "editar", "texto": "ترجمة بعد إعادة تعيين البحث."},
            mutou_estado=True,
        ),
        PassoRobo(
            indice=10,
            tipo_acao="interagir_editor_traducoes",
            seletor=SeletorAlvoQt(estrategia="objeto_ou_texto", valor="traducoes:proximo_pendente"),
            parametros={"sub_op": "proximo_pendente"},
            mutou_estado=False,
        ),
        PassoRobo(
            indice=11,
            tipo_acao="interagir_editor_traducoes",
            seletor=SeletorAlvoQt(
                estrategia="objeto_ou_texto", valor="traducoes:copiar_prompt_mcp"
            ),
            parametros={"sub_op": "copiar_prompt_mcp"},
            mutou_estado=False,
        ),
        PassoRobo(
            indice=12,
            tipo_acao="salvar_croqui",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="Salvar"),
            mutou_estado=True,
        ),
        PassoRobo(
            indice=13,
            tipo_acao="recarregar_sessao_croqui",
            seletor=SeletorAlvoQt(estrategia="acao_toolbar", valor="RecarregarSessao"),
            mutou_estado=True,
        ),
    ]

    estado_inspecionado: list[bool] = []

    def _inspecionar_traducoes(m: MotorRoboCaoticoQt) -> None:
        assert m.janela is not None
        estado_inspecionado.append(m.janela.pagina_traducoes.tem_editor_instanciado())

    passos_executados, falha = motor.executar_sequencia_fase_b(
        passos, inspecionar_antes_encerrar=_inspecionar_traducoes
    )
    assert falha is None
    tipos_reais = [p.tipo_acao for p in passos_executados]
    assert "interagir_editor_traducoes" in tipos_reais
    assert "noop_fallback" not in tipos_reais
    assert estado_inspecionado == [True]


def test_motor_robo_caotico_inicializa_qapplication_quando_ausente(tmp_path: Path) -> None:
    """Garante que o construtor do motor cria QApplication se nenhuma instância estiver ativa."""
    criacoes: list[list[str]] = []
    cfg = ConfiguracaoSessaoCaos(seed=7, max_passos=1, dataset="normal", escopo="janela_principal")
    motor = MotorRoboCaoticoQt(
        tmp_path / "sem_app",
        cfg,
        obter_instancia_app=lambda: None,
        fabrica_app=lambda argv: criacoes.append(list(argv)),
    )
    assert motor.config.seed == 7
    assert len(criacoes) == 1

    # Cobre interrupção precoce de executar_sequencia_fase_b quando uma falha é injetada no passo 1
    cfg_falha = ConfiguracaoSessaoCaos(
        seed=8,
        max_passos=2,
        dataset="normal",
        escopo="janela_principal",
        injetar_falha_no_passo=1,
    )
    motor_falha = MotorRoboCaoticoQt(tmp_path / "falha_seq", cfg_falha)
    passos_falha = [
        PassoRobo(
            indice=1,
            tipo_acao="injecao_falha_teste",
            seletor=SeletorAlvoQt(estrategia="teste", valor="falha"),
            parametros={},
            mutou_estado=False,
        ),
        PassoRobo(
            indice=2,
            tipo_acao="trocar_aba",
            seletor=SeletorAlvoQt(estrategia="barra_lateral", valor="pagina:0"),
            parametros={"indice": 0},
            mutou_estado=False,
        ),
    ]
    executados_falha, falha_capturada = motor_falha.executar_sequencia_fase_b(passos_falha)
    assert falha_capturada is not None
    assert len(executados_falha) == 1

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path
from typing import Any

from editor.ia.catalogo_acp import ComandoAgenteResolvido, GestorCatalogoAcp
from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
from editor.ia.preferencias_ia import RepositorioPreferenciasIa
from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake, RegistroAcpFake
from editor.ia.servidor_acp_fake import AcaoPromptFake, ServidorAcpFake
from editor.views.publish_dialog import PublishDialog


def _criar_gerenciador_fake(
    qtbot: Any, tmp_path: Path, acoes: list[AcaoPromptFake]
) -> tuple[GerenciadorAgenteIa, ServidorAcpFake]:
    fake = ServidorAcpFake(acoes_prompt=acoes)
    ger = GerenciadorAgenteIa(
        catalogo=GestorCatalogoAcp(
            diretorio_base=tmp_path / "ia",
            cliente_http=RegistroAcpFake(),
            ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
        ),
        repositorio_preferencias=RepositorioPreferenciasIa(diretorio_base=tmp_path / "ia"),
        fabrica_conexao=fake.fabrica_conexao,
    )
    ger.conectar_agente(
        ComandoAgenteResolvido(
            agente_id="antigravity-acp",
            nome_exibicao="Google Antigravity",
            comando="agy",
            args=["acp"],
        )
    )
    qtbot.waitUntil(lambda: ger.esta_conectado, timeout=3000)
    return ger, fake


def test_publish_dialog_nao_dispara_ia_ao_abrir_e_gera_sob_demanda_em_background(
    qtbot: Any, tmp_path: Path
) -> None:
    """
    Garante comportamento sob demanda (zero cota na abertura), preenchimento em background
    por sessão ACP descartável e funcionamento manual sem IA.
    """
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    (db_dir / "croqui.yaml").write_text("id: br_mg_cipo\nnome: Serra do Cipó\n", encoding="utf-8")

    # 0. Padrão (habilitar_ia=False): oculta botão de IA e status, preservando preenchimento manual
    dlg_padrao = PublishDialog(titulo_padrao="Serra do Cipó", resumo_arquivos=["croqui.yaml"])
    qtbot.addWidget(dlg_padrao)
    assert dlg_padrao.btn_gerar_ia.isHidden() is True
    assert dlg_padrao.label_status_ia.isHidden() is True
    dlg_padrao.close()

    # 1. Com habilitar_ia=True sem fábrica de IA: clique exibe orientação explícita e mantém envio manual
    dlg_sem_ia = PublishDialog(
        titulo_padrao="Serra do Cipó",
        resumo_arquivos=["croqui.yaml"],
        habilitar_ia=True,
    )
    qtbot.addWidget(dlg_sem_ia)
    assert dlg_sem_ia.btn_gerar_ia.isHidden() is False
    assert dlg_sem_ia.btn_gerar_ia.text() == "✨ Gerar com IA"
    dlg_sem_ia.btn_gerar_ia.click()
    assert not dlg_sem_ia.label_status_ia.isHidden()
    assert "Nenhum agente" in dlg_sem_ia.label_status_ia.text()
    dlg_sem_ia.edit_descricao.setPlainText("Descrição manual")
    assert dlg_sem_ia.obter_dados() == {
        "titulo": "Croqui: Serra do Cipó",
        "descricao": "Descrição manual",
    }
    dlg_sem_ia.close()

    # 2. Com agente ACP conectado: abertura NÃO gasta cota; clique preenche título e descrição
    ger, fake = _criar_gerenciador_fake(
        qtbot,
        tmp_path,
        [
            AcaoPromptFake(
                chunks_texto=[
                    '{"titulo": "Croqui: Serra do Cipó — novas vias", '
                    '"descricao": "Adiciona setor principal e atualiza metadados."}'
                ]
            ),
            AcaoPromptFake(erro_prompt=RuntimeError("falha temporária")),
        ],
    )
    chamadas_fabrica = 0

    def _fabrica() -> Any:
        nonlocal chamadas_fabrica
        chamadas_fabrica += 1
        return ger.criar_gerador_resumo_pr(
            caminho_db_atual=db_dir,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml"],
            titulo_padrao="Serra do Cipó",
        )

    try:
        dlg = PublishDialog(
            titulo_padrao="Serra do Cipó",
            resumo_arquivos=["croqui.yaml", "imagens/capa.webp"],
            fabrica_gerador_ia=_fabrica,
            habilitar_ia=True,
        )
        qtbot.addWidget(dlg)
        assert chamadas_fabrica == 0
        assert fake.prompts_recebidos == []

        dlg.btn_gerar_ia.click()
        qtbot.waitUntil(lambda: dlg.btn_gerar_ia.isEnabled(), timeout=3000)
        assert chamadas_fabrica == 1
        assert dlg.edit_titulo.text() == "Croqui: Serra do Cipó — novas vias"
        assert "setor principal" in dlg.edit_descricao.toPlainText()

        # Erro na segunda tentativa exibe feedback explícito e preserva edição manual
        dlg.btn_gerar_ia.click()
        qtbot.waitUntil(lambda: dlg.btn_gerar_ia.isEnabled(), timeout=3000)
        assert not dlg.label_status_ia.isHidden()
        assert dlg.btn_publicar.isEnabled()
        dlg.accept()
    finally:
        ger.encerrar()


def test_publish_dialog_cancela_geracao_em_andamento_ao_rejeitar_aceitar_ou_fechar(
    qtbot: Any, tmp_path: Path
) -> None:
    """Garante cancelamento cooperativo e desconexão de sinais em reject(), accept() e closeEvent()."""
    db_dir = tmp_path / "db_canc"
    db_dir.mkdir()
    (db_dir / "croqui.yaml").write_text("id: c1\nnome: C1\n", encoding="utf-8")

    ger, fake = _criar_gerenciador_fake(
        qtbot,
        tmp_path,
        [
            AcaoPromptFake(aguardar_cancelamento=True, chunks_texto=["tardio 1"]),
            AcaoPromptFake(aguardar_cancelamento=True, chunks_texto=["tardio 2"]),
            AcaoPromptFake(aguardar_cancelamento=True, chunks_texto=["tardio 3"]),
        ],
    )

    def _fabrica() -> Any:
        return ger.criar_gerador_resumo_pr(
            caminho_db_atual=db_dir,
            caminho_db_base=None,
            arquivos_modificados=["croqui.yaml"],
            titulo_padrao="C1",
        )

    try:
        for acao in ("reject", "accept", "close"):
            fake.aguardando_cancelamento_evento.clear()
            dlg = PublishDialog(titulo_padrao="C1", fabrica_gerador_ia=_fabrica, habilitar_ia=True)
            qtbot.addWidget(dlg)
            dlg.btn_gerar_ia.click()
            qtbot.waitUntil(lambda: fake.aguardando_cancelamento_evento.is_set(), timeout=3000)
            if acao == "reject":
                dlg.reject()
            elif acao == "accept":
                dlg.accept()
            else:
                dlg.close()
            qtbot.wait(40)
            assert dlg.edit_titulo.text() == "Croqui: C1"
    finally:
        ger.encerrar()


def test_publish_dialog_registra_slots_nativos_para_sinais_do_worker_ia() -> None:
    """Garante que os receptores do worker assíncrono em PublishDialog são @Slot nativos Qt."""
    dlg = PublishDialog(titulo_padrao="C1")
    meta = dlg.metaObject()
    assert meta.indexOfSlot("_ao_sugestao_ia_concluida(QString,QString)") >= 0
    assert meta.indexOfSlot("_ao_sugestao_ia_erro(QString)") >= 0
    dlg.close()

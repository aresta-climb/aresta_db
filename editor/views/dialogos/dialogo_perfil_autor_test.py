# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from PIL import Image
from PySide6.QtWidgets import QDialog

from aresta_api.openapi.generated.python.identidade_perfil import (
    CATALOGO_CLUBES_ASSOCIACOES_BRASIL,
    OPCAO_NAO_ASSOCIADO,
    OPCAO_OUTRO_CLUBE,
    validar_assinatura_webp,
)
from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor
from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake


class TesteDialogoPerfilAutor:
    """Testes comportamentais para o diálogo unificado de Completar / Editar Perfil do autor."""

    def teste_inicializacao_padrao_aviso_publico_e_link_privacidade(self, qtbot) -> None:
        dialogo = DialogoPerfilAutor()
        qtbot.addWidget(dialogo)

        assert dialogo.edit_nome.text() == ""
        assert dialogo.combo_clube.currentText() == OPCAO_NAO_ASSOCIADO
        assert dialogo.edit_clube_outro.isHidden()
        assert dialogo.obter_clube_associacao() is None
        assert "outros usuários" in dialogo.label_aviso_publico.text().lower()
        assert dialogo.label_privacidade.openExternalLinks() is True
        assert (
            "https://arestaclimb.com/politica-de-privacidade-editor"
            in dialogo.label_privacidade.text()
        )

    def teste_aceita_nome_publico_livre_uma_palavra_e_rejeita_vazio(self, qtbot) -> None:
        dialogo = DialogoPerfilAutor()
        qtbot.addWidget(dialogo)

        dialogo.edit_nome.setText("   ")
        with usar_dialogos_sistema_fake() as dialogos:
            dialogo.confirmar_e_fechar()
            assert len(dialogos.avisos) == 1
            assert dialogo.result() != QDialog.DialogCode.Accepted

        # Apelido de uma única palavra ("Tonico") é aceito sem restrição de 2 palavras
        dialogo.edit_nome.setText("Tonico")
        dialogo.confirmar_e_fechar()
        assert dialogo.result() == QDialog.DialogCode.Accepted
        assert dialogo.obter_nome_publico() == "Tonico"

    def teste_dropdown_clubes_catalogo_filtro_e_opcao_outro(self, qtbot) -> None:
        femerj = "FEMERJ — Federação de Esportes de Montanha do Estado do Rio de Janeiro"
        assert femerj in CATALOGO_CLUBES_ASSOCIACOES_BRASIL

        dialogo = DialogoPerfilAutor(
            nome_sugerido="Renato Utsch",
            clube_atual="Clube Local Independente",
        )
        qtbot.addWidget(dialogo)

        assert dialogo.edit_nome.text() == "Renato Utsch"
        assert dialogo.combo_clube.currentText() == OPCAO_OUTRO_CLUBE
        assert not dialogo.edit_clube_outro.isHidden()
        assert dialogo.obter_clube_associacao() == "Clube Local Independente"

        # Quando um clube estava selecionado e o filtro muda para outro clube, seleciona o primeiro filtrado
        ceb = "CEB — Centro Excursionista Brasileiro"
        dialogo.combo_clube.setCurrentText(ceb)
        dialogo.edit_busca_clube.setText("FEMERJ")
        assert dialogo.combo_clube.currentText() == femerj
        assert dialogo.edit_clube_outro.isHidden()
        assert dialogo.obter_clube_associacao() == femerj

        # Limpa busca e escolhe "Não sou associado"
        dialogo.edit_busca_clube.setText("")
        dialogo.combo_clube.setCurrentText(OPCAO_NAO_ASSOCIADO)
        assert dialogo.obter_clube_associacao() is None

    def teste_conversao_foto_avatar_webp_em_qthread_e_reversao_para_avatar_padrao(
        self, qtbot, tmp_path: Path
    ) -> None:
        caminho_img = tmp_path / "foto_autor.png"
        Image.new("RGB", (640, 480), (40, 180, 90)).save(caminho_img, format="PNG")

        dialogo = DialogoPerfilAutor(
            nome_sugerido="Tonico",
            avatar_url_atual="https://serving.arestaclimb.com/perfil/x8siJek3FiG3aB/avatar.webp",
        )
        qtbot.addWidget(dialogo)

        with usar_dialogos_sistema_fake() as dialogos:
            dialogos.enfileirar_arquivo_abrir(
                str(caminho_img), "Imagens (*.png *.jpg *.jpeg *.webp)"
            )
            dialogo.selecionar_foto_avatar()

        qtbot.waitUntil(lambda: dialogo.obter_bytes_avatar_webp() is not None, timeout=3000)
        bytes_webp = dialogo.obter_bytes_avatar_webp()
        assert bytes_webp is not None
        assert validar_assinatura_webp(bytes_webp)
        assert dialogo.deseja_remover_avatar() is False

        # Reverte para o avatar padrão do Aresta
        dialogo.usar_avatar_padrao()
        assert dialogo.obter_bytes_avatar_webp() is None
        assert dialogo.deseja_remover_avatar() is True

    def teste_dialogo_perfil_autor_canal_beta_e_estilo_campo_claro(
        self, qtbot, monkeypatch, tmp_path: Path
    ) -> None:
        from editor.views.dialogos.dialogo_perfil_autor import TarefaConversaoAvatarWebp

        monkeypatch.setenv("ARESTA_CANAL", "beta")
        dialogo = DialogoPerfilAutor(
            nome_sugerido="Tonico",
            clube_atual="FEMERJ — Federação de Esportes de Montanha do Estado do Rio de Janeiro",
            modo_edicao=True,
        )
        qtbot.addWidget(dialogo)

        assert dialogo.windowTitle() == "Editar Perfil Público"
        assert dialogo.obter_nome_completo() == "Tonico"
        assert not dialogo.windowIcon().isNull()
        folha = dialogo.edit_nome.styleSheet().lower()
        assert "background-color" in folha
        assert "#ffffff" in folha
        assert "color:" in folha

        # Cancelamento do seletor de arquivos mantém estado
        with usar_dialogos_sistema_fake() as dialogos:
            dialogo.selecionar_foto_avatar()
            assert len(dialogos.arquivos_solicitados) == 1

        # Filtro sem correspondência cai em Não sou associado; Outro vazio exibe aviso
        dialogo.edit_busca_clube.setText("zzzzzz_inexistente")
        assert dialogo.combo_clube.currentText() == OPCAO_NAO_ASSOCIADO
        dialogo.combo_clube.setCurrentText(OPCAO_OUTRO_CLUBE)
        dialogo.edit_clube_outro.setText("   ")
        with usar_dialogos_sistema_fake() as dialogos_clube:
            dialogo.confirmar_e_fechar()
            assert len(dialogos_clube.avisos) == 1

        # TarefaConversaoAvatarWebp exercitada sincronamente (sucesso) e via fluxo real de erro
        arq_ok = tmp_path / "ok.png"
        Image.new("RGB", (32, 32), (10, 20, 30)).save(arq_ok, format="PNG")
        tarefa_ok = TarefaConversaoAvatarWebp(arq_ok)
        recebidos: list[bytes] = []
        tarefa_ok.concluida.connect(recebidos.append)
        tarefa_ok.run()
        assert len(recebidos) == 1

        arq_ruim = tmp_path / "ruim.png"
        arq_ruim.write_bytes(b"corrompido")
        with usar_dialogos_sistema_fake() as dialogos_img:
            dialogos_img.enfileirar_arquivo_abrir(str(arq_ruim), "Imagens")
            dialogo.selecionar_foto_avatar()
            qtbot.waitUntil(lambda: len(dialogos_img.avisos) == 1, timeout=3000)

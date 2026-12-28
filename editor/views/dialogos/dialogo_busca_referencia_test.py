# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import sys
import unittest

from PySide6.QtWidgets import QApplication, QDialog

from aresta_api.proto.generated import croqui_pb2
from editor.models.croqui_model import CroquiModel
from editor.views.dialogos.dialogo_busca_referencia import DialogoBuscaReferencia

app = QApplication.instance() or QApplication(sys.argv)


class DialogoBuscaReferenciaTest(unittest.TestCase):
    def setUp(self):
        croqui = croqui_pb2.Croqui()
        croqui.nome = "Croqui Teste"

        sg_grupo = croqui.setores_ou_grupos.add()
        grupo = sg_grupo.grupo.conteudo
        grupo.uid = "grp_1"
        grupo.nome = "Grupo Teste"

        setor_msg = grupo.setores.add()
        setor = setor_msg.conteudo
        setor.uid = "set_1"
        setor.nome = "Setor Teste"

        via = setor.escaladas.add()
        via.uid = "esc_1"
        via.via_esportiva.nome = "Via Teste"

        self.model = CroquiModel(croqui)
        self.dialogo = DialogoBuscaReferencia(self.model)

    def test_carregar_entidades(self):
        # Deve ter carregado Grupo, Setor, e Via (3 itens no total)
        self.assertEqual(len(self.dialogo.todas_entidades), 3)
        self.assertEqual(self.dialogo.todas_entidades[0]["tipo"], "Grupo")
        self.assertEqual(self.dialogo.todas_entidades[1]["tipo"], "Setor")
        self.assertEqual(self.dialogo.todas_entidades[2]["tipo"], "Escalada")

    def test_popular_lista_e_filtrar(self):
        # Sem filtro
        self.assertEqual(self.dialogo.lista_resultados.count(), 3)

        # Filtrar por "Via"
        self.dialogo.input_busca.setText("Via")
        self.assertEqual(self.dialogo.lista_resultados.count(), 1)
        self.assertIn("Via Teste", self.dialogo.lista_resultados.item(0).text())

    def test_selecionar_retorna_referencia(self):
        # Filtra e seleciona a Via
        self.dialogo.input_busca.setText("Via")
        self.dialogo.lista_resultados.setCurrentRow(0)

        self.dialogo.accept()

        ref = self.dialogo.obter_referencia()
        self.assertIsNotNone(ref)
        self.assertEqual(ref.alvo_uid, "esc_1")
        self.assertEqual(len(ref.pontos_uids), 0)  # Sem nós linkados ainda

    def test_primeiro_item_selecionado_automaticamente(self):
        # Quando a lista inicial carrega, o primeiro item deve estar selecionado
        self.assertEqual(self.dialogo.lista_resultados.currentRow(), 0)

        # Filtrar por "Via" também deve deixar o primeiro (único) item selecionado
        self.dialogo.input_busca.setText("Via")
        self.assertEqual(self.dialogo.lista_resultados.currentRow(), 0)

    def test_busca_ignora_acentos(self):
        # Vamos adicionar uma entidade com acentos manualmente
        self.dialogo.todas_entidades.append(
            {
                "tipo": "Escalada",
                "display": "🧗 Via: Conceição > Vía Láctea",
                "grupo": "",
                "setor": "Conceição",
                "escalada": "Vía Láctea",
            }
        )

        # Filtrar sem acento e tudo minúsculo
        self.dialogo.input_busca.setText("via lactea")
        self.assertEqual(self.dialogo.lista_resultados.count(), 1)
        self.assertIn("Vía Láctea", self.dialogo.lista_resultados.item(0).text())

    def test_setter_todas_entidades(self):
        novas = [
            {
                "tipo": "Setor",
                "display": "🎯 Setor: Novo",
                "grupo": "",
                "setor": "Novo",
                "escalada": "",
            }
        ]
        self.dialogo.todas_entidades = novas
        self.assertEqual(self.dialogo.todas_entidades, novas)

    def test_duplo_clique_em_entidade_aceita_dialogo_e_retorna_referencia(self):
        self.dialogo.input_busca.setText("Via")
        item = self.dialogo.lista_resultados.item(0)
        self.dialogo.lista_resultados.itemDoubleClicked.emit(item)
        self.assertEqual(self.dialogo.result(), QDialog.DialogCode.Accepted)
        ref = self.dialogo.obter_referencia()
        self.assertIsNotNone(ref)
        self.assertEqual(ref.alvo_uid, "esc_1")

    def test_accept_resolve_uid_do_objeto_quando_chave_uid_ausente(self):
        via_obj = croqui_pb2.Escalada(uid="esc_via_obj")
        self.dialogo.todas_entidades = [
            {
                "tipo": "Escalada",
                "display": "🧗 Via: Fallback Obj",
                "escalada_obj": via_obj,
            },
            {
                "tipo": "Escalada",
                "display": "🧗 Via: Sem Uid",
            },
        ]
        self.dialogo.input_busca.setText("Fallback Obj")
        self.dialogo.lista_resultados.setCurrentRow(0)
        self.dialogo.accept()
        ref = self.dialogo.obter_referencia()
        self.assertIsNotNone(ref)
        self.assertEqual(ref.alvo_uid, "esc_via_obj")

        self.dialogo.input_busca.setText("Sem Uid")
        self.dialogo.lista_resultados.setCurrentRow(0)
        self.dialogo.accept()
        ref_sem_uid = self.dialogo.obter_referencia()
        self.assertIsNotNone(ref_sem_uid)
        self.assertEqual(ref_sem_uid.alvo_uid, "")

    def test_accept_sem_dados_selecionados_retorna_sem_erro(self):
        self.dialogo.lista_resultados.clearSelection()
        self.dialogo.lista_resultados.setCurrentRow(-1)
        self.dialogo.accept()
        self.assertIsNone(self.dialogo.obter_referencia())


if __name__ == "__main__":
    unittest.main()

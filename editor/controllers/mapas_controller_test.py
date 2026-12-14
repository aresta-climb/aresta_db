# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import unittest

from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.mapas_controller import MapasController
from editor.models.croqui_model import CroquiModel


class MapasControllerTest(unittest.TestCase):
    def setUp(self):
        self.croqui = croqui_pb2.Croqui()
        # Setup basic hierarchy
        sg = self.croqui.setores_ou_grupos.add()
        self.mapa = sg.setor.conteudo.mapas.add()

        self.model = CroquiModel(self.croqui)
        self.undo_stack = QUndoStack()
        self.controller = MapasController(self.model, self.undo_stack)

        self.msg_mapa_proxy = (
            self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
        )

    def _obter_mapa_referencias_por_nome(self):
        setor = self.croqui.setores_ou_grupos[0].setor.conteudo
        uids_para_nomes = {}
        for e in setor.escaladas:
            tipo = e.WhichOneof("tipo")
            nome = getattr(e, tipo).nome if tipo else ""
            uids_para_nomes[e.uid] = nome
        return {
            uids_para_nomes.get(r.alvo_uid, ""): list(r.pontos_uids) for r in self.mapa.referencias
        }

    def test_adicionar_poi(self):
        # A test to ensure we can add a POI
        novo_poi = croqui_pb2.Mapa.PontoDeInteresse(uid="poi1", rotulo="Ponto 1")
        self.controller.adicionar_poi(self.msg_mapa_proxy, novo_poi)

        self.assertEqual(len(self.mapa.pontos_de_interesse), 1)
        self.assertEqual(self.mapa.pontos_de_interesse[0].uid, "poi1")

        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 0)

    def test_deletar_poi(self):
        # Setup initial
        poi = self.mapa.pontos_de_interesse.add(uid="poi1")
        self.assertEqual(len(self.mapa.pontos_de_interesse), 1)

        self.controller.deletar_poi(self.msg_mapa_proxy, 0)
        self.assertEqual(len(self.mapa.pontos_de_interesse), 0)

        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 1)

    def test_mover_poi(self):
        poi_antigo = croqui_pb2.Mapa.PontoDeInteresse(uid="poi1")
        self.mapa.pontos_de_interesse.append(poi_antigo)

        poi_novo = croqui_pb2.Mapa.PontoDeInteresse(uid="poi1", rotulo="Movel")

        self.controller.mover_poi(self.msg_mapa_proxy, 0, poi_antigo, poi_novo)
        self.assertEqual(self.mapa.pontos_de_interesse[0].rotulo, "Movel")

        self.undo_stack.undo()
        self.assertEqual(self.mapa.pontos_de_interesse[0].rotulo, "")

    def test_adicionar_referencia(self):
        nova_ref = croqui_pb2.Mapa.Referencia(alvo_uid="uid_setor_teste")
        nova_ref.pontos_uids.extend(["poi1", "poi2"])

        self.controller.adicionar_referencia(self.msg_mapa_proxy, nova_ref)

        self.assertEqual(len(self.mapa.referencias), 1)
        self.assertEqual(self.mapa.referencias[0].alvo_uid, "uid_setor_teste")
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), ["poi1", "poi2"])

        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.referencias), 0)

    def test_deletar_referencia(self):
        ref = self.mapa.referencias.add(alvo_uid="uid_setor_teste")
        self.assertEqual(len(self.mapa.referencias), 1)

        self.controller.deletar_referencia(self.msg_mapa_proxy, 0)
        self.assertEqual(len(self.mapa.referencias), 0)

        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.referencias), 1)

    def test_alterar_referencia(self):
        ref_antiga = croqui_pb2.Mapa.Referencia(alvo_uid="uid_setor_antigo")
        ref_antiga.pontos_uids.extend(["poi1"])
        self.mapa.referencias.append(ref_antiga)

        ref_nova = croqui_pb2.Mapa.Referencia(alvo_uid="uid_setor_novo")
        ref_nova.pontos_uids.extend(["poi1", "poi2"])

        self.controller.alterar_referencia(self.msg_mapa_proxy, 0, ref_antiga, ref_nova)
        self.assertEqual(self.mapa.referencias[0].alvo_uid, "uid_setor_novo")
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), ["poi1", "poi2"])

        self.undo_stack.undo()
        self.assertEqual(self.mapa.referencias[0].alvo_uid, "uid_setor_antigo")
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), ["poi1"])

    def test_mover_poi_renomear_id_cascata_referencias_com_undo_redo(self):
        """[TDD] Garante que alterar o ID de um POI atualiza em cascata os IDs nas referências com Undo/Redo."""
        from editor.models.readonly_proxy import _copia_segura

        poi = self.mapa.pontos_de_interesse.add()
        poi.uid = "poi_antigo"
        poi.rotulo = "1"
        poi.circulo.x = 50
        poi.circulo.y = 50
        poi.circulo.raio = 10

        ref = self.mapa.referencias.add()
        ref.alvo_uid = "uid_via_teste"
        ref.pontos_uids.extend(["poi_antigo", "outro_poi"])

        poi_antigo = _copia_segura(self.msg_mapa_proxy.pontos_de_interesse[0])
        poi_novo = _copia_segura(self.msg_mapa_proxy.pontos_de_interesse[0])
        poi_novo.uid = "poi_novo"

        self.controller.mover_poi(self.msg_mapa_proxy, 0, poi_antigo, poi_novo)

        self.assertEqual(self.mapa.pontos_de_interesse[0].uid, "poi_novo")
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), ["poi_novo", "outro_poi"])

        # Undo deve reverter ambos atomicamente
        self.undo_stack.undo()
        self.assertEqual(self.mapa.pontos_de_interesse[0].uid, "poi_antigo")
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), ["poi_antigo", "outro_poi"])

        # Redo deve reaplicar ambos
        self.undo_stack.redo()
        self.assertEqual(self.mapa.pontos_de_interesse[0].uid, "poi_novo")
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), ["poi_novo", "outro_poi"])

    def test_obter_caminho_imagem_mapa(self):

        self.mapa.caminho_imagem_mapa = "mapa.png"
        # We need a way for the controller to know the base path, maybe it queries it from somewhere?
        # Typically the app knows the base db path. We'll pass it to the controller.
        self.controller.set_caminho_db("/fake/path")

        path = self.controller.obter_caminho_imagem_mapa(self.msg_mapa_proxy)
        self.assertEqual(str(path).replace("\\", "/"), "/fake/path/mapa.png")

        self.controller.set_caminho_db(None)
        self.assertIsNone(self.controller.obter_caminho_imagem_mapa(self.msg_mapa_proxy))

    def test_converter_boxes_para_circulos(self):
        poi1 = self.mapa.pontos_de_interesse.add()
        poi1.uid = "poi1"
        poi1.retangulo.x = 10
        poi1.retangulo.y = 10
        poi1.retangulo.comprimento = 40
        poi1.retangulo.largura = 40

        poi2 = self.mapa.pontos_de_interesse.add()
        poi2.uid = "poi2"
        poi2.retangulo.x = 100
        poi2.retangulo.y = 100
        poi2.retangulo.comprimento = 80
        poi2.retangulo.largura = 80

        self.controller.converter_boxes_para_circulos(self.msg_mapa_proxy, [0, 1])

        self.assertTrue(self.mapa.pontos_de_interesse[0].HasField("circulo"))
        self.assertEqual(self.mapa.pontos_de_interesse[0].circulo.raio, 20)
        self.assertTrue(self.mapa.pontos_de_interesse[1].HasField("circulo"))
        self.assertEqual(self.mapa.pontos_de_interesse[1].circulo.raio, 40)

        self.undo_stack.undo()
        self.assertTrue(self.mapa.pontos_de_interesse[0].HasField("retangulo"))
        self.assertTrue(self.mapa.pontos_de_interesse[1].HasField("retangulo"))

    def test_macro_undo_redo_agrupa_comandos(self):
        """Verifica se iniciar_grupo_undo e finalizar_grupo_undo agrupam comandos corretamente."""
        from aresta_api.proto.generated import croqui_pb2

        # Inicia o grupo
        self.controller.iniciar_grupo_undo("Adicionar Dois Pontos")

        # Executa dois comandos separados
        poi1 = croqui_pb2.Mapa.PontoDeInteresse(uid="poi1")
        self.controller.adicionar_poi(self.msg_mapa_proxy, poi1)

        poi2 = croqui_pb2.Mapa.PontoDeInteresse(uid="poi2")
        self.controller.adicionar_poi(self.msg_mapa_proxy, poi2)

        # Finaliza o grupo
        self.controller.finalizar_grupo_undo()

        # A stack deve considerar tudo como 1 único passo de undo
        self.assertEqual(self.undo_stack.count(), 1)

        # Um único undo desfaz os dois (o count não muda, mas o index sim)
        self.undo_stack.undo()
        self.assertEqual(self.undo_stack.index(), 0)

        # Um único redo refaz os dois
        self.undo_stack.redo()
        self.assertEqual(self.undo_stack.index(), 1)

    def test_foco_requisitado_on_undo(self):
        # Configura o contexto do controller
        test_path = "page:mapas/node:Croqui/expando:setores_ou_grupos/item:0/expando:mapas/item:0"
        self.controller.set_contexto(test_path)

        # Prepara a captura do sinal
        sinal_emitido = []

        def _on_foco(path):
            sinal_emitido.append(path)

        self.model.foco_requisitado.connect(_on_foco)

        # Adiciona um POI e desfaz
        novo_poi = croqui_pb2.Mapa.PontoDeInteresse(uid="poi_foco")
        self.controller.adicionar_poi(self.msg_mapa_proxy, novo_poi)

        self.undo_stack.undo()

        self.assertTrue(len(sinal_emitido) > 0)
        # O último sinal deve ser igual ao contexto que gravamos
        self.assertEqual(sinal_emitido[-1], test_path)

        # Testar no redo também
        self.undo_stack.redo()
        self.assertEqual(sinal_emitido[-1], test_path)

    def test_converter_circulos_para_boxes(self):
        """[TDD] Verifica conversao de circulo para retangulo."""
        poi1 = croqui_pb2.Mapa.PontoDeInteresse()
        poi1.circulo.x = 100
        poi1.circulo.y = 200
        poi1.circulo.raio = 50

        poi2 = croqui_pb2.Mapa.PontoDeInteresse()
        poi2.retangulo.x = 10
        poi2.retangulo.y = 10

        self.controller.adicionar_poi(self.msg_mapa_proxy, poi1)
        self.controller.adicionar_poi(self.msg_mapa_proxy, poi2)

        self.controller.converter_circulos_para_boxes(self.msg_mapa_proxy, [0, 1])

        poi_convertido = self.msg_mapa_proxy.pontos_de_interesse[0]
        self.assertTrue(poi_convertido.HasField("retangulo"))
        self.assertFalse(poi_convertido.HasField("circulo"))

        self.assertEqual(poi_convertido.retangulo.x, 100)
        self.assertEqual(poi_convertido.retangulo.y, 200)
        self.assertEqual(poi_convertido.retangulo.comprimento, 100)
        self.assertEqual(poi_convertido.retangulo.largura, 100)

    def test_substituir_imagem(self):
        caminho_rel = "imagens/mapa.webp"
        bytes_antigo = b"antigo"
        bytes_novo = b"novo"
        self.model.definir_imagem_memoria(caminho_rel, bytes_antigo)

        self.controller.substituir_imagem(caminho_rel, bytes_novo)
        self.assertEqual(self.model.obter_bytes_imagem(caminho_rel), bytes_novo)
        self.assertEqual(self.undo_stack.count(), 1)

        self.undo_stack.undo()
        self.assertEqual(self.model.obter_bytes_imagem(caminho_rel), bytes_antigo)

        self.undo_stack.redo()
        self.assertEqual(self.model.obter_bytes_imagem(caminho_rel), bytes_novo)

        # Sem undo_stack
        self.controller.undo_stack = None
        self.controller.substituir_imagem(
            caminho_rel, b"direto", context_path="page:mapas/file:mapa.webp"
        )
        self.assertEqual(self.model.obter_bytes_imagem(caminho_rel), b"direto")

    def test_mapas_controller_grava_no_diario_com_gerenciador_historico(self):
        import tempfile

        from editor.core.diario import GerenciadorDiario
        from editor.core.historico import GerenciadorHistorico

        with tempfile.TemporaryDirectory() as tmp_dir:
            diario = GerenciadorDiario(tmp_dir)
            historico = GerenciadorHistorico(diario=diario)
            controller = MapasController(self.model, historico)

            novo_poi = croqui_pb2.Mapa.PontoDeInteresse(uid="poi_teste", rotulo="Ponto Teste")
            controller.adicionar_poi(self.msg_mapa_proxy, novo_poi)

            self.assertTrue(diario.tem_alteracoes_pendentes())
            comandos = diario.ler_diario_pendente()
            self.assertEqual(len(comandos), 1)
            self.assertEqual(comandos[0]["classe"], "CmdAdicionarRepeated")

    def test_alterar_cor_poi(self):
        poi = self.mapa.pontos_de_interesse.add(uid="poi1", cor="#00FF00")
        self.assertEqual(self.mapa.pontos_de_interesse[0].cor, "#00FF00")

        self.controller.alterar_cor_poi(self.msg_mapa_proxy, 0, "#FF6D00")
        self.assertEqual(self.mapa.pontos_de_interesse[0].cor, "#FF6D00")

        self.undo_stack.undo()
        self.assertEqual(self.mapa.pontos_de_interesse[0].cor, "#00FF00")

        self.undo_stack.redo()
        self.assertEqual(self.mapa.pontos_de_interesse[0].cor, "#FF6D00")

    def test_adicionar_linha(self):
        nos = [
            {
                "x": 100,
                "y": 200,
                "tipo": croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR,
                "rotulo": "01",
            },
            {"x": 150, "y": 100, "tipo": croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA},
        ]
        self.controller.adicionar_linha(
            self.msg_mapa_proxy, id_linha="linha_01", label="Via 01", nos=nos, cor="#FF1744"
        )
        self.assertEqual(len(self.mapa.pontos_de_interesse), 1)
        poi = self.mapa.pontos_de_interesse[0]
        self.assertEqual(poi.uid, "linha_01")
        self.assertEqual(poi.rotulo, "Via 01")
        self.assertEqual(poi.cor, "#FF1744")
        self.assertTrue(poi.HasField("linha"))
        self.assertEqual(len(poi.linha.conteudo.nos), 2)
        self.assertEqual(poi.linha.conteudo.nos[0].x, 100)
        self.assertEqual(poi.linha.conteudo.nos[0].rotulo, "01")

        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 0)

    def test_alterar_tipo_no_e_manipulacao_de_nos(self):
        nos = [
            {"x": 100, "y": 200, "tipo": croqui_pb2.NoTrajeto.TipoNo.PASSAGEM},
            {"x": 200, "y": 100, "tipo": croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA},
        ]
        self.controller.adicionar_linha(self.msg_mapa_proxy, id_linha="linha_01", label="", nos=nos)
        self.assertEqual(
            self.mapa.pontos_de_interesse[0].linha.conteudo.nos[0].tipo,
            croqui_pb2.NoTrajeto.TipoNo.PASSAGEM,
        )

        # Alterar tipo do nó 0 para PROTECAO_FIXA
        self.controller.alterar_tipo_no(
            self.msg_mapa_proxy, 0, 0, croqui_pb2.NoTrajeto.TipoNo.PROTECAO_FIXA
        )
        self.assertEqual(
            self.mapa.pontos_de_interesse[0].linha.conteudo.nos[0].tipo,
            croqui_pb2.NoTrajeto.TipoNo.PROTECAO_FIXA,
        )

        self.undo_stack.undo()
        self.assertEqual(
            self.mapa.pontos_de_interesse[0].linha.conteudo.nos[0].tipo,
            croqui_pb2.NoTrajeto.TipoNo.PASSAGEM,
        )

        # Adicionar nó intermediário
        novo_no = {"x": 150, "y": 150, "tipo": croqui_pb2.NoTrajeto.TipoNo.CRUX}
        self.controller.adicionar_no_linha(self.msg_mapa_proxy, 0, 1, novo_no)
        self.assertEqual(len(self.mapa.pontos_de_interesse[0].linha.conteudo.nos), 3)
        self.assertEqual(self.mapa.pontos_de_interesse[0].linha.conteudo.nos[1].x, 150)
        self.assertEqual(
            self.mapa.pontos_de_interesse[0].linha.conteudo.nos[1].tipo,
            croqui_pb2.NoTrajeto.TipoNo.CRUX,
        )

        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.pontos_de_interesse[0].linha.conteudo.nos), 2)

    def test_obter_pilha_com_gerenciador(self):
        from editor.core.historico import GerenciadorHistorico

        gerenciador = GerenciadorHistorico()
        ctrl = MapasController(self.model, gerenciador)
        self.assertIs(ctrl.obter_pilha(), gerenciador.obter_pilha())

    def test_obter_pilha_direto_sem_wrapper(self):
        pilha_pura = "pilha_pura"
        ctrl = MapasController(self.model, pilha_pura)
        self.assertEqual(ctrl.obter_pilha(), "pilha_pura")

    def test_finalizar_grupo_undo_sem_macro_ativo_nao_dispara_erro(self):
        self.controller.finalizar_grupo_undo()

    def test_macro_undo_redo_aninhado(self):
        from aresta_api.proto.generated import croqui_pb2

        self.controller.iniciar_grupo_undo("Macro Pai")
        poi1 = croqui_pb2.Mapa.PontoDeInteresse(uid="poi_pai")
        self.controller.adicionar_poi(self.msg_mapa_proxy, poi1)

        self.controller.iniciar_grupo_undo("Macro Filho")
        poi2 = croqui_pb2.Mapa.PontoDeInteresse(uid="poi_filho")
        self.controller.adicionar_poi(self.msg_mapa_proxy, poi2)
        self.controller.finalizar_grupo_undo()

        self.controller.finalizar_grupo_undo()
        self.assertEqual(self.undo_stack.count(), 1)
        self.assertEqual(len(self.mapa.pontos_de_interesse), 2)

        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 0)

        self.undo_stack.redo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 2)

    def test_adicionar_linha_com_estilo_explicito(self):
        self.controller.adicionar_linha(
            self.msg_mapa_proxy,
            id_linha="linha_solida",
            label="Via 02",
            nos=[{"x": 10, "y": 20}],
            estilo=croqui_pb2.LinhaTrajeto.EstiloTraco.SOLIDO,
        )
        poi = self.mapa.pontos_de_interesse[-1]
        self.assertEqual(poi.linha.estilo, croqui_pb2.LinhaTrajeto.EstiloTraco.SOLIDO)

    def test_adicionar_linha_com_texto_visivel(self):
        self.controller.adicionar_linha(
            self.msg_mapa_proxy,
            id_linha="v1",
            label="Via 01",
            nos=[{"x": 10, "y": 20}],
            texto_visivel="Texto no Mapa",
        )
        poi = self.mapa.pontos_de_interesse[-1]
        self.assertEqual(poi.texto_visivel, "Texto no Mapa")

    def test_alterar_espessura_linha(self):
        nos = [{"x": 10, "y": 20}, {"x": 30, "y": 40}]
        self.controller.adicionar_linha(self.msg_mapa_proxy, id_linha="l1", nos=nos)
        self.assertEqual(self.mapa.pontos_de_interesse[0].linha.espessura, 3)

        self.controller.alterar_espessura_linha(self.msg_mapa_proxy, 0, nova_espessura=6)
        self.assertEqual(self.mapa.pontos_de_interesse[0].linha.espessura, 6)

        self.undo_stack.undo()
        self.assertEqual(self.mapa.pontos_de_interesse[0].linha.espessura, 3)

        self.undo_stack.redo()
        self.assertEqual(self.mapa.pontos_de_interesse[0].linha.espessura, 6)

    def test_converter_boxes_para_circulos_com_poi_invalido(self):
        poi_circulo = croqui_pb2.Mapa.PontoDeInteresse()
        poi_circulo.circulo.x = 10
        self.controller.adicionar_poi(self.msg_mapa_proxy, poi_circulo)
        idx = len(self.mapa.pontos_de_interesse) - 1
        # Não deve lançar erro ao tentar converter um que não é retangulo
        self.controller.converter_boxes_para_circulos(self.msg_mapa_proxy, [idx])

    def test_manipulacoes_diretas_sem_proxy(self):
        poi_direto = croqui_pb2.Mapa.PontoDeInteresse(uid="direto")
        poi_direto.linha.conteudo.nos.add(x=10, y=20, tipo=croqui_pb2.NoTrajeto.TipoNo.PASSAGEM)
        self.mapa.pontos_de_interesse.append(poi_direto)
        idx = len(self.mapa.pontos_de_interesse) - 1

        self.controller.alterar_cor_poi(self.mapa, idx, "#123456")
        self.assertEqual(self.mapa.pontos_de_interesse[idx].cor, "#123456")

        self.controller.alterar_tipo_no(self.mapa, idx, 0, croqui_pb2.NoTrajeto.TipoNo.CRUX)
        self.assertEqual(
            self.mapa.pontos_de_interesse[idx].linha.conteudo.nos[0].tipo,
            croqui_pb2.NoTrajeto.TipoNo.CRUX,
        )

        self.controller.adicionar_no_linha(self.mapa, idx, 1, {"x": 50, "y": 60})
        self.assertEqual(len(self.mapa.pontos_de_interesse[idx].linha.conteudo.nos), 2)

        self.controller.remover_no_linha(self.mapa, idx, 0)
        self.assertEqual(len(self.mapa.pontos_de_interesse[idx].linha.conteudo.nos), 1)

    def test_adicionar_rota_com_tracado_nova_rota_simples(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        dados_rota = {"nome": "Via Central", "tipo": "boulder", "grau": "V4", "nova": True}
        pontos = [(100.0, 500.0), (120.0, 300.0), (140.0, 100.0)]

        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_rota, pontos
        )

        # Checa criação de escalada, linha e referência
        setor = self.croqui.setores_ou_grupos[0].setor.conteudo
        self.assertEqual(len(setor.escaladas), 1)
        self.assertEqual(setor.escaladas[0].boulder.nome, "Via Central")
        self.assertEqual(len(self.mapa.pontos_de_interesse), 1)
        self.assertEqual(len(self.mapa.referencias), 1)
        self.assertEqual(self.mapa.referencias[0].alvo_uid, setor.escaladas[0].uid)

        # Rótulo de início 1, término sem TOP
        nos = self.mapa.pontos_de_interesse[0].linha.conteudo.nos
        self.assertEqual(nos[0].rotulo, "1")
        self.assertEqual(nos[0].tipo, croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR)
        self.assertEqual(nos[-1].tipo, croqui_pb2.NoTrajeto.TipoNo.PASSAGEM)
        self.assertEqual(nos[-1].rotulo, "")

        # Undo atômico
        self.undo_stack.undo()
        self.assertEqual(len(setor.escaladas), 0)
        self.assertEqual(len(self.mapa.pontos_de_interesse), 0)
        self.assertEqual(len(self.mapa.referencias), 0)

        # Redo atômico
        self.undo_stack.redo()
        self.assertEqual(len(setor.escaladas), 1)
        self.assertEqual(len(self.mapa.pontos_de_interesse), 1)
        self.assertEqual(len(self.mapa.referencias), 1)

    def test_adicionar_rota_com_tracado_existente_sem_duplicar(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        setor = self.croqui.setores_ou_grupos[0].setor.conteudo
        e = setor.escaladas.add()
        e.boulder.nome = "Via Já Cadastrada"
        e.boulder.dificuldade = croqui_pb2.GrauBoulder.V3

        dados_rota = {"nome": "Via Já Cadastrada", "tipo": "boulder", "grau": "V3", "nova": False}
        pontos = [(50.0, 500.0), (50.0, 100.0)]

        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_rota, pontos
        )

        # Não deve duplicar escalada
        self.assertEqual(len(setor.escaladas), 1)
        self.assertEqual(len(self.mapa.referencias), 1)
        self.assertEqual(self.mapa.referencias[0].alvo_uid, setor.escaladas[0].uid)

    def test_adicionar_rota_com_tracado_fatiamento_em_no_preserva_finais(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        # Rota 1 com parada final TOP_PARADA configurada manualmente
        dados_1 = {"nome": "Via 1", "tipo": "via_esportiva", "grau": "7a", "nova": True}
        pontos_1 = [(100.0, 500.0), (100.0, 300.0), (100.0, 100.0)]
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_1, pontos_1
        )
        self.controller.alterar_tipo_no(
            self.msg_mapa_proxy, 0, 2, croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA
        )

        # Rota 2 compartilha (100, 500) e (100, 300) e bifurca para (150, 100)
        dados_2 = {"nome": "Via 2", "tipo": "via_esportiva", "grau": "7b", "nova": True}
        pontos_2 = [(100.0, 500.0), (100.0, 300.0), (150.0, 100.0)]
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_2, pontos_2
        )

        # Verifica fatiamento: a linha original foi fatiada em 2 e a variante é a 3ª linha
        self.assertEqual(len(self.mapa.pontos_de_interesse), 3)
        refs = self._obter_mapa_referencias_por_nome()
        self.assertEqual(len(refs["Via 1"]), 2)
        self.assertEqual(len(refs["Via 2"]), 2)
        self.assertEqual(refs["Via 1"][0], refs["Via 2"][0])  # segmento comum

        # Rótulo compartilhado no início
        pois_por_id = {p.uid: p for p in self.mapa.pontos_de_interesse}
        seg_comum = pois_por_id[refs["Via 1"][0]]
        self.assertEqual(seg_comum.linha.conteudo.nos[0].rotulo, "1, 2")

        # Finais preservados sem desambiguação automática: Via 1 mantém TOP_PARADA e Via 2 fica PASSAGEM
        seg_fim_1 = pois_por_id[refs["Via 1"][1]]
        seg_fim_2 = pois_por_id[refs["Via 2"][1]]
        self.assertEqual(
            seg_fim_1.linha.conteudo.nos[-1].tipo, croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA
        )
        self.assertEqual(seg_fim_1.linha.conteudo.nos[-1].rotulo, "")
        self.assertEqual(
            seg_fim_2.linha.conteudo.nos[-1].tipo, croqui_pb2.NoTrajeto.TipoNo.PASSAGEM
        )
        self.assertEqual(seg_fim_2.linha.conteudo.nos[-1].rotulo, "")

        # Undo atômico
        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 1)
        self.assertEqual(self.mapa.pontos_de_interesse[0].linha.conteudo.nos[0].rotulo, "1")
        self.assertEqual(
            self.mapa.pontos_de_interesse[0].linha.conteudo.nos[-1].tipo,
            croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA,
        )

    def test_adicionar_rota_nao_altera_finais_de_outras_linhas_do_mapa(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        # Cria duas rotas pré-existentes com símbolos finais explícitos (TOP_PARADA e SETA_DIRECIONAL)
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy,
            setor_proxy,
            {"nome": "Via Esportiva 1", "tipo": "via_esportiva", "nova": True},
            [(50.0, 500.0), (50.0, 100.0)],
        )
        self.controller.alterar_tipo_no(
            self.msg_mapa_proxy, 0, 1, croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA
        )
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy,
            setor_proxy,
            {"nome": "Via Esportiva 2", "tipo": "via_esportiva", "nova": True},
            [(150.0, 500.0), (150.0, 100.0)],
        )
        self.controller.alterar_tipo_no(
            self.msg_mapa_proxy, 1, 1, croqui_pb2.NoTrajeto.TipoNo.SETA_DIRECIONAL
        )

        # Adiciona terceira rota completamente independente
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy,
            setor_proxy,
            {"nome": "Via Nova 3", "tipo": "via_esportiva", "nova": True},
            [(250.0, 500.0), (250.0, 100.0)],
        )

        # As linhas pré-existentes não podem ter seus nós finais modificados
        self.assertEqual(
            self.mapa.pontos_de_interesse[0].linha.conteudo.nos[-1].tipo,
            croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA,
        )
        self.assertEqual(
            self.mapa.pontos_de_interesse[1].linha.conteudo.nos[-1].tipo,
            croqui_pb2.NoTrajeto.TipoNo.SETA_DIRECIONAL,
        )

    def test_adicionar_rota_com_tracado_fatiamento_no_meio_da_curva(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        # Rota 1 reta vertical de 100, 500 até 100, 100 com nó intermediário em 100, 300
        dados_1 = {"nome": "Via Alpha", "tipo": "boulder", "grau": "V4", "nova": True}
        pontos_1 = [(100.0, 500.0), (100.0, 300.0), (100.0, 100.0)]
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_1, pontos_1
        )

        # Rota 2 começa em 100, 500, dá snap no meio da curva em (100, 200) e sai para (180, 150)
        dados_2 = {"nome": "Via Beta", "tipo": "boulder", "grau": "V6", "nova": True}
        pontos_2 = [(100.0, 500.0), (100.0, 200.0), (180.0, 150.0)]
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_2, pontos_2
        )

        # Verifica fatiamento por curva
        self.assertEqual(len(self.mapa.pontos_de_interesse), 3)
        refs = self._obter_mapa_referencias_por_nome()
        self.assertEqual(len(refs["Via Alpha"]), 2)
        self.assertEqual(len(refs["Via Beta"]), 2)
        self.assertEqual(refs["Via Alpha"][0], refs["Via Beta"][0])

    def test_adicionar_rota_com_tracado_travessia_triplo(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        # Rota base com 4 nós
        dados_base = {"nome": "Via Base", "tipo": "boulder", "grau": "V3", "nova": True}
        pontos_base = [(100.0, 500.0), (100.0, 400.0), (100.0, 300.0), (100.0, 100.0)]
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_base, pontos_base
        )

        # Travessia entra em (100, 400), percorre até (100, 300) e sai para (180, 250)
        dados_trav = {"nome": "Travessia", "tipo": "boulder", "grau": "V7", "nova": True}
        pontos_trav = [(20.0, 400.0), (100.0, 400.0), (100.0, 300.0), (180.0, 250.0)]
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_trav, pontos_trav
        )

        refs = self._obter_mapa_referencias_por_nome()
        self.assertEqual(len(refs["Via Base"]), 3)
        self.assertEqual(len(refs["Travessia"]), 3)
        self.assertEqual(refs["Via Base"][1], refs["Travessia"][1])

    def test_adicionar_rota_com_tracado_duplo_clique_mesmo_no_nao_quebra(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        # Rota base com 4 nós
        dados_base = {"nome": "Via Base", "tipo": "boulder", "grau": "V3", "nova": True}
        pontos_base = [(100.0, 500.0), (100.0, 400.0), (100.0, 300.0), (100.0, 100.0)]
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_base, pontos_base
        )

        # Nova rota termina com duplo clique no nó (100, 400), gerando pontos repetidos no mesmo nó
        dados_nova = {"nome": "Via Duplo Clique", "tipo": "boulder", "grau": "V4", "nova": True}
        pontos_nova = [(20.0, 450.0), (100.0, 400.0), (100.0, 400.0)]
        # Não deve lançar ValueError de fatiamento triplo
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_nova, pontos_nova
        )

        refs = self._obter_mapa_referencias_por_nome()
        # Via Base continua íntegra (não fatiada)
        self.assertEqual(len(refs["Via Base"]), 1)
        self.assertIn("Via Duplo Clique", refs)

    def test_adicionar_rota_com_tracado_travessia_sentido_inverso_fallback(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        dados_base = {"nome": "Via Base", "tipo": "boulder", "grau": "V3", "nova": True}
        pontos_base = [(100.0, 500.0), (100.0, 400.0), (100.0, 300.0), (100.0, 100.0)]
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_base, pontos_base
        )

        # Travessia no sentido inverso (do nó 2 para o nó 1)
        dados_rev = {"nome": "Travessia Reversa", "tipo": "boulder", "grau": "V5", "nova": True}
        pontos_rev = [(20.0, 250.0), (100.0, 300.0), (100.0, 400.0), (180.0, 450.0)]
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_rev, pontos_rev
        )

        refs = self._obter_mapa_referencias_por_nome()
        self.assertIn("Travessia Reversa", refs)

    def test_adicionar_rota_com_tracado_diversos_tipos(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        # Via esportiva com grau
        dados_esp = {"nome": "Via Esportiva", "tipo": "via_esportiva", "grau": "7a", "nova": True}
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_esp, [(10.0, 50.0), (10.0, 10.0)]
        )

        # Via móvel
        dados_mov = {"nome": "Via Movel", "tipo": "via_movel", "nova": True}
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_mov, [(20.0, 50.0), (20.0, 10.0)]
        )

        # Via múltiplas enfiadas
        dados_mult = {"nome": "Via Multiplas", "tipo": "via_multiplas_enfiadas", "nova": True}
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_mult, [(30.0, 50.0), (30.0, 10.0)]
        )

        # Highline
        dados_hl = {"nome": "Highline Teste", "tipo": "highline", "nova": True}
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_hl, [(40.0, 50.0), (40.0, 10.0)]
        )

        setor = self.croqui.setores_ou_grupos[0].setor.conteudo
        tipos = [e.WhichOneof("tipo") for e in setor.escaladas]
        self.assertIn("via_esportiva", tipos)
        self.assertIn("via_movel", tipos)
        self.assertIn("via_multiplas_enfiadas", tipos)
        self.assertIn("highline", tipos)

    def test_separar_linha_em_no_sucesso_e_undo_redo(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        nos = [
            {"x": 100, "y": 500, "tipo": 1, "rotulo": "1"},
            {"x": 120, "y": 300, "tipo": 0, "rotulo": ""},
            {"x": 140, "y": 100, "tipo": 0, "rotulo": ""},
        ]
        self.controller.adicionar_linha(self.msg_mapa_proxy, id_linha="l_original", nos=nos)
        self.controller.adicionar_referencia(
            self.msg_mapa_proxy,
            croqui_pb2.Mapa.Referencia(alvo_uid="via_original", pontos_uids=["l_original"]),
        )

        id1, id2 = self.controller.separar_linha_em_no(
            self.msg_mapa_proxy, setor_proxy, "l_original", 1
        )
        self.assertEqual(len(self.mapa.pontos_de_interesse), 2)
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), [id1, id2])

        # Undo
        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 1)
        self.assertEqual(self.mapa.pontos_de_interesse[0].uid, "l_original")
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), ["l_original"])

        # Redo
        self.undo_stack.redo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 2)
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), [id1, id2])

    def test_separar_linha_em_no_extremos_ou_invalido_dispara_erro(self):
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        nos = [{"x": 10, "y": 10}, {"x": 20, "y": 20}, {"x": 30, "y": 30}]
        self.controller.adicionar_linha(self.msg_mapa_proxy, id_linha="l_teste", nos=nos)

        with self.assertRaises(ValueError):
            self.controller.separar_linha_em_no(self.msg_mapa_proxy, setor_proxy, "l_teste", 0)

        with self.assertRaises(ValueError):
            self.controller.separar_linha_em_no(self.msg_mapa_proxy, setor_proxy, "l_teste", 2)

        with self.assertRaises(ValueError):
            self.controller.separar_linha_em_no(
                self.msg_mapa_proxy, setor_proxy, "id_inexistente", 1
            )

    def test_adicionar_rota_com_tracado_em_mapa_com_pois_nao_linha_preserva_indices_e_undo(self):
        """[TDD] Garante que adicionar rota em mapa com círculos/não-linhas preserva os POIs e faz Undo limpo."""
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo

        # Insere linha pré-existente
        l_existente = croqui_pb2.Mapa.PontoDeInteresse(uid="linha_existente")
        l_existente.linha.conteudo.nos.add(x=10, y=50, tipo=1, rotulo="1")
        l_existente.linha.conteudo.nos.add(x=10, y=10, tipo=0, rotulo="")
        self.mapa.pontos_de_interesse.append(l_existente)

        # Insere círculos nos índices 1 e 2 (como no caso real do Bloco Viva o Climb)
        c1 = croqui_pb2.Mapa.PontoDeInteresse(uid="sai1")
        c1.circulo.x = 50
        c1.circulo.y = 50
        c1.circulo.raio = 20
        self.mapa.pontos_de_interesse.append(c1)

        c2 = croqui_pb2.Mapa.PontoDeInteresse(uid="sai2")
        c2.circulo.x = 80
        c2.circulo.y = 80
        c2.circulo.raio = 25
        self.mapa.pontos_de_interesse.append(c2)

        self.mapa.referencias.add(
            alvo_uid="uid_antiga", pontos_uids=["linha_existente", "sai1", "sai2"]
        )

        dados_nova = {"nome": "Nova Rota Isolada", "tipo": "boulder", "nova": True}
        pontos = [(100.0, 500.0), (120.0, 300.0), (140.0, 100.0)]

        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_nova, pontos
        )

        # Deve haver 4 POIs no mapa: linha_existente, sai1, sai2 e a nova_linha
        self.assertEqual(len(self.mapa.pontos_de_interesse), 4)

        # CRUCIAL: sai1 no índice 1 e sai2 no índice 2 NÃO podem ter sido sobrescritos por linha!
        self.assertTrue(
            self.mapa.pontos_de_interesse[1].HasField("circulo"),
            "sai1 foi sobrescrito indevidamente por uma linha!",
        )
        self.assertEqual(self.mapa.pontos_de_interesse[1].uid, "sai1")
        self.assertTrue(
            self.mapa.pontos_de_interesse[2].HasField("circulo"),
            "sai2 foi sobrescrito indevidamente por uma linha!",
        )
        self.assertEqual(self.mapa.pontos_de_interesse[2].uid, "sai2")

        # A nova linha deve ter recebido UID único
        id_nova = self.mapa.pontos_de_interesse[3].uid
        self.assertNotIn(id_nova, ["linha_existente", "sai1", "sai2"])

        # Undo deve remover estritamente a nova rota e restaurar os 3 POIs originais intactos
        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 3)
        self.assertTrue(self.mapa.pontos_de_interesse[1].HasField("circulo"))
        self.assertEqual(self.mapa.pontos_de_interesse[1].uid, "sai1")
        self.assertTrue(self.mapa.pontos_de_interesse[2].HasField("circulo"))
        self.assertEqual(self.mapa.pontos_de_interesse[2].uid, "sai2")

    def test_adicionar_multiplas_rotas_sequenciais_sem_colisao_de_id_ou_inicio(self):
        """[TDD] Adiciona sucessivas rotas garantindo IDs e números de início sequenciais disjuntos."""
        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo

        dados_r1 = {"nome": "Rota 1", "tipo": "boulder", "nova": True}
        dados_r2 = {"nome": "Rota 2", "tipo": "boulder", "nova": True}
        dados_r3 = {"nome": "Rota 3", "tipo": "boulder", "nova": True}

        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_r1, [(10.0, 100.0), (10.0, 10.0)]
        )
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_r2, [(50.0, 100.0), (50.0, 10.0)]
        )
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_r3, [(90.0, 100.0), (90.0, 10.0)]
        )

        self.assertEqual(len(self.mapa.pontos_de_interesse), 3)
        self.assertEqual(len(self.mapa.referencias), 3)

        ids = [p.uid for p in self.mapa.pontos_de_interesse]
        self.assertEqual(len(set(ids)), 3, f"IDs colidiram: {ids}")

        inicios = [p.linha.conteudo.nos[0].rotulo for p in self.mapa.pontos_de_interesse]
        self.assertEqual(inicios, ["1", "2", "3"])

    def test_adicionar_rota_com_tracado_garante_uids_e_rotulos(self):
        """[TDD] Verifica se nova rota recebe escalada.uid, poi.uid e referencia.alvo_uid/pontos_uids."""
        from scripts.gerenciar_uids_lib import validar_uid

        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        dados_rota = {"nome": "Super Rota 14c", "tipo": "via_esportiva", "grau": "8a", "nova": True}

        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy, setor_proxy, dados_rota, [(10.0, 100.0), (10.0, 10.0)]
        )

        setor = self.croqui.setores_ou_grupos[0].setor.conteudo
        escalada_criada = setor.escaladas[-1]
        self.assertEqual(escalada_criada.via_esportiva.nome, "Super Rota 14c")
        self.assertTrue(
            validar_uid(escalada_criada.uid), f"Escalada sem UID válido: {escalada_criada.uid}"
        )

        poi_criado = self.mapa.pontos_de_interesse[-1]
        self.assertTrue(validar_uid(poi_criado.uid), f"POI sem UID válido: {poi_criado.uid}")
        self.assertEqual(poi_criado.linha.conteudo.nos[0].rotulo, "1")

        ref_criada = self.mapa.referencias[-1]
        self.assertEqual(ref_criada.alvo_uid, escalada_criada.uid)
        self.assertIn(poi_criado.uid, ref_criada.pontos_uids)

    def test_converter_boxes_e_circulos_branches(self):
        # 1. Converter um único box para círculo (len(cmds) == 1)
        poi_box = croqui_pb2.Mapa.PontoDeInteresse(uid="box_1")
        poi_box.retangulo.x = 10
        poi_box.retangulo.y = 20
        poi_box.retangulo.comprimento = 30
        poi_box.retangulo.largura = 30
        self.controller.adicionar_poi(self.msg_mapa_proxy, poi_box)
        idx_box = len(self.mapa.pontos_de_interesse) - 1

        self.controller.converter_boxes_para_circulos(self.msg_mapa_proxy, [idx_box])
        self.assertTrue(self.mapa.pontos_de_interesse[idx_box].HasField("circulo"))

        # 2. Converter múltiplos círculos para boxes (len(cmds) > 1)
        poi_circ1 = croqui_pb2.Mapa.PontoDeInteresse(uid="circ_1")
        poi_circ1.circulo.x = 5
        poi_circ1.circulo.y = 5
        poi_circ1.circulo.raio = 10
        poi_circ2 = croqui_pb2.Mapa.PontoDeInteresse(uid="circ_2")
        poi_circ2.circulo.x = 25
        poi_circ2.circulo.y = 25
        poi_circ2.circulo.raio = 15
        self.controller.adicionar_poi(self.msg_mapa_proxy, poi_circ1)
        self.controller.adicionar_poi(self.msg_mapa_proxy, poi_circ2)
        idx_c1 = len(self.mapa.pontos_de_interesse) - 2
        idx_c2 = len(self.mapa.pontos_de_interesse) - 1

        self.controller.converter_circulos_para_boxes(self.msg_mapa_proxy, [idx_c1, idx_c2])
        self.assertTrue(self.mapa.pontos_de_interesse[idx_c1].HasField("retangulo"))
        self.assertTrue(self.mapa.pontos_de_interesse[idx_c2].HasField("retangulo"))

    def test_adicionar_mapa_com_arquivo(self):
        setor = self.croqui.setores_ou_grupos[0].setor.conteudo
        novo_mapa = croqui_pb2.Mapa(caminho_imagem_mapa="mapas/novo.webp")
        img_bytes = b"bytes_imagem_mapa"

        # Com imagem e caminho_imagem_mapa
        self.controller.adicionar_mapa_com_arquivo(
            msg_pai=setor,
            campo_nome="mapas",
            index=len(setor.mapas),
            valor_mapa=novo_mapa,
            caminho_absoluto=None,
            img_bytes=img_bytes,
        )
        self.assertEqual(len(setor.mapas), 2)
        self.assertEqual(self.model.obter_bytes_imagem("mapas/novo.webp"), img_bytes)

        # Sem bytes de imagem (len(comandos) == 1)
        mapa_sem_img = croqui_pb2.Mapa()
        self.controller.adicionar_mapa_com_arquivo(
            msg_pai=setor,
            campo_nome="mapas",
            index=len(setor.mapas),
            valor_mapa=mapa_sem_img,
            caminho_absoluto=None,
            img_bytes=None,
        )
        self.assertEqual(len(setor.mapas), 3)

    def test_confluir_rota_em_tracado_fatiamento_em_no_intermediario_e_undo_redo(self):
        """[TDD] Confluência em nó intermediário fatia linha alvo, atualiza referências e suporta Undo/Redo."""
        from editor.core.topologia_trajeto import (
            Ponto2D,
            ResultadoSnap,
            TipoSnap,
            descobrir_caminhos_confluencia,
        )

        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        dados_base = {"nome": "Via Base", "tipo": "boulder", "grau": "V2", "nova": True}
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy,
            setor_proxy,
            dados_base,
            [(100.0, 500.0), (100.0, 300.0), (100.0, 100.0)],
        )
        uid_linha_base = self.mapa.pontos_de_interesse[0].uid
        count_undo_antes = self.undo_stack.count()

        snap = ResultadoSnap(
            tipo=TipoSnap.NO,
            coordenada=Ponto2D(100.0, 300.0),
            id_linha=uid_linha_base,
            indice_no=1,
        )
        analise = descobrir_caminhos_confluencia(
            snap=snap,
            linhas=self.msg_mapa_proxy.pontos_de_interesse,
            referencias=self.msg_mapa_proxy.referencias,
            nomes_por_uid={
                self.croqui.setores_ou_grupos[0].setor.conteudo.escaladas[0].uid: "Via Base"
            },
        )
        self.assertEqual(len(analise.opcoes), 1)
        opcao = analise.opcoes[0]

        dados_nova = {"nome": "Variante Esquerda", "tipo": "boulder", "grau": "V4", "nova": True}
        self.controller.confluir_rota_em_tracado(
            msg_mapa_proxy=self.msg_mapa_proxy,
            msg_setor_proxy=setor_proxy,
            dados_rota=dados_nova,
            pontos_trajeto=[(20.0, 500.0)],
            snap=snap,
            opcao=opcao,
        )

        # Apenas 1 macro de Undo adicionado para toda a operação
        self.assertEqual(self.undo_stack.count(), count_undo_antes + 1)

        # A linha base foi fatiada em 2 + 1 linha exclusiva da nova rota = 3 linhas
        self.assertEqual(len(self.mapa.pontos_de_interesse), 3)
        refs = self._obter_mapa_referencias_por_nome()
        self.assertEqual(len(refs["Via Base"]), 2)
        self.assertEqual(len(refs["Variante Esquerda"]), 2)
        # Ambas compartilham a segunda sublinha até o topo
        self.assertEqual(refs["Via Base"][1], refs["Variante Esquerda"][1])

        # Undo reverte atomicamente para o estado de 1 linha e 1 referência
        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 1)
        self.assertEqual(self.mapa.pontos_de_interesse[0].uid, uid_linha_base)
        refs_apos_undo = self._obter_mapa_referencias_por_nome()
        self.assertEqual(refs_apos_undo, {"Via Base": [uid_linha_base]})

        # Redo reaplica a confluência integralmente
        self.undo_stack.redo()
        self.assertEqual(len(self.mapa.pontos_de_interesse), 3)
        refs_apos_redo = self._obter_mapa_referencias_por_nome()
        self.assertEqual(len(refs_apos_redo["Via Base"]), 2)
        self.assertEqual(len(refs_apos_redo["Variante Esquerda"]), 2)
        self.assertEqual(refs_apos_redo["Via Base"][1], refs_apos_redo["Variante Esquerda"][1])

    def test_confluir_rota_em_tracado_fatiamento_em_curva_e_rota_existente(self):
        """[TDD] Confluência em ponto de curva fatia segmento e vincula escalada pré-existente."""
        from editor.core.topologia_trajeto import (
            Ponto2D,
            ResultadoSnap,
            TipoSnap,
            descobrir_caminhos_confluencia,
        )

        setor = self.croqui.setores_ou_grupos[0].setor.conteudo
        esc_existente = setor.escaladas.add(uid="esc_existente_123")
        esc_existente.boulder.nome = "Boulder Pre-Existente"

        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        dados_base = {"nome": "Via Principal", "tipo": "boulder", "nova": True}
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy,
            setor_proxy,
            dados_base,
            [(100.0, 500.0), (100.0, 100.0)],
        )
        uid_linha_base = self.mapa.pontos_de_interesse[0].uid

        snap = ResultadoSnap(
            tipo=TipoSnap.CURVA,
            coordenada=Ponto2D(100.0, 300.0),
            id_linha=uid_linha_base,
            indice_segmento=0,
        )
        analise = descobrir_caminhos_confluencia(
            snap=snap,
            linhas=self.msg_mapa_proxy.pontos_de_interesse,
            referencias=self.msg_mapa_proxy.referencias,
        )
        self.assertEqual(len(analise.opcoes), 1)

        dados_vinc = {"nome": "Boulder Pre-Existente", "tipo": "boulder", "nova": False}
        self.controller.confluir_rota_em_tracado(
            msg_mapa_proxy=self.msg_mapa_proxy,
            msg_setor_proxy=setor_proxy,
            dados_rota=dados_vinc,
            pontos_trajeto=[(40.0, 500.0), (100.0, 300.0)],
            snap=snap,
            opcao=analise.opcoes[0],
        )

        refs = self._obter_mapa_referencias_por_nome()
        self.assertEqual(len(refs["Via Principal"]), 2)
        self.assertEqual(len(refs["Boulder Pre-Existente"]), 2)
        self.assertEqual(refs["Via Principal"][1], refs["Boulder Pre-Existente"][1])

    def test_confluir_rota_em_tracado_juncao_existente_sem_refatiar(self):
        """[TDD] Confluência em junção existente (requer_fatiamento=False) reaproveita sublinha subsequente."""
        from editor.core.topologia_trajeto import (
            Ponto2D,
            ResultadoSnap,
            TipoSnap,
            descobrir_caminhos_confluencia,
        )

        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        self.controller.adicionar_linha(
            self.msg_mapa_proxy,
            id_linha="sub_1",
            nos=[
                {"x": 100, "y": 500, "tipo": 1, "rotulo": "1"},
                {"x": 100, "y": 300, "tipo": 0, "rotulo": ""},
            ],
        )
        self.controller.adicionar_linha(
            self.msg_mapa_proxy,
            id_linha="sub_2",
            nos=[
                {"x": 100, "y": 300, "tipo": 0, "rotulo": ""},
                {"x": 100, "y": 100, "tipo": 2, "rotulo": "A"},
            ],
        )
        setor = self.croqui.setores_ou_grupos[0].setor.conteudo
        esc1 = setor.escaladas.add(uid="uid_v1")
        esc1.boulder.nome = "Via 1"
        self.controller.adicionar_referencia(
            self.msg_mapa_proxy,
            croqui_pb2.Mapa.Referencia(alvo_uid="uid_v1", pontos_uids=["sub_1", "sub_2"]),
        )

        snap = ResultadoSnap(
            tipo=TipoSnap.NO,
            coordenada=Ponto2D(100.0, 300.0),
            id_linha="sub_1",
            indice_no=1,
        )
        analise = descobrir_caminhos_confluencia(
            snap=snap,
            linhas=self.msg_mapa_proxy.pontos_de_interesse,
            referencias=self.msg_mapa_proxy.referencias,
            nomes_por_uid={"uid_v1": "Via 1"},
        )
        self.assertEqual(len(analise.opcoes), 1)
        self.assertFalse(analise.opcoes[0].requer_fatiamento)

        dados_nova = {"nome": "Via 2", "tipo": "boulder", "nova": True}
        self.controller.confluir_rota_em_tracado(
            msg_mapa_proxy=self.msg_mapa_proxy,
            msg_setor_proxy=setor_proxy,
            dados_rota=dados_nova,
            pontos_trajeto=[(30.0, 500.0)],
            snap=snap,
            opcao=analise.opcoes[0],
        )

        # Não refatiou sub_1 nem sub_2: apenas adicionou 1 linha exclusiva para Via 2 (total 3 POIs)
        self.assertEqual(len(self.mapa.pontos_de_interesse), 3)
        refs = self._obter_mapa_referencias_por_nome()
        self.assertEqual(refs["Via 1"], ["sub_1", "sub_2"])
        self.assertEqual(refs["Via 2"][1], "sub_2")

    def test_confluir_rota_em_tracado_direto_no_topo_final(self):
        """[TDD] Confluência direta no topo final (opcao=None) encerra no mesmo topo sem fatiar."""
        from editor.core.topologia_trajeto import Ponto2D, ResultadoSnap, TipoSnap

        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        self.controller.adicionar_rota_com_tracado(
            self.msg_mapa_proxy,
            setor_proxy,
            {"nome": "Via Direita", "tipo": "boulder", "nova": True},
            [(100.0, 500.0), (100.0, 100.0)],
        )
        self.controller.alterar_tipo_no(
            self.msg_mapa_proxy, 0, 1, croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA
        )
        uid_base = self.mapa.pontos_de_interesse[0].uid

        snap_topo = ResultadoSnap(
            tipo=TipoSnap.NO,
            coordenada=Ponto2D(100.0, 100.0),
            id_linha=uid_base,
            indice_no=1,
        )
        self.controller.confluir_rota_em_tracado(
            msg_mapa_proxy=self.msg_mapa_proxy,
            msg_setor_proxy=setor_proxy,
            dados_rota={"nome": "Via Esquerda", "tipo": "boulder", "nova": True},
            pontos_trajeto=[(20.0, 500.0)],
            snap=snap_topo,
            opcao=None,
        )

        self.assertEqual(len(self.mapa.pontos_de_interesse), 2)
        # A linha base preserva seu TOP_PARADA original sem ser sobrescrita por FIM_TOP 'A'
        self.assertEqual(
            self.mapa.pontos_de_interesse[0].linha.conteudo.nos[-1].tipo,
            croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA,
        )
        self.assertEqual(self.mapa.pontos_de_interesse[0].linha.conteudo.nos[-1].rotulo, "")
        self.assertEqual(
            self.mapa.pontos_de_interesse[1].linha.conteudo.nos[-1].tipo,
            croqui_pb2.NoTrajeto.TipoNo.PASSAGEM,
        )

    def test_confluir_rota_em_tracado_linha_alvo_inexistente_dispara_erro(self):
        """[TDD] Passar snap apontando para linha inexistente dispara ValueError."""
        from editor.core.topologia_trajeto import Ponto2D, ResultadoSnap, TipoSnap

        setor_proxy = self.model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
        snap_invalido = ResultadoSnap(
            tipo=TipoSnap.NO,
            coordenada=Ponto2D(100.0, 100.0),
            id_linha="uid_inexistente",
            indice_no=1,
        )
        with self.assertRaises(ValueError):
            self.controller.confluir_rota_em_tracado(
                msg_mapa_proxy=self.msg_mapa_proxy,
                msg_setor_proxy=setor_proxy,
                dados_rota={"nome": "Via Erro", "tipo": "boulder", "nova": True},
                pontos_trajeto=[(10.0, 500.0)],
                snap=snap_invalido,
                opcao=None,
            )

    def test_substituir_imagem_mapa_atualiza_dimensoes_e_reescala_pois(self):
        """[TDD] Valida que substituir_imagem_mapa no MapasController atualiza dimensões e POIs atomicamente."""
        self.mapa.caminho_imagem_mapa = "imagens/setor_p1.webp"
        self.mapa.largura_mapa = 800
        self.mapa.altura_mapa = 600
        poi = self.mapa.pontos_de_interesse.add(uid="p1", rotulo="1")
        poi.circulo.x = 400
        poi.circulo.y = 300
        poi.circulo.raio = 16
        self.model.definir_imagem_memoria("imagens/setor_p1.webp", b"webp_original")

        self.controller.substituir_imagem_mapa(
            msg_mapa_proxy=self.msg_mapa_proxy,
            caminho_relativo_novo="imagens/setor_p1.webp",
            bytes_novo=b"webp_novo",
            largura_nova=1600,
            altura_nova=1200,
            reescalar_pois=True,
        )

        self.assertEqual(self.undo_stack.count(), 1)
        self.assertEqual(self.mapa.largura_mapa, 1600)
        self.assertEqual(self.mapa.altura_mapa, 1200)
        self.assertEqual(self.mapa.pontos_de_interesse[0].circulo.x, 800)
        self.assertEqual(self.mapa.pontos_de_interesse[0].circulo.y, 600)
        self.assertEqual(self.mapa.pontos_de_interesse[0].circulo.raio, 32)
        self.assertEqual(
            self.model.obter_bytes_imagem("imagens/setor_p1.webp"),
            b"webp_novo",
        )

        self.undo_stack.undo()
        self.assertEqual(self.mapa.largura_mapa, 800)
        self.assertEqual(self.mapa.altura_mapa, 600)
        self.assertEqual(self.mapa.pontos_de_interesse[0].circulo.x, 400)
        self.assertEqual(self.mapa.pontos_de_interesse[0].circulo.y, 300)
        self.assertEqual(self.mapa.pontos_de_interesse[0].circulo.raio, 16)
        self.assertEqual(
            self.model.obter_bytes_imagem("imagens/setor_p1.webp"),
            b"webp_original",
        )

    def test_remover_referencia_parcial_total_multiplas_e_undo_redo(self):
        """[TDD] Valida remoção parcial de pontos_uids, remoção total e reversão via Undo/Redo."""
        self.mapa.referencias.add(alvo_uid="uid_via_1", pontos_uids=["poi_a", "poi_b"])
        self.mapa.referencias.add(alvo_uid="uid_via_2", pontos_uids=["poi_c"])
        self.mapa.referencias.add(alvo_uid="uid_via_1", pontos_uids=["poi_d"])

        # 1. Remoção parcial de poi_a em uid_via_1 (poi_d não tem poi_a, então só 1 referência é afetada)
        afetadas_parcial = self.controller.remover_referencia(
            self.msg_mapa_proxy, alvo_uid="uid_via_1", pontos_uids=["poi_a"]
        )
        self.assertEqual(afetadas_parcial, 1)
        self.assertEqual(len(self.mapa.referencias), 3)
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), ["poi_b"])

        self.undo_stack.undo()
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), ["poi_a", "poi_b"])
        self.undo_stack.redo()
        self.assertEqual(list(self.mapa.referencias[0].pontos_uids), ["poi_b"])

        # 2. Remoção parcial que esvazia os pontos_uids de uma referência remove a entrada inteira
        afetadas_esvaziou = self.controller.remover_referencia(
            self.msg_mapa_proxy, alvo_uid="uid_via_2", pontos_uids=["poi_c"]
        )
        self.assertEqual(afetadas_esvaziou, 1)
        self.assertEqual(len(self.mapa.referencias), 2)

        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.referencias), 3)
        self.assertEqual(self.mapa.referencias[1].alvo_uid, "uid_via_2")

        # 3. Remoção total (pontos_uids=None) em múltiplas entradas do mesmo alvo_uid agrupa em CmdMacro
        afetadas_total = self.controller.remover_referencia(
            self.msg_mapa_proxy, alvo_uid="uid_via_1"
        )
        self.assertEqual(afetadas_total, 2)
        self.assertEqual(len(self.mapa.referencias), 1)
        self.assertEqual(self.mapa.referencias[0].alvo_uid, "uid_via_2")

        # Um único undo restaura ambas as referências de uid_via_1
        self.undo_stack.undo()
        self.assertEqual(len(self.mapa.referencias), 3)

        # 4. Alvo inexistente retorna 0 sem empilhar comando
        count_antes = self.undo_stack.count()
        afetadas_zero = self.controller.remover_referencia(
            self.msg_mapa_proxy, alvo_uid="uid_inexistente"
        )
        self.assertEqual(afetadas_zero, 0)
        self.assertEqual(self.undo_stack.count(), count_antes)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import tempfile
import unittest
from pathlib import Path
from typing import Any

from PySide6.QtGui import QUndoCommand
from PySide6.QtWidgets import QApplication

import editor.commands.comandos_protobuf as mod_proto
from aresta_api.proto.generated.croqui_pb2 import Croqui
from editor.commands.comandos_protobuf import (
    CmdAdicionarRepeated,
    CmdAlterarCampo,
    CmdMacro,
    CmdRemoverRepeated,
)
from editor.core.diario import GerenciadorDiario
from editor.core.historico import GerenciadorHistorico
from editor.models.croqui_model import CroquiModel


class ComandoTeste(QUndoCommand):
    def __init__(
        self, estado: dict, valor_antigo: Any, valor_novo: Any, id_merge: int | None = None
    ):
        super().__init__()
        self.estado = estado
        self.valor_antigo = valor_antigo
        self.valor_novo = valor_novo
        self._id_merge = id_merge

    def undo(self) -> None:
        self.estado["valor"] = self.valor_antigo

    def redo(self) -> None:
        self.estado["valor"] = self.valor_novo

    def id(self) -> int:
        return self._id_merge if self._id_merge is not None else -1

    def mergeWith(self, outro: QUndoCommand) -> bool:
        if isinstance(outro, ComandoTeste) and self.id() != -1 and self.id() == outro.id():
            self.valor_novo = outro.valor_novo
            return True
        return False

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        return {
            "classe": "ComandoTeste",
            "valor_antigo": self.valor_antigo,
            "valor_novo": self.valor_novo,
            "id_merge": self._id_merge,
        }


class DiarioEspiao(GerenciadorDiario):
    """Subclasse determinística sem mock para rastrear chamadas de persistência."""

    def __init__(self, pasta_croqui: Path):
        super().__init__(pasta_croqui)
        self.chamadas_substituir: int = 0
        self.chamadas_gravar: int = 0
        self.ultimos_comandos_substituidos: list[Any] = []

    def substituir_comandos_pendentes(self, comandos: list[Any]) -> None:
        self.chamadas_substituir += 1
        self.ultimos_comandos_substituidos = list(comandos)
        super().substituir_comandos_pendentes(comandos)

    def gravar_comando_pendente(self, comando: Any) -> None:
        self.chamadas_gravar += 1
        super().gravar_comando_pendente(comando)


class TestGerenciadorHistorico(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if not cls.app:
            cls.app = QApplication([])

    def test_fluxo_basico_undo_redo(self):
        gerenciador = GerenciadorHistorico()
        estado = {"valor": 0}

        cmd = ComandoTeste(estado, 0, 10)
        gerenciador.executar(cmd)
        self.assertEqual(estado["valor"], 10)

        gerenciador.desfazer()
        self.assertEqual(estado["valor"], 0)

        gerenciador.refazer()
        self.assertEqual(estado["valor"], 10)

    def test_atalho_push_e_getattr_pilha(self):
        gerenciador = GerenciadorHistorico()
        estado = {"valor": 0}
        cmd = ComandoTeste(estado, 0, 15)

        gerenciador.push(cmd)
        self.assertEqual(estado["valor"], 15)
        self.assertEqual(gerenciador.count(), 1)
        self.assertTrue(gerenciador.canUndo())

    def test_definir_e_obter_gerenciador_diario(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pasta = Path(tmpdir)
            diario1 = GerenciadorDiario(pasta / "d1")
            diario2 = GerenciadorDiario(pasta / "d2")

            gerenciador = GerenciadorHistorico(diario=diario1)
            self.assertIs(gerenciador.obter_gerenciador_diario(), diario1)
            self.assertEqual(diario1._hook_flush, gerenciador.flush_diario_pendente)

            gerenciador.definir_gerenciador_diario(diario2)
            self.assertIs(gerenciador.obter_gerenciador_diario(), diario2)
            self.assertIsNone(diario1._hook_flush)
            self.assertEqual(diario2._hook_flush, gerenciador.flush_diario_pendente)

    def test_merge_de_comandos(self):
        gerenciador = GerenciadorHistorico()
        estado = {"valor": 0}

        cmd1 = ComandoTeste(estado, 0, 5, id_merge=42)
        cmd2 = ComandoTeste(estado, 5, 10, id_merge=42)

        gerenciador.executar(cmd1)
        self.assertEqual(estado["valor"], 5)

        gerenciador.executar(cmd2)
        self.assertEqual(estado["valor"], 10)

        self.assertEqual(gerenciador.count(), 1)
        gerenciador.desfazer()
        self.assertEqual(estado["valor"], 0)

        gerenciador.refazer()
        self.assertEqual(estado["valor"], 10)

    def test_merge_comandos_preserva_cache_diario(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            diario = GerenciadorDiario(Path(tmpdir))
            cmd_salvo = {
                "classe": "CmdAlterarCampo",
                "caminho_msg": "",
                "campo_nome": "nome",
                "valor_novo": "V1",
            }
            diario.gravar_comando_pendente(cmd_salvo)
            diario.consolidar_salvamento()
            diario.exportar_diario_anonimizado()

            gerenciador = GerenciadorHistorico(diario=diario)
            estado = {"valor": 0}

            leituras_disco = []
            orig_ler_salvo = diario.ler_diario_salvo

            def spy_ler():
                leituras_disco.append(True)
                return orig_ler_salvo()

            diario.ler_diario_salvo = spy_ler

            cmd1 = ComandoTeste(estado, 0, 5, id_merge=101)
            cmd2 = ComandoTeste(estado, 5, 10, id_merge=101)

            gerenciador.executar(cmd1)
            gerenciador.executar(cmd2)

            diario.exportar_diario_anonimizado()
            self.assertEqual(len(leituras_disco), 0)

    def test_foco_requisitado_emitido(self):
        gerenciador = GerenciadorHistorico()
        estado = {"valor": 0}

        cmd = ComandoTeste(estado, 0, 10)
        cmd.contexto_ui = "page:mapas/file:teste.md"

        focos_recebidos = []
        gerenciador.sinal_foco_requisitado.connect(focos_recebidos.append)

        gerenciador.executar(cmd)
        self.assertIn("page:mapas/file:teste.md", focos_recebidos)

        focos_recebidos.clear()
        gerenciador.desfazer()
        self.assertIn("page:mapas/file:teste.md", focos_recebidos)

    def test_gerenciador_historico_persiste_no_diario(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)
            gerenciador = GerenciadorHistorico(diario=diario)

            croqui = Croqui(nome="Nome Original")
            model = CroquiModel(croqui)

            cmd = CmdAlterarCampo(model, croqui, "nome", "Nome Alterado")
            gerenciador.executar(cmd)

            self.assertTrue(diario.tem_alteracoes_pendentes())
            comandos_lidos = diario.ler_diario_pendente()
            self.assertEqual(len(comandos_lidos), 1)
            self.assertEqual(comandos_lidos[0]["classe"], "CmdAlterarCampo")
            self.assertEqual(comandos_lidos[0]["valor_novo"], "Nome Alterado")

    def test_gerenciador_historico_restaurar_do_diario(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)

            cmd1_dict = {
                "classe": "CmdAlterarCampo",
                "caminho_msg": "",
                "campo_nome": "nome",
                "valor_antigo": "Inicial",
                "valor_novo": "Intermediario",
                "context_path": None,
            }
            cmd2_dict = {
                "classe": "CmdAlterarCampo",
                "caminho_msg": "",
                "campo_nome": "nome",
                "valor_antigo": "Intermediario",
                "valor_novo": "Final",
                "context_path": None,
            }
            diario.gravar_comando_pendente(cmd1_dict)
            diario.gravar_comando_pendente(cmd2_dict)

            croqui = Croqui(nome="Inicial")
            model = CroquiModel(croqui)
            gerenciador = GerenciadorHistorico()

            restaurados = gerenciador.restaurar_do_diario(model, diario)
            self.assertEqual(restaurados, 2)
            self.assertEqual(croqui.nome, "Final")

            self.assertTrue(gerenciador.obter_pilha().canUndo())
            gerenciador.desfazer()
            self.assertEqual(croqui.nome, "Intermediario")
            gerenciador.desfazer()
            self.assertEqual(croqui.nome, "Inicial")

    def test_restaurar_do_diario_sem_comandos_retorna_zero(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)
            croqui = Croqui(nome="Sem Mudancas")
            model = CroquiModel(croqui)
            gerenciador = GerenciadorHistorico()

            total = gerenciador.restaurar_do_diario(model, diario)
            self.assertEqual(total, 0)
            self.assertIs(gerenciador.obter_gerenciador_diario(), diario)

    def test_gerenciador_historico_carregar_diario_salvo(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)

            diario.gravar_comando_pendente(
                {
                    "classe": "CmdAlterarCampo",
                    "caminho_msg": "",
                    "campo_nome": "nome",
                    "valor_antigo": "Inicial",
                    "valor_novo": "Passo 1",
                    "context_path": None,
                }
            )
            diario.gravar_comando_pendente(
                {
                    "classe": "CmdAlterarCampo",
                    "caminho_msg": "",
                    "campo_nome": "nome",
                    "valor_antigo": "Passo 1",
                    "valor_novo": "Passo 2",
                    "context_path": None,
                }
            )
            diario.consolidar_salvamento()

            croqui = Croqui(nome="Passo 2")
            model = CroquiModel(croqui)
            gerenciador = GerenciadorHistorico()

            carregados = gerenciador.carregar_diario_salvo(model, diario)
            self.assertEqual(carregados, 2)
            self.assertEqual(croqui.nome, "Passo 2")
            self.assertTrue(gerenciador.obter_pilha().isClean())
            self.assertTrue(gerenciador.obter_pilha().canUndo())

            gerenciador.desfazer()
            self.assertEqual(croqui.nome, "Passo 1")
            self.assertFalse(gerenciador.obter_pilha().isClean())

            gerenciador.desfazer()
            self.assertEqual(croqui.nome, "Inicial")

            gerenciador.refazer()
            self.assertEqual(croqui.nome, "Passo 1")

            gerenciador.refazer()
            self.assertEqual(croqui.nome, "Passo 2")
            self.assertTrue(gerenciador.obter_pilha().isClean())

    def test_carregar_diario_salvo_vazio_retorna_zero(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)
            croqui = Croqui()
            model = CroquiModel(croqui)
            gerenciador = GerenciadorHistorico()

            total = gerenciador.carregar_diario_salvo(model, diario)
            self.assertEqual(total, 0)

    def test_carregar_diario_salvo_comando_sem_armar_silencioso(self):
        class ComandoSimplesSemArmar(QUndoCommand):
            def __init__(self):
                super().__init__()
                self.execucoes_redo = 0

            def redo(self):
                if getattr(self, "_ignorar_primeiro_redo", False):
                    self._ignorar_primeiro_redo = False
                    return
                self.execucoes_redo += 1

            def undo(self):
                pass

        class DiarioComandoSimples:
            def ler_diario_salvo(self):
                return [{"classe": "FakeCmd"}]

        class ModelComandoSimples:
            pass

        gerenciador = GerenciadorHistorico()
        orig_deserializar = mod_proto.deserializar_comando
        try:
            mod_proto.deserializar_comando = lambda d, m: ComandoSimplesSemArmar()
            total = gerenciador.carregar_diario_salvo(ModelComandoSimples(), DiarioComandoSimples())
            self.assertEqual(total, 1)
        finally:
            mod_proto.deserializar_comando = orig_deserializar

    def test_gerenciador_historico_restaurar_pendente_com_merge_keystrokes_e_undo_imediato(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)

            croqui1 = Croqui(nome="Inicial")
            model1 = CroquiModel(croqui1)
            gerenciador1 = GerenciadorHistorico(diario=diario)

            palavras = ["N", "No", "Nom", "Nome", "Nome Final"]
            for p in palavras:
                cmd = CmdAlterarCampo(model1, croqui1, "nome", p, session_id="digitacao_nome")
                gerenciador1.executar(cmd)

            self.assertEqual(gerenciador1.obter_pilha().count(), 1)
            self.assertEqual(croqui1.nome, "Nome Final")

            self.assertTrue(diario.tem_alteracoes_pendentes())
            comandos_gravados = diario.ler_diario_pendente()
            self.assertEqual(len(comandos_gravados), 1)
            self.assertEqual(comandos_gravados[0]["valor_antigo"], "Inicial")
            self.assertEqual(comandos_gravados[0]["valor_novo"], "Nome Final")

            croqui2 = Croqui(nome="Inicial")
            model2 = CroquiModel(croqui2)
            gerenciador2 = GerenciadorHistorico()

            gerenciador2.restaurar_do_diario(model2, diario)

            self.assertEqual(croqui2.nome, "Nome Final")
            self.assertEqual(gerenciador2.obter_pilha().count(), 1)

            gerenciador2.desfazer()
            self.assertEqual(croqui2.nome, "Inicial")

            gerenciador2.refazer()
            self.assertEqual(croqui2.nome, "Nome Final")

    def test_restaurar_do_diario_ignora_comando_orfa_ou_corrompido(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)

            croqui_orig = Croqui(nome="Original")
            croqui_orig.creditos.append("Credito 1")
            model_orig = CroquiModel(croqui_orig)

            cmd1 = CmdAlterarCampo(model_orig, croqui_orig, "nome", "Passo 1")
            diario.gravar_comando_pendente(cmd1)

            cmd_orfa = {
                "classe": "CmdAdicionarRepeated",
                "caminho_msg": "",
                "campo_nome": "pontos_de_interesse_inexistentes",
                "index": 0,
                "valor": {},
                "context_path": None,
            }
            diario.gravar_comando_pendente(cmd_orfa)

            cmd3 = CmdAlterarCampo(model_orig, croqui_orig, "nome", "Passo 2")
            diario.gravar_comando_pendente(cmd3)

            croqui_novo = Croqui(nome="Original")
            croqui_novo.creditos.append("Credito 1")
            model_novo = CroquiModel(croqui_novo)
            gerenciador = GerenciadorHistorico()

            total_restaurados = gerenciador.restaurar_do_diario(model_novo, diario)
            self.assertEqual(total_restaurados, 2)
            self.assertEqual(croqui_novo.nome, "Passo 2")

    def test_carregar_comandos_salvos_ignora_comando_corrompido(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)

            croqui_orig = Croqui(nome="Original")
            model_orig = CroquiModel(croqui_orig)

            cmd1 = CmdAlterarCampo(model_orig, croqui_orig, "nome", "Passo 1")
            diario.gravar_comando_pendente(cmd1)

            cmd_invalido = {
                "classe": "CmdAlterarCampo",
                "caminho_msg": "",
                "campo_nome": "nome",
                "valor_antigo": "A",
                "valor_novo": {"__tipo_protobuf__": "TipoProtobufCorrompido", "__bytes__": b""},
            }
            diario.gravar_comando_pendente(cmd_invalido)

            cmd3 = CmdAlterarCampo(model_orig, croqui_orig, "nome", "Passo 2")
            diario.gravar_comando_pendente(cmd3)

            diario.consolidar_salvamento()

            croqui_novo = Croqui(nome="Passo 2")
            model_novo = CroquiModel(croqui_novo)
            gerenciador = GerenciadorHistorico()

            total_carregados = gerenciador.carregar_diario_salvo(model_novo, diario)
            self.assertEqual(total_carregados, 2)

    def test_replay_diario_trata_excecao_generica_inesperada(self):
        with tempfile.TemporaryDirectory() as temp_dir1:
            pasta_croqui1 = Path(temp_dir1)
            diario1 = GerenciadorDiario(pasta_croqui1)
            diario1.gravar_comando_pendente({"classe": "CmdParaErro"})

            gerenciador1 = GerenciadorHistorico()
            model1 = CroquiModel(Croqui())

            def falhar_deserializar(dados, m):
                raise RuntimeError("Erro inesperado simulado")

            orig = mod_proto.deserializar_comando
            try:
                mod_proto.deserializar_comando = falhar_deserializar
                with self.assertLogs("aresta_editor.historico", level="ERROR") as cm_err:
                    res_pendente = gerenciador1.restaurar_do_diario(model1, diario1)
                    self.assertEqual(res_pendente, 0)
                self.assertTrue(
                    any("Erro inesperado ao restaurar comando" in l for l in cm_err.output)
                )
            finally:
                mod_proto.deserializar_comando = orig

        with tempfile.TemporaryDirectory() as temp_dir2:
            pasta_croqui2 = Path(temp_dir2)
            diario2 = GerenciadorDiario(pasta_croqui2)
            diario2.gravar_comando_pendente({"classe": "CmdParaErro"})
            diario2.consolidar_salvamento()

            gerenciador2 = GerenciadorHistorico()
            model2 = CroquiModel(Croqui())

            try:
                mod_proto.deserializar_comando = falhar_deserializar
                with self.assertLogs("aresta_editor.historico", level="ERROR") as cm_err_salvo:
                    res_salvo = gerenciador2.carregar_diario_salvo(model2, diario2)
                    self.assertEqual(res_salvo, 0)
                self.assertTrue(
                    any(
                        "Erro inesperado ao deserializar comando salvo" in l
                        for l in cm_err_salvo.output
                    )
                )
            finally:
                mod_proto.deserializar_comando = orig

    def test_carregar_diario_salvo_e_restaurar_tratam_index_error_como_warning(self):
        cmd_corrompido = {
            "classe": "CmdTesteIndexError",
            "caminho_msg": "",
        }

        def deserializar_index_error(dados, m):
            raise IndexError("Índice de lista fora de alcance")

        orig = mod_proto.deserializar_comando
        try:
            mod_proto.deserializar_comando = deserializar_index_error

            with tempfile.TemporaryDirectory() as temp_dir1:
                pasta_croqui1 = Path(temp_dir1)
                diario1 = GerenciadorDiario(pasta_croqui1)
                diario1.gravar_comando_pendente(cmd_corrompido)

                gerenciador1 = GerenciadorHistorico()
                model1 = CroquiModel(Croqui())

                with self.assertLogs("aresta_editor.historico", level="WARNING") as cm_warn:
                    total = gerenciador1.restaurar_do_diario(model1, diario1)
                    self.assertEqual(total, 0)
                self.assertTrue(
                    any(
                        "Comando corrompido ou órfão descartado do diário pendente" in l
                        for l in cm_warn.output
                    )
                )

            with tempfile.TemporaryDirectory() as temp_dir2:
                pasta_croqui2 = Path(temp_dir2)
                diario2 = GerenciadorDiario(pasta_croqui2)
                diario2.gravar_comando_pendente(cmd_corrompido)
                diario2.consolidar_salvamento()

                gerenciador2 = GerenciadorHistorico()
                model2 = CroquiModel(Croqui())

                with self.assertLogs("aresta_editor.historico", level="WARNING") as cm_warn_salvo:
                    total_salvo = gerenciador2.carregar_diario_salvo(model2, diario2)
                    self.assertEqual(total_salvo, 0)
                self.assertTrue(
                    any(
                        "Comando corrompido ou órfão descartado do diário salvo" in l
                        for l in cm_warn_salvo.output
                    )
                )
        finally:
            mod_proto.deserializar_comando = orig

    def test_sincronizar_diario_pendente_com_debounce(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = DiarioEspiao(pasta_croqui)

            gerenciador = GerenciadorHistorico(diario=diario)
            self.assertEqual(gerenciador.intervalo_debounce_ms, 300)

            estado = {"valor": 0}
            cmd1 = ComandoTeste(estado, 0, 5, id_merge=42)
            cmd2 = ComandoTeste(estado, 5, 10, id_merge=42)
            cmd3 = ComandoTeste(estado, 10, 15, id_merge=42)

            gerenciador.executar(cmd1)
            self.assertEqual(diario.chamadas_substituir, 0)

            gerenciador.executar(cmd2)
            self.assertEqual(diario.chamadas_substituir, 0)
            self.assertTrue(gerenciador._timer_sincronizacao.isActive())

            gerenciador.executar(cmd3)
            self.assertEqual(diario.chamadas_substituir, 0)
            self.assertTrue(gerenciador._timer_sincronizacao.isActive())

            gerenciador.flush_diario_pendente()
            self.assertEqual(diario.chamadas_substituir, 1)
            self.assertFalse(gerenciador._timer_sincronizacao.isActive())

    def test_comando_novo_nao_mesclado_faz_flush_antes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = DiarioEspiao(pasta_croqui)

            gerenciador = GerenciadorHistorico(diario=diario)

            estado = {"valor": 0}
            cmd1 = ComandoTeste(estado, 0, 5, id_merge=42)
            cmd2 = ComandoTeste(estado, 5, 10, id_merge=42)
            cmd_novo = ComandoTeste(estado, 10, 20, id_merge=None)

            gerenciador.executar(cmd1)
            gerenciador.executar(cmd2)
            self.assertTrue(gerenciador._timer_sincronizacao.isActive())
            self.assertEqual(diario.chamadas_substituir, 0)

            gerenciador.executar(cmd_novo)
            self.assertEqual(diario.chamadas_substituir, 1)
            self.assertFalse(gerenciador._timer_sincronizacao.isActive())
            self.assertEqual(diario.chamadas_gravar, 2)

    def test_debounce_zero_sincroniza_imediatamente(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = DiarioEspiao(pasta_croqui)

            gerenciador = GerenciadorHistorico(diario=diario)
            gerenciador.intervalo_debounce_ms = 0

            estado = {"valor": 0}
            cmd1 = ComandoTeste(estado, 0, 5, id_merge=42)
            cmd2 = ComandoTeste(estado, 5, 10, id_merge=42)

            gerenciador.executar(cmd1)
            gerenciador.executar(cmd2)

            self.assertEqual(diario.chamadas_substituir, 1)
            self.assertFalse(gerenciador._timer_sincronizacao.isActive())

    def test_sincronizar_sem_diario_retorna_imediatamente(self):
        gerenciador = GerenciadorHistorico(diario=None)
        estado = {"valor": 0}
        gerenciador.executar(ComandoTeste(estado, 0, 5, id_merge=42))
        gerenciador.executar(ComandoTeste(estado, 5, 10, id_merge=42))
        gerenciador.flush_diario_pendente()
        gerenciador.desfazer()
        gerenciador.refazer()
        self.assertEqual(estado["valor"], 10)

    def test_desfazer_e_refazer_fazem_flush_diario(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = DiarioEspiao(pasta_croqui)

            gerenciador = GerenciadorHistorico(diario=diario)

            estado = {"valor": 0}
            cmd1 = ComandoTeste(estado, 0, 5, id_merge=42)
            cmd2 = ComandoTeste(estado, 5, 10, id_merge=42)

            gerenciador.executar(cmd1)
            gerenciador.executar(cmd2)
            self.assertTrue(gerenciador._timer_sincronizacao.isActive())

            gerenciador.desfazer()
            self.assertFalse(gerenciador._timer_sincronizacao.isActive())
            self.assertGreaterEqual(diario.chamadas_substituir, 1)

            gerenciador.refazer()
            self.assertGreaterEqual(diario.chamadas_substituir, 2)

    def test_limpar_para_timer_debounce(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)
            gerenciador = GerenciadorHistorico(diario=diario)

            estado = {"valor": 0}
            cmd1 = ComandoTeste(estado, 0, 5, id_merge=42)
            cmd2 = ComandoTeste(estado, 5, 10, id_merge=42)

            gerenciador.executar(cmd1)
            gerenciador.executar(cmd2)
            self.assertTrue(gerenciador._timer_sincronizacao.isActive())

            gerenciador.limpar()
            self.assertFalse(gerenciador._timer_sincronizacao.isActive())
            self.assertEqual(gerenciador.count(), 0)

    def test_carregar_diario_salvo_silencia_sinais_ui(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)

            croqui_orig = Croqui(nome="Original")
            model_orig = CroquiModel(croqui_orig)

            cmd1 = CmdAlterarCampo(model_orig, croqui_orig, "nome", "Passo 1")
            cmd2 = CmdAlterarCampo(model_orig, croqui_orig, "nome", "Passo 2")
            diario.gravar_comando_pendente(cmd1)
            diario.gravar_comando_pendente(cmd2)
            diario.consolidar_salvamento()

            croqui_novo = Croqui(nome="Passo 2")
            model_novo = CroquiModel(croqui_novo)
            gerenciador = GerenciadorHistorico()

            sinais_emitidos = []
            gerenciador.sinal_campo_alterado.connect(
                lambda *args: sinais_emitidos.append(("campo", args))
            )
            gerenciador.sinal_item_adicionado.connect(
                lambda *args: sinais_emitidos.append(("adicionado", args))
            )
            gerenciador.sinal_item_removido.connect(
                lambda *args: sinais_emitidos.append(("removido", args))
            )
            gerenciador.sinal_foco_requisitado.connect(
                lambda *args: sinais_emitidos.append(("foco", args))
            )

            total_carregados = gerenciador.carregar_diario_salvo(model_novo, diario)

            self.assertEqual(total_carregados, 2)
            self.assertEqual(gerenciador.count(), 2)
            self.assertEqual(len(sinais_emitidos), 0)

    def test_despachar_sinal_descarta_comando_sem_mensagem_alvo(self):
        croqui = Croqui()
        patr = croqui.patrocinadores.add(nome="Apoiador")
        model = CroquiModel(croqui)
        gerenciador = GerenciadorHistorico()

        sinais_emitidos = []
        gerenciador.sinal_campo_alterado.connect(
            lambda *args: sinais_emitidos.append(("campo", args))
        )
        gerenciador.sinal_item_adicionado.connect(
            lambda *args: sinais_emitidos.append(("adicionado", args))
        )
        gerenciador.sinal_item_removido.connect(
            lambda *args: sinais_emitidos.append(("removido", args))
        )

        cmd_campo = CmdAlterarCampo(model, patr, "nome", "B")
        cmd_add = CmdAdicionarRepeated(model, croqui, "creditos", 0, "teste")
        cmd_rem = CmdRemoverRepeated(model, croqui, "creditos", 0)

        gerenciador.executar(cmd_campo)
        gerenciador.executar(cmd_add)
        gerenciador.executar(cmd_rem)
        sinais_emitidos.clear()

        # Invalida os alvos dos 3 comandos na pilha e percorre undo/redo pela API pública
        cmd_campo.caminho_msg = "setores_ou_grupos.99.setor"
        cmd_campo._msg_cache = None
        cmd_add.caminho_msg = "setores_ou_grupos.99"
        cmd_add._msg_cache = None
        cmd_rem.caminho_msg = "setores_ou_grupos.99"
        cmd_rem._msg_cache = None

        gerenciador.desfazer()
        gerenciador.desfazer()
        gerenciador.desfazer()
        gerenciador.refazer()
        gerenciador.refazer()
        gerenciador.refazer()

        # Sinal indexChanged apontando para índice sem comando (command(...) is None) é descartado
        gerenciador.limpar()
        gerenciador.obter_pilha().indexChanged.emit(5)
        self.assertEqual(len(sinais_emitidos), 0)

    def test_despachar_sinal_sucesso_todos_comandos_canonicos(self):
        croqui = Croqui(nome="Pico")
        croqui.creditos.append("Autor")
        model = CroquiModel(croqui)
        gerenciador = GerenciadorHistorico()

        sinais_campo = []
        sinais_adicionado = []
        sinais_removido = []
        gerenciador.sinal_campo_alterado.connect(lambda *args: sinais_campo.append(args))
        gerenciador.sinal_item_adicionado.connect(lambda *args: sinais_adicionado.append(args))
        gerenciador.sinal_item_removido.connect(lambda *args: sinais_removido.append(args))

        # 1. CmdAlterarCampo (executar/redo e desfazer/undo)
        cmd_campo = CmdAlterarCampo(model, croqui, "nome", "Novo Pico")
        gerenciador.executar(cmd_campo)
        self.assertEqual(sinais_campo[-1], (id(croqui), "nome", "Novo Pico"))

        gerenciador.desfazer()
        self.assertEqual(sinais_campo[-1], (id(croqui), "nome", "Pico"))

        # 2. CmdAdicionarRepeated (executar e desfazer)
        cmd_add = CmdAdicionarRepeated(model, croqui, "creditos", index=0, valor="Novo Autor")
        gerenciador.executar(cmd_add)
        self.assertEqual(sinais_adicionado[-1], (id(croqui), "creditos", 0))

        gerenciador.desfazer()
        self.assertEqual(sinais_removido[-1], (id(croqui), "creditos", 0))

        # 3. CmdRemoverRepeated (executar e desfazer)
        cmd_rem = CmdRemoverRepeated(model, croqui, "creditos", 0)
        gerenciador.executar(cmd_rem)
        self.assertEqual(sinais_removido[-1], (id(croqui), "creditos", 0))

        gerenciador.desfazer()
        self.assertEqual(sinais_adicionado[-1], (id(croqui), "creditos", 0))

        # 4. CmdMacro com subcomandos (executar e desfazer)
        macro = CmdMacro(
            [
                CmdAlterarCampo(model, croqui, "nome", "Nome Macro 1", valor_antigo="Pico"),
                CmdAlterarCampo(model, croqui, "nome", "Nome Macro 2", valor_antigo="Nome Macro 1"),
            ]
        )
        gerenciador.executar(macro)
        self.assertEqual(sinais_campo[-1], (id(croqui), "nome", "Nome Macro 2"))

        gerenciador.desfazer()
        self.assertEqual(sinais_campo[-1], (id(croqui), "nome", "Pico"))
        self.assertEqual(sinais_campo[-2], (id(croqui), "nome", "Nome Macro 1"))

        # 5. Fallback comando com atributo msg sem resolver_msg
        class CmdComMsgDireta(CmdAlterarCampo):
            resolver_msg = None  # type: ignore[assignment]
            msg = None  # type: ignore[assignment]

            def __init__(self, msg_alvo):
                QUndoCommand.__init__(self, "CmdDireto")
                self.pode_mesclar = False
                self.msg = msg_alvo
                self.campo_nome = "nome"
                self.valor_antigo = "Antigo"
                self.valor_novo = "Novo"

            def redo(self):
                pass

            def undo(self):
                pass

        cmd_direto = CmdComMsgDireta(croqui)
        gerenciador.executar(cmd_direto)
        self.assertEqual(sinais_campo[-1], (id(croqui), "nome", "Novo"))

        # 6. Comando composto nativo do Qt (childCount > 0)
        pai = QUndoCommand()
        _filho = CmdAlterarCampo(model, croqui, "nome", "Filho Qt", parent=pai)
        self.assertEqual(pai.childCount(), 1)
        gerenciador.executar(pai)
        self.assertEqual(sinais_campo[-1], (id(croqui), "nome", "Filho Qt"))

    def test_on_index_changed_sem_diferenca_ou_pausado(self):
        gerenciador = GerenciadorHistorico()
        # Sem diferença no índice: nada faz
        gerenciador.obter_pilha().indexChanged.emit(0)

        # Com gravação pausada
        gerenciador._gravacao_pausada = True
        gerenciador.obter_pilha().indexChanged.emit(5)
        self.assertEqual(gerenciador._ultimo_index, 5)

    def test_slot_on_index_changed_registrado_no_metaobject_e_getattr_protege_privados(self):
        gerenciador = GerenciadorHistorico()
        indice_slot = gerenciador.metaObject().indexOfSlot("_on_index_changed(int)")
        self.assertGreaterEqual(indice_slot, 0)

        with self.assertRaises(AttributeError) as ctx:
            _ = gerenciador._atributo_privado_inexistente
        self.assertIn("GerenciadorHistorico", str(ctx.exception))

    def test_carregar_diario_salvo_com_pontos_de_interesse_e_referencias_mapa_desfazer_refazer(
        self,
    ):
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)

            from aresta_api.proto.generated import croqui_pb2

            croqui = Croqui(nome="Croqui Mapa Histórico")
            sg = croqui.setores_ou_grupos.add()
            setor = sg.setor.conteudo
            setor.uid = "set_hist_mapa"
            mapa = setor.mapas.add(caminho_imagem_mapa="imagens/mapa.webp")

            poi_antigo = croqui_pb2.Mapa.PontoDeInteresse(uid="poi_01", rotulo="1")
            poi_antigo.circulo.x = 10
            poi_antigo.circulo.y = 20
            poi_antigo.circulo.raio = 5

            poi_novo = croqui_pb2.Mapa.PontoDeInteresse(uid="poi_01", rotulo="1A")
            poi_novo.circulo.x = 30
            poi_novo.circulo.y = 40
            poi_novo.circulo.raio = 8

            ref = croqui_pb2.Mapa.Referencia(alvo_uid="esc_01", pontos_uids=["poi_01"])

            # Simula entradas gravadas em diario_salvo.bin (incluindo formato legado com nome curto)
            diario.gravar_comando_pendente(
                {
                    "classe": "CmdAdicionarRepeated",
                    "caminho_msg": "set_hist_mapa.mapas.0",
                    "campo_nome": "pontos_de_interesse",
                    "index": 0,
                    "valor": {
                        "__tipo_protobuf__": "PontoDeInteresse",
                        "__bytes__": poi_antigo.SerializeToString(),
                    },
                    "context_path": None,
                }
            )
            diario.gravar_comando_pendente(
                {
                    "classe": "CmdAlterarCampo",
                    "caminho_msg": "set_hist_mapa.mapas.0",
                    "campo_nome": "pontos_de_interesse.0",
                    "valor_antigo": {
                        "__tipo_protobuf__": "PontoDeInteresse",
                        "__bytes__": poi_antigo.SerializeToString(),
                    },
                    "valor_novo": {
                        "__tipo_protobuf__": "PontoDeInteresse",
                        "__bytes__": poi_novo.SerializeToString(),
                    },
                    "context_path": None,
                }
            )
            diario.gravar_comando_pendente(
                {
                    "classe": "CmdAdicionarRepeated",
                    "caminho_msg": "set_hist_mapa.mapas.0",
                    "campo_nome": "referencias",
                    "index": 0,
                    "valor": {
                        "__tipo_protobuf__": "Referencia",
                        "__bytes__": ref.SerializeToString(),
                    },
                    "context_path": None,
                }
            )
            diario.gravar_comando_pendente(
                {
                    "classe": "CmdRemoverRepeated",
                    "caminho_msg": "set_hist_mapa.mapas.0",
                    "campo_nome": "pontos_de_interesse",
                    "index": 0,
                    "valor_removido": {
                        "__tipo_protobuf__": "PontoDeInteresse",
                        "__bytes__": poi_novo.SerializeToString(),
                    },
                    "imagens_removidas_ram": {},
                    "context_path": None,
                }
            )
            diario.consolidar_salvamento()

            # Estado final consolidado no disco após os 4 comandos: 0 POIs e 1 Referencia
            mapa.referencias.append(ref)
            model = CroquiModel(croqui)
            gerenciador = GerenciadorHistorico()

            carregados = gerenciador.carregar_diario_salvo(model, diario)
            self.assertEqual(carregados, 4)

            # Desfaz CmdRemoverRepeated -> restaura poi_novo sem TypeError no MergeFrom
            gerenciador.desfazer()
            self.assertEqual(len(mapa.pontos_de_interesse), 1)
            self.assertEqual(mapa.pontos_de_interesse[0].rotulo, "1A")

            # Desfaz CmdAdicionarRepeated de referencia
            gerenciador.desfazer()
            self.assertEqual(len(mapa.referencias), 0)

            # Desfaz CmdAlterarCampo de pontos_de_interesse.0 -> volta para poi_antigo
            gerenciador.desfazer()
            self.assertEqual(mapa.pontos_de_interesse[0].rotulo, "1")

            # Desfaz CmdAdicionarRepeated de pontos_de_interesse
            gerenciador.desfazer()
            self.assertEqual(len(mapa.pontos_de_interesse), 0)

    def test_carregar_diario_salvo_ciclo_completo_issue_103_sem_logs_erro_e_com_reversao_total(
        self,
    ):
        """
        Reproduz e valida a correção da Issue #103:
        1. Edita vias por caminho posicional enquanto ainda são via_esportiva;
        2. Altera variante oneof para boulder e remove uma via posterior;
        3. Consolida em diario_salvo.bin e reabre o croqui no estado final consolidado;
        4. Verifica que carregar_diario_salvo não emite NENHUM log ERROR/WARNING e não canoniza na carga;
        5. Executa desfazer() até o início e refazer() até o fim restaurando 100% do estado!
        """
        import logging

        from aresta_api.proto.generated import croqui_pb2
        from editor.core.registro_log import obter_logger

        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)

            # Sessão 1: constrói histórico com caminhos posicionais, troca de oneof e remoção
            croqui_s1 = Croqui(nome="Vale Teste")
            setor_s1 = croqui_s1.setores_ou_grupos.add().setor.conteudo
            setor_s1.uid = "set_issue103_01"
            esc0 = setor_s1.escaladas.add(uid="esc_issue103_00")
            esc0.via_esportiva.nome = "Via 0 Inicial"
            esc1 = setor_s1.escaladas.add(uid="esc_issue103_01")
            esc1.via_esportiva.nome = "Via 1 Inicial"

            model_s1 = CroquiModel(croqui_s1)
            hist_s1 = GerenciadorHistorico(diario=diario)

            # Passo 1: edita via_esportiva com alvo posicional (como reportado na Issue #103)
            diario.gravar_comando_pendente(
                {
                    "classe": "CmdAlterarCampo",
                    "caminho_msg": "setores_ou_grupos.0.setor.conteudo.escaladas.0.via_esportiva",
                    "campo_nome": "nome",
                    "valor_antigo": "Via 0 Inicial",
                    "valor_novo": "Via 0 Editada",
                }
            )
            esc0.via_esportiva.nome = "Via 0 Editada"

            # Passo 2: troca esc0 de via_esportiva para boulder (torna via_esportiva inativa no estado final!)
            cmd_oneof = CmdAlterarCampo(
                model=model_s1,
                alvo="esc_issue103_00",
                campo_nome="boulder",
                valor_novo=croqui_pb2.Boulder(nome="Bloco 0 Convertido"),
            )
            hist_s1.executar(cmd_oneof)

            # Passo 3: remove esc1 (torna escaladas.1 inexistente no estado final!)
            from editor.commands.comandos_protobuf import CmdRemoverRepeated

            cmd_rem = CmdRemoverRepeated(
                model=model_s1,
                alvo=setor_s1,
                campo_nome="escaladas",
                index=1,
            )
            hist_s1.executar(cmd_rem)
            diario.consolidar_salvamento()

            # Sessão 2: abre novo CroquiModel já no estado final pós-salvamento
            croqui_s2 = Croqui()
            croqui_s2.ParseFromString(croqui_s1.SerializeToString())
            model_s2 = CroquiModel(croqui_s2)
            hist_s2 = GerenciadorHistorico()

            registros_erro: list[logging.LogRecord] = []

            class _Capturador(logging.Handler):
                def emit(self, record: logging.LogRecord) -> None:
                    if record.levelno >= logging.WARNING:
                        registros_erro.append(record)

            capturador = _Capturador()
            logger_app = obter_logger()
            logger_app.addHandler(capturador)
            try:
                carregados = hist_s2.carregar_diario_salvo(model_s2, diario)
                self.assertEqual(carregados, 3)
                self.assertEqual(registros_erro, [])

                # Enquanto parado na pilha, o comando 0 mantém seu caminho_msg posicional original
                cmd_passo1 = hist_s2.obter_pilha().command(0)
                self.assertEqual(
                    cmd_passo1.caminho_msg,  # type: ignore[attr-defined]
                    "setores_ou_grupos.0.setor.conteudo.escaladas.0.via_esportiva",
                )

                # Desfaz os 3 passos até o início: zero erros e restauração exata!
                hist_s2.desfazer()  # desfaz remoção de esc1
                self.assertEqual(len(croqui_s2.setores_ou_grupos[0].setor.conteudo.escaladas), 2)

                hist_s2.desfazer()  # desfaz troca oneof boulder -> via_esportiva
                esc0_s2 = croqui_s2.setores_ou_grupos[0].setor.conteudo.escaladas[0]
                self.assertEqual(esc0_s2.WhichOneof("tipo"), "via_esportiva")
                self.assertEqual(esc0_s2.via_esportiva.nome, "Via 0 Editada")

                hist_s2.desfazer()  # desfaz edição de nome e canoniza caminho_msg lazy!
                self.assertEqual(esc0_s2.via_esportiva.nome, "Via 0 Inicial")
                self.assertEqual(
                    cmd_passo1.caminho_msg,  # type: ignore[attr-defined]
                    "esc_issue103_00.via_esportiva",
                )
                self.assertEqual(registros_erro, [])

                # Refaz tudo de volta até o estado final
                hist_s2.refazer()
                hist_s2.refazer()
                hist_s2.refazer()
                self.assertEqual(
                    croqui_s2.SerializeToString(deterministic=True),
                    croqui_s1.SerializeToString(deterministic=True),
                )
                self.assertEqual(registros_erro, [])
            finally:
                logger_app.removeHandler(capturador)

    def test_carregar_diario_salvo_desfazer_abaixo_do_salvo_ramificar_restaurar_e_consolidar(
        self,
    ):
        """
        Valida o ciclo completo quando o usuário desfaz abaixo do índice salvo (diario_salvo.bin),
        cria um novo ramo de edições, recupera a sessão via restaurar_do_diario e consolida o salvamento.
        """
        with tempfile.TemporaryDirectory() as temp_dir:
            pasta_croqui = Path(temp_dir)
            diario = GerenciadorDiario(pasta_croqui)

            # Sessão 1: salva 2 comandos ("Inicial" -> "Passo 1" -> "Passo 2")
            croqui_s1 = Croqui(nome="Inicial")
            model_s1 = CroquiModel(croqui_s1)
            hist_s1 = GerenciadorHistorico(diario=diario)
            hist_s1.intervalo_debounce_ms = 0
            hist_s1.executar(CmdAlterarCampo(model_s1, croqui_s1, "nome", "Passo 1"))
            hist_s1.executar(CmdAlterarCampo(model_s1, croqui_s1, "nome", "Passo 2"))
            diario.consolidar_salvamento()
            hist_s1.registrar_salvamento_concluido(hist_s1.obter_pilha().index())
            self.assertTrue(hist_s1.obter_pilha().isClean())

            # Sessão 2: carrega os 2 salvos, desfaz 1 passo abaixo do salvo e cria novo ramo
            croqui_s2 = Croqui(nome="Passo 2")
            model_s2 = CroquiModel(croqui_s2)
            hist_s2 = GerenciadorHistorico()
            hist_s2.intervalo_debounce_ms = 0
            self.assertEqual(hist_s2.carregar_diario_salvo(model_s2, diario), 2)
            hist_s2.definir_gerenciador_diario(diario)

            hist_s2.desfazer()
            self.assertEqual(croqui_s2.nome, "Passo 1")
            hist_s2.executar(CmdAlterarCampo(model_s2, croqui_s2, "nome", "Ramo Novo"))
            self.assertEqual(croqui_s2.nome, "Ramo Novo")

            # Sessão 3 (crash recovery antes de salvar): disco ainda tem "Passo 2" + diario_salvo + diario_pendente
            croqui_s3 = Croqui(nome="Passo 2")
            model_s3 = CroquiModel(croqui_s3)
            hist_s3 = GerenciadorHistorico()
            hist_s3.intervalo_debounce_ms = 0
            self.assertEqual(hist_s3.carregar_diario_salvo(model_s3, diario), 2)
            self.assertEqual(hist_s3.restaurar_do_diario(model_s3, diario), 1)
            self.assertEqual(croqui_s3.nome, "Ramo Novo")

            # A pilha recuperada deve desfazer exatamente "Ramo Novo" -> "Passo 1" -> "Inicial"
            hist_s3.desfazer()
            self.assertEqual(croqui_s3.nome, "Passo 1")
            hist_s3.desfazer()
            self.assertEqual(croqui_s3.nome, "Inicial")
            hist_s3.refazer()
            hist_s3.refazer()
            self.assertEqual(croqui_s3.nome, "Ramo Novo")

            # Consolidando o salvamento na Sessão 3, diario_salvo passa a conter [Passo 1, Ramo Novo]
            diario.consolidar_salvamento()
            hist_s3.registrar_salvamento_concluido(hist_s3.obter_pilha().index())
            self.assertTrue(hist_s3.obter_pilha().isClean())
            salvos_finais = diario.ler_diario_salvo()
            self.assertEqual([c["valor_novo"] for c in salvos_finais], ["Passo 1", "Ramo Novo"])

    def test_carregar_diario_salvo_vazio_limpa_comandos_orfaos_no_ramo_redo(self):
        """
        Garante que carregar_diario_salvo limpa integralmente a QUndoStack mesmo quando
        diario_salvo.bin está vazio e existem comandos desfeitos no ramo de refazer (Issue #110).
        """
        with tempfile.TemporaryDirectory() as temp_dir:
            diario = GerenciadorDiario(Path(temp_dir))
            croqui_m1 = Croqui(nome="Inicial")
            model_m1 = CroquiModel(croqui_m1)
            hist = GerenciadorHistorico(diario=diario)
            hist.intervalo_debounce_ms = 0

            hist.executar(CmdAlterarCampo(model_m1, croqui_m1, "nome", "Orfao"))
            hist.desfazer()
            self.assertEqual(hist.obter_pilha().count(), 1)
            self.assertTrue(hist.obter_pilha().canRedo())

            croqui_m2 = Croqui(nome="Recarregado")
            model_m2 = CroquiModel(croqui_m2)
            carregados = hist.carregar_diario_salvo(model_m2, diario)

            self.assertEqual(carregados, 0)
            self.assertEqual(hist.obter_pilha().count(), 0)
            self.assertFalse(hist.obter_pilha().canRedo())
            self.assertFalse(hist.obter_pilha().canUndo())

    def test_modo_apenas_pendente_desfazer_abaixo_do_salvo_ramificar_e_restaurar_sem_duplicar(
        self,
    ):
        """
        Valida que em modo apenas_pendente=True (LocalRepoWorkspace), salvar, desfazer abaixo
        do ponto salvo e criar novo ramo grava reversões auto-contidas que restauram o estado
        exato pós-crash sem duplicar itens repeated e sem lançar IndexError no Undo subsequente.
        """
        from aresta_api.proto.generated import beta_pb2

        with tempfile.TemporaryDirectory() as temp_dir:
            diario = GerenciadorDiario(Path(temp_dir), apenas_pendente=True)

            def _criar_croqui_com_via(nome_croqui: str, urls_betas: list[str]) -> Croqui:
                c = Croqui(nome=nome_croqui)
                sg = c.setores_ou_grupos.add()
                sg.setor.conteudo.uid = "setor1uid00001"
                sg.setor.conteudo.nome = "Setor"
                esc = sg.setor.conteudo.escaladas.add(uid="via1uid0000001")
                esc.via_esportiva.nome = "Aresta Clássica"
                for u in urls_betas:
                    esc.betas.add(url=u, titulo="Beta", fonte=beta_pb2.FonteMidia.YOUTUBE)
                return c

            # Sessão 1: adiciona beta_1 e altera nome, depois salva em apenas_pendente=True
            croqui_s1 = _criar_croqui_com_via("Inicial", [])
            model_s1 = CroquiModel(croqui_s1)
            hist_s1 = GerenciadorHistorico(diario=diario)
            hist_s1.intervalo_debounce_ms = 0

            via_s1 = croqui_s1.setores_ou_grupos[0].setor.conteudo.escaladas[0]
            beta_1 = beta_pb2.MidiaBeta(
                url="https://youtube.com/watch?v=1",
                titulo="Beta 1",
                fonte=beta_pb2.FonteMidia.YOUTUBE,
            )
            hist_s1.executar(CmdAdicionarRepeated(model_s1, "via1uid0000001", "betas", 0, beta_1))
            hist_s1.executar(CmdAlterarCampo(model_s1, croqui_s1, "nome", "Salvo"))
            diario.consolidar_salvamento()
            hist_s1.registrar_salvamento_concluido(hist_s1.obter_pilha().index())
            self.assertFalse(diario.caminho_salvo.exists())
            self.assertFalse(diario.tem_alteracoes_pendentes())

            # Desfaz os 2 comandos salvos e empilha beta_2 em um novo ramo antes de encerramento abrupto
            hist_s1.desfazer()
            hist_s1.desfazer()
            self.assertEqual(len(via_s1.betas), 0)
            self.assertEqual(croqui_s1.nome, "Inicial")

            beta_2 = beta_pb2.MidiaBeta(
                url="https://youtube.com/watch?v=2",
                titulo="Beta 2",
                fonte=beta_pb2.FonteMidia.YOUTUBE,
            )
            hist_s1.executar(CmdAdicionarRepeated(model_s1, "via1uid0000001", "betas", 0, beta_2))
            self.assertTrue(diario.tem_alteracoes_pendentes())

            # Sessão 2 (recuperação): disco ainda está no estado salvo ("Salvo" + [beta_1])
            croqui_s2 = _criar_croqui_com_via("Salvo", ["https://youtube.com/watch?v=1"])
            model_s2 = CroquiModel(croqui_s2)
            hist_s2 = GerenciadorHistorico()
            hist_s2.intervalo_debounce_ms = 0
            self.assertEqual(hist_s2.carregar_diario_salvo(model_s2, diario), 0)
            self.assertEqual(hist_s2.restaurar_do_diario(model_s2, diario), 1)

            via_s2 = croqui_s2.setores_ou_grupos[0].setor.conteudo.escaladas[0]
            self.assertEqual(croqui_s2.nome, "Inicial")
            self.assertEqual([b.url for b in via_s2.betas], ["https://youtube.com/watch?v=2"])

            # Sessão 3 (segunda recuperação consecutiva sem salvar preserva as reversões salvas)
            croqui_s3 = _criar_croqui_com_via("Salvo", ["https://youtube.com/watch?v=1"])
            model_s3 = CroquiModel(croqui_s3)
            hist_s3 = GerenciadorHistorico()
            hist_s3.intervalo_debounce_ms = 0
            self.assertEqual(hist_s3.carregar_diario_salvo(model_s3, diario), 0)
            self.assertEqual(hist_s3.restaurar_do_diario(model_s3, diario), 1)

            via_s3 = croqui_s3.setores_ou_grupos[0].setor.conteudo.escaladas[0]
            self.assertEqual(croqui_s3.nome, "Inicial")
            self.assertEqual([b.url for b in via_s3.betas], ["https://youtube.com/watch?v=2"])

            # Desfazer o comando restaurado deve esvaziar betas sem lançar IndexError
            hist_s3.desfazer()
            self.assertEqual(len(via_s3.betas), 0)

    def test_modo_apenas_pendente_desfazer_e_refazer_ate_ponto_salvo_esvazia_pendente(self):
        """
        Garante que ao desfazer e em seguida refazer de volta ao índice salvo em apenas_pendente=True,
        diario_pendente.bin volta a ficar vazio e tem_alteracoes_pendentes() retorna False.
        """
        with tempfile.TemporaryDirectory() as temp_dir:
            diario = GerenciadorDiario(Path(temp_dir), apenas_pendente=True)
            croqui = Croqui(nome="Inicial")
            model = CroquiModel(croqui)
            hist = GerenciadorHistorico(diario=diario)
            hist.intervalo_debounce_ms = 0

            hist.executar(CmdAlterarCampo(model, croqui, "nome", "Salvo"))
            diario.consolidar_salvamento()
            hist.registrar_salvamento_concluido(hist.obter_pilha().index())
            self.assertFalse(diario.tem_alteracoes_pendentes())

            hist.desfazer()
            self.assertTrue(diario.tem_alteracoes_pendentes())

            hist.refazer()
            self.assertTrue(hist.obter_pilha().isClean())
            self.assertFalse(diario.tem_alteracoes_pendentes())
            self.assertEqual(diario.ler_diario_pendente(), [])

    def test_rastreamento_origem_mcp_merge_intercalacao_e_recuo_manual(self):
        """
        Valida a instrumentação de origem (humano vs. MCP) no GerenciadorHistorico:
        1. Reversão exata de turno puro MCP.
        2. Detecção de merge de CmdAlterarCampo entre humano e MCP.
        3. Detecção de edição humana intercalada após ações MCP (exigindo confirmação).
        4. Bloqueio seguro quando o usuário já recuou manualmente via Ctrl+Z abaixo do início do turno.
        """
        from editor.core.historico import (
            StatusDesfazerTurnoIa,
            contexto_execucao_mcp,
            esta_em_execucao_mcp,
        )

        self.assertFalse(esta_em_execucao_mcp())
        croqui = Croqui(nome="Original", cidade="Belo Horizonte")
        model = CroquiModel(croqui)
        hist = GerenciadorHistorico()

        # 1. Turno puro MCP com 2 comandos distintos -> desfaz exatamente os 2 passos
        rastreador_puro = hist.iniciar_rastreamento_turno_ia()
        with contexto_execucao_mcp():
            self.assertTrue(esta_em_execucao_mcp())
            hist.executar(CmdAlterarCampo(model, croqui, "nome", "Serra do Cipó"))
            hist.executar(CmdAlterarCampo(model, croqui, "cidade", "Santana do Riacho"))
        self.assertFalse(esta_em_execucao_mcp())
        self.assertEqual(hist.obter_origem_comando(0), "mcp")
        self.assertEqual(hist.obter_origem_comando(1), "mcp")
        self.assertEqual(hist.obter_origem_comando(99), "humano")

        self.assertTrue(rastreador_puro.tem_alteracoes_mcp)
        res_puro = rastreador_puro.desfazer_turno()
        self.assertEqual(res_puro.status, StatusDesfazerTurnoIa.DESFEITO)
        self.assertEqual(res_puro.passos_desfeitos, 2)
        self.assertEqual(croqui.nome, "Original")
        self.assertEqual(croqui.cidade, "Belo Horizonte")

        # 2. Merge de comando humano + MCP no mesmo campo -> detectado como 'misto'
        estado = {"valor": 0}
        hist.limpar()
        hist.executar(ComandoTeste(estado, 0, 1, id_merge=77))
        rastreador_merge = hist.iniciar_rastreamento_turno_ia()
        with contexto_execucao_mcp():
            hist.executar(ComandoTeste(estado, 1, 2, id_merge=77))
        self.assertEqual(hist.obter_origem_comando(0), "misto")
        res_merge = rastreador_merge.desfazer_turno()
        self.assertEqual(res_merge.status, StatusDesfazerTurnoIa.REQUER_CONFIRMACAO_EDICAO_HUMANA)
        self.assertEqual(estado["valor"], 2)

        # 3. Edição humana intercalada após ação MCP -> exige confirmação; com forcar=True desfaz tudo
        hist.limpar()
        rastreador_intercalado = hist.iniciar_rastreamento_turno_ia()
        with contexto_execucao_mcp():
            hist.executar(ComandoTeste(estado, 2, 10))
        hist.executar(ComandoTeste(estado, 10, 20))
        res_bloq = rastreador_intercalado.desfazer_turno()
        self.assertEqual(res_bloq.status, StatusDesfazerTurnoIa.REQUER_CONFIRMACAO_EDICAO_HUMANA)
        self.assertEqual(estado["valor"], 20)
        res_forcado = rastreador_intercalado.desfazer_turno(forcar_com_intercalacao=True)
        self.assertEqual(res_forcado.status, StatusDesfazerTurnoIa.DESFEITO)
        self.assertEqual(res_forcado.passos_desfeitos, 2)
        self.assertEqual(estado["valor"], 2)

        # 4. Recuo manual via Ctrl+Z abaixo do início do turno -> recusa desfazer novamente
        hist.limpar()
        hist.executar(ComandoTeste(estado, 2, 3))
        rastreador_recuo = hist.iniciar_rastreamento_turno_ia()
        with contexto_execucao_mcp():
            hist.executar(ComandoTeste(estado, 3, 4))
        hist.desfazer()
        hist.desfazer()  # recuou abaixo de indice_inicio=1
        res_recuo = rastreador_recuo.desfazer_turno()
        self.assertEqual(res_recuo.status, StatusDesfazerTurnoIa.RECUO_MANUAL_ALEM_DO_TURNO)
        rastreador_recuo.encerrar()
        rastreador_intercalado.encerrar()
        rastreador_merge.encerrar()
        rastreador_puro.encerrar()

        # 5. Turno sem mutações MCP -> NADA_A_DESFAZER + idempotência de encerrar()
        rastreador_vazio = hist.iniciar_rastreamento_turno_ia()
        self.assertFalse(rastreador_vazio.tem_alteracoes_mcp)
        self.assertEqual(
            rastreador_vazio.desfazer_turno().status,
            StatusDesfazerTurnoIa.NADA_A_DESFAZER,
        )
        rastreador_vazio.encerrar()
        rastreador_vazio.encerrar()

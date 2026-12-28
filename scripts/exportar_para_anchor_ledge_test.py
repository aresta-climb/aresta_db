# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para o script de exportação Anchor Ledge."""

import csv
import tempfile
import unittest
from pathlib import Path

from aresta_api.proto.generated import croqui_pb2
from scripts import exportar_para_anchor_ledge


class TestExportarParaAnchorLedge(unittest.TestCase):
    def _obter_descritor_grau(self):
        return croqui_pb2.GrauVia.DESCRIPTOR.enum_types_by_name["GrauVia"]

    def test_converter_graduacao_br_6sup(self) -> None:
        """Converte o grau inteiro real de GrauVia para string brasileira."""
        resultado = exportar_para_anchor_ledge.converter_graduacao(
            croqui_pb2.GrauVia.BR_6SUP,
            self._obter_descritor_grau(),
        )
        self.assertEqual(resultado, "6sup")

    def test_converter_graduacao_br_8a_barra_8b(self) -> None:
        """Converte graduações compostas com barra."""
        resultado = exportar_para_anchor_ledge.converter_graduacao(
            croqui_pb2.GrauVia.BR_8A_BARRA_8B,
            self._obter_descritor_grau(),
        )
        self.assertEqual(resultado, "8a/8b")

    def test_converter_graduacao_desconhecida(self) -> None:
        """Retorna string vazia para grau não especificado ou inexistente."""
        self.assertEqual(
            exportar_para_anchor_ledge.converter_graduacao(
                0,
                self._obter_descritor_grau(),
            ),
            "",
        )
        self.assertEqual(
            exportar_para_anchor_ledge.converter_graduacao(
                999999,
                self._obter_descritor_grau(),
            ),
            "",
        )

    def test_extrair_ano_abertura(self) -> None:
        """Extrai o ano da data de abertura nos formatos YYYY e DD/MM/YYYY."""
        self.assertEqual(exportar_para_anchor_ledge.extrair_ano_abertura("1994"), "1994")
        self.assertEqual(exportar_para_anchor_ledge.extrair_ano_abertura("1994-06"), "1994")
        self.assertEqual(exportar_para_anchor_ledge.extrair_ano_abertura("30/06/1994"), "1994")
        self.assertEqual(exportar_para_anchor_ledge.extrair_ano_abertura("sem-ano"), "")
        self.assertEqual(exportar_para_anchor_ledge.extrair_ano_abertura(""), "")

    def test_extrair_ano_manutencao(self) -> None:
        """Extrai o ano da data de manutenção nos formatos DD/MM/YYYY e YYYY-MM-DD."""
        self.assertEqual(exportar_para_anchor_ledge.extrair_ano_manutencao("27/05/2022"), "2022")
        self.assertEqual(exportar_para_anchor_ledge.extrair_ano_manutencao("2026-07-04"), "2026")
        self.assertEqual(exportar_para_anchor_ledge.extrair_ano_manutencao("sem-ano"), "")
        self.assertEqual(exportar_para_anchor_ledge.extrair_ano_manutencao(""), "")

    def test_mapear_estrelas(self) -> None:
        """Mapeia o destaque para 3 ou 0 estrelas."""
        self.assertEqual(exportar_para_anchor_ledge.mapear_estrelas(True), "3")
        self.assertEqual(exportar_para_anchor_ledge.mapear_estrelas(False), "0")

    def test_determinar_status_e_material(self) -> None:
        """Determina status e material conforme o tipo da via."""
        self.assertEqual(
            exportar_para_anchor_ledge.determinar_status_e_material("via_esportiva"),
            ("OPEN", "UNKNOWN"),
        )
        self.assertEqual(
            exportar_para_anchor_ledge.determinar_status_e_material("via_movel"),
            ("OPEN", "TRAD"),
        )
        self.assertEqual(
            exportar_para_anchor_ledge.determinar_status_e_material("projeto"),
            ("CLOSED", ""),
        )

    def test_processar_croqui_unificado_exporta_csv(self) -> None:
        """Exporta vias diretamente de setores_ou_grupos e mapas_gerais na raiz do Croqui."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            base = Path(tmp_dir)
            pasta_croqui = base / "br_mg_teste"
            pasta_croqui.mkdir(parents=True)

            croqui = croqui_pb2.Croqui(id="br_mg_teste", nome="Pedra Teste")
            mapa_geral = croqui.mapas_gerais.conteudo.mapas.add(
                caminho_imagem_mapa="imagens/geral.webp"
            )
            ref_geral = mapa_geral.referencias.add(alvo_uid="uid_via_1")
            ref_geral.pontos_uids.append("poi_1")

            sg = croqui.setores_ou_grupos.add()
            setor = sg.setor.conteudo
            setor.nome = "Setor Principal"
            esc = setor.escaladas.add(uid="uid_via_1")
            esc.via_esportiva.nome = "Aresta Clássica"
            esc.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_7A
            esc.via_esportiva.extensao = 25
            esc.via_esportiva.quantidade_protecoes_intermediarias = 8
            esc.via_esportiva.conquistadores.append("Fulano")
            esc.via_esportiva.data_abertura = "2010-05"
            esc.via_esportiva.data_manutencao = "10/08/2023"
            esc.via_esportiva.destaque = True
            esc.via_esportiva.descricao = "Linha aérea."

            (pasta_croqui / "compilado.binarypb").write_bytes(croqui.SerializeToString())
            csv_saida = base / "saida.csv"

            exportar_para_anchor_ledge.processar_croqui(
                "br_mg_teste",
                database_dir=str(base),
                output_path=csv_saida,
            )

            self.assertTrue(csv_saida.is_file())
            with open(csv_saida, encoding="utf-8", newline="") as f:
                linhas = list(csv.DictReader(f))
            self.assertEqual(len(linhas), 1)
            self.assertEqual(linhas[0]["id"], "poi_1")
            self.assertEqual(linhas[0]["name"], "Aresta Clássica")
            self.assertEqual(linhas[0]["grade"], "7a")
            self.assertEqual(linhas[0]["height"], "25")
            self.assertEqual(linhas[0]["bolts"], "8")
            self.assertEqual(linhas[0]["stars"], "3")
            self.assertEqual(linhas[0]["sectorId"], "Setor Principal")

    def test_processar_croqui_inexistente_grupos_mapas_setor_e_escalada_vazia(self) -> None:
        """Cobre croqui ausente, grupos com setores (com e sem conteúdo), mapas de setor e escalada sem tipo."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            base = Path(tmp_dir)

            # Croqui inexistente retorna sem criar CSV
            csv_inexistente = base / "inexistente.csv"
            exportar_para_anchor_ledge.processar_croqui(
                "nao_existe", database_dir=str(base), output_path=csv_inexistente
            )
            self.assertFalse(csv_inexistente.exists())

            pasta_croqui = base / "br_mg_grupos"
            pasta_croqui.mkdir(parents=True)
            croqui = croqui_pb2.Croqui(id="br_mg_grupos", nome="Pico Grupos")

            # Entrada sem setor nem grupo preenchido
            croqui.setores_ou_grupos.add()

            # Grupo com 1 setor sem conteúdo e 1 setor completo com mapa, referência e escalada vazia + boulder
            sg_grp = croqui.setores_ou_grupos.add()
            grupo = sg_grp.grupo.conteudo
            grupo.nome = "Grupo Norte"
            setor_sem_conteudo = grupo.setores.add()
            setor_sem_conteudo.caminho = "vazio.md"

            setor_ok = grupo.setores.add().conteudo
            setor_ok.nome = "Setor Norte"
            mapa_setor = setor_ok.mapas.add(caminho_imagem_mapa="imagens/m1.webp")
            ref_vazia = mapa_setor.referencias.add(alvo_uid="uid_sem_pontos")
            _ = ref_vazia
            ref_valida = mapa_setor.referencias.add(alvo_uid="uid_via_g")
            ref_valida.pontos_uids.append("poi_setor_1")

            setor_ok.escaladas.add(uid="uid_sem_tipo")
            esc_g = setor_ok.escaladas.add(uid="uid_via_g")
            esc_g.via_movel.nome = "Fenda Norte"
            esc_g.via_movel.dificuldade = croqui_pb2.GrauVia.BR_5SUP

            (pasta_croqui / "compilado.binarypb").write_bytes(croqui.SerializeToString())
            csv_saida = base / "grupos.csv"
            exportar_para_anchor_ledge.processar_croqui(
                "br_mg_grupos", database_dir=str(base), output_path=csv_saida
            )

            with open(csv_saida, encoding="utf-8", newline="") as f:
                linhas = list(csv.DictReader(f))
            self.assertEqual(len(linhas), 1)
            self.assertEqual(linhas[0]["id"], "poi_setor_1")
            self.assertEqual(linhas[0]["name"], "Fenda Norte")
            self.assertEqual(linhas[0]["boltMaterial"], "TRAD")
            self.assertEqual(linhas[0]["sectorId"], "Setor Norte")


if __name__ == "__main__":
    unittest.main()

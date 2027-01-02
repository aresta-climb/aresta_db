# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import sys
import unittest
from io import StringIO
from pathlib import Path

# Adiciona a raiz do projeto ao path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT_DIR))

from editor.core.serializacao_util import carregar_yaml, serializar_yaml
from scripts import deploy_generated


class DeployGeneratedTest(unittest.TestCase):
    def test_aviso_escalada_duplicada(self):
        # Configurar um croqui compilado fictício unificado
        compiled_data = {
            "setores_ou_grupos": [
                {
                    "setor": {
                        "escaladas": [
                            {"tradicional": {"nome": "Via Normal"}},
                            {"tradicional": {"nome": "Fenda do Desespero"}},
                        ]
                    }
                },
                {
                    "setor": {
                        "escaladas": [
                            {"tradicional": {"nome": "Via Normal"}},  # Duplicado!
                            {"tradicional": {"nome": "Teto do Macaco"}},
                        ]
                    }
                },
            ]
        }

        # Redirecionar stdout para capturar o aviso
        captured_output = StringIO()
        sys.stdout = captured_output

        try:
            # Chamar a função (que ainda vamos implementar)
            deploy_generated.verificar_nomes_duplicados_de_escalada("croqui_teste", compiled_data)
        finally:
            sys.stdout = sys.__stdout__

        saida = captured_output.getvalue()

        self.assertIn(
            "Aviso: A escalada 'Via Normal' aparece mais de uma vez no croqui 'croqui_teste'", saida
        )
        self.assertNotIn("Fenda do Desespero", saida)

    def test_aviso_mapa_duplicado(self):
        compiled_data = {
            "nome": "Croqui Teste",
            "setores_ou_grupos": [
                {
                    "setor": {
                        "nome": "Setor 1",
                        "mapas": [{"caminho_imagem_mapa": "imagens/parede.webp"}],
                        "escaladas": [
                            {
                                "tradicional": {"nome": "Via 1"},
                                "mapas": [{"caminho_imagem_mapa": "imagens/parede.webp"}],
                            }
                        ],
                    }
                }
            ],
        }
        captured_output = StringIO()
        sys.stdout = captured_output
        try:
            deploy_generated.verificar_mapas_duplicados("croqui_teste", compiled_data)
        finally:
            sys.stdout = sys.__stdout__

        saida = captured_output.getvalue()
        self.assertIn(
            "Aviso: O mapa 'imagens/parede.webp' no croqui 'croqui_teste' está sendo exibido em mais de um local",
            saida,
        )
        self.assertIn("duplicação indevida de informação", saida)

    def test_passo_c_gerar_indice_precomputados(self):
        # Configurar um croqui_data unificado com precomputados, resumo, cidade e estado na raiz
        croqui_data = {
            "nome": "Croqui Teste",
            "cidade": "Igarapé",
            "estado": "MG",
            "resumo": "Falésia de quartzito clássica.",
            "localizacao": {"latitude": -200800000, "longitude": -443200000},
            "publicar_croqui": True,
            "precomputados": {
                "total_escaladas": 15,
                "total_setores": 3,
                "total_grupos": 1,
                "total_esportivas": 5,
                "total_moveis": 3,
                "total_boulders": 2,
                "total_multiplas_enfiadas": 5,
                "total_highlines": 0,
            },
        }

        compilados = [("croqui_teste", croqui_data, Path("dummy_pb"))]
        checksums = {"croqui_teste": "dummy_checksum"}

        import tempfile

        # Inicializa a variável global que é esperada pela função passo_c
        with tempfile.TemporaryDirectory() as tmp_dir:
            deploy_generated.GENERATED_DIR = Path(tmp_dir)

            # Chama a função passo_c_gerar_indice e verifica o índice gerado
            indice = deploy_generated.passo_c_gerar_indice(compilados, checksums, is_producao=False)

            # Verifica se o resumo foi criado com cidade, estado e precomputados (sem resumo/descricao)
            self.assertEqual(len(indice.croquis), 1)
            resumo = indice.croquis[0]
            self.assertEqual(resumo.cidade, "Igarapé")
            self.assertEqual(resumo.estado, "MG")
            self.assertEqual(resumo.localizacao.latitude, -200800000)
            self.assertTrue(resumo.HasField("precomputados"))
            self.assertEqual(resumo.precomputados.total_escaladas, 15)
            self.assertEqual(resumo.precomputados.total_setores, 3)
            self.assertEqual(resumo.precomputados.total_grupos, 1)
            self.assertEqual(resumo.precomputados.total_esportivas, 5)
            self.assertEqual(resumo.precomputados.total_moveis, 3)
            self.assertEqual(resumo.precomputados.total_boulders, 2)
            self.assertEqual(resumo.precomputados.total_multiplas_enfiadas, 5)
            self.assertEqual(resumo.precomputados.total_highlines, 0)
            self.assertGreater(resumo.precomputados.nota_qualidade, 0)

            # Verifica que o indice.yaml foi gravado estritamente com quebras LF (\n), inclui cidade, estado e nota_qualidade, e omite resumo/descricao
            indice_yaml = Path(tmp_dir) / "indice.yaml"
            self.assertTrue(indice_yaml.is_file())
            self.assertNotIn(b"\r\n", indice_yaml.read_bytes())
            dados_indice_yaml = deploy_generated.carregar_yaml(
                indice_yaml.read_text(encoding="utf-8")
            )
            self.assertEqual(
                dados_indice_yaml["croquis"][0]["precomputados"]["nota_qualidade"],
                resumo.precomputados.nota_qualidade,
            )
            self.assertNotIn("resumo", dados_indice_yaml["croquis"][0])
            self.assertNotIn("descricao", dados_indice_yaml["croquis"][0])
            self.assertEqual(dados_indice_yaml["croquis"][0]["cidade"], "Igarapé")
            self.assertEqual(dados_indice_yaml["croquis"][0]["estado"], "MG")

    def test_passo_c_gerar_indice_tamanho_download_bytes(self):
        # Configurar croqui de teste com compilado.binarypb e pasta de imagens
        croqui_data = {
            "publicar_croqui": True,
            "precomputados": {
                "total_escaladas": 1,
            },
        }
        checksums = {"croqui_teste": "dummy_checksum"}

        import tempfile

        from editor.core.serializacao_util import carregar_yaml

        with tempfile.TemporaryDirectory() as tmp_dir:
            deploy_generated.GENERATED_DIR = Path(tmp_dir)
            croqui_dir = Path(tmp_dir) / "croqui_teste"
            croqui_dir.mkdir(parents=True, exist_ok=True)

            # Arquivo compilado com 100 bytes
            pb_path = croqui_dir / "compilado.binarypb"
            pb_path.write_bytes(b"x" * 100)

            # Pasta imagens com 500 bytes válidos (200 + 300) e 1000 bytes excluídos em raw_mapas
            imagens_dir = croqui_dir / "imagens"
            imagens_dir.mkdir(parents=True, exist_ok=True)
            (imagens_dir / "foto1.webp").write_bytes(b"a" * 200)
            (imagens_dir / "foto2.webp").write_bytes(b"b" * 300)

            raw_mapas_dir = imagens_dir / "raw_mapas"
            raw_mapas_dir.mkdir(parents=True, exist_ok=True)
            (raw_mapas_dir / "rascunho.png").write_bytes(b"c" * 1000)

            compilados = [("croqui_teste", croqui_data, pb_path)]

            # Executa a geração do índice
            indice = deploy_generated.passo_c_gerar_indice(compilados, checksums, is_producao=False)

            # Verifica se o tamanho total foi calculado e gravado no índice binário (100 + 200 + 300 = 600 bytes)
            self.assertEqual(len(indice.croquis), 1)
            resumo = indice.croquis[0]
            self.assertEqual(resumo.precomputados.tamanho_download_bytes, 600)

            # Verifica se a chave foi espelhada no indice.yaml
            indice_yaml_path = Path(tmp_dir) / "indice.yaml"
            self.assertTrue(indice_yaml_path.is_file())
            dados_yaml = carregar_yaml(indice_yaml_path.read_text(encoding="utf-8"))
            self.assertIn("croquis", dados_yaml)
            self.assertIn("precomputados", dados_yaml["croquis"][0])
            self.assertEqual(
                dados_yaml["croquis"][0]["precomputados"].get("tamanho_download_bytes"), 600
            )

    def test_passo_d_gerar_manifesto_serving_salva_com_quebras_lf(self):
        import tempfile

        from aresta_api.proto.generated import indice_pb2

        with tempfile.TemporaryDirectory() as tmp_dir:
            deploy_generated.GENERATED_DIR = Path(tmp_dir)
            indice = indice_pb2.Indice()
            deploy_generated.passo_d_gerar_manifesto_serving(indice)

            manifesto_yaml = Path(tmp_dir) / "arquivos_serving.yaml"
            self.assertTrue(manifesto_yaml.is_file())
            self.assertNotIn(b"\r\n", manifesto_yaml.read_bytes())

    def test_passo_e_gerar_catalogo_sqlite(self):
        import tempfile

        from aresta_api.proto.generated import croqui_pb2

        with tempfile.TemporaryDirectory() as tmp_dir:
            deploy_generated.GENERATED_DIR = Path(tmp_dir)
            croqui_dir = Path(tmp_dir) / "br_mg_bh_teste"
            croqui_dir.mkdir()

            croqui = croqui_pb2.Croqui()
            croqui.uid = "croqui_teste_1"
            croqui.id = "br_mg_bh_teste"
            croqui.nome = "Pico Teste"
            (croqui_dir / "compilado.binarypb").write_bytes(croqui.SerializeToString())

            caminho_db = deploy_generated.passo_e_gerar_catalogo_sqlite(verbose=True)
            self.assertTrue(caminho_db.is_file())
            self.assertFalse((Path(tmp_dir) / "catalogo.db.gz").exists())

    def test_passo_d_inclui_apenas_catalogo_db(self):
        import tempfile

        from aresta_api.proto.generated import indice_pb2
        from editor.core.serializacao_util import carregar_yaml

        with tempfile.TemporaryDirectory() as tmp_dir:
            deploy_generated.GENERATED_DIR = Path(tmp_dir)
            (Path(tmp_dir) / "catalogo.db").write_bytes(b"sqlite_fake_content")
            (Path(tmp_dir) / "catalogo.db.gz").write_bytes(b"gzip_fake_content")

            indice = indice_pb2.Indice()
            deploy_generated.passo_d_gerar_manifesto_serving(indice)

            manifesto_yaml = Path(tmp_dir) / "arquivos_serving.yaml"
            dados = carregar_yaml(manifesto_yaml.read_text(encoding="utf-8"))
            caminhos = [arq["caminho_relativo"] for arq in dados.get("arquivos", [])]

            self.assertIn("catalogo.db", caminhos)
            self.assertNotIn("catalogo.db.gz", caminhos)

    def test_deploy_gera_catalogo_sqlite_e_manifesto_integrado(self):
        import sqlite3
        import tempfile

        from aresta_api.proto.generated import indice_pb2
        from scripts.gerar_catalogo_sqlite_lib import obter_versao_catalogo

        with tempfile.TemporaryDirectory() as tmp_dir:
            out_dir = Path(tmp_dir) / "out"
            db_dir = Path(tmp_dir) / "database"
            croqui_dir = db_dir / "br_mg_bh_real"
            croqui_dir.mkdir(parents=True)

            (croqui_dir / "setor_real.md").write_text(
                "---\n"
                "uid: setorReal12345\n"
                "nome: Setor Real\n"
                "escaladas:\n"
                "  - uid: viaReal1234567\n"
                "    via_esportiva:\n"
                "      nome: Via Real\n"
                "      dificuldade: BR_7A\n"
                "---\n"
                "Descricao do setor real.\n",
                encoding="utf-8",
            )
            (croqui_dir / "croqui.yaml").write_text(
                "id: br_mg_bh_real\n"
                "uid: croquiReal1234\n"
                "nome: Pico Real\n"
                "estado: MG\n"
                "publicar_croqui: true\n"
                "ultima_migracao: 7\n"
                "setores_ou_grupos:\n"
                "  - setor:\n"
                "      caminho: setor_real.md\n",
                encoding="utf-8",
            )

            deploy_generated.deploy(
                out_dir,
                database_dir=db_dir,
                is_producao=True,
                verbose=False,
            )

            # Verifica catalogo.db
            db_path = out_dir / "catalogo.db"
            gz_path = out_dir / "catalogo.db.gz"
            self.assertTrue(db_path.is_file())
            self.assertFalse(gz_path.exists())

            versao_esperada = obter_versao_catalogo(db_path)
            self.assertEqual(len(versao_esperada), 16)

            # Verifica versao_catalogo em indice.binarypb e indice.yaml
            idx_pb = indice_pb2.Indice()
            idx_pb.ParseFromString((out_dir / "indice.binarypb").read_bytes())
            self.assertEqual(idx_pb.versao_catalogo, versao_esperada)

            idx_yaml = carregar_yaml((out_dir / "indice.yaml").read_text(encoding="utf-8"))
            self.assertEqual(idx_yaml.get("versao_catalogo"), versao_esperada)

            con = sqlite3.connect(db_path)
            try:
                cur = con.cursor()
                cur.execute("SELECT nome FROM catalogo_croquis WHERE croqui_uid = 'croquiReal1234'")
                self.assertEqual(cur.fetchone()[0], "Pico Real")
                cur.execute(
                    "SELECT nome, escalada_grau, tipo FROM catalogo_aresta WHERE uid = 'viaReal1234567'"
                )
                linha_via = cur.fetchone()
                self.assertEqual(linha_via[0], "Via Real")
                self.assertEqual(linha_via[1], "7a")
                self.assertEqual(linha_via[2], "escalada")
            finally:
                con.close()

            # Verifica arquivos_serving.yaml
            manifesto = carregar_yaml(
                (out_dir / "arquivos_serving.yaml").read_text(encoding="utf-8")
            )
            caminhos = [arq["caminho_relativo"] for arq in manifesto.get("arquivos", [])]
            self.assertIn("catalogo.db", caminhos)
            self.assertNotIn("catalogo.db.gz", caminhos)

    def test_precompilacao_linhas_mapas(self):
        from scripts.preparar_submissao_lib import precompilar_linhas_mapas_recursivo

        croqui_data = {
            "mapas_gerais": {
                "conteudo": {
                    "mapas": [
                        {
                            "pontos_de_interesse": [
                                {
                                    "id": "via_1",
                                    "cor": "#FF6D00",
                                    "linha": {
                                        "estilo": "TRACEJADO",
                                        "espessura": 3,
                                        "conteudo": {
                                            "nos": [
                                                {
                                                    "x": 10,
                                                    "y": 20,
                                                    "tipo": 1,
                                                    "rotulo": "1",
                                                },
                                                {"x": 50, "y": 80, "tipo": 0, "rotulo": ""},
                                                {
                                                    "x": 100,
                                                    "y": 200,
                                                    "tipo": 5,
                                                    "rotulo": "",
                                                },
                                            ]
                                        },
                                    },
                                }
                            ]
                        }
                    ]
                }
            }
        }

        precompilar_linhas_mapas_recursivo(croqui_data)

        mapa = croqui_data["mapas_gerais"]["conteudo"]["mapas"][0]
        poi = mapa["pontos_de_interesse"][0]
        self.assertNotIn("conteudo", poi["linha"])
        self.assertIn("compilado", poi["linha"])
        compilado = poi["linha"]["compilado"]
        self.assertIn("caminho_svg", compilado)
        self.assertTrue(compilado["caminho_svg"].startswith("M 10 20"))
        self.assertIn("caixa_delimitadora", compilado)
        self.assertIn("x", compilado["caixa_delimitadora"])
        self.assertIn("y", compilado["caixa_delimitadora"])
        self.assertIn("comprimento", compilado["caixa_delimitadora"])
        self.assertIn("largura", compilado["caixa_delimitadora"])
        # Nós do tipo PASSAGEM (0) não devem gerar marcadores no compilado
        self.assertEqual(len(compilado["marcadores"]), 2)
        tipos_marcadores = [m["tipo"] for m in compilado["marcadores"]]
        self.assertIn(1, tipos_marcadores)
        self.assertIn(5, tipos_marcadores)
        self.assertNotIn(0, tipos_marcadores)

    def test_validacao_linhas_mapas(self):
        from scripts.preparar_submissao_lib import validar_pontos_de_interesse_recursivo

        # Válido com conteúdo
        croqui_valido = {
            "pontos_de_interesse": [
                {"id": "v1", "linha": {"conteudo": {"nos": [{"x": 0, "y": 0}, {"x": 10, "y": 10}]}}}
            ]
        }
        validar_pontos_de_interesse_recursivo(croqui_valido, "raiz")

        # Inválido: menos de 2 nós
        croqui_poucos_nos = {
            "pontos_de_interesse": [
                {"id": "v1", "linha": {"conteudo": {"nos": [{"x": 0, "y": 0}]}}}
            ]
        }
        with self.assertRaises(ValueError):
            validar_pontos_de_interesse_recursivo(croqui_poucos_nos, "raiz")

        # Válido com compilado
        croqui_compilado = {
            "pontos_de_interesse": [
                {"id": "v1", "linha": {"compilado": {"caminho_svg": "M 0 0 C 1 1 2 2 3 3"}}}
            ]
        }
        validar_pontos_de_interesse_recursivo(croqui_compilado, "raiz")

    def test_deploy_com_erros_e_sair_ao_falhar_falso_lanca_runtime_error(self):
        """Testa que deploy() com sair_ao_falhar=False não encerra o processo via sys.exit(1), mas lança RuntimeError."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            db_dir = Path(tmp_dir) / "database"
            croqui_dir = db_dir / "croqui_invalido"
            croqui_dir.mkdir(parents=True)
            (croqui_dir / "croqui.yaml").write_text(
                "id: croqui_invalido\nnome: Croqui Invalido\nultima_migracao: 5\ncampo_inexistente_proto: 123\n",
                encoding="utf-8",
            )
            out_dir = Path(tmp_dir) / "out"
            with self.assertRaises(RuntimeError) as ctx:
                deploy_generated.deploy(out_dir, database_dir=db_dir, sair_ao_falhar=False)
            self.assertIn("campo_inexistente_proto", str(ctx.exception))

    def test_deploy_com_erros_encadeia_excecao_original(self):
        """Testa que deploy() encadeia a exceção original causalmente via raise ... from e."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            db_dir = Path(tmp_dir) / "database"
            croqui_dir = db_dir / "croqui_invalido"
            croqui_dir.mkdir(parents=True)
            (croqui_dir / "croqui.yaml").write_text(
                "id: croqui_invalido\nnome: Croqui Invalido\nultima_migracao: 5\ncampo_inexistente_proto: 123\n",
                encoding="utf-8",
            )
            out_dir = Path(tmp_dir) / "out"
            with self.assertRaises(RuntimeError) as ctx:
                deploy_generated.deploy(out_dir, database_dir=db_dir, sair_ao_falhar=False)
            self.assertIsInstance(ctx.exception.__cause__, ValueError)

    def test_passo_a_compilar_croquis_captura_excecao_e_registra_traceback(self):
        """Testa que passo_a_compilar_croquis registra o traceback completo no console e retorna a exceção."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            croqui_dir = Path(tmp_dir) / "croqui_teste_erro"
            croqui_dir.mkdir(parents=True)
            croqui_data = {
                "id": "croqui_teste_erro",
                "nome": "Teste Erro",
                "ultima_migracao": 5,
                "campo_desconhecido_protobuf": True,
            }
            (croqui_dir / "croqui.yaml").write_text(
                serializar_yaml(croqui_data, incluir_cabecalho_spdx=True),
                encoding="utf-8",
            )
            deploy_generated.GENERATED_DIR = Path(tmp_dir) / "generated"
            captured_output = StringIO()
            sys.stdout = captured_output
            try:
                resultado = deploy_generated.passo_a_compilar_croquis([(croqui_dir, croqui_data)])
            finally:
                sys.stdout = sys.__stdout__

            saida = captured_output.getvalue()
            self.assertIn("ErroValidacaoCroqui", saida)
            self.assertIn("Traceback", saida)

            self.assertEqual(len(resultado), 4)
            compilados, erros, excecoes, database_modificado = resultado
            self.assertEqual(len(erros), 1)
            self.assertEqual(len(excecoes), 1)
            self.assertIsInstance(excecoes[0], ValueError)

    def test_deploy_aviso_referencia_sem_identificador_nao_aborta_compilacao(self):
        """Testa que aviso de referência sem identificador é emitido sem abortar o fluxo de compilação."""
        import tempfile

        from scripts.preparar_submissao_lib import compilar_croqui

        croqui_data = {
            "id": "teste_sem_id",
            "uid": "croquiSemId123",
            "nome": "Teste Sem ID",
            "setores_ou_grupos": [
                {
                    "setor": {
                        "conteudo": {
                            "uid": "setorSemId1234",
                            "nome": "Setor 1",
                            "mapas": [
                                {
                                    "pontos_de_interesse": [
                                        {
                                            "id": "p1",
                                            "uid": "poiSemId123456",
                                            "circulo": {"x": 10, "y": 10, "raio": 5},
                                        }
                                    ],
                                    "referencias": [{"escalada": "Via 1", "ids": ["p1"]}],
                                }
                            ],
                            "escaladas": [
                                {
                                    "uid": "viaSemId123456",
                                    "via_esportiva": {"nome": "Via 1"},
                                }
                            ],
                        }
                    }
                }
            ],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            pico_dir = Path(tmp_dir) / "pico"
            pico_dir.mkdir()
            (pico_dir / "croqui.yaml").write_text(
                serializar_yaml(croqui_data, incluir_cabecalho_spdx=True),
                encoding="utf-8",
            )
            dest_pb = Path(tmp_dir) / "out" / "compilado.binarypb"

            captured_output = StringIO()
            sys.stdout = captured_output
            try:
                compilar_croqui(pico_dir, None, dest_pb)
            finally:
                sys.stdout = sys.__stdout__

            self.assertTrue(dest_pb.is_file())
            self.assertIn("não possui label ou rótulo", captured_output.getvalue())

    def test_passo_a_compilar_croquis_migra_mapas_gerais_raw_pdf_contents(self):
        """Testa se a compilação completa via passo_a_compilar_croquis migra imagens de mapas gerais."""
        import tempfile

        from PIL import Image

        from aresta_api.proto.generated import croqui_pb2

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            croqui_dir = tmp_path / "croqui_lenheiro_fake"
            croqui_dir.mkdir()

            # 1. raw_pdf_contents com imagem
            raw_dir = croqui_dir / "raw_pdf_contents" / "imagens" / "mapas_gerais"
            raw_dir.mkdir(parents=True)
            img_raw = raw_dir / "p0_i3.webp"
            img = Image.new("RGB", (600, 400), color=(10, 20, 30))
            img.save(img_raw, format="WEBP")

            # 2. mapas_gerais.md
            mapas_md = croqui_dir / "mapas_gerais.md"
            mapas_md.write_text(
                "---\n"
                "mapas:\n"
                "  - caminho_imagem_mapa: raw_pdf_contents/imagens/mapas_gerais/p0_i3.webp\n"
                "    largura_mapa: 600\n"
                "    altura_mapa: 400\n"
                "---\n",
                encoding="utf-8",
            )

            # 3. croqui.yaml
            croqui_yaml = croqui_dir / "croqui.yaml"
            croqui_data = {
                "id": "lenheiro_fake",
                "nome": "Lenheiro Fake",
                "ultima_migracao": 7,
                "mapas_gerais": {"caminho": "mapas_gerais.md"},
            }
            croqui_yaml.write_text(
                serializar_yaml(croqui_data, incluir_cabecalho_spdx=True),
                encoding="utf-8",
            )

            generated_dir = tmp_path / "generated"
            deploy_generated.GENERATED_DIR = generated_dir

            compilados, erros, excecoes, database_modificado = (
                deploy_generated.passo_a_compilar_croquis([(croqui_dir, croqui_data)])
            )

            self.assertEqual(len(erros), 0, f"Erros durante compilação: {erros}")
            self.assertEqual(len(excecoes), 0)
            self.assertTrue(database_modificado)

            # Imagem no database deve ter sido migrada
            img_db_migrada = croqui_dir / "imagens" / "mapas_gerais_p0_i3.webp"
            self.assertTrue(img_db_migrada.exists())

            # Imagem no generated deve ter sido copiada
            img_gen_migrada = (
                generated_dir / "lenheiro_fake" / "imagens" / "mapas_gerais_p0_i3.webp"
            )
            self.assertTrue(img_gen_migrada.exists())

            # compilado.yaml deve ser gerado; compilado.md NÃO deve ser gerado
            comp_yaml = generated_dir / "lenheiro_fake" / "compilado.yaml"
            comp_md = generated_dir / "lenheiro_fake" / "compilado.md"
            self.assertTrue(comp_yaml.exists())
            self.assertFalse(comp_md.exists())

            # compilado.binarypb deve conter o novo caminho
            comp_pb = generated_dir / "lenheiro_fake" / "compilado.binarypb"
            self.assertTrue(comp_pb.exists())
            croqui_pb = croqui_pb2.Croqui()
            with open(comp_pb, "rb") as f:
                croqui_pb.ParseFromString(f.read())
            self.assertEqual(
                croqui_pb.mapas_gerais.conteudo.mapas[0].caminho_imagem_mapa,
                "imagens/mapas_gerais_p0_i3.webp",
            )

    def test_passo_a_compilar_croqui_com_anexos(self):
        import tempfile

        from PIL import Image

        from aresta_api.proto.generated import croqui_pb2
        from editor.core.serializacao_util import serializar_yaml

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            croqui_dir = tmp_path / "croqui_com_anexos"
            croqui_dir.mkdir()

            # 1. Pasta anexos/ com dois PDFs fictícios
            anexos_dir = croqui_dir / "anexos"
            anexos_dir.mkdir()
            pdf_ficha = anexos_dir / "ficha.pdf"
            pdf_ficha.write_bytes(b"%PDF-1.4 ficha ficticia")
            pdf_termo = anexos_dir / "termo.pdf"
            pdf_termo.write_bytes(b"%PDF-1.4 termo ficticio")

            # 2. Pasta imagens/ com uma imagem
            imagens_dir = croqui_dir / "imagens"
            imagens_dir.mkdir()
            img_path = imagens_dir / "foto.webp"
            Image.new("RGB", (100, 100), color=(50, 60, 70)).save(img_path, format="WEBP")

            # 3. croqui.yaml
            croqui_yaml = croqui_dir / "croqui.yaml"
            croqui_data = {
                "id": "croqui_com_anexos",
                "nome": "Croqui com Anexos",
                "ultima_migracao": 7,
                "resumo": "Documentos: [Ficha](anexos/ficha.pdf) e [Termo](anexos/termo.pdf)",
                "mapas_gerais": {
                    "conteudo": {"mapas": [{"caminho_imagem_mapa": "imagens/foto.webp"}]}
                },
            }
            with open(croqui_yaml, "w", encoding="utf-8") as f:
                serializar_yaml(croqui_data, f)

            generated_dir = tmp_path / "generated"
            deploy_generated.GENERATED_DIR = generated_dir

            compilados, erros, excecoes, database_modificado = (
                deploy_generated.passo_a_compilar_croquis(
                    [(croqui_dir, croqui_data)], gerar_arquivos_de_debug=True
                )
            )

            self.assertEqual(len(erros), 0, f"Erros durante compilação: {erros}")
            self.assertEqual(len(excecoes), 0)

            # 1. Verifica se os anexos foram copiados para generated/croqui_com_anexos/anexos/
            dest_anexos = generated_dir / "croqui_com_anexos" / "anexos"
            self.assertTrue(dest_anexos.exists(), "Pasta anexos/ deve existir em generated")
            self.assertTrue((dest_anexos / "ficha.pdf").exists())
            self.assertTrue((dest_anexos / "termo.pdf").exists())

            # 2. Verifica se compilado.binarypb contém os anexos indexados em arquivos_externos
            dest_pb = generated_dir / "croqui_com_anexos" / "compilado.binarypb"
            self.assertTrue(dest_pb.exists())
            croqui_pb = croqui_pb2.Croqui()
            with open(dest_pb, "rb") as f:
                croqui_pb.ParseFromString(f.read())

            caminhos_externos = {
                arq.caminho: arq.checksum_sha256 for arq in croqui_pb.arquivos_externos
            }
            self.assertIn("anexos/ficha.pdf", caminhos_externos)
            self.assertIn("anexos/termo.pdf", caminhos_externos)
            self.assertIn("imagens/foto.webp", caminhos_externos)

            # Checksums devem bater com o cálculo real
            self.assertEqual(
                caminhos_externos["anexos/ficha.pdf"], deploy_generated.calcular_sha256(pdf_ficha)
            )
            self.assertEqual(
                caminhos_externos["anexos/termo.pdf"], deploy_generated.calcular_sha256(pdf_termo)
            )

    def test_verificar_imagens_inexistentes_avisa_mapa_inexistente(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            croqui_dir = Path(tmp_dir)
            compiled_data = {
                "setores_ou_grupos": [
                    {"setor": {"mapas": [{"caminho_imagem_mapa": "imagens/mapa_inexistente.webp"}]}}
                ]
            }
            captured_output = StringIO()
            sys.stdout = captured_output
            try:
                deploy_generated.verificar_imagens_inexistentes(
                    croqui_dir, "croqui_teste", compiled_data
                )
            finally:
                sys.stdout = sys.__stdout__

            saida = captured_output.getvalue()
            self.assertIn(
                "Aviso: A imagem 'imagens/mapa_inexistente.webp' referenciada no croqui 'croqui_teste'",
                saida,
            )
            self.assertIn("não foi encontrada no disco", saida)

    def test_verificar_imagens_inexistentes_avisa_markdown_inexistente(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            croqui_dir = Path(tmp_dir)
            compiled_data = {
                "paginas": {
                    "capa": {
                        "conteudo": "# Capa\n\n![Foto da Pedra](imagens/pedra_inexistente.webp)\n"
                    }
                }
            }
            captured_output = StringIO()
            sys.stdout = captured_output
            try:
                deploy_generated.verificar_imagens_inexistentes(
                    croqui_dir, "croqui_teste", compiled_data
                )
            finally:
                sys.stdout = sys.__stdout__

            saida = captured_output.getvalue()
            self.assertIn(
                "Aviso: A imagem 'imagens/pedra_inexistente.webp' referenciada no croqui 'croqui_teste'",
                saida,
            )

    def test_verificar_imagens_inexistentes_avisa_thumbnail_inexistente(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            croqui_dir = Path(tmp_dir)
            compiled_data = {"caminho_thumbnail": "imagens/thumb_inexistente.webp"}
            captured_output = StringIO()
            sys.stdout = captured_output
            try:
                deploy_generated.verificar_imagens_inexistentes(
                    croqui_dir, "croqui_teste", compiled_data
                )
            finally:
                sys.stdout = sys.__stdout__

            saida = captured_output.getvalue()
            self.assertIn(
                "Aviso: A imagem 'imagens/thumb_inexistente.webp' referenciada no croqui 'croqui_teste'",
                saida,
            )

    def test_verificar_imagens_inexistentes_ignora_urls_externas(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            croqui_dir = Path(tmp_dir)
            compiled_data = {
                "resumo": "Texto com link externo: ![Logo](https://exemplo.com/logo.webp) e ![Outro](http://site.com/foto.png)"
            }
            captured_output = StringIO()
            sys.stdout = captured_output
            try:
                deploy_generated.verificar_imagens_inexistentes(
                    croqui_dir, "croqui_teste", compiled_data
                )
            finally:
                sys.stdout = sys.__stdout__

            saida = captured_output.getvalue()
            self.assertNotIn("Aviso:", saida)

    def test_verificar_imagens_inexistentes_sucesso_quando_arquivo_existe(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            croqui_dir = Path(tmp_dir)
            pasta_img = croqui_dir / "imagens"
            pasta_img.mkdir()
            (pasta_img / "mapa_ok.webp").write_bytes(b"dummy")
            (pasta_img / "foto_ok.webp").write_bytes(b"dummy")

            compiled_data = {
                "setores_ou_grupos": [
                    {
                        "setor": {
                            "descricao": "![Foto](imagens/foto_ok.webp)",
                            "mapas": [{"caminho_imagem_mapa": "imagens/mapa_ok.webp"}],
                        }
                    }
                ]
            }
            captured_output = StringIO()
            sys.stdout = captured_output
            try:
                deploy_generated.verificar_imagens_inexistentes(
                    croqui_dir, "croqui_teste", compiled_data
                )
            finally:
                sys.stdout = sys.__stdout__

            saida = captured_output.getvalue()
            self.assertNotIn("Aviso:", saida)

    def test_deploy_retorna_booleano_database_modificado(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            out_dir = Path(tmp_dir) / "out"
            db_vazio = Path(tmp_dir) / "db_vazio"
            db_vazio.mkdir()

            # Sem croquis para compilar, deve retornar False
            resultado = deploy_generated.deploy(out_dir, database_dir=db_vazio)
            self.assertIs(resultado, False)

            # Com um croqui sem UID no croqui.yaml, o saneamento modifica o database na 1ª vez -> True
            db_dir = Path(tmp_dir) / "db"
            croqui_dir = db_dir / "br_mg_mod"
            croqui_dir.mkdir(parents=True)
            (croqui_dir / "croqui.yaml").write_text(
                "id: br_mg_mod\nnome: Mod\nestado: MG\nultima_migracao: 7\n",
                encoding="utf-8",
            )
            resultado1 = deploy_generated.deploy(out_dir, database_dir=db_dir, is_producao=False)
            self.assertIs(resultado1, True)

            # Na 2ª vez já está saneado e com cabeçalho SPDX -> False
            resultado2 = deploy_generated.deploy(out_dir, database_dir=db_dir, is_producao=False)
            self.assertIs(resultado2, False)

    def test_deploy_sem_alvos_compila_todos_os_croquis(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            out_dir = Path(tmp_dir) / "out"
            db_dir = Path(tmp_dir) / "db"
            for cid in ("croqui_a", "croqui_b"):
                cdir = db_dir / cid
                cdir.mkdir(parents=True)
                (cdir / "croqui.yaml").write_text(
                    f"id: {cid}\nnome: {cid}\nestado: MG\npublicar_croqui: true\nultima_migracao: 7\n",
                    encoding="utf-8",
                )

            deploy_generated.deploy(out_dir, database_dir=db_dir, target_paths=None)
            self.assertTrue((out_dir / "croqui_a" / "compilado.binarypb").is_file())
            self.assertTrue((out_dir / "croqui_b" / "compilado.binarypb").is_file())

    def test_passo_c_gerar_indice_com_croqui_uid(self):
        import tempfile

        from scripts.gerenciar_uids_lib import gerar_uid

        croqui_uid_esperado = gerar_uid()
        croqui_data = {
            "id": "croqui_com_uid",
            "uid": croqui_uid_esperado,
            "nome": "Croqui com UID",
            "publicar_croqui": True,
        }
        compilados = [("croqui_com_uid", croqui_data, Path("dummy_pb"))]
        checksums = {"croqui_com_uid": "dummy_hash"}

        with tempfile.TemporaryDirectory() as tmp_dir:
            deploy_generated.GENERATED_DIR = Path(tmp_dir)
            indice = deploy_generated.passo_c_gerar_indice(compilados, checksums, is_producao=False)

            self.assertEqual(len(indice.croquis), 1)
            resumo = indice.croquis[0]
            self.assertEqual(resumo.id, "croqui_com_uid")
            self.assertEqual(resumo.croqui_uid, croqui_uid_esperado)

            indice_yaml = Path(tmp_dir) / "indice.yaml"
            self.assertTrue(indice_yaml.is_file())
            dados_yaml = carregar_yaml(indice_yaml.read_text(encoding="utf-8"))
            self.assertEqual(dados_yaml["croquis"][0]["croqui_uid"], croqui_uid_esperado)

    def test_serving_versao_permanece_v4_com_migracoes_database_only(self):
        from serving.update_serving import get_db_version

        versao = get_db_version()
        self.assertEqual(versao, "v4")

    def test_copiar_imagens_normaliza_caminhos_e_ignora_raw_mapas(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            src = Path(tmp_dir) / "imagens_src"
            dest = Path(tmp_dir) / "imagens_dest"
            src.mkdir()
            (src / "foto.webp").write_bytes(b"foto")
            raw_dir = src / "raw_mapas"
            raw_dir.mkdir()
            (raw_dir / "raw.webp").write_bytes(b"raw")

            deploy_generated.copiar_imagens(src, dest)

            self.assertTrue((dest / "foto.webp").exists())
            self.assertFalse((dest / "raw_mapas").exists())

    def test_copiar_anexos_normaliza_caminhos(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            src = Path(tmp_dir) / "anexos_src"
            dest = Path(tmp_dir) / "anexos_dest"
            src.mkdir()
            (src / "documento.pdf").write_bytes(b"pdf")

            deploy_generated.copiar_anexos(src, dest)

            self.assertTrue((dest / "documento.pdf").exists())

    def test_force_rmtree_normaliza_caminho_e_remove_diretorio(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            pasta = Path(tmp_dir) / "pasta_teste"
            pasta.mkdir()
            (pasta / "arquivo.txt").write_text("conteudo")

            deploy_generated.force_rmtree(pasta)

            self.assertFalse(pasta.exists())

    def test_verificar_titulos_em_descricao_setor_grupo_avisa_se_tiver_h1(self):
        compiled_data = {
            "nome": "Croqui Teste",
            "setores_ou_grupos": [
                {
                    "setor": {
                        "nome": "Setor Bem-vindo",
                        "descricao": "# Setor Bem-vindo\n\nTexto descritivo do setor.",
                    }
                },
                {
                    "grupo": {
                        "nome": "Grupo Vale Oculto",
                        "descricao": "# Grupo Vale Oculto",
                        "setores": [
                            {
                                "nome": "Sub Setor 1",
                                "descricao": "# Sub Setor 1\n\nOutro texto.",
                            }
                        ],
                    }
                },
            ],
        }
        captured_output = StringIO()
        sys.stdout = captured_output
        try:
            deploy_generated.verificar_titulos_em_descricao_setor_grupo(
                "croqui_teste", compiled_data
            )
        finally:
            sys.stdout = sys.__stdout__

        saida = captured_output.getvalue()
        self.assertIn(
            "Aviso: A descrição do setor 'Setor Bem-vindo' no croqui 'croqui_teste' contém título Markdown H1 ('# Setor Bem-vindo').",
            saida,
        )
        self.assertIn(
            "Aviso: A descrição do grupo 'Grupo Vale Oculto' no croqui 'croqui_teste' contém título Markdown H1 ('# Grupo Vale Oculto').",
            saida,
        )
        self.assertIn(
            "Aviso: A descrição do setor 'Sub Setor 1' no croqui 'croqui_teste' contém título Markdown H1 ('# Sub Setor 1').",
            saida,
        )

    def test_verificar_titulos_em_descricao_setor_grupo_sem_aviso_se_sem_h1(self):
        compiled_data = {
            "nome": "Croqui Teste",
            "setores_ou_grupos": [
                {
                    "setor": {
                        "nome": "Setor Limpo",
                        "descricao": "Texto sem título no topo.\n\n## Acesso\nSiga pela trilha.",
                    }
                }
            ],
        }
        captured_output = StringIO()
        sys.stdout = captured_output
        try:
            deploy_generated.verificar_titulos_em_descricao_setor_grupo(
                "croqui_teste", compiled_data
            )
        finally:
            sys.stdout = sys.__stdout__

        saida = captured_output.getvalue()
        self.assertEqual(saida.strip(), "")

    def test_verificar_titulos_em_descricao_setor_grupo_ignora_sem_descricao(self):
        compiled_data = {
            "nome": "Croqui Teste",
            "setores_ou_grupos": [{"setor": {"nome": "Setor Sem Descricao"}}],
        }
        captured_output = StringIO()
        sys.stdout = captured_output
        try:
            deploy_generated.verificar_titulos_em_descricao_setor_grupo(
                "croqui_teste", compiled_data
            )
        finally:
            sys.stdout = sys.__stdout__

        saida = captured_output.getvalue()
        self.assertEqual(saida.strip(), "")

    def test_verificar_titulos_em_descricao_setor_grupo_estrutura_invalida(self):
        compiled_data = {
            "nome": "Croqui Valido",
            "setores_ou_grupos": [
                "item_invalido",
                {"grupo": {"nome": "Grupo Sem Lista Setores", "setores": "invalido"}},
            ],
        }
        captured_output = StringIO()
        sys.stdout = captured_output
        try:
            deploy_generated.verificar_titulos_em_descricao_setor_grupo(
                "croqui_teste", compiled_data
            )
        finally:
            sys.stdout = sys.__stdout__

        saida = captured_output.getvalue()
        self.assertEqual(saida.strip(), "")

    def test_calcular_sha256_computa_digest_correto(self):
        import hashlib
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            arq = Path(tmp_dir) / "amostra.bin"
            conteudo = b"aresta climb sha256 test\n" * 500
            arq.write_bytes(conteudo)

            esperado = hashlib.sha256(conteudo).hexdigest()
            self.assertEqual(deploy_generated.calcular_sha256(arq), esperado)

    def test_sincronizacao_incremental_imagens_e_anexos_reaproveita_checksum_e_remove_orfaos(self):
        import os
        import tempfile

        from PIL import Image

        from aresta_api.proto.generated import croqui_pb2

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_dir = tmp_path / "database"
            croqui_dir = db_dir / "br_mg_sync"
            imagens_dir = croqui_dir / "imagens"
            anexos_dir = croqui_dir / "anexos"
            imagens_dir.mkdir(parents=True)
            anexos_dir.mkdir(parents=True)

            img1 = imagens_dir / "img1.webp"
            Image.new("RGB", (40, 40), color="red").save(img1, "WEBP")
            os.utime(img1, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))

            anexo1 = anexos_dir / "guia.pdf"
            anexo1.write_bytes(b"%PDF-1.4 guia")
            os.utime(anexo1, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))

            (croqui_dir / "croqui.yaml").write_text(
                "id: br_mg_sync\n"
                "uid: syncCroqui1234\n"
                "nome: Croqui Sync\n"
                "estado: MG\n"
                "resumo: '[Guia](anexos/guia.pdf)'\n"
                "caminho_thumbnail: imagens/img1.webp\n"
                "publicar_croqui: true\n"
                "ultima_migracao: 7\n",
                encoding="utf-8",
            )

            out_dir = tmp_path / "generated"
            deploy_generated.deploy(
                out_dir,
                target_paths=[croqui_dir],
                database_dir=db_dir,
                is_producao=True,
            )

            dest_img1 = out_dir / "br_mg_sync" / "imagens" / "img1.webp"
            dest_anexo1 = out_dir / "br_mg_sync" / "anexos" / "guia.pdf"
            self.assertTrue(dest_img1.is_file())
            self.assertTrue(dest_anexo1.is_file())
            self.assertEqual(dest_img1.stat().st_mtime_ns, img1.stat().st_mtime_ns)
            self.assertEqual(dest_anexo1.stat().st_mtime_ns, anexo1.stat().st_mtime_ns)

            # Cria um arquivo órfão na pasta gerada e injeta um hash sentinela no compilado.binarypb
            # para comprovar que o segundo deploy reaproveita o hash sem reler/recomputar img1 quando stat() bate,
            # e remove o órfão sem apagar a pasta inteira.
            orfao_img = out_dir / "br_mg_sync" / "imagens" / "orfao.webp"
            orfao_img.write_bytes(b"orfao")
            orfao_anexo = out_dir / "br_mg_sync" / "anexos" / "orfao.pdf"
            orfao_anexo.write_bytes(b"orfao")

            pb_path = out_dir / "br_mg_sync" / "compilado.binarypb"
            croqui_pb = croqui_pb2.Croqui()
            croqui_pb.ParseFromString(pb_path.read_bytes())
            for ext in croqui_pb.arquivos_externos:
                if ext.caminho == "imagens/img1.webp":
                    ext.checksum_sha256 = "hash_sentinela_reaproveitado"
            pb_path.write_bytes(croqui_pb.SerializeToString())

            deploy_generated.deploy(
                out_dir,
                target_paths=[croqui_dir],
                database_dir=db_dir,
                is_producao=True,
            )

            self.assertFalse(orfao_img.exists())
            self.assertFalse(orfao_anexo.exists())

            croqui_pb_depois = croqui_pb2.Croqui()
            croqui_pb_depois.ParseFromString(pb_path.read_bytes())
            mapa_ext = {
                ext.caminho: ext.checksum_sha256 for ext in croqui_pb_depois.arquivos_externos
            }
            self.assertEqual(mapa_ext["imagens/img1.webp"], "hash_sentinela_reaproveitado")

            # Com --force (force=True), deve recalcular o SHA-256 real ignorando o sentinela
            deploy_generated.deploy(
                out_dir,
                target_paths=[croqui_dir],
                database_dir=db_dir,
                force=True,
                is_producao=True,
            )
            croqui_pb_forcado = croqui_pb2.Croqui()
            croqui_pb_forcado.ParseFromString(pb_path.read_bytes())
            mapa_ext_forcado = {
                ext.caminho: ext.checksum_sha256 for ext in croqui_pb_forcado.arquivos_externos
            }
            self.assertEqual(
                mapa_ext_forcado["imagens/img1.webp"],
                deploy_generated.calcular_sha256(img1),
            )

    def test_deploy_atualiza_dimensoes_mapa_quando_imagem_modificada_mesmo_com_dimensoes_positivas(
        self,
    ):
        import os
        import tempfile

        from PIL import Image

        from aresta_api.proto.generated import croqui_pb2

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_dir = tmp_path / "database"
            croqui_dir = db_dir / "br_mg_dim"
            (croqui_dir / "imagens").mkdir(parents=True)

            img_mapa = croqui_dir / "imagens" / "mapa_setor.webp"
            Image.new("RGB", (400, 300), color="red").save(img_mapa, "WEBP")
            os.utime(img_mapa, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))

            setor_md = croqui_dir / "setor_1.md"
            setor_md.write_text(
                "---\n"
                "uid: setorDim123456\n"
                "nome: Setor Dimensões\n"
                "mapas:\n"
                "  - caminho_imagem_mapa: imagens/mapa_setor.webp\n"
                "    largura_mapa: 400\n"
                "    altura_mapa: 300\n"
                "escaladas: []\n"
                "---\n"
                "Corpo.\n",
                encoding="utf-8",
            )
            (croqui_dir / "croqui.yaml").write_text(
                "id: br_mg_dim\n"
                "uid: croquiDim12345\n"
                "nome: Croqui Dim\n"
                "estado: MG\n"
                "caminho_thumbnail: imagens/mapa_setor.webp\n"
                "publicar_croqui: true\n"
                "ultima_migracao: 7\n"
                "setores_ou_grupos:\n"
                "  - setor:\n"
                "      caminho: setor_1.md\n",
                encoding="utf-8",
            )

            out_dir = tmp_path / "generated"
            deploy_generated.deploy(
                out_dir,
                target_paths=[croqui_dir],
                database_dir=db_dir,
                is_producao=True,
            )

            pb_path = out_dir / "br_mg_dim" / "compilado.binarypb"
            croqui_pb1 = croqui_pb2.Croqui()
            croqui_pb1.ParseFromString(pb_path.read_bytes())
            mapa_pb1 = croqui_pb1.setores_ou_grupos[0].setor.conteudo.mapas[0]
            self.assertEqual(mapa_pb1.largura_mapa, 400)
            self.assertEqual(mapa_pb1.altura_mapa, 300)

            # Substitui a imagem por uma de 800x600 (mudando tamanho/mtime/sha256)
            Image.new("RGB", (800, 600), color="blue").save(img_mapa, "WEBP")
            os.utime(img_mapa, ns=(1_700_000_500_000_000_000, 1_700_000_500_000_000_000))

            # Novo deploy incremental: como a imagem foi copiada, deve atualizar largura_mapa/altura_mapa para 800x600
            deploy_generated.deploy(
                out_dir,
                target_paths=[croqui_dir],
                database_dir=db_dir,
                is_producao=True,
            )

            croqui_pb2_msg = croqui_pb2.Croqui()
            croqui_pb2_msg.ParseFromString(pb_path.read_bytes())
            mapa_pb2 = croqui_pb2_msg.setores_ou_grupos[0].setor.conteudo.mapas[0]
            self.assertEqual(mapa_pb2.largura_mapa, 800)
            self.assertEqual(mapa_pb2.altura_mapa, 600)

            # Terceiro deploy incremental (agora a imagem não mudou mais entre database e generated):
            # deve continuar com 800x600 porque setor_1.md também teve suas dimensões atualizadas!
            deploy_generated.deploy(
                out_dir,
                target_paths=[croqui_dir],
                database_dir=db_dir,
                is_producao=True,
            )
            croqui_pb3_msg = croqui_pb2.Croqui()
            croqui_pb3_msg.ParseFromString(pb_path.read_bytes())
            mapa_pb3 = croqui_pb3_msg.setores_ou_grupos[0].setor.conteudo.mapas[0]
            self.assertEqual(mapa_pb3.largura_mapa, 800)
            self.assertEqual(mapa_pb3.altura_mapa, 600)

    def test_processar_thumbnail_incremental_sincroniza_mtime_e_pula_quando_inalterada(self):
        import os
        import tempfile

        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            croqui_dir = tmp_path / "croqui_thumb"
            (croqui_dir / "imagens").mkdir(parents=True)
            src_img = croqui_dir / "imagens" / "capa.webp"
            Image.new("RGB", (200, 200), color="green").save(src_img, "WEBP")
            os.utime(src_img, ns=(1_650_000_000_000_000_000, 1_650_000_000_000_000_000))

            generated_dir = tmp_path / "generated"
            deploy_generated.GENERATED_DIR = generated_dir
            croqui_data = {"id": "croqui_thumb", "caminho_thumbnail": "imagens/capa.webp"}

            # 1ª execução gera a thumbnail e sincroniza st_mtime_ns com a origem
            gerou1 = deploy_generated.processar_thumbnail(
                croqui_dir, generated_dir, croqui_data, force_thumbnails=False
            )
            self.assertTrue(gerou1)
            dest_thumb = generated_dir / "thumbnails" / "croqui_thumb.webp"
            self.assertTrue(dest_thumb.is_file())
            self.assertEqual(dest_thumb.stat().st_mtime_ns, src_img.stat().st_mtime_ns)

            # 2ª execução com mesmo mtime pula geração
            gerou2 = deploy_generated.processar_thumbnail(
                croqui_dir, generated_dir, croqui_data, force_thumbnails=False
            )
            self.assertFalse(gerou2)

            # Alterando mtime da imagem de origem, regenera automaticamente mesmo com force_thumbnails=False
            os.utime(src_img, ns=(1_660_000_000_000_000_000, 1_660_000_000_000_000_000))
            gerou3 = deploy_generated.processar_thumbnail(
                croqui_dir, generated_dir, croqui_data, force_thumbnails=False
            )
            self.assertTrue(gerou3)
            self.assertEqual(dest_thumb.stat().st_mtime_ns, src_img.stat().st_mtime_ns)

    def test_deploy_target_isola_carregamento_e_atualiza_manifesto_serving_incrementalmente(self):
        import tempfile

        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_dir = tmp_path / "database"
            out_dir = tmp_path / "generated"

            # Cria dois croquis válidos e faz deploy inicial completo
            for cid in ("croqui_1", "croqui_2"):
                cdir = db_dir / cid
                (cdir / "imagens").mkdir(parents=True)
                Image.new("RGB", (30, 30), color="purple").save(
                    cdir / "imagens" / f"{cid}.webp", "WEBP"
                )
                (cdir / "croqui.yaml").write_text(
                    f"id: {cid}\nnome: {cid}\nestado: MG\npublicar_croqui: true\n"
                    f"caminho_thumbnail: imagens/{cid}.webp\nultima_migracao: 7\n",
                    encoding="utf-8",
                )

            deploy_generated.deploy(out_dir, database_dir=db_dir, is_producao=True)

            # Corrompe o croqui.yaml de croqui_2 no database e remove seu compilado.binarypb? Não, mantém compilado.binarypb
            # em generated/croqui_2 mas corrompe database/croqui_2/croqui.yaml para provar que --target croqui_1
            # NÃO lê database/croqui_2/croqui.yaml!
            (db_dir / "croqui_2" / "croqui.yaml").write_text(
                "yaml: [invalido: sem fechar", encoding="utf-8"
            )

            # Executa deploy incremental apenas de croqui_1
            deploy_generated.deploy(
                out_dir,
                target_paths=[db_dir / "croqui_1"],
                database_dir=db_dir,
                is_producao=True,
            )

            manifesto = carregar_yaml(
                (out_dir / "arquivos_serving.yaml").read_text(encoding="utf-8")
            )
            caminhos = {arq["caminho_relativo"] for arq in manifesto.get("arquivos", [])}
            self.assertIn("croqui_1/compilado.binarypb", caminhos)
            self.assertIn("croqui_1/imagens/croqui_1.webp", caminhos)
            self.assertIn("croqui_2/compilado.binarypb", caminhos)
            self.assertIn("croqui_2/imagens/croqui_2.webp", caminhos)

    def test_sincronizar_arquivo_individual_mtime_alterado_mesmo_conteudo_vs_conteudo_diferente(
        self,
    ):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            src = tmp_path / "src.webp"
            dest = tmp_path / "dest.webp"
            src.write_bytes(b"conteudo_original")
            os.utime(src, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))

            hash_orig = deploy_generated.sincronizar_arquivo_individual(
                src, dest, "imagens/src.webp", {}, force=False
            )
            self.assertEqual(dest.stat().st_mtime_ns, src.stat().st_mtime_ns)

            # Muda mtime da origem mantendo mesmo conteúdo -> atualiza mtime do destino sem mudar hash e registra como inalterado
            os.utime(src, ns=(1_700_000_100_000_000_000, 1_700_000_100_000_000_000))
            inalterados_mesmo: set[str] = set()
            hash_mesmo = deploy_generated.sincronizar_arquivo_individual(
                src,
                dest,
                "imagens/src.webp",
                {"imagens/src.webp": hash_orig},
                force=False,
                arquivos_inalterados_out=inalterados_mesmo,
            )
            self.assertEqual(hash_mesmo, hash_orig)
            self.assertEqual(dest.stat().st_mtime_ns, src.stat().st_mtime_ns)
            self.assertIn("imagens/src.webp", inalterados_mesmo)

            # Muda conteúdo da origem mantendo mesmo tamanho -> recalcula SHA-256, copia novo conteúdo e NÃO registra como inalterado
            src.write_bytes(b"conteudo_alterado")
            os.utime(src, ns=(1_700_000_200_000_000_000, 1_700_000_200_000_000_000))
            inalterados_novo: set[str] = set()
            hash_novo = deploy_generated.sincronizar_arquivo_individual(
                src,
                dest,
                "imagens/src.webp",
                {"imagens/src.webp": hash_orig},
                force=False,
                arquivos_inalterados_out=inalterados_novo,
            )
            self.assertNotEqual(hash_novo, hash_orig)
            self.assertEqual(dest.read_bytes(), b"conteudo_alterado")
            self.assertNotIn("imagens/src.webp", inalterados_novo)

    def test_validar_sem_extensoes_vazadas_em_memoria_detecta_croqui_e_markdown(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            pico_dir = Path(tmp_dir)
            with self.assertRaises(ValueError) as ctx_yaml:
                deploy_generated.validar_sem_extensoes_vazadas(
                    pico_dir,
                    dados_croqui_memoria={"id": "c1", "ext_metadados": {"x": 1}},
                    cache_md_memoria={},
                )
            self.assertIn("croqui.yaml", str(ctx_yaml.exception))

            with self.assertRaises(ValueError) as ctx_md:
                deploy_generated.validar_sem_extensoes_vazadas(
                    pico_dir,
                    dados_croqui_memoria={"id": "c1"},
                    cache_md_memoria={"setor.md": ({"ext_metadados": {"x": 1}}, "corpo")},
                )
            self.assertIn("setor.md", str(ctx_md.exception))

    def test_atualizar_saude_croquis_e_create_parser(self):
        import tempfile

        parser = deploy_generated.create_parser()
        args = parser.parse_args(["--target", "database/meu_croqui", "--force"])
        self.assertEqual(args.target, ["database/meu_croqui"])
        self.assertTrue(args.force)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_dir = tmp_path / "database"
            cdir = db_dir / "croqui_saude"
            cdir.mkdir(parents=True)
            dados_croqui = {
                "id": "croqui_saude",
                "nome": "Croqui Saude",
                "estado": "MG",
                "publicar_croqui": True,
                "setores_ou_grupos": [],
            }
            (cdir / "croqui.yaml").write_text(
                serializar_yaml(dados_croqui, incluir_cabecalho_spdx=True),
                encoding="utf-8",
            )
            out_md = tmp_path / "STATUS_CROQUIS.md"
            ok = deploy_generated.atualizar_saude_croquis(
                alvos=["croqui_saude"],
                base_path=db_dir,
                output_path=out_md,
                dados_em_memoria={"croqui_saude": (dados_croqui, {})},
            )
            self.assertTrue(ok)
            self.assertTrue(out_md.is_file())
            self.assertIn("croqui_saude", out_md.read_text(encoding="utf-8"))

    def test_deploy_com_contexto_memoria_processa_em_ram_e_persiste_uma_vez(self):
        import tempfile

        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_dir = tmp_path / "database"
            cdir = db_dir / "croqui_ram"
            cdir.mkdir(parents=True)
            out_dir = tmp_path / "generated"

            # Nenhum croqui.yaml ou setor_ram.md existe no disco antes do deploy!
            dados_croqui = {
                "uid": gerar_uid(),
                "id": "croqui_ram",
                "nome": "Croqui RAM",
                "estado": "MG",
                "ultima_migracao": obter_ultima_versao_migracao(),
                "publicar_croqui": True,
                "paginas": {
                    "explorar": [
                        {
                            "uid": gerar_uid(),
                            "titulo": "Sobre",
                            "conteudo": {"caminho": "secao_sobre.md"},
                        }
                    ]
                },
                "setores_ou_grupos": [{"setor": {"caminho": "setor_ram.md"}}],
            }
            cache_md = {
                "setor_ram.md": (
                    {
                        "uid": gerar_uid(),
                        "nome": "Setor RAM",
                        "escaladas": [
                            {
                                "uid": gerar_uid(),
                                "via_esportiva": {"nome": "Via RAM"},
                            }
                        ],
                    },
                    "Descrição do setor RAM",
                ),
                "secao_sobre.md": (None, "Texto da seção sobre"),
            }
            corpos_brutos = {
                "setor_ram.md": "Descrição do setor RAM\n",
                "secao_sobre.md": "Texto da seção sobre\n",
            }

            with deploy_generated.usar_contexto_memoria_deploy(
                [cdir],
                dados_croqui,
                cache_md=cache_md,
                corpos_brutos_md=corpos_brutos,
            ) as ctx:
                modificado = deploy_generated.deploy(
                    out_dir,
                    target_paths=[cdir],
                    database_dir=db_dir,
                    is_producao=False,
                )
                self.assertFalse(modificado)
                self.assertTrue(ctx.persistido_no_disco)

            # Após o deploy, croqui.yaml, setor_ram.md e secao_sobre.md foram persistidos uma única vez
            self.assertTrue((cdir / "croqui.yaml").is_file())
            self.assertTrue((cdir / "setor_ram.md").is_file())
            self.assertTrue((cdir / "secao_sobre.md").is_file())
            self.assertTrue((out_dir / "croqui_ram" / "compilado.binarypb").is_file())
            self.assertTrue(
                (cdir / "setor_ram.md")
                .read_text(encoding="utf-8")
                .endswith("---\nDescrição do setor RAM\n")
            )
            self.assertEqual(
                (cdir / "secao_sobre.md").read_text(encoding="utf-8"),
                "Texto da seção sobre\n",
            )

            # Caso 2: mutação de corpo/dimensões em RAM e fallback sem corpos_brutos
            from PIL import Image

            (cdir / "imagens").mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (60, 40), color="green").save(cdir / "imagens" / "mapa.webp", "WEBP")
            cache_md_mutado = {
                "setor_ram.md": (
                    {
                        "uid": gerar_uid(),
                        "nome": "Setor RAM",
                        "descricao": "Extra movido",
                        "mapas": [
                            {
                                "caminho_imagem_mapa": "imagens/mapa.webp",
                                "largura_mapa": 10,
                                "altura_mapa": 10,
                                "pontos_de_interesse": [],
                                "referencias": [],
                            }
                        ],
                    },
                    "Corpo base",
                ),
                "secao_sobre.md": (None, "Corpo alterado"),
            }
            with deploy_generated.usar_contexto_memoria_deploy(
                [cdir],
                dados_croqui,
                cache_md=cache_md_mutado,
                corpos_brutos_md={"secao_sobre.md": "Corpo antigo diferente"},
            ) as ctx2:
                modificado2 = deploy_generated.deploy(
                    out_dir,
                    target_paths=[cdir],
                    database_dir=db_dir,
                    is_producao=False,
                )
                self.assertTrue(modificado2)
                self.assertTrue(ctx2.persistido_no_disco)

            # Caso 3: erro em corrigir_database com contexto em memória ainda persiste arquivos no disco
            cdir_erro = db_dir / "croqui_erro_ram"
            cdir_erro.mkdir(parents=True)
            dados_erro = {
                "uid": "uid_invalido",
                "id": "croqui_erro_ram",
                "nome": "Croqui Erro",
                "ultima_migracao": obter_ultima_versao_migracao(),
                "caminho_thumbnail": "imagens/inexistente.webp",
            }
            with deploy_generated.usar_contexto_memoria_deploy(
                [cdir_erro],
                dados_erro,
            ) as ctx_erro:
                with self.assertRaises(RuntimeError):
                    deploy_generated.deploy(
                        out_dir,
                        target_paths=[cdir_erro],
                        database_dir=db_dir,
                        is_producao=False,
                    )
                self.assertTrue(ctx_erro.persistido_no_disco)
                self.assertTrue((cdir_erro / "croqui.yaml").is_file())

    def test_persistir_contexto_memoria_no_disco_usa_snapshot_para_evitar_reserializacao(
        self,
    ) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "croqui_snap"
            cdir.mkdir(parents=True)
            dados_croqui = {
                "uid": "00000000-0000-4000-8000-000000000001",
                "id": "croqui_snap",
                "nome": "Croqui Snap",
            }
            fm_setor_a = {
                "uid": "00000000-0000-4000-8000-000000000003",
                "nome": "Setor A",
                "escaladas": [{"uid": "00000000-0000-4000-8000-000000000004", "nome": "Via 1"}],
            }
            fm_setor_b = {
                "uid": "00000000-0000-4000-8000-000000000005",
                "nome": "Setor B",
                "escaladas": [],
            }
            ctx1 = deploy_generated.ContextoMemoriaDeploy(
                croqui_data=dados_croqui,
                cache_md={
                    "setor_a.md": (fm_setor_a, "Corpo A"),
                    "setor_b.md": (fm_setor_b, "Corpo B"),
                },
                corpos_brutos_md={
                    "setor_a.md": "\nCorpo A\n",
                    "setor_b.md": "\nCorpo B\n",
                },
            )

            # Antes de persistir, o snapshot não existe
            self.assertFalse(
                deploy_generated.arquivo_inalterado_no_snapshot(
                    cdir / "croqui.yaml", dados_croqui, None
                )
            )

            deploy_generated.persistir_contexto_memoria_no_disco(cdir, ctx1)

            # Agora os snapshots de croqui.yaml, setor_a.md e setor_b.md devem acusar inalterado
            self.assertTrue(
                deploy_generated.arquivo_inalterado_no_snapshot(
                    cdir / "croqui.yaml", dados_croqui, None
                )
            )
            self.assertTrue(
                deploy_generated.arquivo_inalterado_no_snapshot(
                    cdir / "setor_a.md", fm_setor_a, "\nCorpo A\n"
                )
            )

            # Mudança de ordem de chaves, tipo ou lista deve invalidar a comparação estrutural
            self.assertFalse(
                deploy_generated.estruturas_identicas_com_ordem(
                    {"nome": "Setor A", "uid": "00000000-0000-4000-8000-000000000003"},
                    {"uid": "00000000-0000-4000-8000-000000000003", "nome": "Setor A"},
                )
            )
            self.assertFalse(
                deploy_generated.estruturas_identicas_com_ordem(fm_setor_a, "nao_eh_dict")
            )
            self.assertFalse(deploy_generated.estruturas_identicas_com_ordem([1, 2], [1, 3]))

            # Segunda persistência: setor_a e croqui.yaml inalterados, setor_b modificado
            fm_setor_b_mod = {
                "uid": "00000000-0000-4000-8000-000000000005",
                "nome": "Setor B Modificado",
                "escaladas": [],
            }
            ctx2 = deploy_generated.ContextoMemoriaDeploy(
                croqui_data=dados_croqui,
                cache_md={
                    "setor_a.md": (fm_setor_a, "Corpo A"),
                    "setor_b.md": (fm_setor_b_mod, "Corpo B"),
                    "malha_estrada.yaml": (
                        {
                            "latitude_referencia_e7": -195600000,
                            "longitude_referencia_e7": -439600000,
                            "nos": [{"no_osm_id": 500, "distancia_metros": 0}],
                        },
                        "",
                    ),
                },
                corpos_brutos_md={
                    "setor_a.md": "\nCorpo A\n",
                    "setor_b.md": "\nCorpo B\n",
                },
            )
            deploy_generated.persistir_contexto_memoria_no_disco(cdir, ctx2)
            # Reexecuta persistir_contexto_memoria_no_disco com malha_estrada.yaml inalterada no snapshot
            deploy_generated.persistir_contexto_memoria_no_disco(cdir, ctx2)
            self.assertTrue((cdir / "malha_estrada.yaml").is_file())
            self.assertIn(
                "Setor B Modificado",
                (cdir / "setor_b.md").read_text(encoding="utf-8"),
            )

    def test_verificar_malha_estrada_croqui_avisa_quando_ausente_ou_defasada(self):
        dados_sem_malha = {
            "nome": "Gruta da Lapinha",
            "localizacao": {"latitude": -195600000, "longitude": -439600000},
        }
        buf1 = StringIO()
        sys.stdout = buf1
        try:
            deploy_generated.verificar_malha_estrada_croqui("br_mg_lapinha", dados_sem_malha)
        finally:
            sys.stdout = sys.__stdout__
        self.assertIn(
            "Aviso: O croqui 'Gruta da Lapinha' ('br_mg_lapinha') está sem mapa de pontos de estrada atualizado",
            buf1.getvalue(),
        )

        for dados_ok in (
            {"nome": "Sem Localizacao"},
            {"nome": "Zero", "localizacao": {"latitude": 0, "longitude": 0}},
            {
                "nome": "Gruta da Lapinha",
                "localizacao": {"latitude": -195600000, "longitude": -439600000},
                "malha_estrada": {
                    "conteudo": {
                        "latitude_referencia_e7": -195600000,
                        "longitude_referencia_e7": -439600000,
                        "versao": 5,
                        "nos": [{"no_osm_id": 500, "distancia_metros": 0}],
                    }
                },
            },
        ):
            buf2 = StringIO()
            sys.stdout = buf2
            try:
                deploy_generated.verificar_malha_estrada_croqui("br_mg_lapinha", dados_ok)
            finally:
                sys.stdout = sys.__stdout__
            self.assertEqual(buf2.getvalue(), "")

    def test_aviso_escalada_duplicada_ignora_placeholders_genericos(self):
        compiled_data = {
            "setores_ou_grupos": [
                {
                    "setor": {
                        "escaladas": [
                            {"uid": "u1", "via_esportiva": {"nome": "Via sem informação"}},
                            {"uid": "u2", "via_esportiva": {"nome": "Via sem informação"}},
                            {"uid": "u3", "via_esportiva": {"nome": "Projeto"}},
                            {"uid": "u4", "via_esportiva": {"nome": "Projeto"}},
                            {"uid": "u5", "via_esportiva": {"nome": "Golpe Ninja"}},
                            {"uid": "u6", "via_esportiva": {"nome": "Golpe Ninja"}},
                        ]
                    }
                }
            ]
        }
        buf = StringIO()
        sys.stdout = buf
        try:
            deploy_generated.verificar_nomes_duplicados_de_escalada("croqui_teste", compiled_data)
        finally:
            sys.stdout = sys.__stdout__

        saida = buf.getvalue()
        self.assertNotIn("Via sem informação", saida)
        self.assertNotIn("Projeto", saida)
        self.assertIn(
            "Aviso: A escalada 'Golpe Ninja' aparece mais de uma vez no croqui 'croqui_teste'",
            saida,
        )

    def test_verificar_escaladas_sem_mapa_resolve_alvo_uid(self):
        compiled_data = {
            "setores_ou_grupos": [
                {
                    "setor": {
                        "escaladas": [
                            {
                                "uid": "uid_mapeada",
                                "via_esportiva": {"nome": "Via Mapeada"},
                            },
                            {"uid": "uid_orfa", "via_esportiva": {"nome": "Via Sem Mapa"}},
                        ],
                        "mapas": [
                            {
                                "pontos_de_interesse": [{"uid": "p1", "rotulo": "01"}],
                                "referencias": [{"alvo_uid": "uid_mapeada", "pontos_uids": ["p1"]}],
                            }
                        ],
                    }
                }
            ]
        }
        buf = StringIO()
        sys.stdout = buf
        try:
            deploy_generated.verificar_escaladas_sem_mapa("croqui_teste", compiled_data)
        finally:
            sys.stdout = sys.__stdout__

        saida = buf.getvalue()
        self.assertNotIn("Via Mapeada", saida)
        self.assertIn(
            "Aviso: A escalada 'Via Sem Mapa' não está referenciada em nenhum mapa no croqui 'croqui_teste'.",
            saida,
        )

    def test_deploy_diferencia_erro_validacao_compilacao_de_erro_interno(self):
        import tempfile

        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao
        from scripts.preparar_submissao_lib import ErroValidacaoCroqui

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_dir = tmp_path / "database"
            out_dir = tmp_path / "generated"

            # Croqui válido
            c_ok = db_dir / "croqui_ok"
            c_ok.mkdir(parents=True)
            (c_ok / "croqui.yaml").write_text(
                f"uid: {gerar_uid()}\n"
                "id: croqui_ok\n"
                "nome: Ok\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )

            # Croqui com erro genuíno de validação (PNG proibido)
            c_png = db_dir / "croqui_png"
            c_png.mkdir(parents=True)
            (c_png / "croqui.yaml").write_text(
                f"uid: {gerar_uid()}\n"
                "id: croqui_png\n"
                "nome: PNG\n"
                "caminho_thumbnail: imagens/capa.png\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )

            # Croqui com erro interno (vazamento de Shadow State ext_metadados)
            c_shadow = db_dir / "croqui_shadow"
            c_shadow.mkdir(parents=True)
            (c_shadow / "croqui.yaml").write_text(
                f"uid: {gerar_uid()}\n"
                "id: croqui_shadow\n"
                "nome: Shadow\n"
                "ext_metadados:\n  caminho: vazado\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )

            # 1. Somente erro genuíno de validação (nenhum compilado) -> ErroValidacaoCompilacao
            with self.assertRaises(deploy_generated.ErroValidacaoCompilacao) as ctx_val:
                deploy_generated.deploy(
                    out_dir,
                    target_paths=[c_png],
                    database_dir=db_dir,
                    is_producao=False,
                    sair_ao_falhar=False,
                )
            self.assertIsInstance(ctx_val.exception.__cause__, ErroValidacaoCroqui)

            # 2. Somente erro genuíno de validação acompanhado de outro croqui válido -> ErroValidacaoCompilacao
            with self.assertRaises(deploy_generated.ErroValidacaoCompilacao) as ctx_val_parcial:
                deploy_generated.deploy(
                    out_dir,
                    target_paths=[c_ok, c_png],
                    database_dir=db_dir,
                    is_producao=False,
                    sair_ao_falhar=False,
                )
            self.assertIsInstance(ctx_val_parcial.exception.__cause__, ErroValidacaoCroqui)

            # 3. Erro interno (Shadow State) -> RuntimeError comum (NÃO ErroValidacaoCompilacao)
            with self.assertRaises(RuntimeError) as ctx_shadow:
                deploy_generated.deploy(
                    out_dir,
                    target_paths=[c_shadow],
                    database_dir=db_dir,
                    is_producao=False,
                    sair_ao_falhar=False,
                )
            self.assertNotIsInstance(ctx_shadow.exception, deploy_generated.ErroValidacaoCompilacao)

            # 4. Mistura de erro de validação + erro interno -> RuntimeError com causa interna
            with self.assertRaises(RuntimeError) as ctx_misto:
                deploy_generated.deploy(
                    out_dir,
                    target_paths=[c_png, c_shadow],
                    database_dir=db_dir,
                    is_producao=False,
                    sair_ao_falhar=False,
                )
            self.assertNotIsInstance(ctx_misto.exception, deploy_generated.ErroValidacaoCompilacao)
            self.assertNotIsInstance(ctx_misto.exception.__cause__, ErroValidacaoCroqui)

    def test_deploy_compila_sidecars_traducao_em_pacotes_binarios_manifesto_e_tamanho(self):
        import tempfile

        from aresta_api.proto.generated import croqui_pb2
        from editor.core.traducoes_croqui import (
            EntradaTraducao,
            SidecarTraducao,
            calcular_hash_origem,
            salvar_sidecar_traducao,
        )
        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        with tempfile.TemporaryDirectory() as tmp_dir:
            raiz = Path(tmp_dir)
            db_dir = raiz / "database"
            out_dir = raiz / "generated"
            c_dir = db_dir / "croqui_i18n"
            c_dir.mkdir(parents=True)

            uid_croqui = gerar_uid()
            uid_setor = gerar_uid()
            desc_setor_orig = "Parede clássica.\n\n![Foto](imagens/foto.webp)"
            (c_dir / "imagens").mkdir(parents=True)
            from PIL import Image

            Image.new("RGB", (64, 64), (10, 20, 30)).save(c_dir / "imagens" / "foto.webp", "WEBP")
            (c_dir / "setor_1.md").write_text(
                f"---\nuid: {uid_setor}\nnome: Setor Sul\n---\n{desc_setor_orig}\n",
                encoding="utf-8",
            )
            (c_dir / "croqui.yaml").write_text(
                f"uid: {uid_croqui}\n"
                "id: croqui_i18n\n"
                "nome: Serra Global\n"
                "idioma_original: pt\n"
                "resumo: Falésia internacional.\n"
                "publicar_croqui: true\n"
                "setores_ou_grupos:\n"
                "  - setor:\n"
                "      caminho: setor_1.md\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )
            sidecar_en = SidecarTraducao(
                idioma="en",
                entidades={
                    uid_croqui: {
                        "resumo": EntradaTraducao(
                            texto="International crag.",
                            hash_origem=calcular_hash_origem("Falésia internacional."),
                            origem="humano",
                        )
                    },
                    uid_setor: {
                        "descricao": EntradaTraducao(
                            texto="Classic wall.\n\n![Photo](imagens/foto.webp)",
                            hash_origem=calcular_hash_origem(desc_setor_orig),
                            origem="ia",
                        )
                    },
                },
            )
            salvar_sidecar_traducao(c_dir / "i18n" / "en.yaml", sidecar_en)
            # Pacote órfão pré-existente deve ser removido na compilação incremental (force=False)
            (out_dir / "croqui_i18n" / "traducoes").mkdir(parents=True)
            (out_dir / "croqui_i18n" / "traducoes" / "fr.binarypb").write_bytes(b"orfao")

            deploy_generated.deploy(
                out_dir,
                database_dir=db_dir,
                is_producao=True,
                force=False,
                sair_ao_falhar=False,
            )

            pacote_en_path = out_dir / "croqui_i18n" / "traducoes" / "en.binarypb"
            self.assertTrue(pacote_en_path.is_file())
            self.assertFalse((out_dir / "croqui_i18n" / "traducoes" / "fr.binarypb").exists())

            from aresta_api.proto.generated import traducao_croqui_pb2

            pacote_en = traducao_croqui_pb2.PacoteTraducaoCroqui()
            pacote_en.ParseFromString(pacote_en_path.read_bytes())
            self.assertEqual(pacote_en.croqui_uid, uid_croqui)
            self.assertEqual(pacote_en.idioma, "en")
            self.assertEqual(
                pacote_en.precomputados.origem_geral,
                traducao_croqui_pb2.OrigemTraducaoPacote.MISTA_IA_E_HUMANA,
            )
            self.assertFalse(pacote_en.precomputados.contem_traducao_desatualizada)
            self.assertEqual(pacote_en.precomputados.total_campos_traduzidos, 2)
            self.assertEqual(
                pacote_en.entidades[uid_croqui].campos["resumo"],
                "International crag.",
            )
            # Markdown traduzido recebe aplicar_tabela_nas_imagens mantendo paridade com compilado
            self.assertIn(
                "![Photo](imagens/foto.webp)",
                pacote_en.entidades[uid_setor].campos["descricao"],
            )
            self.assertIn("|", pacote_en.entidades[uid_setor].campos["descricao"])

            # Registrado em arquivos_externos, precomputados.idiomas_traducao_disponiveis e arquivos_serving.yaml
            croqui_comp = croqui_pb2.Croqui()
            croqui_comp.ParseFromString(
                (out_dir / "croqui_i18n" / "compilado.binarypb").read_bytes()
            )
            caminhos_ext = {e.caminho: e.checksum_sha256 for e in croqui_comp.arquivos_externos}
            self.assertIn("traducoes/en.binarypb", caminhos_ext)
            self.assertEqual(list(croqui_comp.precomputados.idiomas_traducao_disponiveis), ["en"])

            manifesto = carregar_yaml(
                (out_dir / "arquivos_serving.yaml").read_text(encoding="utf-8")
            )
            caminhos_serving = {item["caminho_relativo"] for item in manifesto["arquivos"]}
            self.assertIn("croqui_i18n/traducoes/en.binarypb", caminhos_serving)

            # Tamanho de download contabiliza traduções compiladas
            from aresta_api.proto.generated import indice_pb2

            indice_bin = indice_pb2.Indice()
            indice_bin.ParseFromString((out_dir / "indice.binarypb").read_bytes())
            tamanho_pb = (out_dir / "croqui_i18n" / "compilado.binarypb").stat().st_size
            tamanho_img = (out_dir / "croqui_i18n" / "imagens" / "foto.webp").stat().st_size
            tamanho_trad = pacote_en_path.stat().st_size
            self.assertEqual(
                indice_bin.croquis[0].precomputados.tamanho_download_bytes,
                tamanho_pb + tamanho_img + tamanho_trad,
            )

            # Remover sidecars deve limpar pasta traducoes/ na próxima compilação incremental
            (c_dir / "i18n" / "en.yaml").unlink()
            deploy_generated.deploy(
                out_dir,
                database_dir=db_dir,
                is_producao=True,
                force=False,
                sair_ao_falhar=False,
            )
            self.assertFalse(pacote_en_path.exists())
            self.assertFalse((out_dir / "croqui_i18n" / "traducoes").exists())

    def test_deploy_falha_fail_fast_em_sidecar_invalido_ou_vazamento_shadow_state_i18n(self):
        import tempfile

        from editor.core.traducoes_croqui import ErroValidacaoTraducao
        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        with tempfile.TemporaryDirectory() as tmp_dir:
            raiz = Path(tmp_dir)
            db_dir = raiz / "database"
            out_dir = raiz / "generated"

            # 1. Sidecar com idioma não suportado -> ErroValidacaoCompilacao causada por ErroValidacaoTraducao
            c_invalido = db_dir / "croqui_i18n_invalido"
            (c_invalido / "i18n").mkdir(parents=True)
            (c_invalido / "croqui.yaml").write_text(
                f"uid: {gerar_uid()}\n"
                "id: croqui_i18n_invalido\n"
                "nome: Invalido\n"
                "idioma_original: pt\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )
            (c_invalido / "i18n" / "xx.yaml").write_text(
                "# SPDX-License-Identifier: ODbL-1.0\nidioma: xx\nentidades: {}\n",
                encoding="utf-8",
            )
            with self.assertRaises(deploy_generated.ErroValidacaoCompilacao) as ctx_invalido:
                deploy_generated.deploy(
                    out_dir,
                    target_paths=[c_invalido],
                    database_dir=db_dir,
                    is_producao=False,
                    sair_ao_falhar=False,
                )
            self.assertIsInstance(ctx_invalido.exception.__cause__, ErroValidacaoTraducao)

            # 2. Croqui com sidecar i18n/ mas sem idioma_original -> ErroValidacaoTraducao
            c_sem_idioma = db_dir / "croqui_sem_idioma"
            (c_sem_idioma / "i18n").mkdir(parents=True)
            (c_sem_idioma / "croqui.yaml").write_text(
                f"uid: {gerar_uid()}\n"
                "id: croqui_sem_idioma\n"
                "nome: Sem Idioma\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )
            (c_sem_idioma / "i18n" / "en.yaml").write_text(
                "# SPDX-License-Identifier: ODbL-1.0\nidioma: en\nentidades: {}\n",
                encoding="utf-8",
            )
            with self.assertRaises(deploy_generated.ErroValidacaoCompilacao) as ctx_sem_idioma:
                deploy_generated.deploy(
                    out_dir,
                    target_paths=[c_sem_idioma],
                    database_dir=db_dir,
                    is_producao=False,
                    sair_ao_falhar=False,
                )
            self.assertIsInstance(ctx_sem_idioma.exception.__cause__, ErroValidacaoTraducao)
            with self.assertRaises(ErroValidacaoTraducao):
                deploy_generated.sincronizar_traducoes_exportaveis(
                    c_sem_idioma,
                    out_dir / "croqui_sem_idioma",
                    {"id": "croqui_sem_idioma"},
                    {},
                )

            # 3. Vazamento de Shadow State dentro de i18n/*.yaml (modo RAM) -> ValueError / RuntimeError
            c_vazado = db_dir / "croqui_vazado_i18n"
            (c_vazado / "i18n").mkdir(parents=True)
            (c_vazado / "croqui.yaml").write_text(
                f"uid: {gerar_uid()}\n"
                "id: croqui_vazado_i18n\n"
                "nome: Vazado\n"
                "idioma_original: pt\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )
            (c_vazado / "i18n" / "en.yaml").write_text(
                "# SPDX-License-Identifier: ODbL-1.0\n"
                "idioma: en\n"
                "entidades:\n"
                "  ext_metadados: vazado\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                deploy_generated.validar_sem_extensoes_vazadas(
                    c_vazado,
                    dados_croqui_memoria={"id": "croqui_vazado_i18n"},
                    cache_md_memoria={},
                )

    def test_passo_c_recalcula_tamanho_download_preservado_com_anexos_e_traducoes(self):
        import tempfile

        from aresta_api.proto.generated import indice_pb2

        with tempfile.TemporaryDirectory() as tmp_dir:
            out_dir = Path(tmp_dir)
            deploy_generated.GENERATED_DIR = out_dir
            c_dir = out_dir / "croqui_pres"
            (c_dir / "imagens").mkdir(parents=True)
            (c_dir / "anexos").mkdir(parents=True)
            (c_dir / "traducoes").mkdir(parents=True)
            (c_dir / "compilado.binarypb").write_bytes(b"p" * 100)
            (c_dir / "imagens" / "foto.webp").write_bytes(b"i" * 200)
            (c_dir / "anexos" / "doc.pdf").write_bytes(b"a" * 300)
            (c_dir / "traducoes" / "en.binarypb").write_bytes(b"t" * 400)

            resumo_pres = indice_pb2.ResumoCroqui(
                id="croqui_pres",
                croqui_uid="CrqPres0000001",
                nome="Preservado",
                caminho_relativo="croqui_pres/compilado.binarypb",
            )
            indice = deploy_generated.passo_c_gerar_indice(
                compilados=[],
                checksums={},
                preservados=[resumo_pres],
                is_producao=True,
            )
            self.assertEqual(len(indice.croquis), 1)
            self.assertEqual(indice.croquis[0].precomputados.tamanho_download_bytes, 1000)

    def test_deploy_poda_traducoes_orfas_e_omite_pacote_vazio(self):
        import tempfile

        from aresta_api.proto.generated import traducao_croqui_pb2
        from editor.core.traducoes_croqui import (
            EntradaTraducao,
            SidecarTraducao,
            calcular_hash_origem,
            salvar_sidecar_traducao,
        )
        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        with tempfile.TemporaryDirectory() as tmp_dir:
            raiz = Path(tmp_dir)
            db_dir = raiz / "database"
            out_dir = raiz / "generated"

            uid_c = gerar_uid()
            c_dir = db_dir / "croqui_orfao_ok"
            (c_dir / "i18n").mkdir(parents=True)
            (c_dir / "croqui.yaml").write_text(
                "# SPDX-License-Identifier: ODbL-1.0\n"
                "# Copyright (C) 2026 Aresta Climb Contributors\n"
                f"uid: {uid_c}\n"
                "id: croqui_orfao_ok\n"
                "nome: Croqui Orfao OK\n"
                "resumo: Resumo vivo\n"
                "idioma_original: pt-BR\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )
            h_resumo = calcular_hash_origem("Resumo vivo")
            salvar_sidecar_traducao(
                c_dir / "i18n" / "en.yaml",
                SidecarTraducao(
                    idioma="en",
                    entidades={
                        uid_c: {
                            "resumo": EntradaTraducao(
                                texto="Live summary", hash_origem=h_resumo, origem="humano"
                            )
                        },
                        "UidOrfao000001": {
                            "descricao": EntradaTraducao(
                                texto="Orphan", hash_origem=h_resumo, origem="ia"
                            )
                        },
                    },
                ),
            )
            salvar_sidecar_traducao(
                c_dir / "i18n" / "fr.yaml",
                SidecarTraducao(
                    idioma="fr",
                    entidades={
                        "UidOrfao000001": {
                            "descricao": EntradaTraducao(
                                texto="Orphelin", hash_origem=h_resumo, origem="ia"
                            )
                        }
                    },
                ),
            )
            # Pacote antigo de fr.binarypb deve ser removido após a poda
            (out_dir / "croqui_orfao_ok" / "traducoes").mkdir(parents=True)
            (out_dir / "croqui_orfao_ok" / "traducoes" / "fr.binarypb").write_bytes(b"antigo")

            deploy_generated.deploy(
                out_dir,
                target_paths=[c_dir],
                database_dir=db_dir,
                is_producao=False,
                sair_ao_falhar=False,
            )

            pacote_en_path = out_dir / "croqui_orfao_ok" / "traducoes" / "en.binarypb"
            self.assertTrue(pacote_en_path.is_file())
            self.assertFalse((out_dir / "croqui_orfao_ok" / "traducoes" / "fr.binarypb").exists())
            self.assertFalse((c_dir / "i18n" / "fr.yaml").exists())

            pacote_en = traducao_croqui_pb2.PacoteTraducaoCroqui()
            pacote_en.ParseFromString(pacote_en_path.read_bytes())
            self.assertEqual(list(pacote_en.entidades.keys()), [uid_c])
            self.assertEqual(pacote_en.entidades[uid_c].campos["resumo"], "Live summary")

            # Compilação direta sobre sidecar contendo apenas órfãos (ex.: modo RAM sem escrita prévia)
            # não emite .binarypb vazio e remove pacotes/pasta traducoes/ obsoletos
            c_so_orfao = db_dir / "croqui_so_orfao"
            (c_so_orfao / "i18n").mkdir(parents=True)
            salvar_sidecar_traducao(
                c_so_orfao / "i18n" / "es.yaml",
                SidecarTraducao(
                    idioma="es",
                    entidades={
                        "UidOrfao000001": {
                            "descricao": EntradaTraducao(
                                texto="Huerfano", hash_origem=h_resumo, origem="ia"
                            )
                        }
                    },
                ),
            )
            dest_so_orfao = out_dir / "croqui_so_orfao"
            (dest_so_orfao / "traducoes").mkdir(parents=True)
            (dest_so_orfao / "traducoes" / "es.binarypb").write_bytes(b"obsoleto")

            ext = deploy_generated.sincronizar_traducoes_exportaveis(
                c_so_orfao,
                dest_so_orfao,
                {"uid": uid_c, "id": "croqui_so_orfao", "idioma_original": "pt-BR"},
                {},
            )
            self.assertEqual(ext, [])
            self.assertFalse((dest_so_orfao / "traducoes").exists())

    def test_contexto_memoria_deploy_persiste_e_remove_traducoes_antes_de_corrigir_database(
        self,
    ):
        """ContextoMemoriaDeploy persiste/remove i18n/ antes de corrigir_database e no fallback."""
        import tempfile

        from editor.core.traducoes_croqui import (
            EntradaTraducao,
            SidecarTraducao,
            calcular_hash_origem,
            salvar_sidecar_traducao,
        )
        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_dir = tmp_path / "database"
            out_dir = tmp_path / "generated"
            c_dir = db_dir / "br_mg_ctx_i18n"
            c_dir.mkdir(parents=True)

            uid_c = gerar_uid()
            h_res = calcular_hash_origem("Summary in English")
            # Cenário crítico: disco ainda tem i18n/en.yaml, mas em memória o idioma_original
            # mudou para 'en', removendo 'en' e adicionando 'pt-BR'
            salvar_sidecar_traducao(
                c_dir / "i18n" / "en.yaml",
                SidecarTraducao(
                    idioma="en",
                    entidades={
                        uid_c: {
                            "resumo": EntradaTraducao(
                                texto="Old en", hash_origem=h_res, origem="humano"
                            )
                        }
                    },
                ),
            )
            croqui_data = {
                "uid": uid_c,
                "id": "br_mg_ctx_i18n",
                "nome": "Contexto I18n",
                "idioma_original": "en",
                "resumo": "Summary in English",
                "ultima_migracao": obter_ultima_versao_migracao(),
            }
            sidecar_pt = SidecarTraducao(
                idioma="pt-BR",
                entidades={
                    uid_c: {
                        "resumo": EntradaTraducao(
                            texto="Resumo em português", hash_origem=h_res, origem="humano"
                        )
                    }
                },
            )

            with deploy_generated.usar_contexto_memoria_deploy(
                [c_dir],
                croqui_data,
                traducoes_salvar={"pt-BR": sidecar_pt},
                traducoes_remover={"en"},
            ) as ctx:
                deploy_generated.deploy(
                    out_dir,
                    target_paths=[c_dir],
                    database_dir=db_dir,
                    is_producao=False,
                    sair_ao_falhar=False,
                )
                self.assertTrue(ctx.traducoes_persistidas)

            self.assertFalse((c_dir / "i18n" / "en.yaml").exists())
            self.assertTrue((c_dir / "i18n" / "pt-BR.yaml").is_file())
            self.assertTrue((out_dir / "br_mg_ctx_i18n" / "traducoes" / "pt-BR.binarypb").is_file())
            self.assertFalse((out_dir / "br_mg_ctx_i18n" / "traducoes" / "en.binarypb").exists())

            # Fallback direto via persistir_contexto_memoria_no_disco remove último idioma e pasta i18n/
            ctx_fallback = deploy_generated.ContextoMemoriaDeploy(
                croqui_data=croqui_data,
                traducoes_remover={"pt-BR"},
            )
            deploy_generated.persistir_contexto_memoria_no_disco(c_dir, ctx_fallback)
            self.assertTrue(ctx_fallback.traducoes_persistidas)
            self.assertFalse((c_dir / "i18n").exists())

    def test_falhas_leitura_corrompida_em_carregar_um_croqui_hashes_e_manifesto(self):
        import tempfile

        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # 1. croqui.yaml com bytes UTF-8 inválidos retorna None com aviso
            pasta_corrompida = tmp_path / "croqui_corrompido"
            pasta_corrompida.mkdir()
            (pasta_corrompida / "croqui.yaml").write_bytes(b"\xff\xfe\xfd")
            self.assertIsNone(deploy_generated.carregar_um_croqui(pasta_corrompida))

            # 2. compilado.binarypb truncado/inválido retorna {}
            pb_corrompido = tmp_path / "compilado.binarypb"
            pb_corrompido.write_bytes(b"\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff")
            self.assertEqual(
                deploy_generated.carregar_hashes_externos_anteriores(pb_corrompido), {}
            )

            # 3. arquivos_serving.yaml corrompido em modo incremental (alvos != None) é reconstruído
            out_dir = tmp_path / "generated"
            out_dir.mkdir()
            (out_dir / "arquivos_serving.yaml").write_bytes(b"\xff\xfe\xfd")
            db_dir = tmp_path / "database"
            c_dir = db_dir / "br_mg_manifesto_ok"
            c_dir.mkdir(parents=True)
            (c_dir / "croqui.yaml").write_text(
                f"# SPDX-License-Identifier: ODbL-1.0\n"
                f"# Copyright (C) 2026 Aresta Climb Contributors\n"
                f"uid: {gerar_uid()}\n"
                f"id: br_mg_manifesto_ok\n"
                f"nome: Manifesto OK\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )
            deploy_generated.deploy(
                out_dir,
                target_paths=[c_dir],
                database_dir=db_dir,
                is_producao=False,
                sair_ao_falhar=False,
            )
            self.assertIn(
                "br_mg_manifesto_ok/compilado.binarypb",
                (out_dir / "arquivos_serving.yaml").read_text(encoding="utf-8"),
            )

    def test_deploy_preserva_picos_parceiros_existente_no_manifesto(self):
        import tempfile

        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "generated"
            out_dir.mkdir()
            (out_dir / "picos_parceiros.binarypb").write_bytes(b"catalogo-parceiros-existente")

            db_dir = tmp_path / "database"
            c_dir = db_dir / "br_mg_editor_isolado"
            c_dir.mkdir(parents=True)
            (c_dir / "croqui.yaml").write_text(
                f"# SPDX-License-Identifier: ODbL-1.0\n"
                f"# Copyright (C) 2026 Aresta Climb Contributors\n"
                f"uid: {gerar_uid()}\n"
                f"id: br_mg_editor_isolado\n"
                f"nome: Editor Isolado\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )

            deploy_generated.deploy(
                out_dir,
                target_paths=[c_dir],
                database_dir=db_dir,
                is_producao=False,
                sair_ao_falhar=False,
            )
            manifesto = (out_dir / "arquivos_serving.yaml").read_text(encoding="utf-8")
            self.assertIn("picos_parceiros.binarypb", manifesto)

    def test_deploy_nunca_importa_validador_picos_parceiros_em_subprocesso(self):
        """Prova em processo isolado que `deploy()` não importa nem depende de `validador_picos_parceiros_lib`."""
        import subprocess
        import tempfile

        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "generated"
            db_dir = tmp_path / "database"
            c_dir = db_dir / "br_mg_isolamento_editor"
            c_dir.mkdir(parents=True)
            (c_dir / "croqui.yaml").write_text(
                f"# SPDX-License-Identifier: ODbL-1.0\n"
                f"# Copyright (C) 2026 Aresta Climb Contributors\n"
                f"uid: {gerar_uid()}\n"
                f"id: br_mg_isolamento_editor\n"
                f"nome: Isolamento Editor\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )
            codigo = (
                "import sys\n"
                "from pathlib import Path\n"
                "class _BloqueadorParceiros:\n"
                "    def find_spec(self, fullname, path=None, target=None):\n"
                "        if fullname == 'scripts.validador_picos_parceiros_lib':\n"
                "            raise ModuleNotFoundError('Bloqueado: deploy() não pode depender de parceiros')\n"
                "        return None\n"
                "sys.meta_path.insert(0, _BloqueadorParceiros())\n"
                "from scripts import deploy_generated\n"
                f"deploy_generated.deploy(Path({str(out_dir)!r}), target_paths=[Path({str(c_dir)!r})], "
                f"database_dir=Path({str(db_dir)!r}), is_producao=False, sair_ao_falhar=False)\n"
            )
            res = subprocess.run(
                [sys.executable, "-c", codigo],
                cwd=ROOT_DIR,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, f"stderr={res.stderr}\nstdout={res.stdout}")

    def test_compilar_apenas_parceiros_gera_binarypb_e_atualiza_manifesto(self):
        import tempfile

        from aresta_api.proto.generated import picos_parceiros_pb2

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_dir = tmp_path / "database"
            db_dir.mkdir()
            parc_dir = tmp_path / "parceiros"
            parc_dir.mkdir()
            (parc_dir / "dapraescalar.yaml").write_text(
                "# SPDX-License-Identifier: ODbL-1.0\n"
                "# Copyright (C) 2026 Aresta Climb Contributors\n"
                "origem: dapraescalar\n"
                "picos:\n"
                "  - uid: DeployParc0001\n"
                "    nome: Pedra Teste\n"
                "    cidade: Itabirito\n"
                "    estado: MG\n"
                "    pais_iso2: BR\n"
                "    latitude: -20.25\n"
                "    longitude: -43.80\n"
                "    altitude_m: 1200.0\n",
                encoding="utf-8",
            )
            out_dir = tmp_path / "generated"
            out_dir.mkdir()
            (out_dir / "arquivos_serving.yaml").write_text(
                "arquivos:\n- caminho_relativo: indice.binarypb\n  checksum_sha256: h_ind\n",
                encoding="utf-8",
            )

            saida = deploy_generated.compilar_apenas_parceiros(
                out_dir, parceiros_dir=parc_dir, database_dir=db_dir
            )
            self.assertTrue(saida.is_file())
            self.assertFalse((out_dir / "indice.binarypb").exists())
            cat = picos_parceiros_pb2.CatalogoPicosParceiros()
            cat.ParseFromString(saida.read_bytes())
            self.assertEqual([p.uid for p in cat.picos], ["DeployParc0001"])
            self.assertIn(
                "picos_parceiros.binarypb",
                (out_dir / "arquivos_serving.yaml").read_text(encoding="utf-8"),
            )

    def test_compilar_apenas_parceiros_sem_atualizar_manifesto(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_dir = tmp_path / "database"
            db_dir.mkdir()
            parc_dir = tmp_path / "parceiros"
            parc_dir.mkdir()
            out_sem_man = tmp_path / "generated_sem_manifesto"

            saida_sem_man = deploy_generated.compilar_apenas_parceiros(
                out_sem_man,
                parceiros_dir=parc_dir,
                database_dir=db_dir,
                atualizar_manifesto=False,
            )
            self.assertTrue(saida_sem_man.is_file())
            self.assertFalse((out_sem_man / "arquivos_serving.yaml").exists())

    def test_executar_cli_deploy_apenas_parceiros_sucesso_e_erro(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_dir = tmp_path / "database"
            db_dir.mkdir()
            parc_dir = tmp_path / "parceiros"
            parc_dir.mkdir()
            out_dir = tmp_path / "generated"

            rc_ok = deploy_generated.executar_cli_deploy(
                [
                    "--apenas-parceiros",
                    "--output-dir",
                    str(out_dir),
                    "--parceiros-dir",
                    str(parc_dir),
                    "--database-dir",
                    str(db_dir),
                ]
            )
            self.assertEqual(rc_ok, 0)
            self.assertTrue((out_dir / "picos_parceiros.binarypb").is_file())

            (parc_dir / "invalido.yaml").write_text("picos: [quebrado\n", encoding="utf-8")
            rc_erro = deploy_generated.executar_cli_deploy(
                [
                    "--apenas-parceiros",
                    "--output-dir",
                    str(out_dir),
                    "--parceiros-dir",
                    str(parc_dir),
                    "--database-dir",
                    str(db_dir),
                ]
            )
            self.assertEqual(rc_erro, 1)

    def test_executar_cli_deploy_rebuild_completo_compila_parceiros_e_chama_saude(self):
        import tempfile

        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_dir = tmp_path / "database"
            c_dir = db_dir / "br_mg_cli_full"
            c_dir.mkdir(parents=True)
            (c_dir / "croqui.yaml").write_text(
                f"# SPDX-License-Identifier: ODbL-1.0\n"
                f"# Copyright (C) 2026 Aresta Climb Contributors\n"
                f"uid: {gerar_uid()}\n"
                f"id: br_mg_cli_full\n"
                f"nome: CLI Full\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )
            parc_dir = tmp_path / "parceiros"
            parc_dir.mkdir()
            out_dir = tmp_path / "generated"
            chamadas_saude: list[object] = []

            rc_com_parc = deploy_generated.executar_cli_deploy(
                [
                    "--output-dir",
                    str(out_dir),
                    "--parceiros-dir",
                    str(parc_dir),
                    "--database-dir",
                    str(db_dir),
                    "--no-producao",
                ],
                atualizador_saude=lambda alvos: chamadas_saude.append(alvos) is None,
            )
            self.assertEqual(rc_com_parc, 0)
            self.assertTrue((out_dir / "picos_parceiros.binarypb").is_file())
            self.assertEqual(chamadas_saude, [None])

    def test_executar_cli_deploy_rebuild_sem_pasta_parceiros_e_alvo_invalido_retorna_1(self):
        import tempfile

        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_dir = tmp_path / "database"
            c_dir = db_dir / "br_mg_cli_sem_parc"
            c_dir.mkdir(parents=True)
            (c_dir / "croqui.yaml").write_text(
                f"# SPDX-License-Identifier: ODbL-1.0\n"
                f"# Copyright (C) 2026 Aresta Climb Contributors\n"
                f"uid: {gerar_uid()}\n"
                f"id: br_mg_cli_sem_parc\n"
                f"nome: CLI Sem Parc\n"
                f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
                encoding="utf-8",
            )
            out_sem_parc = tmp_path / "generated_sem_parc"
            rc_sem_parc = deploy_generated.executar_cli_deploy(
                [
                    "--output-dir",
                    str(out_sem_parc),
                    "--parceiros-dir",
                    str(tmp_path / "parceiros_inexistente"),
                    "--database-dir",
                    str(db_dir),
                    "--no-producao",
                    "--no-status",
                ]
            )
            self.assertEqual(rc_sem_parc, 0)
            self.assertFalse((out_sem_parc / "picos_parceiros.binarypb").exists())

            # Target específico válido pula recomposição de parceiros; target inválido retorna exit 1
            rc_target = deploy_generated.executar_cli_deploy(
                [
                    "--target",
                    str(c_dir),
                    "--output-dir",
                    str(out_sem_parc),
                    "--database-dir",
                    str(db_dir),
                    "--no-producao",
                    "--no-status",
                ]
            )
            self.assertEqual(rc_target, 0)

            rc_alvo_invalido = deploy_generated.executar_cli_deploy(
                [
                    "--target",
                    str(tmp_path / "croqui_inexistente"),
                    "--output-dir",
                    str(out_sem_parc),
                    "--database-dir",
                    str(db_dir),
                    "--no-status",
                ]
            )
            self.assertEqual(rc_alvo_invalido, 1)


if __name__ == "__main__":
    unittest.main()

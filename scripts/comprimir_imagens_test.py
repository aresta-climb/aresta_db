# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.comprimir_imagens import (
    comprimir_imagem,
    comprimir_imagem_para_bytes,
    main,
    processar_diretorio,
)


class TestComprimirImagens(unittest.TestCase):
    def setUp(self):
        # Create a temporary directory for file tests
        self.test_dir = tempfile.TemporaryDirectory()
        self.test_dir_path = Path(self.test_dir.name)

    def tearDown(self):
        self.test_dir.cleanup()

    def criar_imagem_teste(self, width, height, color="red"):
        img = Image.new("RGB", (width, height), color=color)
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        return buf.getvalue()

    def test_comprimir_imagem_para_bytes_diminui_area(self):
        # Imagem maior que max_area 100x100 = 10000
        img_bytes = self.criar_imagem_teste(200, 200)  # Area = 40000

        # Comprimir com max_area 10000 (100x100)
        resultado, final_w, final_h = comprimir_imagem_para_bytes(
            img_bytes, quality=80, max_area=10000
        )

        self.assertIsNotNone(resultado)
        self.assertIsInstance(resultado, bytes)

        # Verificar o tamanho usando PIL
        with Image.open(io.BytesIO(resultado)) as final_img:
            self.assertEqual(final_img.format, "WEBP")
            area = final_img.width * final_img.height
            self.assertLessEqual(area, 10000)
            self.assertEqual(final_w, final_img.width)
            self.assertEqual(final_h, final_img.height)

            # Since aspect ratio is 1:1, it should be exactly 100x100
            self.assertEqual(final_img.width, 100)
            self.assertEqual(final_img.height, 100)

    def test_comprimir_imagem_para_bytes_mantem_formato_se_menor(self):
        # Imagem menor que a area maxima
        img_bytes = self.criar_imagem_teste(50, 50)

        # Comprimir
        resultado, final_w, final_h = comprimir_imagem_para_bytes(
            img_bytes, quality=80, max_area=10000
        )

        # Deve converter para WEBP de qualquer forma
        self.assertIsNotNone(resultado)
        with Image.open(io.BytesIO(resultado)) as final_img:
            self.assertEqual(final_img.format, "WEBP")
            self.assertEqual(final_img.width, 50)
            self.assertEqual(final_img.height, 50)

    def test_comprimir_imagem_para_bytes_ja_eh_webp_pequeno(self):
        # Se for um webp menor que o limite, talvez possamos retornar os mesmos bytes?
        # A especificacao nao fala se converte webp pequeno de volta para webp.
        # Vamos assumir que sempre processa, pois a UI precisa ler os bytes como webp.
        pass

    def test_comprimir_imagem_substitui_arquivo(self):
        # Criar imagem local de 200x200 (area 40000)
        file_path = self.test_dir_path / "teste.jpg"
        with open(file_path, "wb") as f:
            f.write(self.criar_imagem_teste(200, 200))

        # Comprimir para max_area 10000
        teve_alteracao = comprimir_imagem(file_path, quality=80, max_area=10000)

        self.assertTrue(teve_alteracao)
        self.assertFalse(file_path.exists(), "Original jpg should have been deleted")

        webp_path = file_path.with_suffix(".webp")
        self.assertTrue(webp_path.exists(), "Webp file should have been created")

        with Image.open(webp_path) as img:
            self.assertEqual(img.format, "WEBP")
            self.assertEqual(img.width, 100)
            self.assertEqual(img.height, 100)

    def test_comprimir_imagem_preserva_extensao_webp(self):
        # Criar imagem local de 200x200 (area 40000) ja como .webp
        file_path = self.test_dir_path / "teste.webp"
        with open(file_path, "wb") as f:
            img = Image.new("RGB", (200, 200), color="blue")
            img.save(f, format="WEBP")

        # Comprimir para max_area 10000
        teve_alteracao = comprimir_imagem(file_path, quality=80, max_area=10000)

        self.assertTrue(teve_alteracao)
        self.assertTrue(file_path.exists())

        with Image.open(file_path) as img:
            self.assertEqual(img.format, "WEBP")
            self.assertEqual(img.width, 100)
            self.assertEqual(img.height, 100)

    def test_comprimir_imagem_converte_modo_paleta_pula_webp_pequeno_e_trata_erros(self):
        # Imagem em modo L (grayscale) converte para RGB/RGBA antes de salvar como WebP
        img_l = Image.new("L", (40, 40), color=128)
        buf_l = io.BytesIO()
        img_l.save(buf_l, format="PNG")
        res_bytes, w, h = comprimir_imagem_para_bytes(buf_l.getvalue(), quality=80, max_area=10000)
        self.assertEqual((w, h), (40, 40))
        with Image.open(io.BytesIO(res_bytes)) as webp_l:
            self.assertEqual(webp_l.format, "WEBP")

        # WebP já dentro do limite retorna False sem reprocessar
        webp_pequeno = self.test_dir_path / "pequeno.webp"
        Image.new("RGB", (30, 30), color="green").save(webp_pequeno, format="WEBP")
        self.assertFalse(comprimir_imagem(webp_pequeno, quality=80, max_area=10000))

        # Falha ao remover original após conversão é registrada sem quebrar o retorno True
        jpg_locked = self.test_dir_path / "travado.jpg"
        jpg_locked.write_bytes(self.criar_imagem_teste(80, 80))

        def _falhar_remocao(_p: Path) -> None:
            raise PermissionError("em uso")

        self.assertTrue(
            comprimir_imagem(jpg_locked, quality=80, max_area=10000, removedor=_falhar_remocao)
        )
        self.assertTrue(jpg_locked.with_suffix(".webp").exists())

        # Arquivo corrompido retorna False sem lançar exceção
        corrompido = self.test_dir_path / "corrompido.png"
        corrompido.write_bytes(b"nao_eh_imagem")
        self.assertFalse(comprimir_imagem(corrompido, quality=80, max_area=10000))

    def test_processar_diretorio_e_main_cli(self):
        # Diretório vazio
        pasta_vazia = self.test_dir_path / "vazia"
        pasta_vazia.mkdir()
        processar_diretorio(pasta_vazia, quality=80, max_area=10000, recursivo=False)

        # Diretório com imagens, .tmp.webp ignorado, subdiretório e raw_pdf_contents ignorado
        pasta_lote = self.test_dir_path / "lote"
        sub = pasta_lote / "sub"
        raw_pdf = pasta_lote / "raw_pdf_contents"
        sub.mkdir(parents=True)
        raw_pdf.mkdir(parents=True)

        (pasta_lote / "a.png").write_bytes(self.criar_imagem_teste(120, 120))
        (pasta_lote / "ignorar.tmp.webp").write_bytes(b"tmp")
        (pasta_lote / "ja_ok.webp").write_bytes(
            comprimir_imagem_para_bytes(self.criar_imagem_teste(20, 20), 80, 10000)[0]
        )
        (sub / "b.jpg").write_bytes(self.criar_imagem_teste(120, 120))
        (raw_pdf / "c.png").write_bytes(self.criar_imagem_teste(120, 120))

        # Modo não recursivo otimiza apenas raiz
        processar_diretorio(pasta_lote, quality=80, max_area=10000, recursivo=False)
        self.assertTrue((pasta_lote / "a.webp").exists())
        self.assertTrue((sub / "b.jpg").exists())

        # Modo recursivo via main() otimiza sub/ mas ignora raw_pdf_contents/
        main([str(pasta_lote), "--max-area", "10000", "--recursivo"])
        self.assertTrue((sub / "b.webp").exists())
        self.assertTrue((raw_pdf / "c.png").exists())
        self.assertFalse((raw_pdf / "c.webp").exists())

        # main() em arquivo único e em caminho inexistente
        arq_unico = self.test_dir_path / "unico.jpg"
        arq_unico.write_bytes(self.criar_imagem_teste(120, 120))
        main([str(arq_unico), "--max-area", "10000"])
        self.assertTrue(arq_unico.with_suffix(".webp").exists())

        main([str(self.test_dir_path / "nao_existe")])


if __name__ == "__main__":
    unittest.main()

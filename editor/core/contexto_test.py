# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import unittest

from editor.core.contexto import ContextoUIPath


class ContextoUIPathTest(unittest.TestCase):
    def test_parse_vazio(self):
        ctx = ContextoUIPath("")
        self.assertIsNone(ctx.pagina)
        self.assertEqual(ctx.caminho_local_arvore, "")
        self.assertIsNone(ctx.arquivo_mapa)

    def test_parse_none(self):
        ctx = ContextoUIPath(None)
        self.assertIsNone(ctx.pagina)
        self.assertEqual(ctx.caminho_local_arvore, "")
        self.assertIsNone(ctx.arquivo_mapa)

    def test_parse_dados(self):
        uri = "page:dados/node:root/node:Croqui/expando:setores_ou_grupos"
        ctx = ContextoUIPath(uri)
        self.assertEqual(ctx.pagina, "dados")
        self.assertEqual(
            ctx.caminho_local_arvore, "node:root/node:Croqui/expando:setores_ou_grupos"
        )
        self.assertIsNone(ctx.arquivo_mapa)

    def test_parse_mapas(self):
        uri = "page:mapas/file:setor_principal.md"
        ctx = ContextoUIPath(uri)
        self.assertEqual(ctx.pagina, "mapas")
        self.assertEqual(ctx.arquivo_mapa, "setor_principal.md")
        self.assertEqual(ctx.caminho_local_arvore, "")

    def test_parse_imagens(self):
        uri = "page:imagens/file:foto_setor.webp"
        ctx = ContextoUIPath(uri)
        self.assertEqual(ctx.pagina, "imagens")
        self.assertEqual(ctx.arquivo_mapa, "foto_setor.webp")
        self.assertEqual(ctx.caminho_local_arvore, "")

    def test_parse_legado(self):
        uri = "node:root/node:Croqui"
        ctx = ContextoUIPath(uri)
        self.assertIsNone(ctx.pagina)
        self.assertEqual(ctx.caminho_local_arvore, "node:root/node:Croqui")
        self.assertIsNone(ctx.arquivo_mapa)
        self.assertIsNone(ctx.campo_alvo)

    def test_parse_dados_com_campo_alvo(self):
        uri = "page:dados/node:root/node:Croqui/campo:url_google_maps"
        ctx = ContextoUIPath(uri)
        self.assertEqual(ctx.pagina, "dados")
        self.assertEqual(ctx.caminho_local_arvore, "node:root/node:Croqui")
        self.assertEqual(ctx.campo_alvo, "url_google_maps")
        self.assertIsNone(ctx.arquivo_mapa)

    def test_parse_legado_com_campo_alvo(self):
        uri = "node:root/node:Croqui/campo:revisado_manualmente"
        ctx = ContextoUIPath(uri)
        self.assertIsNone(ctx.pagina)
        self.assertEqual(ctx.caminho_local_arvore, "node:root/node:Croqui")
        self.assertEqual(ctx.campo_alvo, "revisado_manualmente")

    def test_parse_mapas_por_caminho_arvore(self):
        uri = (
            "page:mapas/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:mapas/item:0"
        )
        ctx = ContextoUIPath(uri)
        self.assertEqual(ctx.pagina, "mapas")
        self.assertIsNone(ctx.arquivo_mapa)
        self.assertEqual(
            ctx.caminho_local_arvore,
            "node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:mapas/item:0",
        )
        self.assertIsNone(ctx.campo_alvo)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors


class ContextoUIPath:
    """
    Classe utilitária para analisar strings globais de contexto de foco na UI.
    A string (URI) segue o formato: page:<pagina>/<restante>
    Ex: 'page:dados/node:root/node:Croqui/node:paginas/expando:explorar'
    Ex: 'page:mapas/file:setor_principal.md'
    """

    def __init__(self, raw_path: str | None = None) -> None:
        self.raw_path: str = raw_path if raw_path else ""
        self._pagina: str | None = None
        self._caminho_local_arvore: str = ""
        self._arquivo_mapa: str | None = None
        self._campo_alvo: str | None = None

        self._parse()

    def _parse(self) -> None:
        if not self.raw_path:
            return

        partes = self.raw_path.split("/", 1)
        primeira_parte = partes[0]

        if primeira_parte.startswith("page:"):
            self._pagina = primeira_parte.split(":", 1)[1]
            if len(partes) > 1:
                resto = partes[1]
                if self._pagina in ("mapas", "imagens") and resto.startswith("file:"):
                    self._arquivo_mapa = resto.split(":", 1)[1]
                else:
                    self._caminho_local_arvore = resto
        else:
            # Caso não tenha prefixo de página, assume que o path inteiro é o caminho da árvore local.
            self._caminho_local_arvore = self.raw_path

        if "/campo:" in self._caminho_local_arvore:
            caminho_arvore, campo = self._caminho_local_arvore.rsplit("/campo:", 1)
            self._caminho_local_arvore = caminho_arvore
            self._campo_alvo = campo if campo else None

    @property
    def pagina(self) -> str | None:
        return self._pagina

    @property
    def caminho_local_arvore(self) -> str:
        return self._caminho_local_arvore

    @property
    def arquivo_mapa(self) -> str | None:
        return self._arquivo_mapa

    @property
    def campo_alvo(self) -> str | None:
        return self._campo_alvo

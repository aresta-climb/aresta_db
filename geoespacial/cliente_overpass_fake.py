# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Fake determinístico em memória para ClienteOverpass (malha viária e contexto local)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from geoespacial.cliente_overpass import ClienteOverpass
from geoespacial.transporte_http_streaming import ErroOperacaoGeoespacialCancelada


class ClienteOverpassFake(ClienteOverpass):
    """Fake determinístico em memória para consultas à Overpass API sem rede."""

    def __init__(
        self,
        elementos_padrao: list[dict[str, Any]] | None = None,
        simular_erro: Exception | None = None,
        evento_entrou: threading.Event | None = None,
        evento_liberar: threading.Event | None = None,
    ) -> None:
        super().__init__(url_endpoint="https://overpass.fake/api/interpreter")
        self.elementos_padrao: list[dict[str, Any]] = (
            list(elementos_padrao) if elementos_padrao is not None else []
        )
        self.respostas_por_coordenada: dict[tuple[int, int], list[dict[str, Any]]] = {}
        self.respostas_por_trecho_query: list[tuple[str, list[dict[str, Any]]]] = []
        self.historico_consultas: list[tuple[float, float]] = []
        self.historico_queries_ql: list[str] = []
        self.simular_erro = simular_erro
        self.evento_entrou = evento_entrou
        self.evento_liberar = evento_liberar

    def registrar_resposta(
        self,
        latitude: float,
        longitude: float,
        elementos: list[dict[str, Any]],
    ) -> None:
        """Registra elementos OSM específicos para `(latitude, longitude)`."""
        chave = (round(latitude * 10_000_000), round(longitude * 10_000_000))
        self.respostas_por_coordenada[chave] = list(elementos)

    def registrar_resposta_query(
        self,
        trecho_query: str,
        elementos: list[dict[str, Any]],
    ) -> None:
        """Registra elementos OSM retornados quando `trecho_query` ocorre na query QL."""
        self.respostas_por_trecho_query.append((trecho_query, list(elementos)))

    def consultar_malha(
        self,
        latitude: float,
        longitude: float,
        *,
        ao_progresso: Callable[[str, int], None] | None = None,
        verificador_cancelamento: Callable[[], bool] | None = None,
    ) -> list[dict[str, Any]]:
        """Retorna os elementos pré-configurados por coordenada ou padrão."""
        if ao_progresso is not None:
            ao_progresso("Consultando Overpass em memória...", 25)
        if self.evento_entrou is not None:
            self.evento_entrou.set()
        if self.evento_liberar is not None:
            self.evento_liberar.wait(timeout=2.0)
        if verificador_cancelamento is not None and verificador_cancelamento():
            raise ErroOperacaoGeoespacialCancelada("Operação Overpass cancelada.")
        if self.simular_erro is not None:
            raise self.simular_erro
        self.historico_consultas.append((latitude, longitude))
        chave = (round(latitude * 10_000_000), round(longitude * 10_000_000))
        if chave in self.respostas_por_coordenada:
            return list(self.respostas_por_coordenada[chave])
        return list(self.elementos_padrao)

    def executar_query_ql(
        self,
        query_ql: str,
        *,
        ao_progresso: Callable[[str, int], None] | None = None,
        verificador_cancelamento: Callable[[], bool] | None = None,
        rotulo_operacao: str = "dados OSM",
        pct_inicio: int = 16,
        pct_fim: int = 42,
    ) -> list[dict[str, Any]]:
        """Executa consulta Overpass QL determinística em memória."""
        _ = (rotulo_operacao, pct_fim)
        if verificador_cancelamento is not None and verificador_cancelamento():
            raise ErroOperacaoGeoespacialCancelada("Operação Overpass cancelada.")
        if self.simular_erro is not None:
            raise self.simular_erro
        if ao_progresso is not None:
            ao_progresso("Consultando contexto OSM em memória...", pct_inicio)
        self.historico_queries_ql.append(query_ql)
        for trecho, elementos in self.respostas_por_trecho_query:
            if trecho in query_ql:
                return list(elementos)
        return list(self.elementos_padrao)

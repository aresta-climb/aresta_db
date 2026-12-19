# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de transporte determinístico em memória para o Sentry SDK.
Captura envelopes reais (eventos, anexos binários e métricas `trace_metric`)
sem realizar tráfego de rede externo e permite simular falhas determinísticas de I/O.
"""

import json
from typing import Any

from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport


class TransporteSentryFake(Transport):
    """Transporte em memória compatível com o contrato real de `sentry_sdk.transport.Transport`."""

    def __init__(self, *, erro_ao_enviar: Exception | None = None) -> None:
        super().__init__()
        self.erro_ao_enviar: Exception | None = erro_ao_enviar
        self.envelopes: list[Envelope] = []
        self.eventos: list[dict[str, Any]] = []
        self.anexos_por_evento: list[list[tuple[str, bytes]]] = []
        self.metricas: list[dict[str, Any]] = []
        self.chamadas_flush: int = 0

    def capture_envelope(self, envelope: Envelope) -> None:
        """Registra o envelope recebido, decodificando eventos, anexos e métricas."""
        if self.erro_ao_enviar is not None:
            raise self.erro_ao_enviar

        self.envelopes.append(envelope)
        anexos_deste_envelope: list[tuple[str, bytes]] = []
        tem_evento = False

        for item in envelope.items:
            tipo = item.headers.get("type")
            if tipo == "event":
                tem_evento = True
                self.eventos.append(json.loads(item.get_bytes().decode("utf-8")))
            elif tipo == "attachment":
                nome = str(item.headers.get("filename") or "")
                anexos_deste_envelope.append((nome, item.get_bytes()))
            elif tipo == "trace_metric":
                payload = json.loads(item.get_bytes().decode("utf-8"))
                itens_metrica = payload.get("items", [])
                self.metricas.extend(itens_metrica)

        if tem_evento:
            self.anexos_por_evento.append(anexos_deste_envelope)

    def flush(self, timeout: float, callback: Any | None = None) -> None:
        """Registra explicitamente toda chamada síncrona de `flush` para auditoria de bloqueio."""
        _ = (timeout, callback)
        self.chamadas_flush += 1

    def limpar(self) -> None:
        """Reinicia todos os registros acumulados em memória."""
        self.envelopes.clear()
        self.eventos.clear()
        self.anexos_por_evento.clear()
        self.metricas.clear()
        self.chamadas_flush = 0

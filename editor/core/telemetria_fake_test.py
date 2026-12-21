# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import pytest
import sentry_sdk
from sentry_sdk.attachments import Attachment

from editor.core.telemetria import encerrar_telemetria
from editor.core.telemetria_fake import TransporteSentryFake


def test_transporte_fake_captura_eventos_anexos_e_flush() -> None:
    transporte = TransporteSentryFake()
    sentry_sdk.init(
        dsn="https://public@example.com/1",
        auto_enabling_integrations=False,
        enable_backpressure_handling=False,
        transport=transporte,
    )
    try:
        with sentry_sdk.new_scope() as escopo:
            escopo.add_attachment(bytes=b"dados-diario", filename="diario_pendente.bin")
            escopo.set_tag("etapa_falha", "teste_unit")
            escopo.capture_exception(RuntimeError("falha simulada"))

        assert len(transporte.eventos) == 1
        assert transporte.eventos[0]["tags"]["etapa_falha"] == "teste_unit"
        assert transporte.anexos_por_evento == [[("diario_pendente.bin", b"dados-diario")]]
        assert transporte.chamadas_flush == 0

        sentry_sdk.flush(timeout=1.0)
        assert transporte.chamadas_flush == 1
    finally:
        encerrar_telemetria(timeout=0.5)


def test_transporte_fake_captura_metricas_e_permite_limpar() -> None:
    transporte = TransporteSentryFake()
    sentry_sdk.init(
        dsn="https://public@example.com/1",
        auto_enabling_integrations=False,
        enable_backpressure_handling=False,
        transport=transporte,
    )
    try:
        sentry_sdk.metrics.count(
            "editor.falha_externa",
            1,
            attributes={"etapa": "satelite", "categoria": "timeout"},
        )
        sentry_sdk.flush(timeout=1.0)

        assert len(transporte.metricas) == 1
        metrica = transporte.metricas[0]
        assert metrica["name"] == "editor.falha_externa"
        assert metrica["value"] == 1.0
        assert metrica["attributes"]["etapa"]["value"] == "satelite"
        assert metrica["attributes"]["categoria"]["value"] == "timeout"

        transporte.limpar()
        assert transporte.eventos == []
        assert transporte.anexos_por_evento == []
        assert transporte.metricas == []
        assert transporte.envelopes == []
        assert transporte.chamadas_flush == 0
    finally:
        encerrar_telemetria(timeout=0.5)


def test_transporte_fake_simula_falha_deterministica_de_io() -> None:
    transporte = TransporteSentryFake(erro_ao_enviar=ConnectionError("sem rede"))
    envelope = sentry_sdk.envelope.Envelope()
    envelope.add_item(Attachment(bytes=b"x", filename="a.bin").to_envelope_item())
    with pytest.raises(ConnectionError, match="sem rede"):
        transporte.capture_envelope(envelope)

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from editor.core.temporizador_coalescencia import TemporizadorCoalescencia


class TestTemporizadorCoalescencia:
    def test_agendamento_e_disparo_apos_intervalo(self, qtbot) -> None:
        disparos: list[int] = []
        temporizador = TemporizadorCoalescencia(atraso_padrao_ms=50)

        assert temporizador.esta_ativo() is False

        temporizador.agendar(lambda: disparos.append(1))
        assert temporizador.esta_ativo() is True

        qtbot.waitUntil(lambda: len(disparos) == 1, timeout=1000)
        assert temporizador.esta_ativo() is False
        assert len(disparos) == 1

    def test_reagendamento_reinicia_contagem(self, qtbot) -> None:
        disparos: list[int] = []
        temporizador = TemporizadorCoalescencia(atraso_padrao_ms=80)

        temporizador.agendar(lambda: disparos.append(1))
        qtbot.wait(40)
        assert len(disparos) == 0

        # Reagenda antes de expirar
        temporizador.agendar(lambda: disparos.append(1))
        qtbot.wait(50)
        # 40ms + 50ms = 90ms total, mas o timer reiniciou aos 40ms, então ainda não expirou
        assert len(disparos) == 0

        qtbot.waitUntil(lambda: len(disparos) == 1, timeout=1000)
        assert len(disparos) == 1

    def test_descartar_cancela_execucao(self, qtbot) -> None:
        disparos: list[int] = []
        temporizador = TemporizadorCoalescencia(atraso_padrao_ms=50)

        temporizador.agendar(lambda: disparos.append(1))
        assert temporizador.esta_ativo() is True

        temporizador.descartar()
        assert temporizador.esta_ativo() is False

        qtbot.wait(100)
        assert len(disparos) == 0

    def test_forcar_descarga_executa_imediatamente(self) -> None:
        disparos: list[int] = []
        temporizador = TemporizadorCoalescencia(atraso_padrao_ms=10000)

        temporizador.agendar(lambda: disparos.append(1))
        assert temporizador.esta_ativo() is True

        temporizador.forcar_descarga()
        assert len(disparos) == 1
        assert temporizador.esta_ativo() is False

    def test_forcar_descarga_sem_agendamento_nao_falha(self) -> None:
        temporizador = TemporizadorCoalescencia(atraso_padrao_ms=50)
        assert temporizador.esta_ativo() is False
        temporizador.forcar_descarga()
        assert temporizador.esta_ativo() is False

    def test_agendar_substitui_callback_anterior(self, qtbot) -> None:
        disparos_antigo: list[int] = []
        disparos_novo: list[int] = []
        temporizador = TemporizadorCoalescencia(atraso_padrao_ms=60)

        temporizador.agendar(lambda: disparos_antigo.append(1))
        temporizador.agendar(lambda: disparos_novo.append(1))

        qtbot.waitUntil(lambda: len(disparos_novo) == 1, timeout=1000)
        assert len(disparos_antigo) == 0
        assert len(disparos_novo) == 1

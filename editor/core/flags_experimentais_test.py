# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from editor.core.flags_experimentais import (
    FLAG_HABILITAR_ACP,
    FLAG_HABILITAR_EXPERIMENTAIS,
    FLAG_HABILITAR_NAVEGACAO,
    FLAG_HABILITAR_TRADUCOES,
    FlagsExperimentais,
    interpretar_flags_experimentais_cli,
)


def test_flags_experimentais_iniciam_todas_desabilitadas_por_padrao() -> None:
    flags = FlagsExperimentais()

    assert flags.acp is False
    assert flags.traducoes is False
    assert flags.navegacao is False
    assert flags.campos_ocultos_croqui() == frozenset({"idioma_original", "mapa_navegacao"})


def test_flags_experimentais_todas_habilitadas() -> None:
    flags = FlagsExperimentais.todas_habilitadas()

    assert flags.acp is True
    assert flags.traducoes is True
    assert flags.navegacao is True
    assert flags.campos_ocultos_croqui() == frozenset()


def test_interpretar_flags_cli_sem_argumentos_experimentais_preserva_demais_args() -> None:
    flags, restantes = interpretar_flags_experimentais_cli(
        ["--headless", "database/br_mg_igarape_pedra_grande", "--smoke-test"]
    )

    assert flags == FlagsExperimentais()
    assert restantes == ["--headless", "database/br_mg_igarape_pedra_grande", "--smoke-test"]


def test_interpretar_flags_cli_habilita_flags_individuais_e_preserva_caminho() -> None:
    flags_acp, rest_acp = interpretar_flags_experimentais_cli(
        [FLAG_HABILITAR_ACP, "database/teste"]
    )
    assert flags_acp == FlagsExperimentais(acp=True, traducoes=False, navegacao=False)
    assert rest_acp == ["database/teste"]

    flags_trad, rest_trad = interpretar_flags_experimentais_cli([FLAG_HABILITAR_TRADUCOES])
    assert flags_trad == FlagsExperimentais(acp=False, traducoes=True, navegacao=False)
    assert flags_trad.campos_ocultos_croqui() == frozenset({"mapa_navegacao"})
    assert rest_trad == []

    flags_nav, rest_nav = interpretar_flags_experimentais_cli([FLAG_HABILITAR_NAVEGACAO])
    assert flags_nav == FlagsExperimentais(acp=False, traducoes=False, navegacao=True)
    assert flags_nav.campos_ocultos_croqui() == frozenset({"idioma_original"})
    assert rest_nav == []


def test_interpretar_flags_cli_atalho_habilitar_experimentais_ativa_todas() -> None:
    flags, restantes = interpretar_flags_experimentais_cli(
        ["database/croqui_x", FLAG_HABILITAR_EXPERIMENTAIS]
    )

    assert flags == FlagsExperimentais.todas_habilitadas()
    assert restantes == ["database/croqui_x"]

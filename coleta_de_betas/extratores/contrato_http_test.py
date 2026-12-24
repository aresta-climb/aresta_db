# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários para os contratos HTTP e de busca web usados pelos extratores de betas.
"""

from coleta_de_betas.extratores.cliente_http_fake import (
    BuscadorWebFake,
    ClienteHttpFake,
    RespostaHttpFake,
)
from coleta_de_betas.extratores.contrato_http import (
    BuscadorWebProtocolo,
    ClienteHttpProtocolo,
    RespostaHttpProtocolo,
)


def test_fakes_cumprem_contratos_http_e_busca_web_em_tempo_de_execucao() -> None:
    """Valida que os fakes determinísticos satisfazem os protocolos de produção."""
    resposta = RespostaHttpFake(
        status_code=200, texto="ok", conteudo_bytes=b"ok", dados_json={"a": 1}
    )
    cliente = ClienteHttpFake()
    buscador = BuscadorWebFake()

    assert isinstance(resposta, RespostaHttpProtocolo)
    assert isinstance(cliente, ClienteHttpProtocolo)
    assert isinstance(buscador, BuscadorWebProtocolo)


def test_objeto_incompleto_nao_satisfaz_contratos_http_nem_busca_web() -> None:
    """Garante que objetos sem os métodos exigidos não satisfazem os protocolos."""
    objeto_incompleto = object()

    assert not isinstance(objeto_incompleto, RespostaHttpProtocolo)
    assert not isinstance(objeto_incompleto, ClienteHttpProtocolo)
    assert not isinstance(objeto_incompleto, BuscadorWebProtocolo)

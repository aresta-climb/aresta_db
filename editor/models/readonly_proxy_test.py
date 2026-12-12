# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import pytest

from aresta_api.proto.generated.croqui_pb2 import Croqui, Patrocinador
from editor.models.readonly_proxy import ReadOnlyProxy


def test_readonly_proxy_reads_primitive():
    croqui = Croqui(nome="Teste Inicial")
    proxy = ReadOnlyProxy(croqui)

    assert proxy.nome == "Teste Inicial", "Leitura de campo primitivo falhou"


def test_readonly_proxy_prevents_primitive_assignment():
    croqui = Croqui(nome="Teste Inicial")
    proxy = ReadOnlyProxy(croqui)

    with pytest.raises(RuntimeError, match="Proibido alterar o atributo"):
        proxy.nome = "Mutei!"


def test_readonly_proxy_reads_repeated_and_nested():
    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patrocinador 1")
    proxy = ReadOnlyProxy(croqui)

    assert len(proxy.patrocinadores) == 1, "Falha ao ler tamanho de lista"
    assert proxy.patrocinadores[0].nome == "Patrocinador 1", (
        "Falha ao ler sub-campo de item iterado"
    )

    nomes = [p.nome for p in proxy.patrocinadores]
    assert nomes == ["Patrocinador 1"], "Falha ao iterar em repeated proxy"


def test_readonly_proxy_prevents_nested_assignment():
    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patrocinador 1")
    proxy = ReadOnlyProxy(croqui)

    proxy_patr = proxy.patrocinadores[0]

    with pytest.raises(RuntimeError, match="Proibido alterar o atributo"):
        proxy_patr.nome = "Tentando Hackear"


def test_readonly_proxy_prevents_list_mutation_methods():
    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patrocinador Existente")
    proxy = ReadOnlyProxy(croqui)

    methods = ["add", "append", "extend", "insert", "remove", "pop", "clear", "sort", "reverse"]

    for method in methods:
        with pytest.raises(RuntimeError, match="Proibido chamar"):
            _ = getattr(proxy.patrocinadores, method)


def test_readonly_proxy_prevents_list_setitem():
    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patrocinador Original")
    proxy = ReadOnlyProxy(croqui)

    with pytest.raises(RuntimeError, match="Proibido atribuir itens"):
        proxy.patrocinadores[0] = Patrocinador(nome="Substitui!")


def test_readonly_proxy_prevents_list_delitem():
    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patrocinador Original")
    proxy = ReadOnlyProxy(croqui)

    with pytest.raises(RuntimeError, match="Proibido deletar itens"):
        del proxy.patrocinadores[0]


def test_readonly_proxy_repeated_scalar():
    croqui = Croqui()
    croqui.creditos.append("Renato")

    proxy = ReadOnlyProxy(croqui)
    assert len(proxy.creditos) == 1
    assert proxy.creditos[0] == "Renato"

    with pytest.raises(RuntimeError, match="Proibido chamar 'append'"):
        _ = proxy.creditos.append

    with pytest.raises(RuntimeError, match="Proibido atribuir itens"):
        proxy.creditos[0] = "Hakcer"


def test_readonly_proxy_copia_segura():
    from editor.models.readonly_proxy import _copia_segura

    croqui = Croqui(nome="Teste Deep Copy")
    croqui.patrocinadores.add(nome="Patrocinador Original")
    proxy = ReadOnlyProxy(croqui)

    copia = _copia_segura(proxy)

    assert type(copia) == Croqui, "Cópia deve ser o tipo original da mensagem Protobuf"
    assert copia is not croqui, "A cópia deve ser um objeto diferente na memória"

    assert copia.nome == "Teste Deep Copy"
    assert copia.patrocinadores[0].nome == "Patrocinador Original"

    copia.nome = "Alterado"
    copia.patrocinadores[0].nome = "Patrocinador Alterado"

    assert croqui.nome == "Teste Deep Copy"
    assert croqui.patrocinadores[0].nome == "Patrocinador Original"


def test_readonly_list_proxy_copia_segura():
    from editor.models.readonly_proxy import _copia_segura

    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patrocinador 1")
    croqui.patrocinadores.add(nome="Patrocinador 2")

    proxy = ReadOnlyProxy(croqui)
    lista_proxy = proxy.patrocinadores

    lista_copia = _copia_segura(lista_proxy)

    assert type(lista_copia) == list, "A cópia da lista deve ser uma lista python"
    assert lista_copia is not croqui.patrocinadores, (
        "A cópia não pode ser a lista nativa referenciada em memória!"
    )
    assert len(lista_copia) == 2
    assert type(lista_copia[0]) == Patrocinador
    assert lista_copia[0] is not croqui.patrocinadores[0], (
        "Os elementos internos da lista também devem ser instâncias diferentes (deep copy)"
    )
    assert lista_copia[0].nome == "Patrocinador 1"

    lista_copia[0].nome = "Hackeado"
    assert croqui.patrocinadores[0].nome == "Patrocinador 1"


def test_readonly_proxy_prevents_extension_mutation():
    from aresta_api.proto.generated import croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import ArquivoMarkdown

    md = ArquivoMarkdown(conteudo="# Texto")
    md.Extensions[croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo].caminho_original = "original.md"

    proxy = ReadOnlyProxy(md)

    # Acesso de leitura deve funcionar
    assert (
        proxy.Extensions[croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo].caminho_original
        == "original.md"
    )
    assert croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo in proxy.Extensions

    with pytest.raises(
        RuntimeError,
        match="Violação de Arquitetura MVC: Proibido alterar o atributo 'caminho_novo'",
    ):
        proxy.Extensions[
            croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
        ].caminho_novo = "hackeado.md"

    with pytest.raises(RuntimeError, match="Proibido deletar a extensão"):
        del proxy.Extensions[croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo]

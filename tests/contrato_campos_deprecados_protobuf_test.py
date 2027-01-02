# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Teste de contrato de proibição de mensagens e campos deprecados de Protobuf.

Inspeciona dinamicamente os descritores Protobuf para identificar mensagens e campos marcados
com [deprecated = true] (Pico, Croqui.picos, Croqui.descricao, ResumoCroqui.descricao,
PontoDeInteresse.id, PontoDeInteresse.label, Referencia.ids, Referencia.escalada,
Referencia.setor, Referencia.grupo) e audita a AST dos arquivos Python das pastas
editor/, scripts/, serving/, geoespacial/ e coleta_de_betas/, garantindo que o código
utilize exclusivamente o modelo unificado na raiz de Croqui (permitindo escrita nos
campos legados de v4 estritamente nas funções isoladas de síntese dual-write).
"""

import ast
from pathlib import Path
from typing import Any

from aresta_api.proto.generated import (
    croqui_experimental_pb2,
    croqui_pb2,
    indice_pb2,
)

PASTA_RAIZ: Path = Path(__file__).resolve().parent.parent
PASTAS_AUDITADAS: list[Path] = [
    PASTA_RAIZ / "editor",
    PASTA_RAIZ / "scripts",
    PASTA_RAIZ / "serving",
    PASTA_RAIZ / "geoespacial",
    PASTA_RAIZ / "coleta_de_betas",
]

FUNCOES_SINTESE_DUAL_WRITE_V4: frozenset[str] = frozenset(
    {
        "sintetizar_retrocompatibilidade_pico_v4",
        "sintetizar_retrocompatibilidade_paginas_v4",
    }
)

ARQUIVOS_CATALOGO_PICOS_PARCEIROS: frozenset[str] = frozenset(
    {
        "validador_picos_parceiros_lib.py",
        "validador_picos_parceiros_lib_test.py",
    }
)

NOMES_OBJETO_CATALOGO_PICOS_PARCEIROS: frozenset[str] = frozenset(
    {
        "cat",
        "cat1",
        "cat2",
        "cat_novo",
        "catalogo",
        "novo",
        "anterior",
        "lido",
        "resultado",
        "res",
        "res_vazio",
        "res_inc",
    }
)


def obter_campos_deprecados_por_mensagem() -> dict[str, set[str]]:
    """Extrai dos descritores Protobuf todos os campos marcados como [deprecated = true]."""
    deprecados: dict[str, set[str]] = {}

    def _inspecionar_descriptor(msg_desc: Any) -> None:
        campos = {f.name for f in msg_desc.fields if f.GetOptions().deprecated}
        if campos:
            deprecados[msg_desc.name] = campos
        for nested in msg_desc.nested_types:
            _inspecionar_descriptor(nested)

    for desc_modulo in (
        croqui_pb2.DESCRIPTOR,
        croqui_experimental_pb2.DESCRIPTOR,
        indice_pb2.DESCRIPTOR,
    ):
        for msg_desc in desc_modulo.message_types_by_name.values():
            _inspecionar_descriptor(msg_desc)
    return deprecados


class VisitanteASTCamposDeprecados(ast.NodeVisitor):
    """Analisa a AST de um módulo Python em busca de uso de mensagens ou campos Protobuf deprecados."""

    def __init__(self, caminho_arquivo: Path) -> None:
        self.caminho_arquivo: Path = caminho_arquivo
        self.eh_arquivo_teste: bool = caminho_arquivo.name.endswith("_test.py")
        self.eh_modulo_sintese_v4: bool = (
            caminho_arquivo.resolve()
            == (PASTA_RAIZ / "scripts" / "preparar_submissao_lib.py").resolve()
        )
        self.violacoes: list[tuple[int, str, str]] = []  # (linha, campo, detalhe)
        self._pilha_funcoes: list[str] = []

    def _dentro_de_sintese_v4(self) -> bool:
        return self.eh_modulo_sintese_v4 and bool(
            FUNCOES_SINTESE_DUAL_WRITE_V4.intersection(self._pilha_funcoes)
        )

    def _eh_teste_retrocompatibilidade_compilador(self) -> bool:
        return self.caminho_arquivo.name in (
            "preparar_submissao_lib_test.py",
            "deploy_generated_test.py",
        )

    def _eh_contexto_catalogo_picos_parceiros(self, nome_base: str) -> bool:
        """Autoriza `.picos` apenas em objetos `CatalogoPicosParceiros`/`ResultadoValidacaoParceiros`."""
        return nome_base in NOMES_OBJETO_CATALOGO_PICOS_PARCEIROS and (
            self.caminho_arquivo.name in ARQUIVOS_CATALOGO_PICOS_PARCEIROS
            or "compilar_apenas_parceiros" in self._pilha_funcoes
        )

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._pilha_funcoes.append(node.name)
        self.generic_visit(node)
        self._pilha_funcoes.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._pilha_funcoes.append(node.name)
        self.generic_visit(node)
        self._pilha_funcoes.pop()

    def visit_Assign(self, node: ast.Assign) -> None:
        """Bloqueia atribuições `...['picos'] = ...` e `...['botoes'] = ...` em código de produção fora da síntese v4."""
        if not self.eh_arquivo_teste and not self._dentro_de_sintese_v4():
            for alvo in node.targets:
                if (
                    isinstance(alvo, ast.Subscript)
                    and isinstance(alvo.slice, ast.Constant)
                    and alvo.slice.value in ("picos", "botoes")
                ):
                    chave = str(alvo.slice.value)
                    self.violacoes.append(
                        (
                            node.lineno,
                            chave,
                            f"Escrita na chave legada '{chave}' fora da síntese dual-write v4",
                        )
                    )
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        """Verifica chamadas de instanciação de mensagens Protobuf deprecadas ou com campos deprecados."""
        func_name = ""
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            func_name = node.func.attr

        if func_name in ("Pico", "Botao", "DestinoBotao") and not self._dentro_de_sintese_v4():
            self.violacoes.append(
                (
                    node.lineno,
                    func_name,
                    f"Instanciação direta da mensagem deprecada '{func_name}' (use Croqui/PaginasCroqui)",
                )
            )

        if func_name in ("Croqui", "ResumoCroqui") and not self._dentro_de_sintese_v4():
            campos_proibidos = (
                ("picos", "descricao", "botoes")
                if func_name == "Croqui"
                else ("descricao", "resumo")
            )
            for keyword in node.keywords:
                if keyword.arg in campos_proibidos:
                    self.violacoes.append(
                        (
                            node.lineno,
                            keyword.arg,
                            f"Passagem do campo removido/deprecado '{keyword.arg}' ao instanciar {func_name}",
                        )
                    )

        for keyword in node.keywords:
            if keyword.arg == "resumo_edicao":
                self.violacoes.append(
                    (
                        node.lineno,
                        keyword.arg,
                        "Uso de campo/parâmetro deprecado 'resumo_edicao' em chamada",
                    )
                )

        if func_name in ("PontoDeInteresse", "Referencia") or (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "add"
            and hasattr(node.func.value, "attr")
            and node.func.value.attr in ("referencias", "pontos_de_interesse")
        ):
            if "croqui_model_test.py" not in str(self.caminho_arquivo):
                for keyword in node.keywords:
                    if keyword.arg:
                        if keyword.arg in ("id", "label") and (
                            func_name == "PontoDeInteresse"
                            or (
                                isinstance(node.func, ast.Attribute)
                                and getattr(node.func.value, "attr", "") == "pontos_de_interesse"
                            )
                        ):
                            self.violacoes.append(
                                (
                                    node.lineno,
                                    keyword.arg,
                                    f"Uso de campo deprecado '{keyword.arg}' em POI",
                                )
                            )
                        elif keyword.arg in ("ids", "escalada", "setor", "grupo") and (
                            func_name == "Referencia"
                            or (
                                isinstance(node.func, ast.Attribute)
                                and getattr(node.func.value, "attr", "") == "referencias"
                            )
                        ):
                            self.violacoes.append(
                                (
                                    node.lineno,
                                    keyword.arg,
                                    f"Uso de campo deprecado '{keyword.arg}' em Referência",
                                )
                            )

        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        """Verifica acessos a atributos deprecados em Croqui, ResumoCroqui, POI ou Referência."""
        nome_base = ""
        if isinstance(node.value, ast.Name):
            nome_base = node.value.id.lower()
        elif isinstance(node.value, ast.Attribute):
            nome_base = node.value.attr.lower()

        attr = node.attr

        # 0. Checagem de unificação Pico -> Croqui e PaginasCroqui: .picos, .botoes e Croqui/ResumoCroqui.descricao
        if attr in ("picos", "botoes"):
            eh_picos_parceiros = attr == "picos" and self._eh_contexto_catalogo_picos_parceiros(
                nome_base
            )
            if (
                not self._dentro_de_sintese_v4()
                and not self._eh_teste_retrocompatibilidade_compilador()
                and not eh_picos_parceiros
            ):
                self.violacoes.append(
                    (
                        node.lineno,
                        attr,
                        f"Acesso ao campo deprecado '.{attr}' fora da síntese v4",
                    )
                )
        elif attr == "descricao" and (
            "croqui" in nome_base or nome_base == "resumo" or nome_base.startswith("resumo_")
        ):
            if (
                not self._dentro_de_sintese_v4()
                and not self._eh_teste_retrocompatibilidade_compilador()
            ):
                self.violacoes.append(
                    (
                        node.lineno,
                        attr,
                        f"Acesso ao campo removido/deprecado '{nome_base}.descricao' fora da síntese v4",
                    )
                )
        elif attr == "resumo" and (nome_base == "resumo" or nome_base.startswith("resumo_")):
            self.violacoes.append(
                (
                    node.lineno,
                    attr,
                    f"Acesso ao campo removido '{nome_base}.resumo' em ResumoCroqui (PEA-0023)",
                )
            )

        # 1. Checagem de PontoDeInteresse: .label ou .id (quando nome_base é POI)
        elif attr == "label" and (
            nome_base == "p"
            or any(
                p in nome_base
                for p in (
                    "poi",
                    "ponto",
                    "p1",
                    "p2",
                    "pt",
                    "p_orig",
                    "p_hover",
                    "p_novo",
                    "linha",
                    "geom",
                )
            )
        ):
            self.violacoes.append(
                (
                    node.lineno,
                    attr,
                    f"Acesso ao campo deprecado '{attr}' em POI (use 'rotulo')",
                )
            )
        elif attr == "id" and (
            nome_base == "p"
            or any(
                p in nome_base
                for p in ("poi", "ponto", "p1", "p2", "linha_cand", "sub1", "sub2", "sub3")
            )
        ):
            self.violacoes.append(
                (
                    node.lineno,
                    attr,
                    f"Acesso a '{nome_base}.id' deprecado em POI (use '{nome_base}.uid')",
                )
            )

        # 2. Checagem de Referencia: .ids, .escalada, .setor, .grupo
        elif attr == "ids" and (
            nome_base == "r" or any(r in nome_base for r in ("ref", "referencia"))
        ):
            self.violacoes.append(
                (
                    node.lineno,
                    attr,
                    f"Acesso ao campo deprecado '{nome_base}.ids' (use '{nome_base}.pontos_uids')",
                )
            )
        elif attr in ("escalada", "setor", "grupo") and (
            nome_base == "r" or any(r in nome_base for r in ("ref", "referencia"))
        ):
            # Descarta variáveis de SetorOuGrupo como sg_ref
            if not any(sg in nome_base for sg in ("sg", "setor_ou_grupo")):
                self.violacoes.append(
                    (
                        node.lineno,
                        attr,
                        f"Acesso ao campo deprecado '{nome_base}.{attr}' em Referência (use '{nome_base}.alvo_uid')",
                    )
                )

        # 3. Checagem de CroquiExperimental: .resumo_edicao
        elif attr == "resumo_edicao":
            self.violacoes.append(
                (
                    node.lineno,
                    attr,
                    "Acesso ao campo deprecado 'resumo_edicao' em CroquiExperimental",
                )
            )

        self.generic_visit(node)


def test_proibicao_campos_deprecados_protobuf() -> None:
    """Garante que nenhum arquivo nas pastas auditadas utiliza campos deprecados fora da síntese v4."""
    campos_deprecados = obter_campos_deprecados_por_mensagem()

    # Descritores de mensagem e campos deprecados da unificação Pico -> Croqui e Botao -> PaginasCroqui
    for msg_deprecada in (croqui_pb2.Pico, croqui_pb2.Botao, croqui_pb2.DestinoBotao):
        opcoes_msg = msg_deprecada.DESCRIPTOR.GetOptions()
        assert opcoes_msg.deprecated is True
        assert (
            opcoes_msg.Extensions[croqui_pb2.mensagem_formato_na_ui]
            == croqui_pb2.MensagemFormatoUi.INVISIVEL
        )

    assert "Croqui" in campos_deprecados
    assert {"picos", "descricao", "botoes"}.issubset(campos_deprecados["Croqui"])
    for nome_campo in ("picos", "descricao", "botoes"):
        opcoes_campo = croqui_pb2.Croqui.DESCRIPTOR.fields_by_name[nome_campo].GetOptions()
        assert (
            opcoes_campo.Extensions[croqui_pb2.formato_na_ui] == croqui_pb2.CampoFormatoUi.INVISIVEL
        )

    desc_resumo = indice_pb2.ResumoCroqui.DESCRIPTOR
    assert "descricao" not in desc_resumo.fields_by_name
    assert "resumo" not in desc_resumo.fields_by_name
    assert desc_resumo.fields_by_number.get(3) is None
    assert desc_resumo.fields_by_number.get(13) is None

    # Descritores de POI e Referencia
    assert "PontoDeInteresse" in campos_deprecados
    assert "Referencia" in campos_deprecados
    assert "id" in campos_deprecados["PontoDeInteresse"]
    assert "label" in campos_deprecados["PontoDeInteresse"]
    assert "ids" in campos_deprecados["Referencia"]
    assert "escalada" in campos_deprecados["Referencia"]
    assert "setor" in campos_deprecados["Referencia"]
    assert "grupo" in campos_deprecados["Referencia"]

    total_violacoes: list[str] = []

    for pasta in PASTAS_AUDITADAS:
        assert pasta.exists(), f"Pasta auditada esperada não encontrada: {pasta}"
        for arq in sorted(pasta.rglob("*.py")):
            if "__pycache__" in arq.parts or ".pytest_cache" in arq.parts:
                continue

            try:
                conteudo = arq.read_text(encoding="utf-8")
                arvore = ast.parse(conteudo, filename=str(arq))
            except Exception as e:
                total_violacoes.append(f"{arq}: Erro ao fazer parse AST: {e}")
                continue

            visitante = VisitanteASTCamposDeprecados(arq)
            visitante.visit(arvore)

            for linha, campo, detalhe in visitante.violacoes:
                rel_path = arq.relative_to(PASTA_RAIZ)
                total_violacoes.append(f"{rel_path}:{linha} [{campo}] {detalhe}")

    assert not total_violacoes, (
        f"Foram encontrados {len(total_violacoes)} usos de mensagens/campos deprecados de Protobuf:\n"
        + "\n".join(total_violacoes[:30])
    )


def test_visitante_ast_detecta_acessos_indevidos_a_picos_pico_e_descricao(tmp_path: Path) -> None:
    """Garante que o guardião AST detecta violações reais de `.picos`, `Pico()` e `croqui.descricao`."""
    arq_falso = tmp_path / "modulo_violador.py"
    codigo = (
        "def processar(croqui, resumo_croqui, dados):\n"
        "    x = croqui.picos[0]\n"
        "    y = croqui.descricao\n"
        "    z = resumo_croqui.descricao\n"
        "    w = resumo_croqui.resumo\n"
        "    p = Pico(nome='Legado')\n"
        "    c = Croqui(descricao='Antiga')\n"
        "    r = ResumoCroqui(resumo='Removido')\n"
        "    dados['picos'] = []\n"
        "    return x, y, z, w, p, c, r\n"
    )
    arvore = ast.parse(codigo, filename=str(arq_falso))
    visitante = VisitanteASTCamposDeprecados(arq_falso)
    visitante.visit(arvore)

    campos_detectados = [campo for _, campo, _ in visitante.violacoes]
    assert campos_detectados == [
        "picos",
        "descricao",
        "descricao",
        "resumo",
        "Pico",
        "descricao",
        "resumo",
        "picos",
    ]


def test_visitante_ast_detecta_acessos_indevidos_a_botoes_e_mensagens_legadas(
    tmp_path: Path,
) -> None:
    """Garante que o guardião AST bloqueia `.botoes`, `Botao()`, `DestinoBotao()`, `Croqui(botoes=...)` e `dados['botoes'] = []`."""
    arq_falso = tmp_path / "modulo_violador_botoes.py"
    codigo = (
        "def processar(croqui, dados):\n"
        "    a = croqui.botoes[0]\n"
        "    b = Botao(texto='Antigo')\n"
        "    d = DestinoBotao()\n"
        "    c = Croqui(botoes=[])\n"
        "    dados['botoes'] = []\n"
        "    return a, b, d, c\n"
    )
    arvore = ast.parse(codigo, filename=str(arq_falso))
    visitante = VisitanteASTCamposDeprecados(arq_falso)
    visitante.visit(arvore)

    campos_detectados = [campo for _, campo, _ in visitante.violacoes]
    assert campos_detectados == [
        "botoes",
        "Botao",
        "DestinoBotao",
        "botoes",
        "botoes",
    ]


def test_visitante_ast_permite_catalogo_picos_parceiros_mas_bloqueia_croqui_picos_e_pico(
    tmp_path: Path,
) -> None:
    """No módulo de picos parceiros, `catalogo.picos` é válido, mas `croqui.picos`, `Pico()` e `Croqui(picos=...)` seguem bloqueados."""
    arq_parc = tmp_path / "validador_picos_parceiros_lib.py"
    codigo = (
        "def compilar(catalogo, croqui):\n"
        "    total = len(catalogo.picos)\n"
        "    invalido = croqui.picos\n"
        "    legado = Pico(nome='Proibido')\n"
        "    outro = Croqui(picos=[])\n"
        "    return total, invalido, legado, outro\n"
    )
    arvore = ast.parse(codigo, filename=str(arq_parc))
    visitante = VisitanteASTCamposDeprecados(arq_parc)
    visitante.visit(arvore)

    campos_detectados = [campo for _, campo, _ in visitante.violacoes]
    assert campos_detectados == ["picos", "Pico", "picos"]

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes unitários da biblioteca pura de gerenciamento de UIDs e URLs aresta.cc."""

import string
from pathlib import Path
from typing import Any

import pytest

from scripts.gerenciar_uids_lib import (
    ALFABETO_BASE62,
    DOMINIO_CURTO,
    TAMANHO_UID,
    extrair_uid_de_url,
    formatar_url_aresta,
    gerar_uid,
    validar_uid,
)


def test_constantes() -> None:
    """Valida as constantes fundamentais da biblioteca."""
    assert TAMANHO_UID == 14
    assert len(ALFABETO_BASE62) == 62
    assert set(ALFABETO_BASE62) == set(string.digits + string.ascii_letters)
    assert DOMINIO_CURTO == "aresta.cc"


def test_gerar_uid_formato_e_tamanho() -> None:
    """Garante que gerar_uid produz uma string de 14 caracteres em Base62."""
    uid = gerar_uid()
    assert isinstance(uid, str)
    assert len(uid) == 14
    assert validar_uid(uid) is True
    # Não deve conter separadores de Base64 padrão como '-' ou '_'
    assert "-" not in uid
    assert "_" not in uid


def test_gerar_uid_unicidade_estatistica() -> None:
    """Garante que a geração de múltiplos UIDs não produz colisões."""
    uids = {gerar_uid() for _ in range(1000)}
    assert len(uids) == 1000


def test_validar_uid_casos_validos() -> None:
    """Valida identificadores válidos de 14 caracteres alfanuméricos."""
    assert validar_uid("x8siJek3FiG3aB") is True
    assert validar_uid("0123456789ABCD") is True
    assert validar_uid("abcdefghijklmn") is True
    assert validar_uid("ABCDEFGHIJKLMN") is True


def test_validar_uid_casos_invalidos() -> None:
    """Valida rejeição de identificadores com tamanho incorreto ou caracteres inválidos."""
    # Tamanho menor
    assert validar_uid("x8siJek3FiG3a") is False
    assert validar_uid("") is False

    # Tamanho maior
    assert validar_uid("x8siJek3FiG3aBC") is False

    # Caracteres inválidos (hífen, underline, símbolos, espaços)
    assert validar_uid("x8si-ek3FiG3aB") is False
    assert validar_uid("x8si_ek3FiG3aB") is False
    assert validar_uid("x8siJek3FiG3a ") is False
    assert validar_uid(" x8siJek3FiG3a") is False
    assert validar_uid("x8siJek3FiG3a@") is False
    assert validar_uid("x8siJek3FiG3aã") is False

    # Tipo não-string
    assert validar_uid(None) is False
    assert validar_uid(12345678901234) is False  # type: ignore[arg-type]


def test_formatar_url_aresta_valido() -> None:
    """Garante que formatar_url_aresta gera URLs canônicas de exatamente 32 caracteres."""
    url = formatar_url_aresta("x8siJek3FiG3aB")
    assert url == "https://aresta.cc/x8siJek3FiG3aB"
    assert len(url) == 32


def test_formatar_url_aresta_invalido() -> None:
    """Garante que formatar_url_aresta rejeita UIDs inválidos levantando ValueError."""
    with pytest.raises(ValueError, match="UID inválido"):
        formatar_url_aresta("curto")

    with pytest.raises(ValueError, match="UID inválido"):
        formatar_url_aresta("invalido_com_underline")


def test_extrair_uid_de_url_validas() -> None:
    """Testa a extração de UIDs a partir de diversas variações de URLs aresta.cc."""
    assert extrair_uid_de_url("https://aresta.cc/x8siJek3FiG3aB") == "x8siJek3FiG3aB"
    assert extrair_uid_de_url("https://www.aresta.cc/x8siJek3FiG3aB") == "x8siJek3FiG3aB"
    assert extrair_uid_de_url("http://aresta.cc/x8siJek3FiG3aB") == "x8siJek3FiG3aB"
    assert extrair_uid_de_url("https://aresta.cc/x8siJek3FiG3aB/") == "x8siJek3FiG3aB"
    assert extrair_uid_de_url("aresta.cc/x8siJek3FiG3aB") == "x8siJek3FiG3aB"
    assert (
        extrair_uid_de_url("https://aresta.cc/x8siJek3FiG3aB?src=qrcode#detalhes")
        == "x8siJek3FiG3aB"
    )


def test_extrair_uid_de_url_invalidas() -> None:
    """Testa rejeição de URLs com domínio incorreto, caminhos inexistentes ou UIDs inválidos."""
    # Outro domínio
    assert extrair_uid_de_url("https://google.com/x8siJek3FiG3aB") is None
    assert extrair_uid_de_url("https://arestaclimb.com/x8siJek3FiG3aB") is None

    # Sem caminho / sem UID
    assert extrair_uid_de_url("https://aresta.cc/") is None
    assert extrair_uid_de_url("https://aresta.cc") is None

    # UID no caminho com tamanho inválido
    assert extrair_uid_de_url("https://aresta.cc/curto") is None
    assert extrair_uid_de_url("https://aresta.cc/uidMuitoLongoParaOMunicipioDeSeteLagoas") is None

    # UID com caracteres inválidos
    assert extrair_uid_de_url("https://aresta.cc/x8si_ek3FiG3aB") is None
    assert extrair_uid_de_url("https://aresta.cc/x8si-ek3FiG3aB") is None

    # String vazia ou inválida
    assert extrair_uid_de_url("") is None
    assert extrair_uid_de_url("   ") is None
    assert extrair_uid_de_url(None) is None  # type: ignore[arg-type]

    # URL sintaticamente malformada levantando exceção no urlparse
    assert extrair_uid_de_url("http://[") is None


def test_sanear_uids_croqui_completo(tmp_path: Path) -> None:
    """Testa sanear_uids_croqui gerando UIDs para entidades e resolvendo referências."""
    from scripts.gerenciar_uids_lib import sanear_uids_croqui

    pico = tmp_path / "croqui_teste"
    pico.mkdir()

    yaml_conteudo = """\
id: "br_mg_teste"
nome: "Pico de Teste"
paginas:
  explorar:
    - titulo: "Como Chegar"
      conteudo:
        caminho: "como_chegar.md"
"""
    (pico / "croqui.yaml").write_text(yaml_conteudo, encoding="utf-8")

    setor_conteudo = """\
---
nome: "Setor Inicial"
escaladas:
  - via_esportiva:
      nome: "Via do Sol"
mapas:
  - caminho_imagem_mapa: "mapas/m1.webp"
    pontos_de_interesse:
      - id: "p1"
        label: "01"
        circulo: {x: 10, y: 10, raio: 5}
    referencias:
      - escalada: "Via do Sol"
        ids: ["p1"]
---
Texto do setor.
"""
    (pico / "setor1.md").write_text(setor_conteudo, encoding="utf-8")

    # 1. Executa saneamento
    modificado = sanear_uids_croqui(pico)
    assert modificado is True

    # 2. Verifica se UIDs foram gerados e referências migradas
    texto_yaml = (pico / "croqui.yaml").read_text(encoding="utf-8")
    assert "uid:" in texto_yaml

    texto_md = (pico / "setor1.md").read_text(encoding="utf-8")
    assert "uid:" in texto_md
    assert "rotulo: '01'" in texto_md or 'rotulo: "01"' in texto_md or "rotulo: 01" in texto_md
    assert "alvo_uid:" in texto_md
    assert "pontos_uids:" in texto_md

    # 3. Idempotência: rodar novamente não deve modificar o disco
    modificado_novamente = sanear_uids_croqui(pico)
    assert modificado_novamente is False


def test_sanear_uids_croqui_com_cache_em_memoria(tmp_path: Path) -> None:
    """Garante que sanear_uids_croqui atualiza estruturas em memória in-place e persiste alterações."""
    from scripts.gerenciar_uids_lib import sanear_uids_croqui

    pico = tmp_path / "croqui_mem"
    pico.mkdir()
    (pico / "croqui.yaml").write_text("id: br_mg_mem\nnome: Mem\n", encoding="utf-8")
    (pico / "setor1.md").write_text("---\nnome: Setor Mem\n---\nCorpo\n", encoding="utf-8")

    dados_croqui_mem: dict[str, Any] = {"id": "br_mg_mem", "nome": "Mem"}
    cache_md_mem: dict[str, tuple[dict[str, Any] | None, str]] = {
        "setor1.md": (
            {
                "nome": "Setor Mem",
                "escaladas": [
                    {"nome": "Via Plana"},
                    {"via_esportiva": {}},
                ],
            },
            "Corpo",
        )
    }

    modificado = sanear_uids_croqui(
        pico,
        dados_croqui_memoria=dados_croqui_mem,
        cache_md_memoria=cache_md_mem,
    )
    assert modificado is True
    assert validar_uid(dados_croqui_mem.get("uid")) is True
    fm_setor, _ = cache_md_mem["setor1.md"]
    assert fm_setor is not None
    assert validar_uid(str(fm_setor.get("uid"))) is True


def test_sanear_uids_croqui_preenche_cidade_e_estado_na_raiz(tmp_path: Path) -> None:
    """Garante que sanear_uids_croqui faz backfill de cidade e estado na raiz a partir do slug quando ausentes."""
    from editor.core.serializacao_util import carregar_yaml
    from scripts.gerenciar_uids_lib import sanear_uids_croqui

    pico_dir = tmp_path / "br_mg_pedro_leopoldo_gruta_do_bau"
    pico_dir.mkdir(parents=True)
    (pico_dir / "croqui.yaml").write_text(
        """uid: Zazz5il9mKvyUZ
id: br_mg_pedro_leopoldo_gruta_do_bau
nome: Gruta do Baú
""",
        encoding="utf-8",
    )

    modificado = sanear_uids_croqui(pico_dir)
    assert modificado is True

    dados = carregar_yaml((pico_dir / "croqui.yaml").read_text(encoding="utf-8"))
    assert dados["cidade"] == "Pedro Leopoldo"
    assert dados["estado"] == "MG"

    # Idempotente na segunda execução e preserva valores customizados existentes
    assert sanear_uids_croqui(pico_dir) is False


def test_sanear_uids_croqui_ignora_arquivos_yaml_estruturais_no_cache(tmp_path: Path) -> None:
    """Garante que sanear_uids_croqui nunca trata .yaml estruturais como Markdown com frontmatter."""
    from scripts.gerenciar_uids_lib import sanear_uids_croqui

    pico_dir = tmp_path / "br_mg_igarape_yaml"
    pico_dir.mkdir(parents=True)
    dados_croqui: dict[str, Any] = {
        "uid": gerar_uid(),
        "id": "br_mg_igarape_yaml",
        "nome": "Teste YAML",
        "cidade": "Igarapé",
        "estado": "MG",
    }
    cache_md: dict[str, tuple[dict[str, Any] | None, str]] = {
        "mapa_navegacao.yaml": ({"id": "manter_intacto", "trechos": []}, ""),
    }
    assert (
        sanear_uids_croqui(
            pico_dir,
            dados_croqui_memoria=dados_croqui,
            cache_md_memoria=cache_md,
            persistir_no_disco=True,
        )
        is False
    )
    assert cache_md["mapa_navegacao.yaml"][0] == {"id": "manter_intacto", "trechos": []}
    assert not (pico_dir / "mapa_navegacao.yaml").exists()


def test_sanear_uids_croqui_preenche_patrocinadores_e_mapa_navegacao_externo_e_inline(
    tmp_path: Path,
) -> None:
    """Garante saneamento e ordenação de uid como 1ª chave em patrocinadores e mapa_navegacao."""
    from scripts.gerenciar_uids_lib import sanear_uids_croqui, validar_uid

    pico_dir = tmp_path / "br_mg_nav_uids"
    pico_dir.mkdir(parents=True)
    (pico_dir / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        f"uid: {gerar_uid()}\n"
        "id: br_mg_nav_uids\n"
        "nome: Teste\n"
        "cidade: Igarapé\n"
        "estado: MG\n"
        "patrocinadores:\n"
        "  - nome: Loja X\n"
        "    mensagem: Apoio\n"
        f"  - nome: Loja Y\n    uid: {gerar_uid()}\n"
        "mapa_navegacao:\n"
        "  caminho: mapa_navegacao.yaml\n",
        encoding="utf-8",
    )
    (pico_dir / "mapa_navegacao.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "estacionamentos:\n"
        "  - nome: Est 1\n"
        "trechos:\n"
        f"  - nome: Tr 1\n    uid: {gerar_uid()}\n"
        "marcos:\n"
        "  - titulo: Marco 1\n",
        encoding="utf-8",
    )

    assert sanear_uids_croqui(pico_dir) is True
    assert sanear_uids_croqui(pico_dir) is False

    from editor.core.serializacao_util import carregar_yaml

    c_lido = carregar_yaml((pico_dir / "croqui.yaml").read_text(encoding="utf-8"))
    n_lido = carregar_yaml((pico_dir / "mapa_navegacao.yaml").read_text(encoding="utf-8"))
    for p in c_lido["patrocinadores"]:
        assert list(p.keys())[0] == "uid"
        assert validar_uid(p["uid"])
    for col in ("estacionamentos", "trechos", "marcos"):
        assert list(n_lido[col][0].keys())[0] == "uid"
        assert validar_uid(n_lido[col][0]["uid"])

    # Também cobre mapa_navegacao inline e cache em memória sem escrita em disco
    dados_inline: dict[str, Any] = {
        "uid": gerar_uid(),
        "id": "br_mg_inline",
        "cidade": "Pains",
        "estado": "MG",
        "mapa_navegacao": {"conteudo": {"marcos": [{"titulo": "Água"}]}},
    }
    assert (
        sanear_uids_croqui(pico_dir, dados_croqui_memoria=dados_inline, persistir_no_disco=False)
        is True
    )
    assert validar_uid(dados_inline["mapa_navegacao"]["conteudo"]["marcos"][0]["uid"])

    # Ramo cache_md_memoria para mapa_navegacao.yaml externo sem ler do disco
    nav_cache_dict: dict[str, Any] = {
        "estacionamentos": [{"nome": "Est Cache"}],
        "trechos": [{"nome": "Trilha Cache"}],
    }
    cache_md: dict[str, tuple[dict[str, Any] | None, str]] = {
        "mapa_navegacao.yaml": (nav_cache_dict, ""),
    }
    dados_com_cache: dict[str, Any] = {
        "uid": gerar_uid(),
        "id": "br_mg_cache_nav",
        "mapa_navegacao": {"caminho": "mapa_navegacao.yaml"},
    }
    assert (
        sanear_uids_croqui(
            pico_dir,
            dados_croqui_memoria=dados_com_cache,
            cache_md_memoria=cache_md,
            persistir_no_disco=False,
        )
        is True
    )
    assert validar_uid(nav_cache_dict["estacionamentos"][0]["uid"])
    assert validar_uid(nav_cache_dict["trechos"][0]["uid"])


def test_gerar_uid_unico_descarta_colisoes_e_registra_novo_uid() -> None:
    from scripts.gerenciar_uids_lib import gerar_uid_unico

    existentes = {"DupUid00000001"}
    sequencia = iter(["DupUid00000001", "UnicoUid000001"])
    novo = gerar_uid_unico(existentes, gerador=lambda: next(sequencia))
    assert novo == "UnicoUid000001"
    assert "UnicoUid000001" in existentes


def test_sanear_uids_croqui_gera_e_reposiciona_uids_de_enfiadas(tmp_path: Path) -> None:
    from scripts.gerenciar_uids_lib import sanear_uids_croqui

    pico_dir = tmp_path / "br_mg_enfiadas"
    pico_dir.mkdir()
    uid_existente = gerar_uid()
    (pico_dir / "croqui.yaml").write_text(
        f"# SPDX-License-Identifier: ODbL-1.0\nuid: {gerar_uid()}\nid: br_mg_enfiadas\nnome: Pico\n",
        encoding="utf-8",
    )
    (pico_dir / "setor_parede.md").write_text(
        f"---\nuid: {gerar_uid()}\nnome: Parede\nescaladas:\n"
        f"  - uid: {gerar_uid()}\n"
        "    via_multiplas_enfiadas:\n"
        "      nome: Grande Parede\n"
        "      enfiadas:\n"
        "        - via_esportiva:\n"
        "            nome: E1\n"
        "        - via_esportiva:\n"
        "            nome: E2\n"
        f"          uid: {uid_existente}\n"
        "---\nTexto.\n",
        encoding="utf-8",
    )
    assert sanear_uids_croqui(pico_dir) is True
    assert sanear_uids_croqui(pico_dir) is False
    from scripts.markdown_frontmatter_lib import parse_md_com_frontmatter

    fm, _ = parse_md_com_frontmatter(pico_dir / "setor_parede.md")
    assert fm is not None
    enfiadas = fm["escaladas"][0]["via_multiplas_enfiadas"]["enfiadas"]
    assert list(enfiadas[0].keys())[0] == "uid"
    assert validar_uid(enfiadas[0]["uid"])
    assert list(enfiadas[1].keys())[0] == "uid"
    assert enfiadas[1]["uid"] == uid_existente


def test_sanear_uids_croqui_subpaginas_e_auxiliar_em_memoria_sem_persistir(tmp_path: Path) -> None:
    """Garante geração de UID em subpáginas de `paginas` e limpeza de `uid`/`id` em auxiliar com persistir_no_disco=False."""
    from scripts.gerenciar_uids_lib import sanear_uids_croqui

    pico_dir = tmp_path / "br_mg_subpaginas"
    pico_dir.mkdir()
    dados_croqui: dict[str, Any] = {
        "uid": gerar_uid(),
        "id": "br_mg_subpaginas",
        "nome": "Pico Subpaginas",
        "cidade": "Igarapé",
        "estado": "MG",
        "paginas": {
            "explorar": {
                "subpaginas": [
                    {"titulo": "Como Chegar"},
                ]
            }
        },
    }
    cache_md: dict[str, tuple[dict[str, Any] | None, str]] = {
        "capa.md": ({"titulo": "Capa", "uid": "12345678901234", "id": "capa_old"}, "# Capa\n")
    }
    modificado = sanear_uids_croqui(
        pico_dir,
        dados_croqui_memoria=dados_croqui,
        cache_md_memoria=cache_md,
        persistir_no_disco=False,
    )
    assert modificado is True
    subpagina = dados_croqui["paginas"]["explorar"]["subpaginas"][0]
    assert list(subpagina.keys())[0] == "uid"
    assert validar_uid(subpagina["uid"]) is True
    fm_capa, _ = cache_md["capa.md"]
    assert fm_capa is not None
    assert "uid" not in fm_capa
    assert "id" not in fm_capa

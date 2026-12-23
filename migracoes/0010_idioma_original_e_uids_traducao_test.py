# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

import importlib
from pathlib import Path

from editor.core.serializacao_util import carregar_yaml
from scripts.gerenciar_uids_lib import validar_uid
from serving.update_serving import get_db_version

mig = importlib.import_module("migracoes.0010_idioma_original_e_uids_traducao")


def test_migracao_0010_nao_afeta_versao_serving() -> None:
    """Valida que a migração 0010 declara MIGRATION_ID=10 e AFETA_VERSAO_SERVING=False (v4)."""
    assert mig.MIGRATION_ID == 10
    assert mig.AFETA_VERSAO_SERVING is False
    assert get_db_version() == "v4"


def test_migracao_0010_preenche_idioma_original_uids_externo_e_idempotente(tmp_path: Path) -> None:
    """Valida preenchimento de idioma_original=pt, UIDs únicos em patrocinadores e mapa_navegacao.yaml e idempotência."""
    pico_dir = tmp_path / "br_mg_teste"
    pico_dir.mkdir()

    (pico_dir / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "uid: CrqUid00000001\n"
        "id: br_mg_teste\n"
        "nome: Pedra Teste\n"
        "publicar_croqui: true\n"
        "mapa_navegacao:\n"
        "  caminho: mapa_navegacao.yaml\n"
        "patrocinadores:\n"
        "  - nome: Loja A\n"
        "    mensagem: Apoio local\n"
        "  - nome: Loja B\n"
        "    uid: PatExist000001\n"
        "ultima_migracao: 9\n",
        encoding="utf-8",
    )
    (pico_dir / "mapa_navegacao.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "estacionamentos:\n"
        "  - nome: Estacionamento Principal\n"
        "trechos:\n"
        "  - nome: Trilha Principal\n"
        "marcos:\n"
        "  - titulo: Bifurcação\n"
        "destinos:\n"
        "  - alvo_uid: SetUid00000001\n",
        encoding="utf-8",
    )

    mig.migrar(pico_dir)

    croqui_pos = carregar_yaml((pico_dir / "croqui.yaml").read_text(encoding="utf-8"))
    nav_pos = carregar_yaml((pico_dir / "mapa_navegacao.yaml").read_text(encoding="utf-8"))

    assert croqui_pos["idioma_original"] == "pt-BR"
    assert croqui_pos["ultima_migracao"] == 10

    # Patrocinador 1 ganhou UID como 1ª chave; patrocinador 2 preservou UID existente
    pat0, pat1 = croqui_pos["patrocinadores"]
    assert list(pat0.keys())[0] == "uid"
    assert validar_uid(pat0["uid"])
    assert pat1["uid"] == "PatExist000001"

    # Entidades de navegação ganharam UID como 1ª chave; destinos permanecem sem uid
    for colecao in ("estacionamentos", "trechos", "marcos"):
        item = nav_pos[colecao][0]
        assert list(item.keys())[0] == "uid"
        assert validar_uid(item["uid"])
    assert "uid" not in nav_pos["destinos"][0]

    # Todos os UIDs gerados são únicos entre si
    uids_todos = {
        croqui_pos["uid"],
        pat0["uid"],
        pat1["uid"],
        nav_pos["estacionamentos"][0]["uid"],
        nav_pos["trechos"][0]["uid"],
        nav_pos["marcos"][0]["uid"],
    }
    assert len(uids_todos) == 6

    # Idempotência estrita na segunda execução
    texto_croqui_1 = (pico_dir / "croqui.yaml").read_text(encoding="utf-8")
    texto_nav_1 = (pico_dir / "mapa_navegacao.yaml").read_text(encoding="utf-8")
    mig.migrar(pico_dir)
    assert (pico_dir / "croqui.yaml").read_text(encoding="utf-8") == texto_croqui_1
    assert (pico_dir / "mapa_navegacao.yaml").read_text(encoding="utf-8") == texto_nav_1


def test_migracao_0010_preserva_idioma_existente_e_suporta_navegacao_inline_ou_ausente(
    tmp_path: Path,
) -> None:
    """Preserva idioma_original já definido, migra mapa_navegacao inline e ignora pasta sem croqui.yaml."""
    vazia = tmp_path / "sem_croqui"
    vazia.mkdir()
    mig.migrar(vazia)
    assert not (vazia / "croqui.yaml").exists()

    pico_fr = tmp_path / "fr_fontainebleau"
    pico_fr.mkdir()
    (pico_fr / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "uid: CrqFr000000001\n"
        "id: fr_fontainebleau\n"
        "nome: Fontainebleau\n"
        "idioma_original: fr\n"
        "mapa_navegacao:\n"
        "  conteudo:\n"
        "    estacionamentos:\n"
        "      - nome: Parking Bas Cuvier\n"
        "    trechos:\n"
        "      - nome: Sentier Bleu\n"
        "    marcos:\n"
        "      - titulo: Carrefour\n"
        "campo_extra_custom: valor\n",
        encoding="utf-8",
    )

    mig.migrar(pico_fr)
    dados = carregar_yaml((pico_fr / "croqui.yaml").read_text(encoding="utf-8"))
    assert dados["idioma_original"] == "fr"
    assert dados["campo_extra_custom"] == "valor"
    nav_inline = dados["mapa_navegacao"]["conteudo"]
    assert validar_uid(nav_inline["estacionamentos"][0]["uid"])
    assert validar_uid(nav_inline["trechos"][0]["uid"])
    assert validar_uid(nav_inline["marcos"][0]["uid"])

    # Código legado 'pt' é promovido para 'pt-BR'
    pico_legado = tmp_path / "br_mg_legado"
    pico_legado.mkdir()
    (pico_legado / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "uid: CrqLeg00000001\n"
        "id: br_mg_legado\n"
        "nome: Legado\n"
        "idioma_original: pt\n",
        encoding="utf-8",
    )
    mig.migrar(pico_legado)
    dados_leg = carregar_yaml((pico_legado / "croqui.yaml").read_text(encoding="utf-8"))
    assert dados_leg["idioma_original"] == "pt-BR"

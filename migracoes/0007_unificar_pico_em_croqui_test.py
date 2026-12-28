# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes unitários e de integração da Migração 0007: Unificação de Pico na raiz de Croqui."""

from __future__ import annotations

import importlib
from pathlib import Path

from scripts.gerenciar_uids_lib import validar_uid
from scripts.helpers_migracao import (
    carregar_markdown_migrado,
    carregar_yaml_migrado,
    configurar_croqui_teste,
)


def test_migracao_0007_declara_afeta_versao_serving_falso_e_id_7() -> None:
    """Garante que a migração 0007 não altera a versão pública de serving (mantém v4)."""
    mod = importlib.import_module("migracoes.0007_unificar_pico_em_croqui")
    assert mod.AFETA_VERSAO_SERVING is False
    assert mod.MIGRATION_ID == 7


def test_migracao_0007_achata_pico_mantem_nome_croqui_e_extrai_descricao_relevante(
    tmp_path: Path,
) -> None:
    """Promove metadados de picos[0], converte descricao->resumo e cria botão Sobre o Local."""
    mod = importlib.import_module("migracoes.0007_unificar_pico_em_croqui")

    yaml_inicial = """
    uid: nxZd44LfKUlR1H
    id: br_mg_betim_pedreira
    nome: Pedreira Dr. Gravatá - Guia Oficial
    descricao: Resumo curto para o cartão da vitrine.
    creditos:
    - Autor A
    caminho_thumbnail: imagens/capa.webp
    botoes:
    - uid: axpnQInJsigqZt
      texto: Como Chegar
      destino:
        secao_textual:
          caminho: como_chegar.md
    picos:
    - nome: Pedreira
      descricao: |
        # Pedreira Dr. Gravatá

        Texto histórico detalhado com **Markdown** e informações sobre a rocha.
      cidade: Betim
      estado: MG
      localizacao:
        latitude: -199500000
        longitude: -441900000
      url_google_maps: https://maps.app.goo.gl/teste
      nome_associacao: ARESTA
      url_filiacao_associacao: https://arestaclimb.com/filiar
      chave_pix_manutencao: pix@aresta.org
      patrocinadores:
      - nome: Ginásio Local
        mensagem: Apoie a escalada
      mapas_gerais:
        caminho: mapas_gerais.md
      mapa_navegacao:
        caminho: mapa_navegacao.yaml
      malha_estrada:
        caminho: malha_estrada.yaml
      setores_ou_grupos:
      - setor:
          caminho: setor_central.md
    ultima_migracao: 6
    publicar_croqui: true
    """
    croqui_dir = configurar_croqui_teste(
        tmp_path,
        yaml_inicial,
        arquivos={"sobre_o_local.md": "Arquivo já existente para forçar desambiguação de sufixo"},
    )

    mod.migrar(croqui_dir)
    migrado = carregar_yaml_migrado(croqui_dir)

    assert "picos" not in migrado
    assert "descricao" not in migrado
    assert migrado["nome"] == "Pedreira Dr. Gravatá - Guia Oficial"
    assert migrado["cidade"] == "Betim"
    assert migrado["estado"] == "MG"
    assert migrado["resumo"] == "Resumo curto para o cartão da vitrine."
    assert migrado["localizacao"] == {"latitude": -199500000, "longitude": -441900000}
    assert migrado["url_google_maps"] == "https://maps.app.goo.gl/teste"
    assert migrado["nome_associacao"] == "ARESTA"
    assert migrado["url_filiacao_associacao"] == "https://arestaclimb.com/filiar"
    assert migrado["chave_pix_manutencao"] == "pix@aresta.org"
    assert migrado["patrocinadores"] == [{"nome": "Ginásio Local", "mensagem": "Apoie a escalada"}]
    assert migrado["mapas_gerais"] == {"caminho": "mapas_gerais.md"}
    assert migrado["mapa_navegacao"] == {"caminho": "mapa_navegacao.yaml"}
    assert migrado["malha_estrada"] == {"caminho": "malha_estrada.yaml"}
    assert migrado["setores_ou_grupos"] == [{"setor": {"caminho": "setor_central.md"}}]
    assert migrado["ultima_migracao"] == 7

    # Ordem ergonômica das chaves principais no croqui.yaml
    chaves = list(migrado.keys())
    assert (
        chaves.index("nome")
        < chaves.index("cidade")
        < chaves.index("estado")
        < chaves.index("resumo")
    )

    # Botão criado com desambiguação sobre_o_local_2.md e cabeçalho SPDX ODbL-1.0
    assert len(migrado["botoes"]) == 2
    novo_botao = migrado["botoes"][1]
    assert validar_uid(novo_botao["uid"])
    assert novo_botao["texto"] == "Sobre o Local"
    assert novo_botao["destino"] == {"secao_textual": {"caminho": "sobre_o_local_2.md"}}

    arq_novo = croqui_dir / "sobre_o_local_2.md"
    assert arq_novo.is_file()
    texto_bruto = arq_novo.read_text(encoding="utf-8")
    assert "SPDX-License-Identifier: ODbL-1.0" in texto_bruto
    _, corpo = carregar_markdown_migrado(croqui_dir, "sobre_o_local_2.md")
    assert "Texto histórico detalhado" in corpo


def test_migracao_0007_casos_borda_resumo_vazio_descricao_trivial_e_idempotencia(
    tmp_path: Path,
) -> None:
    """
    Cobre:
    - Croqui sem descricao própria aproveitando Pico.descricao curta como resumo (sem botão extra).
    - Fallback de nome do pico quando Croqui.nome está ausente.
    - Descarte de Pico.descricao trivial (< 45 chars) quando resumo já existe.
    - Idempotência em croqui já unificado e pasta sem croqui.yaml.
    """
    mod = importlib.import_module("migracoes.0007_unificar_pico_em_croqui")

    # 1. Pasta sem croqui.yaml não falha
    pasta_vazia = tmp_path / "sem_yaml"
    pasta_vazia.mkdir()
    mod.migrar(pasta_vazia)

    # 2. Croqui sem nome e sem descricao, herdando de picos[0]
    dir_heranca = configurar_croqui_teste(
        tmp_path / "c1",
        """
        uid: aBcDeFgHiJkLmN
        id: br_mg_sitio
        picos:
        - nome: Sítio Escola
          descricao: Campo escola tradicional com 70 vias acessíveis para iniciantes.
          cidade: Lagoa Santa
          estado: MG
        """,
    )
    mod.migrar(dir_heranca)
    d1 = carregar_yaml_migrado(dir_heranca)
    assert d1["nome"] == "Sítio Escola"
    assert d1["resumo"] == "Campo escola tradicional com 70 vias acessíveis para iniciantes."
    assert "botoes" not in d1
    assert not (dir_heranca / "sobre_o_local.md").exists()

    # 3. Croqui com resumo existente e Pico.descricao curta trivial (< 45 chars) -> ignora trivial
    dir_trivial = configurar_croqui_teste(
        tmp_path / "c2",
        """
        uid: zYxWvUtSrQpOnM
        id: br_mg_veu
        nome: Setor Véu das Noivas
        descricao: Croqui completo de boulders em Poços de Caldas.
        chave_customizada: preservada
        picos:
        - nome: Véu
          descricao: Localizado em Poços de Caldas, MG.
          estado: MG
        """,
    )
    mod.migrar(dir_trivial)
    d2 = carregar_yaml_migrado(dir_trivial)
    assert d2["resumo"] == "Croqui completo de boulders em Poços de Caldas."
    assert d2["chave_customizada"] == "preservada"
    assert "botoes" not in d2
    assert not (dir_trivial / "sobre_o_local.md").exists()

    # 4. Segunda execução sobre croqui já unificado é idempotente
    mod.migrar(dir_trivial)
    d2_reexec = carregar_yaml_migrado(dir_trivial)
    assert d2_reexec == d2

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Teste de contrato para as rotinas de serialização do Editor Desktop.

Garante que o editor, ao salvar croquis novos ou editados:
1. Sempre gera UIDs válidos de 14 caracteres Base62 para todas as entidades.
2. Preserva imutavelmente os UIDs já existentes em entidades persistidas.
3. Serializa exclusivamente 'rotulo' em pontos de interesse, nunca gravando o campo depreciado 'label'.
4. Serializa exclusivamente 'alvo_uid' e 'pontos_uids' em referências de mapas, nunca gravando
   campos depreciados ('escalada', 'setor', 'grupo').
"""

from pathlib import Path

from aresta_api.proto.generated.croqui_pb2 import (
    ArquivoGrupo,
    ArquivoMapas,
    ArquivoMarkdown,
    ArquivoSetor,
    Croqui,
)
from editor.core.serializacao_util import serializar_yaml
from editor.models.croqui_model import CroquiModel
from scripts.deploy_generated import validar_sem_extensoes_vazadas
from scripts.gerenciar_uids_lib import gerar_uid, validar_uid
from scripts.preparar_submissao_lib import parse_md_com_frontmatter


def test_contrato_editor_serializacao_croqui_novo_gera_uids_e_sem_legados(qapp, tmp_path: Path):
    """Garante que um novo croqui serializado pelo editor cumpre o contrato Pure NanoID e rótulos."""
    croqui = Croqui(nome="Croqui Novo Contrato")

    # Adiciona um setor via ArquivoSetor diretamente na raiz
    setor_ou_grupo = croqui.setores_ou_grupos.add()
    setor_arq = setor_ou_grupo.setor
    setor_arq.caminho = "setor_novo.md"
    setor_arq.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_original = "setor_novo.md"

    conteudo_setor = setor_arq.conteudo
    conteudo_setor.nome = "Setor Novo Contrato"

    # Adiciona escalada sem UID
    esc = conteudo_setor.escaladas.add()
    esc.via_esportiva.nome = "Via Nova Contrato"

    # Adiciona mapa com POI e referência (usando uid/rotulo/alvo_uid/pontos_uids canônicos, sem campos deprecados)
    mapa = conteudo_setor.mapas.add(caminho_imagem_mapa="imagens/mapa.webp")
    poi = mapa.pontos_de_interesse.add(rotulo="1")
    poi.circulo.x = 100
    poi.circulo.y = 200
    poi.circulo.raio = 15

    # Referência conectando via e poi: como uids ainda serão gerados na serialização,
    # atribuímos uid temporário válido ou testamos geração automática de uid da escalada/poi
    uid_esc_gerado = gerar_uid()
    uid_poi_gerado = gerar_uid()
    esc.uid = ""
    poi.uid = uid_poi_gerado
    esc_sem_uid = conteudo_setor.escaladas.add()
    esc_sem_uid.via_esportiva.nome = "Via Sem UID Inicial"
    esc.uid = uid_esc_gerado
    mapa.referencias.add(alvo_uid=uid_esc_gerado, pontos_uids=[uid_poi_gerado])

    # Adiciona página textual sem UID e apresentação base em Explorar
    croqui.paginas.explorar.conteudo.conteudo = "# Apresentação"
    pag = croqui.paginas.regras.subpaginas.add(titulo="Avisos")
    pag.conteudo.conteudo = "# Avisos importantes"

    model = CroquiModel(croqui)
    pasta_destino = tmp_path / "novo_croqui"
    pasta_destino.mkdir()

    # Executa a serialização
    dados_yaml = model.extrair_arquivos_e_serializar(pasta_destino)

    # 1. Valida croqui.yaml
    assert "uid" in dados_yaml
    assert validar_uid(dados_yaml["uid"]) is True
    assert "paginas" in dados_yaml
    assert dados_yaml["paginas"]["explorar"]["conteudo"]["caminho"] == "explorar.md"
    assert len(dados_yaml["paginas"]["regras"]["subpaginas"]) == 1
    assert "uid" in dados_yaml["paginas"]["regras"]["subpaginas"][0]
    assert validar_uid(dados_yaml["paginas"]["regras"]["subpaginas"][0]["uid"]) is True

    # 2. Valida arquivo .md do setor gerado no disco
    arquivo_md = pasta_destino / "setor_novo.md"
    assert arquivo_md.exists()

    frontmatter, _ = parse_md_com_frontmatter(arquivo_md)
    assert frontmatter is not None

    # UID do setor
    assert "uid" in frontmatter
    assert validar_uid(frontmatter["uid"]) is True

    # UID da escalada
    escaladas = frontmatter.get("escaladas", [])
    assert len(escaladas) == 2
    assert validar_uid(escaladas[0]["uid"]) is True
    assert validar_uid(escaladas[1]["uid"]) is True
    uid_escalada = escaladas[0]["uid"]

    # POI: uid presente, rotulo presente, label e id ausentes
    mapas = frontmatter.get("mapas", [])
    assert len(mapas) == 1
    pois = mapas[0].get("pontos_de_interesse", [])
    assert len(pois) == 1
    assert "uid" in pois[0]
    assert validar_uid(pois[0]["uid"]) is True
    assert pois[0].get("rotulo") == "1"
    assert "label" not in pois[0], "O campo 'label' não pode ser emitido pelo editor."
    assert "id" not in pois[0], "O campo depreciado 'id' não pode ser emitido pelo editor."
    uid_poi = pois[0]["uid"]

    # Referência: alvo_uid e pontos_uids presentes, escalada/setor/grupo/ids/indice_mapa_alvo ausentes
    refs = mapas[0].get("referencias", [])
    assert len(refs) == 1
    assert refs[0].get("alvo_uid") == uid_escalada
    assert refs[0].get("pontos_uids") == [uid_poi]
    assert "escalada" not in refs[0], (
        "O campo depreciado 'escalada' não pode ser emitido pelo editor."
    )
    assert "setor" not in refs[0]
    assert "grupo" not in refs[0]
    assert "ids" not in refs[0], "O campo depreciado 'ids' não pode ser emitido pelo editor."
    assert "indice_mapa_alvo" not in refs[0], (
        "O campo depreciado 'indice_mapa_alvo' não pode ser emitido pelo editor."
    )


def test_contrato_editor_serializacao_preserva_uids_existentes(qapp, tmp_path: Path):
    """Garante que salvar um croqui existente preserva estritamente os UIDs já alocados."""
    uid_croqui_original = gerar_uid()
    uid_setor_original = gerar_uid()
    uid_esc_original = gerar_uid()
    uid_poi_original = gerar_uid()

    croqui = Croqui(nome="Croqui Existente", uid=uid_croqui_original)

    setor_ou_grupo = croqui.setores_ou_grupos.add()
    setor_arq = setor_ou_grupo.setor
    setor_arq.caminho = "setor_existente.md"
    setor_arq.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_original = "setor_existente.md"

    conteudo_setor = setor_arq.conteudo
    conteudo_setor.uid = uid_setor_original
    conteudo_setor.nome = "Setor Existente"

    esc = conteudo_setor.escaladas.add(uid=uid_esc_original)
    esc.via_esportiva.nome = "Via Existente"

    mapa = conteudo_setor.mapas.add(caminho_imagem_mapa="imagens/mapa.webp")
    poi = mapa.pontos_de_interesse.add(uid=uid_poi_original, rotulo="10")
    poi.circulo.x = 50
    poi.circulo.y = 60
    poi.circulo.raio = 10

    mapa.referencias.add(alvo_uid=uid_esc_original, pontos_uids=[uid_poi_original])

    model = CroquiModel(croqui)
    pasta_destino = tmp_path / "croqui_existente"
    pasta_destino.mkdir()

    # Modifica o nome da via antes de salvar via CroquiController (contrato público MVC)
    from PySide6.QtGui import QUndoStack

    from editor.controllers.croqui_controller import CroquiController

    CroquiController(model, QUndoStack()).alterar_campo(esc.via_esportiva, "nome", "Via Renomeada")

    uid_pagina_original = gerar_uid()
    pag = croqui.paginas.regras.subpaginas.add(titulo="Regras", uid=uid_pagina_original)
    pag.conteudo.conteudo = "# Regras"

    dados_yaml = model.extrair_arquivos_e_serializar(pasta_destino)

    # UIDs devem ser idênticos aos originais
    assert dados_yaml["uid"] == uid_croqui_original
    assert dados_yaml["paginas"]["regras"]["subpaginas"][0]["uid"] == uid_pagina_original

    arquivo_md = pasta_destino / "setor_existente.md"
    frontmatter, _ = parse_md_com_frontmatter(arquivo_md)

    assert frontmatter["uid"] == uid_setor_original
    assert frontmatter["escaladas"][0]["uid"] == uid_esc_original
    assert frontmatter["escaladas"][0]["via_esportiva"]["nome"] == "Via Renomeada"

    poi_salvo = frontmatter["mapas"][0]["pontos_de_interesse"][0]
    assert poi_salvo["uid"] == uid_poi_original
    assert poi_salvo["rotulo"] == "10"
    assert "label" not in poi_salvo
    assert "id" not in poi_salvo, "O campo depreciado 'id' não deve ser gravado."

    ref_salva = frontmatter["mapas"][0]["referencias"][0]
    assert ref_salva["alvo_uid"] == uid_esc_original
    assert ref_salva["pontos_uids"] == [uid_poi_original]
    assert "escalada" not in ref_salva
    assert "ids" not in ref_salva, "O campo depreciado 'ids' não deve ser gravado."
    assert "indice_mapa_alvo" not in ref_salva, (
        "O campo depreciado 'indice_mapa_alvo' não deve ser gravado."
    )


def test_contrato_editor_serializacao_sem_vazamento_extensoes_shadow_state(qapp, tmp_path: Path):
    """Garante que a serialização do editor nunca vaza extensões de shadow state para croqui.yaml nem para arquivos .md."""
    croqui = Croqui(nome="Croqui Teste Vazamento", uid=gerar_uid())
    croqui.Extensions[Croqui.ext_metadados_arquivo].caminho_original = "croqui.yaml"
    croqui.Extensions[
        Croqui.ext_metadados_arquivo
    ].dados_json_originais = '{"nome": "Croqui Teste Vazamento"}'

    # Mapas gerais na raiz apenas com caminho e extensão de shadow state
    croqui.mapas_gerais.caminho = "mapas_gerais.md"
    croqui.mapas_gerais.Extensions[
        ArquivoMapas.ext_metadados_arquivo
    ].caminho_original = "mapas_gerais.md"
    croqui.mapas_gerais.Extensions[
        ArquivoMapas.ext_metadados_arquivo
    ].dados_json_originais = '{"mapas": []}'

    # Setor apenas com caminho e extensão de shadow state
    sg1 = croqui.setores_ou_grupos.add()
    sg1.setor.caminho = "setor_1.md"
    sg1.setor.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_original = "setor_1.md"
    sg1.setor.Extensions[
        ArquivoSetor.ext_metadados_arquivo
    ].dados_json_originais = '{"nome": "Setor 1"}'

    # Grupo apenas com caminho e extensão de shadow state
    sg2 = croqui.setores_ou_grupos.add()
    sg2.grupo.caminho = "grupo_1.md"
    sg2.grupo.Extensions[ArquivoGrupo.ext_metadados_arquivo].caminho_original = "grupo_1.md"
    sg2.grupo.Extensions[
        ArquivoGrupo.ext_metadados_arquivo
    ].dados_json_originais = '{"nome": "Grupo 1"}'

    # Página textual apenas com caminho e extensão de shadow state
    pag = croqui.paginas.explorar.subpaginas.add(titulo="Informações", uid=gerar_uid())
    pag.conteudo.caminho = "info.md"
    pag.conteudo.Extensions[ArquivoMarkdown.ext_metadados_arquivo].caminho_original = "info.md"
    pag.conteudo.Extensions[ArquivoMarkdown.ext_metadados_arquivo].dados_json_originais = "# Info"

    # Mapa de navegação na raiz com caminho e extensão de shadow state
    from aresta_api.proto.generated.croqui_pb2 import ArquivoMapaNavegacao

    croqui.mapa_navegacao.caminho = "mapa_navegacao.yaml"
    croqui.mapa_navegacao.Extensions[
        ArquivoMapaNavegacao.ext_metadados_arquivo
    ].caminho_original = "mapa_navegacao.yaml"
    croqui.mapa_navegacao.Extensions[
        ArquivoMapaNavegacao.ext_metadados_arquivo
    ].dados_json_originais = '{"trechos": []}'

    pasta_destino = tmp_path / "croqui_vazamento"
    pasta_destino.mkdir()

    model = CroquiModel(croqui)
    dados_yaml = model.extrair_arquivos_e_serializar(pasta_destino)

    arquivo_yaml = pasta_destino / "croqui.yaml"
    with open(arquivo_yaml, "w", encoding="utf-8") as f:
        serializar_yaml(dados_yaml, f, sort_keys=False)

    # Nenhuma extensão de shadow state pode vazar no croqui.yaml ou arquivos secundários
    validar_sem_extensoes_vazadas(pasta_destino)

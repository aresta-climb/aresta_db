# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes orientados a comportamento para `editor.core.carregador_croqui`."""

from __future__ import annotations

import threading
from pathlib import Path

from editor.core.carregador_croqui import (
    PacoteCroquiCarregado,
    carregar_pacote_croqui,
    hidratar_arquivos_externos_protobuf,
    pre_aquecer_modulos_editor,
)
from editor.models.croqui_model import CroquiModel
from scripts.gerenciar_uids_lib import gerar_uid
from scripts.migrador import obter_ultima_versao_migracao


def _criar_croqui_completo_disco(pasta_db: Path) -> tuple[str, str]:
    pasta_db.mkdir(parents=True, exist_ok=True)
    uid_croqui = gerar_uid()
    uid_botao = gerar_uid()
    uid_setor = gerar_uid()
    uid_grupo = gerar_uid()
    uid_subsetor = gerar_uid()
    uid_esc = gerar_uid()
    uid_poi = gerar_uid()

    (pasta_db / "historia.md").write_text(
        "---\ntitulo: Historia\n---\nTexto historico do pico.\n",
        encoding="utf-8",
    )
    (pasta_db / "resumo.md").write_text(
        "Texto sem frontmatter.\n",
        encoding="utf-8",
    )
    (pasta_db / "mapas_gerais.md").write_text(
        f"---\nmapas:\n  - caminho_imagem_mapa: imagens/geral.webp\n    pontos_de_interesse:\n      - uid: {uid_poi}\n        rotulo: P1\n---\n",
        encoding="utf-8",
    )
    (pasta_db / "malha.yaml").write_text(
        "versao: 3\nlatitude_referencia_e7: -195000000\nlongitude_referencia_e7: -439000000\nnos:\n  - latitude_e7: -195000000\n    longitude_e7: -439000000\n    distancia_metros: 100\n    duracao_minutos: 2\n",
        encoding="utf-8",
    )
    (pasta_db / "base_navegacao.yaml").write_text(
        "versao: 1\ncurvas_nivel:\n  - cota_metros: 1200\n    mestra: true\n    lat_inicial_e7: -195000000\n    lon_inicial_e7: -439000000\n    deltas_lat_lon_e7: [10, 20]\n",
        encoding="utf-8",
    )
    (pasta_db / "mapa_navegacao.yaml").write_text(
        "estacionamentos:\n  - nome: Est Principal\n    localizacao:\n      latitude: -195000000\n      longitude: -439000000\nbase_vetorial:\n  caminho: base_navegacao.yaml\n",
        encoding="utf-8",
    )
    (pasta_db / "setor_principal.md").write_text(
        f"---\nuid: {uid_setor}\nnome: Setor Principal\nescaladas:\n  - uid: {uid_esc}\n    via:\n      nome: Via Classica\n---\nDescricao do setor.\n",
        encoding="utf-8",
    )
    (pasta_db / "subsetor_a.md").write_text(
        f"---\nuid: {uid_subsetor}\nnome: Subsetor A\n---\r\nDescricao CRLF.\n",
        encoding="utf-8",
    )
    (pasta_db / "grupo_norte.md").write_text(
        f"---\nuid: {uid_grupo}\nnome: Grupo Norte\nsetores:\n  - caminho: subsetor_a.md\n---\nDescricao do grupo.\n",
        encoding="utf-8",
    )
    (pasta_db / "curadoria_betas.yaml").write_text(
        f"uid: ignorar\nescaladas:\n  - escalada_uid: {uid_esc}\n    uid: ignorar\n    betas_nao_scorados:\n      - url: https://youtube.com/watch?v=abc12345678\n        titulo: Beta 1\n",
        encoding="utf-8",
    )

    # Note: referencia legada curadoria_betas.md para exercitar fallback automatico para .yaml
    (pasta_db / "croqui.yaml").write_text(
        f"id: br_mg_teste\n"
        f"uid: {uid_croqui}\n"
        f"nome: Croqui Completo\n"
        f"cidade: Santana do Riacho\n"
        f"estado: MG\n"
        f"resumo: Resumo do croqui completo.\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n"
        f"localizacao:\n  latitude: -195000000\n  longitude: -439000000\n"
        f"curadoria_betas:\n  caminho: curadoria_betas.md\n"
        f"paginas:\n"
        f"  explorar:\n"
        f"    conteudo:\n      caminho: historia.md\n"
        f"    subpaginas:\n"
        f"      - uid: {uid_botao}\n        titulo: Historia\n        conteudo:\n          caminho: historia.md\n"
        f"      - uid: {gerar_uid()}\n        titulo: Resumo\n        conteudo:\n          caminho: resumo.md\n"
        f"mapas_gerais:\n  caminho: mapas_gerais.md\n"
        f"malha_estrada:\n  caminho: malha.yaml\n"
        f"mapa_navegacao:\n  caminho: mapa_navegacao.yaml\n"
        f"setores_ou_grupos:\n"
        f"  - setor:\n      caminho: setor_principal.md\n"
        f"  - grupo:\n      caminho: grupo_norte.md\n",
        encoding="utf-8",
    )
    return uid_setor, uid_esc


def test_carregar_pacote_croqui_em_thread_secundaria_e_instanciar_croqui_model(
    qapp, tmp_path: Path
) -> None:
    _ = qapp
    pasta_db = tmp_path / "database" / "br_mg_teste"
    uid_setor, uid_esc = _criar_croqui_completo_disco(pasta_db)

    caixa: list[PacoteCroquiCarregado | None] = []

    def _worker() -> None:
        pre_aquecer_modulos_editor()
        caixa.append(
            carregar_pacote_croqui(
                pasta_db,
                obter_commit_sha=lambda: "abc123def456",
            )
        )

    th = threading.Thread(target=_worker)
    th.start()
    th.join(timeout=10.0)

    pacote = caixa[0]
    assert pacote is not None
    assert pacote.commit_base_sha == "abc123def456"
    assert pacote.croqui_data["nome"] == "Croqui Completo"
    assert pacote.resultado_qualidade_inicial.nota_qualidade > 0

    # Instancia CroquiModel na UI thread sem refazer I/O e valida resolução de UIDs e serialização
    model = CroquiModel.criar_de_pacote_carregado(pacote)
    assert model.obter_objeto_por_uid(uid_setor) is not None
    assert model.obter_objeto_por_uid(uid_esc) is not None
    ro = model.obter_croqui_readonly()
    assert len(ro.curadoria_betas.conteudo.escaladas) == 1
    assert ro.paginas.explorar.conteudo.conteudo.strip() == "Texto historico do pico."
    assert ro.paginas.explorar.subpaginas[0].conteudo.conteudo.strip() == "Texto historico do pico."
    assert ro.paginas.explorar.subpaginas[1].conteudo.conteudo.strip() == "Texto sem frontmatter."
    assert (
        ro.setores_ou_grupos[1].grupo.conteudo.setores[0].conteudo.descricao.strip()
        == "Descricao CRLF."
    )

    serializado = model.extrair_arquivos_e_serializar(pasta_db, persistir_no_disco=False)
    assert serializado["id"] == "br_mg_teste"


def test_carregar_pacote_croqui_ausente_vazio_e_arquivos_invalidos(tmp_path: Path) -> None:
    # Diretório inexistente ou sem croqui.yaml retorna None
    assert carregar_pacote_croqui(tmp_path / "inexistente", executar_migracoes=False) is None
    pasta_sem_yaml = tmp_path / "sem_yaml"
    pasta_sem_yaml.mkdir()
    assert carregar_pacote_croqui(pasta_sem_yaml, executar_migracoes=False) is None

    # Hidratação defensiva para caminhos vazios, ausentes, inline e YAML/tipos corrompidos
    from aresta_api.proto.generated.croqui_pb2 import Croqui

    hidratar_arquivos_externos_protobuf(Croqui(), tmp_path / "nao_existe")

    pasta_err = tmp_path / "croqui_quebrado"
    pasta_err.mkdir()
    (pasta_err / "vazio.md").write_text("---\n---\n", encoding="utf-8")
    (pasta_err / "yaml_ruim.md").write_text("---\n: [invalido\n---\n", encoding="utf-8")
    (pasta_err / "yaml_puro_ruim.yaml").write_text(": [invalido", encoding="utf-8")
    (pasta_err / "tipo_errado.md").write_text(
        "---\nescaladas: nao_eh_lista\n---\n", encoding="utf-8"
    )
    (pasta_err / "md_sem_corpo.md").write_text("---\na: 1\n---", encoding="utf-8")
    (pasta_err / "dir_md.md").mkdir()
    (pasta_err / "mapa_nav_orfao.yaml").write_text(
        "base_vetorial:\n  caminho: base_ausente.yaml\n", encoding="utf-8"
    )

    (pasta_err / "croqui.yaml").write_text(
        f"id: quebrado\nnome: Quebrado\nultima_migracao: {obter_ultima_versao_migracao()}\n"
        "curadoria_betas:\n  caminho: yaml_puro_ruim.yaml\n"
        "paginas:\n"
        "  explorar:\n"
        "    subpaginas:\n"
        "      - titulo: B1\n        conteudo:\n          caminho: md_sem_corpo.md\n"
        "      - titulo: B2\n        conteudo:\n          caminho: dir_md.md\n"
        "mapas_gerais:\n  caminho: vazio.md\n"
        "malha_estrada:\n  caminho: ausente.yaml\n"
        "mapa_navegacao:\n  caminho: mapa_nav_orfao.yaml\n"
        "setores_ou_grupos:\n"
        "  - setor:\n      caminho: tipo_errado.md\n"
        "  - setor:\n      conteudo:\n        nome: Setor Inline\n"
        "  - grupo:\n      caminho: yaml_ruim.md\n",
        encoding="utf-8",
    )
    pacote = carregar_pacote_croqui(pasta_err, executar_migracoes=False)
    assert pacote is not None
    assert pacote.croqui_msg.paginas.explorar.subpaginas[0].conteudo.conteudo == ""
    assert not pacote.croqui_msg.HasField("malha_estrada")
    assert not pacote.croqui_msg.mapa_navegacao.conteudo.HasField("base_vetorial")

    pasta_err_nav = tmp_path / "croqui_nav_ausente"
    pasta_err_nav.mkdir()
    (pasta_err_nav / "croqui.yaml").write_text(
        f"id: nav_ausente\nnome: Nav Ausente\nultima_migracao: {obter_ultima_versao_migracao()}\n"
        "mapa_navegacao:\n  caminho: mapa_ausente.yaml\n",
        encoding="utf-8",
    )
    pacote_nav = carregar_pacote_croqui(pasta_err_nav, executar_migracoes=False)
    assert pacote_nav is not None
    assert not pacote_nav.croqui_msg.HasField("mapa_navegacao")


def test_carregar_pacote_croqui_hidrata_sidecars_traducao_em_background(
    qapp, tmp_path: Path
) -> None:
    """Sidecars `i18n/*.yaml` devem ser hidratados fora da UI thread e entregues ao CroquiModel e ao avaliador."""
    _ = qapp
    from editor.core.traducoes_croqui import (
        EntradaTraducao,
        SidecarTraducao,
        calcular_hash_origem,
        salvar_sidecar_traducao,
    )

    pasta_db = tmp_path / "br_mg_bg_trad"
    pasta_db.mkdir()
    uid_c = gerar_uid()
    (pasta_db / "croqui.yaml").write_text(
        f"uid: {uid_c}\n"
        "id: br_mg_bg_trad\n"
        "nome: Serra BG\n"
        "idioma_original: pt\n"
        "resumo: Resumo único.\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    h = calcular_hash_origem("Resumo único.")
    for loc in ("en", "es", "fr", "de", "it", "nl", "ja", "ar"):
        salvar_sidecar_traducao(
            pasta_db / "i18n" / f"{loc}.yaml",
            SidecarTraducao(
                idioma=loc,
                entidades={
                    uid_c: {
                        "resumo": EntradaTraducao(texto=f"Trad {loc}", hash_origem=h, origem="ia")
                    }
                },
            ),
        )

    from editor.core.flags_experimentais import FlagsExperimentais

    # Por padrão (traducoes=False), sidecars continuam hidratados na RAM mas a tarefa fica omitida da qualidade inicial
    pacote_padrao = carregar_pacote_croqui(pasta_db, executar_migracoes=False)
    assert pacote_padrao is not None
    assert len(pacote_padrao.traducoes_em_memoria) == 8
    ids_padrao = {
        t.id_tarefa for e in pacote_padrao.resultado_qualidade_inicial.etapas for t in e.tarefas
    }
    assert "etapa2_traducoes_croqui" not in ids_padrao
    assert "etapa2_coordenadas_setores" not in ids_padrao

    # Com traducoes=True, a tarefa de tradução entra no diagnóstico inicial com 100 pts
    pacote = carregar_pacote_croqui(
        pasta_db,
        executar_migracoes=False,
        flags_experimentais=FlagsExperimentais(traducoes=True),
    )
    assert pacote is not None
    assert len(pacote.traducoes_em_memoria) == 8
    t_trad = {t.id_tarefa: t for e in pacote.resultado_qualidade_inicial.etapas for t in e.tarefas}[
        "etapa2_traducoes_croqui"
    ]
    assert t_trad.pontos_obtidos == 100
    assert t_trad.concluida is True

    model = CroquiModel.criar_de_pacote_carregado(pacote)
    assert len(model.obter_traducoes_em_memoria()) == 8
    assert model.obter_entrada_traducao_memoria("ja", uid_c, "resumo") is not None

    # Sidecar corrompido não bloqueia abertura do croqui (reporta erro e mantém carregamento funcional)
    (pasta_db / "i18n" / "en.yaml").write_text(
        "idioma: invalido_xx\nentidades: {}\n", encoding="utf-8"
    )
    pacote_err = carregar_pacote_croqui(pasta_db, executar_migracoes=False)
    assert pacote_err is not None
    assert pacote_err.traducoes_em_memoria == {}


def test_carregar_pacote_croqui_bloqueia_schema_futuro_fail_fast(tmp_path: Path) -> None:
    """Croqui com ultima_migracao superior à versão embutida lança ErroSchemaIncompativel sem tocar no disco."""
    import pytest

    from scripts.migrador import ErroSchemaIncompativel

    versao_atual = obter_ultima_versao_migracao()
    pasta_db = tmp_path / "croqui_futuro"
    pasta_db.mkdir()
    conteudo_original = (
        f"id: br_mg_futuro\n"
        f"nome: Futuro\n"
        f"ultima_migracao: {versao_atual + 2}\n"
        f"campo_futuro_desconhecido: preservar\n"
    )
    yaml_path = pasta_db / "croqui.yaml"
    yaml_path.write_text(conteudo_original, encoding="utf-8")

    with pytest.raises(ErroSchemaIncompativel) as exc_info:
        carregar_pacote_croqui(pasta_db, executar_migracoes=True)

    assert exc_info.value.versao_croqui == versao_atual + 2
    assert exc_info.value.versao_suportada == versao_atual
    assert yaml_path.read_text(encoding="utf-8") == conteudo_original

    # Mesmo quando diretório de migrações do editor estiver vazio (versao_editor == 0), não pula a guarda
    dir_mig_vazio = tmp_path / "migracoes_vazio"
    dir_mig_vazio.mkdir()
    pasta_v1 = tmp_path / "croqui_v1"
    pasta_v1.mkdir()
    (pasta_v1 / "croqui.yaml").write_text(
        "id: br_mg_v1\nnome: V1\nultima_migracao: 1\n", encoding="utf-8"
    )
    with pytest.raises(ErroSchemaIncompativel) as exc_vazio:
        carregar_pacote_croqui(
            pasta_v1,
            executar_migracoes=True,
            diretorio_migracoes=dir_mig_vazio,
        )
    assert exc_vazio.value.versao_croqui == 1
    assert exc_vazio.value.versao_suportada == 0

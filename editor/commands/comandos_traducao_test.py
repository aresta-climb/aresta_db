# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais TDD para os comandos Undo/Redo de traduções (`comandos_traducao.py`)."""

from __future__ import annotations

from pathlib import Path

from aresta_api.proto.generated.croqui_pb2 import Croqui
from editor.commands.comandos_protobuf import deserializar_comando
from editor.commands.comandos_traducao import (
    ComandoSalvarLoteTraducoes,
    ComandoSalvarTraducao,
)
from editor.core.diario import GerenciadorDiario
from editor.core.historico import GerenciadorHistorico
from editor.core.traducoes_croqui import calcular_hash_origem
from editor.models.croqui_model import CroquiModel


def test_comando_salvar_traducao_undo_redo_serializacao_diario_e_descarte(
    qapp, tmp_path: Path
) -> None:
    """
    Dado um CroquiModel com GerenciadorHistorico e GerenciadorDiario em pasta real,
    quando ComandoSalvarTraducao é executado, desfeito, refeito e reidratado do diário,
    então altera apenas o buffer em memória (permitindo Discard sem sujar `i18n/`),
    emite `traducoes_alteradas` e sobrevive à serialização/deserialização integral.
    """
    _ = qapp
    croqui = Croqui(uid="CrqCmd00000001", id="br_mg_cmd", nome="Serra Cmd", resumo="Resumo orig")
    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)

    eventos: list[str] = []
    model.traducoes_alteradas.connect(eventos.append)

    diario = GerenciadorDiario(tmp_path)
    historico = GerenciadorHistorico(diario=diario)

    h_orig = calcular_hash_origem("Resumo orig")
    cmd1 = ComandoSalvarTraducao(
        model=model,
        idioma="en",
        uid="CrqCmd00000001",
        campo="resumo",
        texto_novo="Original summary",
        hash_origem=h_orig,
        origem="humano",
    )
    historico.executar(cmd1)

    # Buffer em memória atualizado, disco intacto (Discard seguro)
    entrada = model.obter_entrada_traducao_memoria("en", "CrqCmd00000001", "resumo")
    assert entrada is not None
    assert entrada.texto == "Original summary"
    assert entrada.hash_origem == h_orig
    assert entrada.origem == "humano"
    assert not (tmp_path / "i18n").exists()
    assert eventos == ["en"]

    # Sobrescrever com nova tradução e testar Undo -> restaura versão anterior -> Undo -> remove
    cmd2 = ComandoSalvarTraducao(
        model=model,
        idioma="en",
        uid="CrqCmd00000001",
        campo="resumo",
        texto_novo="Updated summary",
        hash_origem=h_orig,
        origem="ia",
    )
    historico.executar(cmd2)
    entrada2 = model.obter_entrada_traducao_memoria("en", "CrqCmd00000001", "resumo")
    assert entrada2 is not None and entrada2.texto == "Updated summary" and entrada2.origem == "ia"

    historico.undo()
    entrada_pos_undo1 = model.obter_entrada_traducao_memoria("en", "CrqCmd00000001", "resumo")
    assert entrada_pos_undo1 is not None
    assert entrada_pos_undo1.texto == "Original summary"
    assert entrada_pos_undo1.origem == "humano"

    historico.undo()
    assert model.obter_entrada_traducao_memoria("en", "CrqCmd00000001", "resumo") is None
    assert model.obter_sidecar_traducao("en") is None

    historico.redo()
    assert model.obter_entrada_traducao_memoria("en", "CrqCmd00000001", "resumo") is not None

    # Remover tradução passando texto vazio e desfazer
    cmd_limpar = ComandoSalvarTraducao(
        model=model,
        idioma="en",
        uid="CrqCmd00000001",
        campo="resumo",
        texto_novo="",
        hash_origem=h_orig,
        origem="humano",
    )
    historico.executar(cmd_limpar)
    assert model.obter_entrada_traducao_memoria("en", "CrqCmd00000001", "resumo") is None
    historico.undo()
    assert model.obter_entrada_traducao_memoria("en", "CrqCmd00000001", "resumo") is not None

    # Serialização anonimizada mascara textos para telemetria Sentry
    ser_anon = cmd2.serializar(anonimizado=True)
    assert ser_anon["texto_novo"] == f"<str len={len('Updated summary')}>"
    assert ser_anon["texto_anterior"] == f"<str len={len('Original summary')}>"
    assert cmd1.serializar(anonimizado=True)["texto_anterior"] is None

    # Reconstrução completa a partir do diário persistido (incluindo carregamento silencioso)
    registros = diario.ler_diario_pendente()
    assert len(registros) >= 1
    model_novo = CroquiModel(Croqui(uid="CrqCmd00000001", id="br_mg_cmd", nome="Serra Cmd"))
    cmd_reconst = deserializar_comando(cmd1.serializar(anonimizado=False), model_novo)
    assert isinstance(cmd_reconst, ComandoSalvarTraducao)
    cmd_reconst.armar_carregamento_silencioso()
    cmd_reconst.redo()
    assert model_novo.obter_entrada_traducao_memoria("en", "CrqCmd00000001", "resumo") is None
    cmd_reconst.redo()
    ent_reconst = model_novo.obter_entrada_traducao_memoria("en", "CrqCmd00000001", "resumo")
    assert ent_reconst is not None and ent_reconst.texto == "Original summary"


def test_comando_salvar_lote_traducoes_atomico_coalesce_sinal_e_deserializa(
    qapp, tmp_path: Path
) -> None:
    """
    Dado um lote com múltiplas traduções (incluindo atualização e remoção),
    quando ComandoSalvarLoteTraducoes é executado e desfeito,
    então aplica todas atomicamente com emissão coalescida de `traducoes_alteradas`,
    restaura o estado prévio no `undo()` e serializa/deserializa via `deserializar_comando`.
    """
    _ = qapp
    croqui = Croqui(uid="CrqLote0000001", id="br_mg_lote", nome="Serra Lote")
    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)

    h1 = calcular_hash_origem("Texto 1")
    h2 = calcular_hash_origem("Texto 2")

    # Estado prévio com 1 entrada existente
    cmd_inicial = ComandoSalvarTraducao(
        model=model,
        idioma="ja",
        uid="CrqLote0000001",
        campo="resumo",
        texto_novo="前の要約",
        hash_origem=h1,
        origem="humano",
    )
    cmd_inicial.redo()

    eventos: list[str] = []
    model.traducoes_alteradas.connect(eventos.append)

    cmd_lote = ComandoSalvarLoteTraducoes(
        model=model,
        idioma="ja",
        itens=[
            {
                "uid": "CrqLote0000001",
                "campo": "resumo",
                "texto": "新しい要約",
                "hash_origem": h1,
                "origem": "ia",
            },
            {
                "uid": "SetLote0000001",
                "campo": "descricao",
                "texto": "岩場の説明",
                "hash_origem": h2,
                "origem": "ia",
            },
        ],
    )
    cmd_lote.redo()

    # Coalescência: apenas 1 sinal emitido para todo o lote
    assert eventos == ["ja"]
    e1 = model.obter_entrada_traducao_memoria("ja", "CrqLote0000001", "resumo")
    e2 = model.obter_entrada_traducao_memoria("ja", "SetLote0000001", "descricao")
    assert e1 is not None and e1.texto == "新しい要約" and e1.origem == "ia"
    assert e2 is not None and e2.texto == "岩場の説明"

    # Undo restaura o snapshot exato de cada item
    cmd_lote.undo()
    e1_undo = model.obter_entrada_traducao_memoria("ja", "CrqLote0000001", "resumo")
    assert e1_undo is not None and e1_undo.texto == "前の要約" and e1_undo.origem == "humano"
    assert model.obter_entrada_traducao_memoria("ja", "SetLote0000001", "descricao") is None

    # Serialização (anonimizada e completa) e deserialização com remoção via texto vazio em lote
    dados_anon = cmd_lote.serializar(anonimizado=True)
    assert dados_anon["itens"][0]["texto"] == f"<str len={len('新しい要約')}>"
    assert dados_anon["anteriores"][0]["texto"] == f"<str len={len('前の要約')}>"
    assert dados_anon["anteriores"][1]["texto"] is None

    dados_ser = cmd_lote.serializar()
    model2 = CroquiModel(Croqui(uid="CrqLote0000001"))
    cmd_reconst = deserializar_comando(dados_ser, model2)
    assert isinstance(cmd_reconst, ComandoSalvarLoteTraducoes)
    cmd_reconst.redo()
    e2_reconst = model2.obter_entrada_traducao_memoria("ja", "SetLote0000001", "descricao")
    assert e2_reconst is not None and e2_reconst.texto == "岩場の説明"

    cmd_limpa_lote = ComandoSalvarLoteTraducoes(
        model=model2,
        idioma="ja",
        itens=[
            {
                "uid": "CrqLote0000001",
                "campo": "resumo",
                "texto": "",
                "hash_origem": h1,
                "origem": "humano",
            },
            {
                "uid": "SetLote0000001",
                "campo": "descricao",
                "texto": "",
                "hash_origem": h2,
                "origem": "humano",
            },
        ],
    )
    cmd_limpa_lote.redo()
    assert model2.obter_sidecar_traducao("ja") is None
    cmd_limpa_lote.undo()
    assert model2.obter_sidecar_traducao("ja") is not None


def test_comando_salvar_traducao_merge_with_sessao_foco_e_diario(qapp, tmp_path: Path) -> None:
    """
    Dado ComandoSalvarTraducao com pode_mesclar e session_id,
    quando digitações contínuas ocorrem na mesma sessão de foco,
    então coalescem em um único comando na pilha (id=1009), desfazendo tudo em 1 Undo,
    mas não mesclam entre sessões diferentes, campos diferentes ou comandos não mescláveis.
    """
    _ = qapp
    croqui = Croqui(uid="CrqMrg00000001", id="br_mg_mrg", nome="Serra Merge", resumo="Resumo")
    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    historico = GerenciadorHistorico()
    h_orig = calcular_hash_origem("Resumo")

    # 1. Sem pode_mesclar -> id == -1
    cmd_fixo = ComandoSalvarTraducao(
        model=model,
        idioma="en",
        uid="CrqMrg00000001",
        campo="resumo",
        texto_novo="Initial",
        hash_origem=h_orig,
        origem="humano",
        pode_mesclar=False,
    )
    assert ComandoSalvarTraducao.ID_COMANDO == 1009
    assert cmd_fixo.id() == -1
    historico.executar(cmd_fixo)

    # 2. Sessão 1: duas digitações consecutivas coalescem em 1 único comando no QUndoStack
    cmd_s1_a = ComandoSalvarTraducao(
        model=model,
        idioma="en",
        uid="CrqMrg00000001",
        campo="resumo",
        texto_novo="Initial edit",
        hash_origem=h_orig,
        origem="humano",
        pode_mesclar=True,
        session_id=10,
    )
    assert cmd_s1_a.id() == 1009
    historico.executar(cmd_s1_a)
    assert historico.obter_pilha().count() == 2

    cmd_s1_b = ComandoSalvarTraducao(
        model=model,
        idioma="en",
        uid="CrqMrg00000001",
        campo="resumo",
        texto_novo="Initial edit complete",
        hash_origem=h_orig,
        origem="humano",
        pode_mesclar=True,
        session_id=10,
    )
    historico.executar(cmd_s1_b)
    assert historico.obter_pilha().count() == 2
    ent = model.obter_entrada_traducao_memoria("en", "CrqMrg00000001", "resumo")
    assert ent is not None and ent.texto == "Initial edit complete"

    # Um único Undo volta diretamente para "Initial"
    historico.undo()
    ent_undo = model.obter_entrada_traducao_memoria("en", "CrqMrg00000001", "resumo")
    assert ent_undo is not None and ent_undo.texto == "Initial"
    historico.redo()
    ent_redo = model.obter_entrada_traducao_memoria("en", "CrqMrg00000001", "resumo")
    assert ent_redo is not None and ent_redo.texto == "Initial edit complete"

    # 3. Sessão diferente ou aprovação discreta (pode_mesclar=False) NÃO mescla
    cmd_s2 = ComandoSalvarTraducao(
        model=model,
        idioma="en",
        uid="CrqMrg00000001",
        campo="resumo",
        texto_novo="New session",
        hash_origem=h_orig,
        origem="humano",
        session_id=11,
    )
    assert cmd_s2.pode_mesclar is True
    historico.executar(cmd_s2)
    assert historico.obter_pilha().count() == 3

    # Rejeições diretas de mergeWith
    assert cmd_fixo.mergeWith(cmd_s1_a) is False
    assert cmd_s1_a.mergeWith(cmd_fixo) is False
    cmd_lote = ComandoSalvarLoteTraducoes(model=model, idioma="en", itens=[])
    assert cmd_s1_a.mergeWith(cmd_lote) is False
    cmd_outro_idioma = ComandoSalvarTraducao(
        model=model,
        idioma="es",
        uid="CrqMrg00000001",
        campo="resumo",
        texto_novo="Resumen",
        hash_origem=h_orig,
        session_id=10,
    )
    assert cmd_s1_a.mergeWith(cmd_outro_idioma) is False

    # 4. Serialização e deserialização preservam pode_mesclar e session_id
    dados = cmd_s2.serializar()
    assert dados["pode_mesclar"] is True
    assert dados["session_id"] == 11
    cmd_reconst = deserializar_comando(dados, model)
    assert isinstance(cmd_reconst, ComandoSalvarTraducao)
    assert cmd_reconst.pode_mesclar is True
    assert cmd_reconst.session_id == 11

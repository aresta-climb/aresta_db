# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io
import logging

import pytest
from PIL import Image

from aresta_api.proto.generated import croqui_pb2
from aresta_api.proto.generated.croqui_pb2 import (
    Boulder,
    Coordenada,
    Croqui,
    Mapa,
    Patrocinador,
    TrechoNavegacao,
)
from editor.commands.comandos_protobuf import (
    CmdAdicionarRepeated,
    CmdAlterarAnexo,
    CmdAlterarCampo,
    CmdAlterarImagem,
    CmdMacro,
    CmdMoverRepeated,
    CmdRemoverRepeated,
    ComandoEditor,
    MensagemAlvoNaoEncontradaError,
    _buscar_mensagem_por_uid,
    deserializar_comando,
    navegar_para_alvo,
    navegar_para_mensagem,
    resolver_alvo_mensagem,
    resolver_caminho_mensagem,
    validar_pertence_ao_croqui,
)
from editor.models.croqui_model import CroquiModel
from editor.models.readonly_proxy import ReadOnlyProxy

# ==============================================================================
# 1. Testes de CmdAlterarCampo (Primitivos, UIDs, Merge, Oneof, Repeated Item)
# ==============================================================================


def test_cmd_alterar_campo_primitivo_e_renomeacao_com_merge():
    """Valida alteração de primitivos, renomeação com sincronização de UID e mergeWith."""
    croqui = Croqui(nome="Croqui Original")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_001"
    setor.nome = "Setor Antigo"

    esc = setor.escaladas.add(uid="esc_001")
    esc.via_esportiva.nome = "Via Velha"

    model = CroquiModel(croqui)

    # 1. Alteração com captura automática de valor_antigo
    cmd1 = CmdAlterarCampo(
        model=model,
        alvo=setor,
        campo_nome="nome",
        valor_novo="Setor Novo",
    )
    assert cmd1.valor_antigo == "Setor Antigo"
    cmd1.executar_redo()
    assert setor.nome == "Setor Novo"
    assert model.indice_uids.obter("set_001").nome_setor == "Setor Novo"

    cmd1.undo()
    assert setor.nome == "Setor Antigo"
    assert model.indice_uids.obter("set_001").nome_setor == "Setor Antigo"

    # 2. Renomeação de escalada via alvo str (UID)
    cmd_renomear = CmdAlterarCampo(
        model=model,
        alvo="esc_001",
        campo_nome="nome",
        valor_novo="Via Nova",
    )
    assert cmd_renomear.valor_antigo == "Via Velha"
    cmd_renomear.executar_redo()
    assert esc.via_esportiva.nome == "Via Nova"
    assert model.indice_uids.obter("esc_001").nome_escalada == "Via Nova"

    cmd_renomear.undo()
    assert esc.via_esportiva.nome == "Via Velha"
    assert model.indice_uids.obter("esc_001").nome_escalada == "Via Velha"

    # 3. Teste de mergeWith com session_id
    cmd_merge1 = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="resumo",
        valor_novo="A",
        pode_mesclar=True,
        session_id="sess_123",
    )
    cmd_merge1.executar_redo()
    assert croqui.resumo == "A"

    cmd_merge2 = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="resumo",
        valor_novo="AB",
        pode_mesclar=True,
        session_id="sess_123",
    )
    assert cmd_merge1.mergeWith(cmd_merge2) is True
    assert croqui.resumo == "AB"

    # Incompatibilidades de merge
    cmd_incompativel_session = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="resumo",
        valor_novo="ABC",
        pode_mesclar=True,
        session_id="sess_outra",
    )
    assert cmd_merge1.mergeWith(cmd_incompativel_session) is False

    cmd_incompativel_campo = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="nome",
        valor_novo="Outro",
        pode_mesclar=True,
        session_id="sess_123",
    )
    assert cmd_merge1.mergeWith(cmd_incompativel_campo) is False

    # Undo deve reverter para o estado anterior a toda a sessão
    cmd_merge1.undo()
    assert croqui.resumo == ""


def test_cmd_alterar_campo_tipos_primitivos_e_nulos():
    """Valida alteração de primitivos opcionais/nulos (strings vazias, booleanos tri-state, inteiros)."""
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor Estacionamento"
    setor.sinal_de_celular = True

    esc = setor.escaladas.add(uid="esc_002")
    via = esc.via_esportiva

    model = CroquiModel(croqui)

    # 1. Esvaziar string opcional limpa o campo no Protobuf
    cmd_str = CmdAlterarCampo(model, setor, "nome", "")
    cmd_str.executar_redo()
    assert not setor.HasField("nome")
    cmd_str.undo()
    assert setor.HasField("nome")
    assert setor.nome == "Setor Estacionamento"

    # 2. Booleano tri-state para None
    cmd_bool = CmdAlterarCampo(model, setor, "sinal_de_celular", None)
    cmd_bool.executar_redo()
    assert not setor.HasField("sinal_de_celular")
    cmd_bool.undo()
    assert setor.HasField("sinal_de_celular")
    assert setor.sinal_de_celular is True

    # 3. Inteiro nullable para 0 (presente!) e depois para None
    cmd_int = CmdAlterarCampo(model, via, "extensao", 0)
    cmd_int.executar_redo()
    assert via.HasField("extensao")
    assert via.extensao == 0
    cmd_int.undo()
    assert not via.HasField("extensao")


def test_cmd_alterar_campo_repeated_item_indexado():
    """Valida alteração de item indexado de lista repeated primitiva e composta."""
    croqui = Croqui()
    croqui.creditos.extend(["Credito 1", "Credito 2"])

    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_rep_001"
    setor.mapas.add(caminho_imagem_mapa="mapa_a.webp", largura_mapa=100)

    model = CroquiModel(croqui)

    # 1. Item primitivo em repeated ("creditos.0")
    cmd_prim = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="creditos.0",
        valor_novo="Credito Modificado",
    )
    assert cmd_prim.valor_antigo == "Credito 1"
    cmd_prim.executar_redo()
    assert croqui.creditos[0] == "Credito Modificado"

    cmd_prim.undo()
    assert croqui.creditos[0] == "Credito 1"

    # 2. Item composto em repeated ("mapas.0")
    novo_mapa = Mapa(caminho_imagem_mapa="mapa_b.webp", largura_mapa=250)
    cmd_comp = CmdAlterarCampo(
        model=model,
        alvo="set_rep_001",
        campo_nome="mapas.0",
        valor_novo=novo_mapa,
    )
    assert cmd_comp.valor_antigo.caminho_imagem_mapa == "mapa_a.webp"
    cmd_comp.executar_redo()
    assert setor.mapas[0].caminho_imagem_mapa == "mapa_b.webp"
    assert setor.mapas[0].largura_mapa == 250

    cmd_comp.undo()
    assert setor.mapas[0].caminho_imagem_mapa == "mapa_a.webp"
    assert setor.mapas[0].largura_mapa == 100


def test_cmd_alterar_campo_oneof_e_submensagem():
    """Valida alteração e reversão de oneofs e submensagens singulares."""
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_oneof_001"
    esc = setor.escaladas.add(uid="esc_oneof_001")
    esc.via_esportiva.nome = "Via Teste"

    model = CroquiModel(croqui)

    # 1. Oneof: troca de via_esportiva para boulder
    novo_boulder = Boulder(nome="Bloco Alpha")
    cmd_oneof = CmdAlterarCampo(
        model=model,
        alvo="esc_oneof_001",
        campo_nome="boulder",
        valor_novo=novo_boulder,
    )
    cmd_oneof.executar_redo()
    assert esc.WhichOneof("tipo") == "boulder"
    assert esc.boulder.nome == "Bloco Alpha"

    cmd_oneof.undo()
    assert esc.WhichOneof("tipo") == "via_esportiva"
    assert esc.via_esportiva.nome == "Via Teste"

    # 2. Submensagem singular (Coordenada em Croqui)
    coord = Coordenada(latitude=-200000000, longitude=-440000000)
    cmd_sub = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="localizacao",
        valor_novo=coord,
    )
    assert cmd_sub.valor_antigo is None
    cmd_sub.executar_redo()
    assert croqui.HasField("localizacao")
    assert croqui.localizacao.latitude == -200000000

    cmd_sub.undo()
    assert not croqui.HasField("localizacao")

    # 3. Limpeza de submensagem singular para None
    cmd_sub.executar_redo()
    assert croqui.HasField("localizacao")
    cmd_sub_limpa = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="localizacao",
        valor_novo=None,
    )
    cmd_sub_limpa.executar_redo()
    assert not croqui.HasField("localizacao")
    cmd_sub_limpa.undo()
    assert croqui.HasField("localizacao")


def test_cmd_alterar_campo_serializacao_deserializacao():
    """Valida serialização e deserialização para o diário de CmdAlterarCampo."""
    croqui = Croqui(nome="Croqui Serializar")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_ser_001"
    setor.nome = "Setor Original"

    model = CroquiModel(croqui)

    cmd = CmdAlterarCampo(
        model=model,
        alvo="set_ser_001",
        campo_nome="nome",
        valor_novo="Setor Deserializado",
        context_path="set_ser_001.nome",
        pode_mesclar=True,
        session_id="sess_abc",
    )

    dados = cmd.serializar()
    assert dados["classe"] == "CmdAlterarCampo"
    assert dados["caminho_msg"] == "set_ser_001"
    assert dados["campo_nome"] == "nome"
    assert dados["valor_novo"] == "Setor Deserializado"

    cmd_recriado = deserializar_comando(dados, model)
    assert isinstance(cmd_recriado, CmdAlterarCampo)
    cmd_recriado.executar_redo()
    assert setor.nome == "Setor Deserializado"
    cmd_recriado.undo()
    assert setor.nome == "Setor Original"


# ==============================================================================
# 2. Testes de CmdAlterarImagem e CmdAlterarAnexo
# ==============================================================================


def test_cmd_alterar_imagem_adicao_substituicao_remocao():
    """Valida adições, substituições e remoções de imagens na RAM com CmdAlterarImagem."""
    croqui = Croqui()
    model = CroquiModel(croqui)

    sinais_emitidos: list[str] = []
    model.imagem_alterada.connect(lambda caminho: sinais_emitidos.append(caminho))

    img = Image.new("RGB", (200, 200), color="blue")
    buf = io.BytesIO()
    img.save(buf, format="WEBP")
    bytes_webp_1 = buf.getvalue()

    # 1. Adição (bytes_antigos capturado como None)
    cmd_add = CmdAlterarImagem(
        model=model,
        nome_arquivo="setores/foto1.webp",
        bytes_novos=bytes_webp_1,
    )
    assert cmd_add.bytes_antigos is None
    cmd_add.executar_redo()
    assert model.obter_bytes_imagem("setores/foto1.webp") == bytes_webp_1
    assert "setores/foto1.webp" in sinais_emitidos

    cmd_add.undo()
    assert model.obter_bytes_imagem("setores/foto1.webp") is None

    # Redo restaura
    cmd_add.executar_redo()
    assert model.obter_bytes_imagem("setores/foto1.webp") == bytes_webp_1

    # 2. Substituição (bytes_antigos capturado automaticamente)
    bytes_webp_2 = b"RIFF_FAKE_WEBP_NOVO_VALOR"
    cmd_subst = CmdAlterarImagem(
        model=model,
        nome_arquivo="setores/foto1.webp",
        bytes_novos=bytes_webp_2,
    )
    assert cmd_subst.bytes_antigos == bytes_webp_1
    cmd_subst.executar_redo()
    assert model.obter_bytes_imagem("setores/foto1.webp") == bytes_webp_2

    cmd_subst.undo()
    assert model.obter_bytes_imagem("setores/foto1.webp") == bytes_webp_1

    # 3. Remoção (bytes_novos=None)
    cmd_rem = CmdAlterarImagem(
        model=model,
        nome_arquivo="setores/foto1.webp",
        bytes_novos=None,
    )
    assert cmd_rem.bytes_antigos == bytes_webp_1
    cmd_rem.executar_redo()
    assert model.obter_bytes_imagem("setores/foto1.webp") is None

    cmd_rem.undo()
    assert model.obter_bytes_imagem("setores/foto1.webp") == bytes_webp_1

    # 4. Serialização e deserialização com e sem anonimização
    dados = cmd_subst.serializar()
    assert dados["classe"] == "CmdAlterarImagem"
    assert dados["nome_arquivo"] == "setores/foto1.webp"

    dados_anon = cmd_subst.serializar(anonimizado=True)
    assert dados_anon["bytes_novos"] is not None

    cmd_recriado = deserializar_comando(dados, model)
    assert isinstance(cmd_recriado, CmdAlterarImagem)
    cmd_recriado.executar_redo()
    assert model.obter_bytes_imagem("setores/foto1.webp") == bytes_webp_2


def test_cmd_alterar_anexo_adicao_substituicao_remocao():
    """Valida adições, substituições e remoções de anexos na RAM com CmdAlterarAnexo."""
    croqui = Croqui()
    model = CroquiModel(croqui)

    # 1. Adição
    cmd_add = CmdAlterarAnexo(
        model=model,
        nome_arquivo="documentos/guia.pdf",
        bytes_novos=b"%PDF-1.4-FAKE",
    )
    assert cmd_add.bytes_antigos is None
    cmd_add.executar_redo()
    assert model.obter_bytes_anexo("documentos/guia.pdf") == b"%PDF-1.4-FAKE"

    cmd_add.undo()
    assert model.obter_bytes_anexo("documentos/guia.pdf") is None

    # 2. Substituição
    cmd_add.executar_redo()
    cmd_subst = CmdAlterarAnexo(
        model=model,
        nome_arquivo="documentos/guia.pdf",
        bytes_novos=b"%PDF-2.0-NOVO",
    )
    assert cmd_subst.bytes_antigos == b"%PDF-1.4-FAKE"
    cmd_subst.executar_redo()
    assert model.obter_bytes_anexo("documentos/guia.pdf") == b"%PDF-2.0-NOVO"

    cmd_subst.undo()
    assert model.obter_bytes_anexo("documentos/guia.pdf") == b"%PDF-1.4-FAKE"

    # 3. Remoção
    cmd_rem = CmdAlterarAnexo(
        model=model,
        nome_arquivo="documentos/guia.pdf",
        bytes_novos=None,
    )
    cmd_rem.executar_redo()
    assert model.obter_bytes_anexo("documentos/guia.pdf") is None

    cmd_rem.undo()
    assert model.obter_bytes_anexo("documentos/guia.pdf") == b"%PDF-1.4-FAKE"

    # 4. Serialização e deserialização
    dados = cmd_subst.serializar()
    assert dados["classe"] == "CmdAlterarAnexo"
    assert dados["nome_arquivo"] == "documentos/guia.pdf"

    cmd_recriado = deserializar_comando(dados, model)
    assert isinstance(cmd_recriado, CmdAlterarAnexo)
    cmd_recriado.executar_redo()
    assert model.obter_bytes_anexo("documentos/guia.pdf") == b"%PDF-2.0-NOVO"


# ==============================================================================
# 3. Testes de Repeated (CmdAdicionarRepeated, CmdRemoverRepeated, CmdMoverRepeated)
# ==============================================================================


def test_cmd_adicionar_remover_repeated_primitives():
    """Valida adição e remoção em campos repeated primitivos."""
    croqui = Croqui()
    croqui.creditos.append("Renato")
    model = CroquiModel(croqui)

    # Adicionar "Silva" no índice 1
    cmd_add = CmdAdicionarRepeated(model, croqui, "creditos", 1, "Silva")
    cmd_add.redo()
    assert list(croqui.creditos) == ["Renato", "Silva"]

    cmd_add.undo()
    assert list(croqui.creditos) == ["Renato"]

    # Remover "Renato" no índice 0
    cmd_rem = CmdRemoverRepeated(model, croqui, "creditos", 0, "Renato")
    cmd_rem.redo()
    assert list(croqui.creditos) == []

    cmd_rem.undo()
    assert list(croqui.creditos) == ["Renato"]


def test_cmd_adicionar_remover_repeated_composite():
    """Valida adição e remoção em campos repeated compostos."""
    croqui = Croqui()
    patrocinador = Patrocinador(nome="Patrocinador Falso")
    model = CroquiModel(croqui)

    cmd_add = CmdAdicionarRepeated(model, croqui, "patrocinadores", 0, patrocinador)
    cmd_add.redo()
    assert len(croqui.patrocinadores) == 1
    assert croqui.patrocinadores[0].nome == "Patrocinador Falso"

    cmd_add.undo()
    assert len(croqui.patrocinadores) == 0

    # recoloca para poder testar remoção
    cmd_add.redo()

    cmd_rem = CmdRemoverRepeated(model, croqui, "patrocinadores", 0, croqui.patrocinadores[0])
    cmd_rem.redo()
    assert len(croqui.patrocinadores) == 0

    cmd_rem.undo()
    assert len(croqui.patrocinadores) == 1
    assert croqui.patrocinadores[0].nome == "Patrocinador Falso"


def test_cmd_remover_repeated_limpa_imagens_orfas_da_ram_e_restaura_no_undo():
    """Garante que ao remover uma subárvore com imagens na memória, elas são limpas e restauradas no undo."""
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor Fugitivos"
    mapa = setor.mapas.add()
    mapa.caminho_imagem_mapa = "imagens/setor_fugitivos_p0.webp"

    model = CroquiModel(croqui)
    model.definir_imagem_memoria("imagens/setor_fugitivos_p0.webp", b"conteudo_bytes_ram")

    cmd_rem = CmdRemoverRepeated(model, setor, "mapas", 0, setor.mapas[0])
    assert "imagens/setor_fugitivos_p0.webp" in cmd_rem.imagens_removidas_ram
    assert cmd_rem.imagens_removidas_ram["imagens/setor_fugitivos_p0.webp"] == b"conteudo_bytes_ram"

    cmd_rem.redo()
    assert len(setor.mapas) == 0
    assert "imagens/setor_fugitivos_p0.webp" not in model.obter_imagens_em_memoria()

    cmd_rem.undo()
    assert len(setor.mapas) == 1
    assert "imagens/setor_fugitivos_p0.webp" in model.obter_imagens_em_memoria()
    assert model.obter_bytes_imagem("imagens/setor_fugitivos_p0.webp") == b"conteudo_bytes_ram"


def test_cmd_remover_repeated_preserva_imagem_compartilhada_em_ram():
    """Garante que imagem compartilhada por mais de uma mensagem não seja removida da RAM."""
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    mapa1 = setor.mapas.add()
    mapa1.caminho_imagem_mapa = "imagens/compartilhada.webp"
    mapa2 = setor.mapas.add()
    mapa2.caminho_imagem_mapa = "imagens/compartilhada.webp"

    model = CroquiModel(croqui)
    model.definir_imagem_memoria("imagens/compartilhada.webp", b"conteudo_comp")

    cmd_rem = CmdRemoverRepeated(model, setor, "mapas", 0, setor.mapas[0])
    assert cmd_rem.imagens_removidas_ram == {}

    cmd_rem.redo()
    assert len(setor.mapas) == 1
    assert "imagens/compartilhada.webp" in model.obter_imagens_em_memoria()


def test_cmd_remover_repeated_serializacao_com_imagens_em_ram():
    """Valida serialização e deserialização com imagens de RAM em CmdRemoverRepeated."""
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    mapa = setor.mapas.add()
    mapa.caminho_imagem_mapa = "imagens/mapa.webp"

    model = CroquiModel(croqui)
    model.definir_imagem_memoria("imagens/mapa.webp", b"bytes_teste")

    cmd_rem = CmdRemoverRepeated(model, setor, "mapas", 0, setor.mapas[0])
    dados = cmd_rem.serializar(anonimizado=False)
    assert "imagens_removidas_ram" in dados
    assert dados["imagens_removidas_ram"] == {"imagens/mapa.webp": b"bytes_teste"}

    cmd_deserializado = deserializar_comando(dados, model)
    assert cmd_deserializado.imagens_removidas_ram == {"imagens/mapa.webp": b"bytes_teste"}

    dados_anon = cmd_rem.serializar(anonimizado=True)
    assert "imagens_removidas_ram" in dados_anon
    assert dados_anon["imagens_removidas_ram"]["imagens/mapa.webp"] != b"bytes_teste"


def test_cmd_mover_repeated():
    """Valida reordenação de itens repeated com CmdMoverRepeated."""
    croqui = Croqui()
    croqui.creditos.extend(["A", "B", "C"])
    model = CroquiModel(croqui)

    cmd = CmdMoverRepeated(model, croqui, "creditos", 0, 2)
    cmd.redo()
    assert list(croqui.creditos) == ["B", "C", "A"]
    cmd.undo()
    assert list(croqui.creditos) == ["A", "B", "C"]


def test_cmd_repeated_com_alvo_str_e_uid():
    """Valida CmdAdicionarRepeated, CmdRemoverRepeated e CmdMoverRepeated com alvos por UID string."""
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_rep_uid"
    setor.nome = "Setor Repeated"

    model = CroquiModel(croqui)

    # 1. CmdAdicionarRepeated com alvo UID string
    m1 = Mapa(caminho_imagem_mapa="mapa_1.webp", largura_mapa=100)
    cmd_add = CmdAdicionarRepeated(
        model=model,
        alvo="set_rep_uid",
        campo_nome="mapas",
        index=0,
        valor=m1,
    )
    cmd_add.executar_redo()
    assert len(setor.mapas) == 1
    assert setor.mapas[0].caminho_imagem_mapa == "mapa_1.webp"

    cmd_add.undo()
    assert len(setor.mapas) == 0

    cmd_add.executar_redo()

    # Adiciona segundo mapa
    m2 = Mapa(caminho_imagem_mapa="mapa_2.webp", largura_mapa=200)
    cmd_add2 = CmdAdicionarRepeated(
        model=model,
        alvo="set_rep_uid",
        campo_nome="mapas",
        index=1,
        valor=m2,
    )
    cmd_add2.executar_redo()
    assert len(setor.mapas) == 2

    # 2. CmdMoverRepeated com alvo UID string
    cmd_mov = CmdMoverRepeated(
        model=model,
        alvo="set_rep_uid",
        campo_nome="mapas",
        index_from=0,
        index_to=1,
    )
    cmd_mov.executar_redo()
    assert setor.mapas[0].caminho_imagem_mapa == "mapa_2.webp"
    assert setor.mapas[1].caminho_imagem_mapa == "mapa_1.webp"

    cmd_mov.undo()
    assert setor.mapas[0].caminho_imagem_mapa == "mapa_1.webp"
    assert setor.mapas[1].caminho_imagem_mapa == "mapa_2.webp"

    # 3. CmdRemoverRepeated com alvo UID string (valor_removido capturado automaticamente)
    cmd_rem = CmdRemoverRepeated(
        model=model,
        alvo="set_rep_uid",
        campo_nome="mapas",
        index=0,
    )
    cmd_rem.executar_redo()
    assert len(setor.mapas) == 1
    assert setor.mapas[0].caminho_imagem_mapa == "mapa_2.webp"

    cmd_rem.undo()
    assert len(setor.mapas) == 2
    assert setor.mapas[0].caminho_imagem_mapa == "mapa_1.webp"


def test_cmd_repeated_serializacao_deserializacao():
    """Valida serialização e deserialização de CmdAdicionarRepeated e CmdMoverRepeated."""
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_ser_rep"
    setor.nome = "Setor Ser Rep"

    model = CroquiModel(croqui)

    m1 = Mapa(caminho_imagem_mapa="mapa_serializado.webp")
    cmd_add = CmdAdicionarRepeated(
        model=model,
        alvo="set_ser_rep",
        campo_nome="mapas",
        index=0,
        valor=m1,
    )
    dados_add = cmd_add.serializar()
    assert dados_add["classe"] == "CmdAdicionarRepeated"
    cmd_add_recriado = deserializar_comando(dados_add, model)
    assert isinstance(cmd_add_recriado, CmdAdicionarRepeated)
    cmd_add_recriado.executar_redo()
    assert len(setor.mapas) == 1
    assert setor.mapas[0].caminho_imagem_mapa == "mapa_serializado.webp"

    m2 = Mapa(caminho_imagem_mapa="mapa_dois.webp")
    setor.mapas.append(m2)
    assert len(setor.mapas) == 2

    cmd_mov = CmdMoverRepeated(
        model=model,
        alvo="set_ser_rep",
        campo_nome="mapas",
        index_from=0,
        index_to=1,
    )
    dados_mov = cmd_mov.serializar()
    assert dados_mov["classe"] == "CmdMoverRepeated"
    cmd_mov_recriado = deserializar_comando(dados_mov, model)
    assert isinstance(cmd_mov_recriado, CmdMoverRepeated)
    cmd_mov_recriado.executar_redo()
    assert setor.mapas[0].caminho_imagem_mapa == "mapa_dois.webp"
    assert setor.mapas[1].caminho_imagem_mapa == "mapa_serializado.webp"


# ==============================================================================
# 4. Testes de Resolução em 3 Níveis, Navegação Tardia e Validações
# ==============================================================================


def test_resolucao_alvo_3_niveis_e_navegacao_tardia():
    """Valida resolução e navegação tardia de alvos nos 3 níveis (UID, ancestral com UID, fallback posicional)."""
    croqui = Croqui(nome="Croqui Teste")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_1234567890"
    setor.nome = "Setor A"

    mapa_setor = setor.mapas.add(caminho_imagem_mapa="setor_mapa.webp")
    esc = setor.escaladas.add(uid="esc_1234567890")
    esc.via_esportiva.nome = "Via 1"

    patr = croqui.patrocinadores.add(nome="Aresta Equipamentos")
    croqui.localizacao.latitude = -200000000

    model = CroquiModel(croqui)
    indice_uids = model.indice_uids

    # 1. Testes de resolver_alvo_mensagem
    assert resolver_alvo_mensagem(croqui, croqui, indice_uids) == ""
    # Nível 1: UID direto
    assert resolver_alvo_mensagem(croqui, setor, indice_uids) == "set_1234567890"
    assert resolver_alvo_mensagem(croqui, esc, indice_uids) == "esc_1234567890"
    # Nível 2: Ancestral mais próximo com UID + subcaminho relativo
    assert resolver_alvo_mensagem(croqui, mapa_setor, indice_uids) == "set_1234567890.mapas.0"
    assert (
        resolver_alvo_mensagem(croqui, esc.via_esportiva, indice_uids)
        == "esc_1234567890.via_esportiva"
    )
    # Nível 3: Fallback posicional desde a raiz
    assert resolver_alvo_mensagem(croqui, sg, indice_uids) == "setores_ou_grupos.0"
    assert resolver_alvo_mensagem(croqui, patr, indice_uids) == "patrocinadores.0"
    assert resolver_alvo_mensagem(croqui, croqui.localizacao, indice_uids) == "localizacao"

    # 2. Testes de navegar_para_alvo
    assert navegar_para_alvo(croqui, "", indice_uids) is croqui
    assert navegar_para_alvo(croqui, "root", indice_uids) is croqui
    assert navegar_para_alvo(croqui, "set_1234567890", indice_uids) is setor
    assert navegar_para_alvo(croqui, "esc_1234567890", indice_uids) is esc
    assert navegar_para_alvo(croqui, "set_1234567890.mapas.0", indice_uids) is mapa_setor
    assert (
        navegar_para_alvo(croqui, "esc_1234567890.via_esportiva", indice_uids) is esc.via_esportiva
    )
    assert navegar_para_alvo(croqui, "setores_ou_grupos.0", indice_uids) is sg
    assert navegar_para_alvo(croqui, "patrocinadores.0", indice_uids) is patr
    assert navegar_para_alvo(croqui, "localizacao", indice_uids) is croqui.localizacao

    # Casos limites de navegação
    assert navegar_para_alvo(croqui, "uid_inexistente", indice_uids) is None
    assert navegar_para_alvo(croqui, "set_1234567890.campo_inexistente", indice_uids) is None
    assert navegar_para_alvo(croqui, "patrocinadores.99", indice_uids) is None
    assert navegar_para_alvo(None, "patrocinadores.0", indice_uids) is None

    # 3. Teste da propriedade alvo em ComandoEditor
    cmd = ComandoEditor()
    assert cmd.alvo is None
    cmd.alvo = "set_1234567890"
    assert cmd.alvo == "set_1234567890"
    assert cmd.caminho_msg == "set_1234567890"

    # 4. Testes de validar_pertence_ao_croqui com alvo str e Message
    assert validar_pertence_ao_croqui(model, croqui) == ""
    assert validar_pertence_ao_croqui(model, setor) == "set_1234567890"
    assert validar_pertence_ao_croqui(model, "set_1234567890") == "set_1234567890"
    assert validar_pertence_ao_croqui(model, "set_1234567890.mapas.0") == "set_1234567890.mapas.0"
    assert validar_pertence_ao_croqui(model, "patrocinadores.0") == "patrocinadores.0"

    # Mensagem órfã e string inválida rejeitadas
    setor_orfa = Croqui().setores_ou_grupos.add().setor.conteudo
    setor_orfa.uid = "orfa_12345"
    with pytest.raises(ValueError, match="órfã"):
        validar_pertence_ao_croqui(model, setor_orfa)

    with pytest.raises(ValueError, match="não encontrada"):
        validar_pertence_ao_croqui(model, "alvo_inexistente_123")


def test_buscar_mensagem_por_uid_casos_borda():
    """Valida busca recursiva direta por UID nos casos limites."""
    assert _buscar_mensagem_por_uid(None, "uid_qualquer") is None

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_uid_1"
    achado = _buscar_mensagem_por_uid(croqui, "set_uid_1")
    assert achado is not None
    assert achado[0] is setor
    assert achado[1] == "setores_ou_grupos.0.setor.conteudo"

    assert _buscar_mensagem_por_uid(croqui, "uid_inexistente") is None


def test_comando_editor_carregamento_silencioso():
    """Garante que a armação de carregamento silencioso omite mutação no primeiro redo()."""
    croqui = Croqui(nome="Nome Atual")
    model = CroquiModel(croqui)

    cmd = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="nome",
        valor_novo="Nome Mutado",
        valor_antigo="Nome Antigo",
    )
    cmd.armar_carregamento_silencioso()

    # Primeiro redo (durante push na inicialização) NÃO deve alterar o modelo
    cmd.redo()
    assert croqui.nome == "Nome Atual"

    # Ao desfazer, deve aplicar o valor antigo normalmente
    cmd.undo()
    assert croqui.nome == "Nome Antigo"

    # Ao refazer, a flag já está limpa e deve aplicar a mutação normalmente
    cmd.redo()
    assert croqui.nome == "Nome Mutado"


def test_guarda_integridade_mensagem_orfa_rejeitada():
    """Garante que comandos sobre mensagens desconectadas da árvore são rejeitados na instanciação."""
    croqui = Croqui(nome="Croqui Teste")
    model = CroquiModel(croqui)
    croqui_orfao = Croqui(nome="Croqui Órfão")

    with pytest.raises(ValueError, match="órfã|árvore"):
        CmdAlterarCampo(model, croqui_orfao, "nome", "Novo")

    with pytest.raises(ValueError, match="órfã|árvore"):
        CmdAdicionarRepeated(model, croqui_orfao, "patrocinadores", 0, Patrocinador(nome="P1"))

    with pytest.raises(ValueError, match="órfã|árvore"):
        CmdRemoverRepeated(model, croqui_orfao, "patrocinadores", 0, Patrocinador(nome="P1"))

    with pytest.raises(ValueError, match="órfã|árvore"):
        CmdMoverRepeated(model, croqui_orfao, "patrocinadores", 0, 1)


def test_guarda_integridade_campo_invalido_rejeitado():
    """Garante que campos inexistentes no DESCRIPTOR Protobuf são rejeitados."""
    croqui = Croqui(nome="Croqui Teste")
    model = CroquiModel(croqui)

    with pytest.raises(ValueError, match="não existe"):
        CmdAlterarCampo(model, croqui, "campo_completamente_inexistente", "B")

    with pytest.raises(ValueError, match="não existe"):
        CmdAdicionarRepeated(model, croqui, "pontos_de_interesse", 0, "algo")


def test_guarda_integridade_mensagem_conectada_valida():
    """Garante que mensagem conectada na árvore é aceita sem erro."""
    croqui = Croqui(nome="Croqui Teste")
    croqui.patrocinadores.add(nome="Patrocinador Legítimo")
    model = CroquiModel(croqui)

    proxy_croqui = model.obter_croqui_readonly()
    proxy_patr = proxy_croqui.patrocinadores[0]
    cmd_alt = CmdAlterarCampo(model, proxy_patr, "nome", "Patrocinador Modificado")
    assert cmd_alt is not None

    cmd_add = CmdAdicionarRepeated(
        model, proxy_croqui, "patrocinadores", 1, Patrocinador(nome="P1")
    )
    assert cmd_add is not None


def test_validar_pertence_ao_croqui_casos_limite():
    """Valida tratamentos de parâmetros inválidos em validar_pertence_ao_croqui."""
    with pytest.raises(ValueError, match="inválida"):
        validar_pertence_ao_croqui(None, Croqui())

    with pytest.raises(ValueError, match="inválida"):
        validar_pertence_ao_croqui(CroquiModel(Croqui()), None)

    class ModelSemRoot:
        def obter_croqui_readonly(self):
            return None

    # Se root for None, caminho é vazio
    assert validar_pertence_ao_croqui(ModelSemRoot(), Croqui()) == ""


def test_navegar_para_mensagem_limites_e_oneofs():
    """Valida navegação direta em mensagem Protobuf com oneofs e índices inválidos."""
    croqui = Croqui()

    # 1. Caminho raiz
    assert navegar_para_mensagem(croqui, "") is croqui
    assert navegar_para_mensagem(croqui, "root") is croqui

    # 2. Índice fora de limite em lista vazia deve retornar None com segurança
    assert navegar_para_mensagem(croqui, "setores_ou_grupos.0") is None

    # Adiciona setor com caminho (variante externa do oneof)
    sg = croqui.setores_ou_grupos.add()
    sg.setor.caminho = "setores/setor1.md"

    # 3. Índice dentro do limite
    assert navegar_para_mensagem(croqui, "setores_ou_grupos.0") is sg
    assert navegar_para_mensagem(croqui, "setores_ou_grupos.0.setor") is sg.setor

    # 4. Índice além do tamanho da lista
    assert navegar_para_mensagem(croqui, "setores_ou_grupos.1") is None
    assert navegar_para_mensagem(croqui, "setores_ou_grupos.5") is None

    # 5. Oneof inativo: sg.setor tem 'caminho', então acessar 'conteudo' deve retornar None
    assert sg.setor.WhichOneof("arquivo") == "caminho"
    assert navegar_para_mensagem(croqui, "setores_ou_grupos.0.setor.conteudo") is None
    assert navegar_para_mensagem(croqui, "setores_ou_grupos.0.setor.conteudo.mapas.0") is None

    # 6. Campo inexistente
    assert navegar_para_mensagem(croqui, "campo_que_nao_existe") is None
    assert navegar_para_mensagem(croqui, "setores_ou_grupos.0.campo_que_nao_existe") is None


def test_comando_editor_resolucao_tardia_e_alvo_inexistente(caplog):
    """Garante que comando instanciado com caminho tardio trata graciosamente alvo apagado."""
    croqui = Croqui()
    patr = croqui.patrocinadores.add()
    patr.nome = "Patrocinador Antigo"
    model = CroquiModel(croqui)

    # 1. Instanciação direta com caminho_msg (resolução tardia)
    cmd = CmdAlterarCampo(
        model=model,
        alvo="patrocinadores.0",
        campo_nome="nome",
        valor_antigo="Patrocinador Antigo",
        valor_novo="Patrocinador Novo",
    )
    assert cmd.caminho_msg == "patrocinadores.0"
    assert cmd.msg is patr

    # 2. Executa redo e undo normalmente
    cmd.executar_redo()
    assert patr.nome == "Patrocinador Novo"
    cmd.undo()
    assert patr.nome == "Patrocinador Antigo"

    # 3. Remove o patrocinador da árvore do croqui tornando o caminho inválido
    croqui.ClearField("patrocinadores")
    assert len(croqui.patrocinadores) == 0

    # 4. Tentar executar undo() com alvo inexistente deve registrar erro e abortar com segurança
    with caplog.at_level(logging.ERROR):
        cmd.undo()
    assert "Falha ao resolver mensagem alvo no caminho 'patrocinadores.0'" in caplog.text


def test_deserializar_comando_sem_navegacao_ansiosa(caplog):
    """Garante que a deserialização não tenta acessar a mensagem ansiosamente na carga nem loga erro."""
    croqui = Croqui()
    model = CroquiModel(croqui)

    dados = {
        "classe": "CmdAlterarCampo",
        "alvo": "setores_ou_grupos.5.setor.conteudo",
        "campo_nome": "nome",
        "valor_antigo": "Antigo",
        "valor_novo": "Novo",
        "context_path": None,
    }

    with caplog.at_level(logging.WARNING):
        cmd = deserializar_comando(dados, model)
    assert isinstance(cmd, CmdAlterarCampo)
    assert cmd.caminho_msg == "setores_ou_grupos.5.setor.conteudo"
    assert caplog.records == []


def test_mensagem_alvo_nao_encontrada_error_e_msg_cache(caplog):
    """Valida cache de mensagem e comportamento da exceção MensagemAlvoNaoEncontradaError."""
    assert issubclass(MensagemAlvoNaoEncontradaError, LookupError)

    croqui = Croqui()
    patr = croqui.patrocinadores.add()
    patr.nome = "Patrocinador A"
    model = CroquiModel(croqui)

    # 1. Comando instanciado com mensagem viva (popula _msg_cache)
    cmd = CmdAlterarCampo(
        model=model,
        alvo=patr,
        campo_nome="nome",
        valor_antigo="Patrocinador A",
        valor_novo="Patrocinador B",
    )
    assert cmd._msg_cache is patr

    # Se a árvore for alterada mas _msg_cache estiver presente:
    croqui.ClearField("patrocinadores")
    assert len(croqui.patrocinadores) == 0

    caplog.clear()
    with caplog.at_level(logging.ERROR):
        msg_resolvida = cmd.msg
    assert msg_resolvida is patr
    assert "Falha ao resolver mensagem alvo" not in caplog.text

    # 2. Quando _msg_cache é None e o caminho não existe no modelo:
    cmd._msg_cache = None
    with pytest.raises(MensagemAlvoNaoEncontradaError):
        cmd._obter_msg(levantar_se_nao_encontrado=True)

    with caplog.at_level(logging.ERROR):
        assert cmd.msg is None

    # 3. Casos de borda: caminho_msg ou model None
    cmd._caminho_msg = None
    assert cmd._obter_msg() is None

    cmd.model = None
    assert cmd._obter_msg() is None


def test_comando_editor_metodos_base_e_validacao():
    """Valida métodos da classe base ComandoEditor e validador de pertencimento."""
    croqui = Croqui(nome="Croqui Teste")
    model = CroquiModel(croqui)

    with pytest.raises(ValueError, match="não existe na mensagem"):
        validar_pertence_ao_croqui(model, "", "campo_totalmente_invalido", "CmdTeste")

    # Métodos da classe base ComandoEditor
    cmd = ComandoEditor()
    assert cmd.caminho_msg is None
    assert cmd._obter_msg() is None

    # msg.setter atualiza cache
    cmd.msg = "objeto_cache"
    assert cmd.msg == "objeto_cache"

    # Quando model existe mas caminho_msg é None, retorna cache
    cmd.model = model
    assert cmd._obter_msg() == "objeto_cache"

    # Métodos abstratos levantam NotImplementedError
    with pytest.raises(NotImplementedError):
        cmd.executar_redo()
    with pytest.raises(NotImplementedError):
        cmd.serializar()


def test_deserializar_comando_desconhecido_lanca_erro():
    """Garante que classe desconhecida para deserializar_comando levanta ValueError."""
    croqui = Croqui()
    model = CroquiModel(croqui)

    with pytest.raises(ValueError, match="Classe de comando desconhecida"):
        deserializar_comando({"classe": "ComandoAlien"}, model)


def test_cmd_macro_completo():
    """Valida o ciclo de vida completo de CmdMacro."""
    croqui = Croqui(nome="Croqui Inicial")
    model = CroquiModel(croqui)

    macro = CmdMacro(texto="Macro Teste")
    assert macro.text() == "Macro Teste"
    assert len(macro.comandos) == 0

    cmd1 = CmdAlterarCampo(model, croqui, "nome", "Croqui Intermediário")
    cmd2 = CmdAlterarCampo(model, croqui, "resumo", "Novo Resumo")
    macro.adicionar_comando(cmd1)
    macro.adicionar_comando(cmd2)
    assert len(macro.comandos) == 2

    # Redo
    macro.executar_redo()
    assert croqui.nome == "Croqui Intermediário"
    assert croqui.resumo == "Novo Resumo"

    # Undo
    macro.undo()
    assert croqui.nome == "Croqui Inicial"
    assert croqui.resumo == ""

    # Armar carregamento silencioso
    macro.armar_carregamento_silencioso()
    macro.redo()
    # Primeiro redo com a flag não altera
    assert croqui.nome == "Croqui Inicial"
    macro.undo()
    macro.redo()
    assert croqui.nome == "Croqui Intermediário"

    # Serialização e Deserialização
    dados = macro.serializar()
    assert dados["classe"] == "CmdMacro"
    assert len(dados["comandos"]) == 2
    macro_recriado = deserializar_comando(dados, model)
    assert isinstance(macro_recriado, CmdMacro)
    assert len(macro_recriado.comandos) == 2


def test_cmd_alterar_imagem_merge_e_contexto():
    """Valida mergeWith, id() e notificação de foco em CmdAlterarImagem."""
    croqui = Croqui()
    model = CroquiModel(croqui)

    foco_recebido: list[str] = []
    model.foco_requisitado.connect(lambda ctx: foco_recebido.append(ctx))

    cmd1 = CmdAlterarImagem(
        model=model,
        nome_arquivo="setores/foto.webp",
        bytes_novos=b"FOTO_1",
        pode_mesclar=True,
        context_path="campo.foto",
    )
    assert cmd1.id() == CmdAlterarImagem.ID_COMANDO
    cmd1.executar_redo()
    assert model.obter_bytes_imagem("setores/foto.webp") == b"FOTO_1"
    assert "campo.foto" in foco_recebido

    cmd2 = CmdAlterarImagem(
        model=model,
        nome_arquivo="setores/foto.webp",
        bytes_novos=b"FOTO_2",
        pode_mesclar=True,
        context_path="campo.foto.2",
    )
    assert cmd1.mergeWith(cmd2) is True
    assert model.obter_bytes_imagem("setores/foto.webp") == b"FOTO_2"

    cmd_incompativel = CmdAlterarImagem(
        model=model,
        nome_arquivo="setores/outra.webp",
        bytes_novos=b"FOTO_3",
        pode_mesclar=True,
    )
    assert cmd1.mergeWith(cmd_incompativel) is False

    cmd_sem_merge = CmdAlterarImagem(
        model=model,
        nome_arquivo="setores/foto.webp",
        bytes_novos=b"FOTO_4",
        pode_mesclar=False,
    )
    assert cmd_sem_merge.id() == -1
    assert cmd1.mergeWith(cmd_sem_merge) is False
    assert cmd_sem_merge.mergeWith(cmd1) is False

    cmd1.undo()
    assert model.obter_bytes_imagem("setores/foto.webp") is None


def test_cmd_alterar_anexo_merge_e_contexto():
    """Valida mergeWith, id() e notificação de foco em CmdAlterarAnexo."""
    croqui = Croqui()
    model = CroquiModel(croqui)

    foco_recebido: list[str] = []
    model.foco_requisitado.connect(lambda ctx: foco_recebido.append(ctx))

    cmd1 = CmdAlterarAnexo(
        model=model,
        nome_arquivo="docs/manual.pdf",
        bytes_novos=b"PDF_1",
        pode_mesclar=True,
        context_path="campo.manual",
    )
    assert cmd1.id() == CmdAlterarAnexo.ID_COMANDO
    cmd1.executar_redo()
    assert model.obter_bytes_anexo("docs/manual.pdf") == b"PDF_1"
    assert "campo.manual" in foco_recebido

    cmd2 = CmdAlterarAnexo(
        model=model,
        nome_arquivo="docs/manual.pdf",
        bytes_novos=b"PDF_2",
        pode_mesclar=True,
    )
    assert cmd1.mergeWith(cmd2) is True
    assert model.obter_bytes_anexo("docs/manual.pdf") == b"PDF_2"

    cmd_outro = CmdAlterarAnexo(
        model=model,
        nome_arquivo="docs/outro.pdf",
        bytes_novos=b"PDF_3",
        pode_mesclar=True,
    )
    assert cmd1.mergeWith(cmd_outro) is False

    cmd_sem_merge = CmdAlterarAnexo(
        model=model,
        nome_arquivo="docs/manual.pdf",
        bytes_novos=b"PDF_4",
        pode_mesclar=False,
    )
    assert cmd_sem_merge.id() == -1
    assert cmd1.mergeWith(cmd_sem_merge) is False


def test_cmd_alterar_campo_oneof_nome_direto_e_extensao():
    """Valida CmdAlterarCampo com campo_nome sendo o identificador do oneof e extensão de metadados."""
    from aresta_api.proto.generated.croqui_pb2 import ArquivoSetor, Boulder

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_oneof_dir"
    esc = setor.escaladas.add(uid="esc_oneof_dir")

    model = CroquiModel(croqui)

    # 1. Ativa variante via tupla (nome_variante, valor) no oneof "tipo"
    cmd_oneof = CmdAlterarCampo(
        model=model,
        alvo="esc_oneof_dir",
        campo_nome="tipo",
        valor_novo=("boulder", Boulder(nome="Bloco Teste")),
    )
    cmd_oneof.executar_redo()
    assert esc.WhichOneof("tipo") == "boulder"
    assert esc.boulder.nome == "Bloco Teste"

    # Limpa o oneof passando valor_novo=None
    cmd_limpa = CmdAlterarCampo(
        model=model,
        alvo="esc_oneof_dir",
        campo_nome="tipo",
        valor_novo=None,
    )
    cmd_limpa.executar_redo()
    assert esc.WhichOneof("tipo") is None

    cmd_limpa.undo()
    assert esc.WhichOneof("tipo") == "boulder"

    # 2. Extensão de metadados caminho_novo
    cmd_ext = CmdAlterarCampo(
        model=model,
        alvo=sg.setor,
        campo_nome="ext_metadados_arquivo",
        valor_novo="setores/novo_caminho.md",
        field_ext=ArquivoSetor.ext_metadados_arquivo,
    )
    cmd_ext.executar_redo()
    assert (
        sg.setor.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_novo
        == "setores/novo_caminho.md"
    )
    cmd_ext.undo()
    assert sg.setor.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_novo == ""


def test_cmd_repeated_context_path_e_casos_alvo_nulo():
    """Valida foco_requisitado e tratamento gracioso de alvo apagado em comandos de repeated."""
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_rep_ctx"

    model = CroquiModel(croqui)

    focos: list[str] = []
    model.foco_requisitado.connect(lambda ctx: focos.append(ctx))

    m = Mapa(caminho_imagem_mapa="mapa_foco.webp")
    cmd_add = CmdAdicionarRepeated(
        model=model,
        alvo="set_rep_ctx",
        campo_nome="mapas",
        index=0,
        valor=m,
        context_path="mapas.0.foco",
    )
    cmd_add.executar_redo()
    assert "mapas.0.foco" in focos
    cmd_add.undo()
    assert len(setor.mapas) == 0

    cmd_add.executar_redo()
    cmd_rem = CmdRemoverRepeated(
        model=model,
        alvo="set_rep_ctx",
        campo_nome="mapas",
        index=0,
        context_path="mapas.removida",
    )
    cmd_rem.executar_redo()
    assert "mapas.removida" in focos
    cmd_rem.undo()

    cmd_mov = CmdMoverRepeated(
        model=model,
        alvo="set_rep_ctx",
        campo_nome="mapas",
        index_from=0,
        index_to=0,
        context_path="mapas.movida",
    )
    cmd_mov.executar_redo()
    assert "mapas.movida" in focos
    cmd_mov.undo()

    # Alvo nulo / apagado não quebra nem propaga exceção
    cmd_add._caminho_msg = "alvo_inexistente"
    cmd_add._msg_cache = None
    cmd_add.undo()
    cmd_add.executar_redo()

    cmd_rem._caminho_msg = "alvo_inexistente"
    cmd_rem._msg_cache = None
    cmd_rem.undo()
    cmd_rem.executar_redo()

    cmd_mov._caminho_msg = "alvo_inexistente"
    cmd_mov._msg_cache = None
    cmd_mov.undo()
    cmd_mov.executar_redo()


def test_resolver_caminho_mensagem_direto():
    """Valida resolver_caminho_mensagem diretamente em todos os seus ramos e tipos de campo."""
    from editor.commands.comandos_protobuf import resolver_caminho_mensagem

    assert resolver_caminho_mensagem(None, None) == ""
    croqui = Croqui()
    assert resolver_caminho_mensagem(croqui, croqui) == ""

    patr = croqui.patrocinadores.add(nome="Patrocinador")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    esc = setor.escaladas.add(uid="esc_res")
    via = esc.via_esportiva
    via.nome = "Via Res"

    assert resolver_caminho_mensagem(croqui, patr) == "patrocinadores.0"
    assert resolver_caminho_mensagem(croqui, sg) == "setores_ou_grupos.0"
    assert resolver_caminho_mensagem(croqui, sg.setor) == "setores_ou_grupos.0.setor"
    assert resolver_caminho_mensagem(croqui, setor) == "setores_ou_grupos.0.setor.conteudo"
    assert (
        resolver_caminho_mensagem(croqui, esc) == "setores_ou_grupos.0.setor.conteudo.escaladas.0"
    )
    assert (
        resolver_caminho_mensagem(croqui, via)
        == "setores_ou_grupos.0.setor.conteudo.escaladas.0.via_esportiva"
    )

    # Alvo não contido na árvore retorna ""
    outro_patr = Patrocinador(nome="Outro")
    assert resolver_caminho_mensagem(croqui, outro_patr) == ""


def test_deserializar_comando_legado_delegado():
    """Garante que deserializar_comando aceita e delega para comandos legados em COMANDOS_LEGADOS_MAP."""
    croqui = Croqui()
    patr = croqui.patrocinadores.add(nome="Patrocinador Antigo")
    model = CroquiModel(croqui)

    dados_legado = {
        "classe": "CmdAlterarPrimitivo",
        "caminho_msg": "patrocinadores.0",
        "campo_nome": "nome",
        "valor_antigo": "Patrocinador Antigo",
        "valor_novo": "Patrocinador Moderno",
    }
    cmd = deserializar_comando(dados_legado, model)
    assert cmd.__class__.__name__ == "CmdAlterarPrimitivo"
    cmd.executar_redo()
    assert patr.nome == "Patrocinador Moderno"


def test_comandos_protobuf_cobertura_casos_borda():
    """Cobre casos de borda de proxy, parent, validações de campo com ponto e ramificações de merge."""
    from PySide6.QtGui import QUndoCommand

    from editor.commands.comandos_protobuf import (
        _buscar_mensagem_por_uid,
        navegar_para_alvo,
        resolver_alvo_mensagem,
        resolver_caminho_mensagem,
        validar_pertence_ao_croqui,
    )
    from editor.models.readonly_proxy import ReadOnlyProxy

    # 1. ComandoEditor com parent
    parent_cmd = QUndoCommand()
    cmd_parent = ComandoEditor(parent=parent_cmd)
    assert cmd_parent is not None

    # 2. ReadOnlyProxy em resoluções
    croqui = Croqui()
    patr = croqui.patrocinadores.add(nome="Patrocinador Proxy")
    proxy_croqui = ReadOnlyProxy(croqui)
    proxy_patr = ReadOnlyProxy(patr)

    assert resolver_alvo_mensagem(proxy_croqui, proxy_croqui) == ""
    assert resolver_alvo_mensagem(proxy_croqui, proxy_patr) == "patrocinadores.0"
    assert resolver_alvo_mensagem(None, None) == ""
    assert resolver_caminho_mensagem(proxy_croqui, proxy_croqui) == ""
    assert resolver_caminho_mensagem(proxy_croqui, proxy_patr) == "patrocinadores.0"
    assert resolver_caminho_mensagem(croqui, "objeto_sem_descriptor") == ""

    assert _buscar_mensagem_por_uid(proxy_croqui, "uid_inexistente") is None
    assert _buscar_mensagem_por_uid("objeto_sem_descriptor", "qualquer") is None

    # 3. validar_pertence_ao_croqui com "root", "", e campo com ponto inválido
    model = CroquiModel(croqui)
    assert validar_pertence_ao_croqui(model, "root") == ""
    assert validar_pertence_ao_croqui(model, "") == ""
    with pytest.raises(ValueError, match="não existe"):
        validar_pertence_ao_croqui(model, croqui, "campo_invalido.0")

    # 4. navegar_para_alvo com índice uids None e busca por prefixo na árvore
    croqui.setores_ou_grupos.add().setor.conteudo.uid = "set_busca_dir"
    assert navegar_para_alvo(croqui, "set_busca_dir", indice_uids=None) is not None
    assert navegar_para_alvo(croqui, "set_busca_dir.mapas.99", indice_uids=None) is None


def test_cmd_alterar_campo_casos_borda_merge_e_variantes():
    """Valida redirecionamento de variante, repeated além do limite e mergeWith."""
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_borda_001"
    esc = setor.escaladas.add(uid="esc_borda_001")
    esc.via_esportiva.nome = "Via Original"

    model = CroquiModel(croqui)

    # 1. Alvo é a própria Escalada (Message), mas campo_nome é "nome" (da variante ativa)
    cmd_var = CmdAlterarCampo(
        model=model,
        alvo=esc,
        campo_nome="nome",
        valor_novo="Via Redirecionada",
    )
    assert cmd_var.caminho_msg == "esc_borda_001.via_esportiva"
    cmd_var.executar_redo()
    assert esc.via_esportiva.nome == "Via Redirecionada"

    # 2. Repeated com índice fora do limite tem valor_antigo inferido como None
    cmd_rep_lim = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="creditos.99",
        valor_novo="Credito Extra",
    )
    assert cmd_rep_lim.valor_antigo is None

    # 3. Limpeza de variante ativa passando nome da variante e None
    cmd_limpa_var = CmdAlterarCampo(
        model=model,
        alvo="esc_borda_001",
        campo_nome="via_esportiva",
        valor_novo=None,
    )
    cmd_limpa_var.executar_redo()
    assert esc.WhichOneof("tipo") is None

    # 4. Extensão inferida automaticamente por nome sem passar field_ext
    from aresta_api.proto.generated.croqui_pb2 import ArquivoSetor

    # Sem extensão prévia (captura "" como valor_antigo)
    cmd_ext_nova = CmdAlterarCampo(
        model=model,
        alvo=sg.setor,
        campo_nome="ext_metadados_arquivo",
        valor_novo="inicial.md",
    )
    assert cmd_ext_nova.valor_antigo == ""
    cmd_ext_nova.executar_redo()

    # Com extensão prévia (captura "inicial.md" como valor_antigo)
    cmd_ext_auto = CmdAlterarCampo(
        model=model,
        alvo=sg.setor,
        campo_nome="ext_metadados_arquivo",
        valor_novo="novo.md",
    )
    assert cmd_ext_auto.valor_antigo == "inicial.md"
    cmd_ext_auto.executar_redo()
    assert sg.setor.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_novo == "novo.md"

    # Restaura variante para testar navegação interna
    cmd_limpa_var.undo()
    assert esc.WhichOneof("tipo") == "via_esportiva"

    # Navegação por UID com resolução de variante ativa interna
    assert navegar_para_alvo(croqui, "esc_borda_001.nome", model.indice_uids) is not None
    # Navegação direta para variante inativa retorna None
    assert navegar_para_mensagem(esc, "boulder") is None

    # 5. mergeWith com context_path, tipos incompatíveis e alvo nulo
    cmd1 = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="resumo",
        valor_novo="A",
        pode_mesclar=True,
        session_id="s1",
    )
    assert cmd1.id() == CmdAlterarCampo.ID_COMANDO

    cmd_sem_merge = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="resumo",
        valor_novo="A",
        pode_mesclar=False,
    )
    assert cmd_sem_merge.id() == -1

    cmd2 = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="resumo",
        valor_novo="AB",
        pode_mesclar=True,
        session_id="s1",
        context_path="desc.foco",
    )
    assert cmd1.mergeWith(cmd2) is True
    assert cmd1.context_path == "desc.foco"

    # mergeWith quando outro não pode mesclar
    cmd2_sem_merge = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="resumo",
        valor_novo="ABC",
        pode_mesclar=False,
        session_id=None,
    )
    assert cmd1.mergeWith(cmd2_sem_merge) is False
    assert cmd_sem_merge.mergeWith(cmd1) is False

    cmd_outro_tipo = CmdAlterarImagem(
        model=model, nome_arquivo="x.webp", bytes_novos=b"1", pode_mesclar=True
    )
    assert cmd1.mergeWith(cmd_outro_tipo) is False

    cmd_outro_alvo = CmdAlterarCampo(
        model=model,
        alvo="set_borda_001",
        campo_nome="descricao",
        valor_novo="Outro",
        pode_mesclar=True,
        session_id="s1",
    )
    assert cmd1.mergeWith(cmd_outro_alvo) is False

    # Alvo nulo / apagado em ambos os comandos
    cmd1._caminho_msg = "inexistente"
    cmd1._msg_cache = None
    cmd_alvo_nulo2 = CmdAlterarCampo(
        model=model,
        alvo=croqui,
        campo_nome="resumo",
        valor_novo="ABC",
        pode_mesclar=True,
        session_id="s1",
    )
    cmd_alvo_nulo2._caminho_msg = "inexistente"
    cmd_alvo_nulo2._msg_cache = None
    assert cmd1.mergeWith(cmd_alvo_nulo2) is False

    # 6. mergeWith em CmdAlterarImagem e CmdAlterarAnexo com tipos incompatíveis e context_path
    cmd_img1 = CmdAlterarImagem(
        model=model, nome_arquivo="a.webp", bytes_novos=b"1", pode_mesclar=True
    )
    cmd_img2 = CmdAlterarImagem(
        model=model,
        nome_arquivo="a.webp",
        bytes_novos=b"2",
        pode_mesclar=True,
        context_path="img.foco",
    )
    assert cmd_img1.mergeWith(cmd_img2) is True
    assert cmd_img1.context_path == "img.foco"
    assert cmd_img1.mergeWith(cmd1) is False
    assert cmd_img1.mergeWith("invalido") is False

    cmd_anx1 = CmdAlterarAnexo(
        model=model, nome_arquivo="a.pdf", bytes_novos=b"1", pode_mesclar=True
    )
    cmd_anx2 = CmdAlterarAnexo(
        model=model,
        nome_arquivo="a.pdf",
        bytes_novos=b"2",
        pode_mesclar=True,
        context_path="anx.foco",
    )
    assert cmd_anx1.mergeWith(cmd_anx2) is True
    assert cmd_anx1.context_path == "anx.foco"
    assert cmd_anx1.mergeWith(cmd1) is False
    assert cmd_anx1.mergeWith("invalido") is False

    # Resolução de caminho e alvo com submensagens aninhadas e proxy
    assert resolver_caminho_mensagem(sg, sg.setor.conteudo) == "setor.conteudo"
    assert resolver_caminho_mensagem("string_sem_descriptor", croqui) == ""
    proxy_croqui = ReadOnlyProxy(croqui)
    assert (
        resolver_caminho_mensagem(proxy_croqui, sg.setor.conteudo)
        == "setores_ou_grupos.0.setor.conteudo"
    )

    class IndiceComProxy:
        def obter_objeto(self, uid):
            if uid == "set_proxy_ancora":
                return ReadOnlyProxy(setor)
            return None

    assert (
        navegar_para_alvo(croqui, "set_proxy_ancora.nome", indice_uids=IndiceComProxy()) is not None
    )
    assert navegar_para_mensagem(None, "setores_ou_grupos.0") is None
    assert navegar_para_mensagem(proxy_croqui, "setores_ou_grupos.0") is sg
    assert navegar_para_mensagem(object(), "campo_totalmente_inexistente") is None

    # Primitivo escalar sem has_presence (sint32 latitude em Coordenada)
    croqui.localizacao.latitude = -200000000
    cmd_coord = CmdAlterarCampo(
        model=model,
        alvo=croqui.localizacao,
        campo_nome="latitude",
        valor_novo=-210000000,
    )
    assert cmd_coord.valor_antigo == -200000000
    cmd_coord.executar_redo()
    assert croqui.localizacao.latitude == -210000000
    cmd_coord.undo()
    assert croqui.localizacao.latitude == -200000000


def test_garantir_uids_em_mensagem_e_comandos_geram_uid_automatico():
    """
    Valida que `garantir_uids_em_mensagem`, `CmdAdicionarRepeated` e `CmdAlterarCampo`
    geram automaticamente UIDs NanoID (14 caracteres Base62) para entidades e submensagens
    ativas com campo `uid` vazio, preservam UIDs existentes, mantêm determinismo em Undo/Redo
    e serialização, indexam imediatamente no `IndiceUidsModel` e não ativam submensagens
    singulares vazias (`HasField`).
    """
    from editor.commands.comandos_protobuf import garantir_uids_em_mensagem
    from scripts.gerenciar_uids_lib import validar_uid

    # 1. Primitivos e None retornam string vazia sem erro
    assert garantir_uids_em_mensagem(None) == ""
    assert garantir_uids_em_mensagem("texto_primitivo") == ""
    assert garantir_uids_em_mensagem(123) == ""

    # 2. Mensagem sem campo uid e com submensagem singular opcional vazia (HasField preservado False)
    ref_isolada = croqui_pb2.Mapa.Referencia(alvo_uid="esc_1")
    assert not ref_isolada.HasField("ajuste_de_camera")
    assert garantir_uids_em_mensagem(ref_isolada) == ""
    assert not ref_isolada.HasField("ajuste_de_camera")

    # E quando a submensagem singular opcional está preenchida, percorre-a sem erro
    ref_isolada.ajuste_de_camera.zoom = 1.5
    assert ref_isolada.HasField("ajuste_de_camera")
    assert garantir_uids_em_mensagem(ref_isolada) == ""

    # 3. ArquivoSetor / ArquivoGrupo com caminho externo não devem ter `.conteudo` ativado
    arq_setor_caminho = croqui_pb2.ArquivoSetor(caminho="setor_externo.md")
    assert garantir_uids_em_mensagem(arq_setor_caminho) == ""
    assert arq_setor_caminho.WhichOneof("arquivo") == "caminho"

    arq_grupo_caminho = croqui_pb2.ArquivoGrupo(caminho="grupo_externo.md")
    assert garantir_uids_em_mensagem(arq_grupo_caminho) == ""
    assert arq_grupo_caminho.WhichOneof("arquivo") == "caminho"

    # ArquivoSetor recém-instanciado sem variante explícita gera UID no `.conteudo`
    arq_setor_vazio = croqui_pb2.ArquivoSetor()
    uid_arq_vazio = garantir_uids_em_mensagem(ReadOnlyProxy(arq_setor_vazio))
    assert validar_uid(uid_arq_vazio)
    assert arq_setor_vazio.conteudo.uid == uid_arq_vazio

    # 4. Criação de modelo e adição via CmdAdicionarRepeated
    croqui = croqui_pb2.Croqui(uid="crq_uid_auto01", nome="Croqui Teste UIDs")
    model = CroquiModel(croqui)

    # 4a. Adição de SetorOuGrupo (variante grupo e variante setor) sem UID prévio
    novo_sg_grupo = croqui_pb2.SetorOuGrupo()
    novo_sg_grupo.grupo.conteudo.nome = "Grupo Novo"
    cmd_add_grupo = CmdAdicionarRepeated(
        model=model,
        alvo=croqui,
        campo_nome="setores_ou_grupos",
        index=0,
        valor=novo_sg_grupo,
    )
    uid_grupo = novo_sg_grupo.grupo.conteudo.uid
    assert validar_uid(uid_grupo)
    assert cmd_add_grupo.valor.grupo.conteudo.uid == uid_grupo
    cmd_add_grupo.executar_redo()
    assert model.indice_uids.obter_objeto(uid_grupo) is not None

    novo_sg_setor = croqui_pb2.SetorOuGrupo()
    novo_sg_setor.setor.conteudo.nome = "Setor Raiz Novo"
    cmd_add_setor_raiz = CmdAdicionarRepeated(
        model=model,
        alvo=croqui,
        campo_nome="setores_ou_grupos",
        index=1,
        valor=novo_sg_setor,
    )
    uid_setor_raiz = novo_sg_setor.setor.conteudo.uid
    assert validar_uid(uid_setor_raiz)
    assert not novo_sg_setor.setor.conteudo.HasField("precomputados")
    cmd_add_setor_raiz.executar_redo()
    assert model.indice_uids.obter_objeto(uid_setor_raiz) is not None

    # 4b. Adição de ArquivoSetor dentro de Grupo.setores
    grupo_no_modelo = croqui.setores_ou_grupos[0].grupo.conteudo
    novo_arq_setor = croqui_pb2.ArquivoSetor()
    novo_arq_setor.conteudo.nome = "Setor Interno"
    cmd_add_setor_interno = CmdAdicionarRepeated(
        model=model,
        alvo=grupo_no_modelo,
        campo_nome="setores",
        index=0,
        valor=novo_arq_setor,
    )
    uid_setor_interno = novo_arq_setor.conteudo.uid
    assert validar_uid(uid_setor_interno)
    cmd_add_setor_interno.executar_redo()
    assert model.indice_uids.obter_objeto(uid_setor_interno) is not None

    # 4c. Adição de Escalada com múltiplas enfiadas aninhadas sem UIDs prévios
    setor_no_modelo = croqui.setores_ou_grupos[1].setor.conteudo
    nova_via = croqui_pb2.Escalada()
    nova_via.via_multiplas_enfiadas.nome = "Via Paredão"
    enf1 = nova_via.via_multiplas_enfiadas.enfiadas.add()
    enf1.via_esportiva.nome = "Enfiada 1"
    enf2 = nova_via.via_multiplas_enfiadas.enfiadas.add(uid="enf_uid_fixo02")
    enf2.via_movel.nome = "Enfiada 2"

    cmd_add_via = CmdAdicionarRepeated(
        model=model,
        alvo=setor_no_modelo,
        campo_nome="escaladas",
        index=0,
        valor=nova_via,
    )
    uid_via = nova_via.uid
    uid_enf1 = nova_via.via_multiplas_enfiadas.enfiadas[0].uid
    assert validar_uid(uid_via)
    assert validar_uid(uid_enf1)
    assert uid_via != uid_enf1
    # UID preexistente deve ser preservado
    assert nova_via.via_multiplas_enfiadas.enfiadas[1].uid == "enf_uid_fixo02"

    cmd_add_via.executar_redo()
    assert model.indice_uids.obter_objeto(uid_via) is not None

    # 4d. Ciclo Undo/Redo e serialização/deserialização preservam exatamente o mesmo UID
    cmd_add_via.undo()
    assert model.indice_uids.obter_objeto(uid_via) is None
    cmd_add_via.executar_redo()
    assert setor_no_modelo.escaladas[0].uid == uid_via
    assert setor_no_modelo.escaladas[0].via_multiplas_enfiadas.enfiadas[0].uid == uid_enf1
    assert model.indice_uids.obter_objeto(uid_via) is not None

    dados_ser = cmd_add_via.serializar()
    cmd_add_via.undo()
    cmd_deser = CmdAdicionarRepeated.deserializar(dados_ser, model)
    assert cmd_deser.valor.uid == uid_via
    cmd_deser.executar_redo()
    assert setor_no_modelo.escaladas[0].uid == uid_via

    # 4e. PaginaTexto e Mapa.PontoDeInteresse recebem UID automaticamente (incluindo SecaoPaginas lazy antes de HasField)
    nova_pagina = croqui_pb2.PaginaTexto(titulo="Guia de Bolso")
    cmd_add_pagina = CmdAdicionarRepeated(
        model=model,
        alvo=croqui.paginas.explorar,
        campo_nome="subpaginas",
        index=0,
        valor=nova_pagina,
    )
    assert validar_uid(nova_pagina.uid)
    cmd_add_pagina.executar_redo()
    assert croqui.paginas.explorar.subpaginas[0].uid == nova_pagina.uid

    # Alterar conteudo base de SecaoPaginas lazy (antes de HasField("regras")) resolve sem erro de órfão
    cmd_alt_regras = CmdAlterarCampo(
        model=model,
        alvo=croqui.paginas.regras.conteudo,
        campo_nome="conteudo",
        valor_novo="# Regras base",
    )
    cmd_alt_regras.executar_redo()
    assert croqui.paginas.regras.conteudo.conteudo == "# Regras base"

    mapa = setor_no_modelo.mapas.add(caminho_imagem_mapa="imagens/parede.webp")
    novo_poi = croqui_pb2.Mapa.PontoDeInteresse(rotulo="P1")
    cmd_add_poi = CmdAdicionarRepeated(
        model=model,
        alvo=mapa,
        campo_nome="pontos_de_interesse",
        index=0,
        valor=novo_poi,
    )
    assert validar_uid(novo_poi.uid)
    cmd_add_poi.executar_redo()
    assert mapa.pontos_de_interesse[0].uid == novo_poi.uid

    # 5. CmdAlterarCampo gera UID em repeated_item e oneof (tupla e variante direta)
    via_substituta = croqui_pb2.Escalada()
    via_substituta.boulder.nome = "Boulder Substituto"
    cmd_alt_item = CmdAlterarCampo(
        model=model,
        alvo=setor_no_modelo,
        campo_nome="escaladas.0",
        valor_novo=via_substituta,
    )
    uid_substituta = via_substituta.uid
    assert validar_uid(uid_substituta)
    cmd_alt_item.executar_redo()
    assert setor_no_modelo.escaladas[0].uid == uid_substituta
    assert model.indice_uids.obter_objeto(uid_substituta) is not None
    cmd_alt_item.undo()
    assert setor_no_modelo.escaladas[0].uid == uid_via

    # CmdAlterarCampo trocando variante oneof por tupla (nome_oneof="tipo") com submensagens com uid
    vme_nova = croqui_pb2.ViaMultiplasEnfiadas(nome="Multi Nova")
    vme_nova.enfiadas.add().via_esportiva.nome = "Enfiada Via Oneof"
    cmd_alt_oneof_tupla = CmdAlterarCampo(
        model=model,
        alvo=setor_no_modelo.escaladas[0],
        campo_nome="tipo",
        valor_novo=("via_multiplas_enfiadas", vme_nova),
    )
    uid_enf_oneof = vme_nova.enfiadas[0].uid
    assert validar_uid(uid_enf_oneof)
    cmd_alt_oneof_tupla.executar_redo()
    assert setor_no_modelo.escaladas[0].via_multiplas_enfiadas.enfiadas[0].uid == uid_enf_oneof

    # CmdAlterarCampo trocando variante oneof pelo nome direto do campo da variante
    arq_grupo_novo = croqui_pb2.ArquivoGrupo()
    arq_grupo_novo.conteudo.nome = "Convertido em Grupo"
    cmd_alt_oneof_direto = CmdAlterarCampo(
        model=model,
        alvo=croqui.setores_ou_grupos[1],
        campo_nome="grupo",
        valor_novo=arq_grupo_novo,
    )
    uid_grupo_convertido = arq_grupo_novo.conteudo.uid
    assert validar_uid(uid_grupo_convertido)
    cmd_alt_oneof_direto.executar_redo()
    assert croqui.setores_ou_grupos[1].grupo.conteudo.uid == uid_grupo_convertido
    assert model.indice_uids.obter_objeto(uid_grupo_convertido) is not None
    cmd_alt_oneof_direto.undo()
    assert croqui.setores_ou_grupos[1].setor.conteudo.uid == uid_setor_raiz


def test_cmd_alterar_campo_rejeita_repeated_sem_indice_e_tipos_incompativeis_fail_fast():
    """
    Valida que CmdAlterarCampo rejeita no __init__ (antes de empilhar no QUndoStack)
    campos repeated sem índice, índices em campos escalares e tipos incompatíveis com o FieldDescriptor.
    """
    croqui = croqui_pb2.Croqui(nome="Croqui Blindado")
    croqui.creditos.append("Autor 1")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_val_01"
    esc = setor.escaladas.add(uid="esc_val_01")
    esc.via_esportiva.nome = "Via 1"
    model = CroquiModel(croqui)

    # 1. Campo repeated sem índice deve falhar no __init__ com ValueError
    with pytest.raises(ValueError, match="repeated"):
        CmdAlterarCampo(model, croqui, "creditos", ["Autor A", "Autor B"])

    with pytest.raises(ValueError, match="repeated"):
        CmdAlterarCampo(model, croqui, "patrocinadores", [])

    # 2. Índice em campo que não é repeated ou índice não numérico
    with pytest.raises(ValueError, match="não é uma lista"):
        CmdAlterarCampo(model, croqui, "nome.0", "Outro")

    with pytest.raises(ValueError, match="Índice inválido"):
        CmdAlterarCampo(model, croqui, "creditos.abc", "Outro")

    # 3. Tipos escalares incompatíveis (string, int, bool, float, enum)
    with pytest.raises(TypeError, match="string"):
        CmdAlterarCampo(model, croqui, "nome", 12345)

    with pytest.raises(TypeError, match="inteiro"):
        CmdAlterarCampo(model, esc.via_esportiva, "extensao", "25m")

    with pytest.raises(TypeError, match="inteiro"):
        CmdAlterarCampo(model, esc.via_esportiva, "extensao", True)

    with pytest.raises(TypeError, match="booleano"):
        CmdAlterarCampo(model, setor, "sinal_de_celular", "sim")

    # Enum inválido (string crua ou número inexistente no enum) e válido
    with pytest.raises(TypeError, match="enum"):
        CmdAlterarCampo(model, esc.via_esportiva, "dificuldade", "BR_7A")

    with pytest.raises(ValueError, match="enum"):
        CmdAlterarCampo(model, esc.via_esportiva, "dificuldade", 999999)

    cmd_enum_ok = CmdAlterarCampo(model, esc.via_esportiva, "dificuldade", 1)
    cmd_enum_ok.executar_redo()
    assert esc.via_esportiva.dificuldade == 1

    # 4. Submensagem e Oneof com dict ou classe de mensagem incorreta
    with pytest.raises(TypeError, match="Coordenada"):
        CmdAlterarCampo(model, croqui, "localizacao", {"latitude": -20, "longitude": -44})

    with pytest.raises(TypeError, match="Coordenada"):
        CmdAlterarCampo(model, croqui, "localizacao", croqui_pb2.Patrocinador(nome="Errada"))

    with pytest.raises(TypeError, match="oneof"):
        CmdAlterarCampo(model, esc, "tipo", "boulder")

    with pytest.raises(ValueError, match="variante"):
        CmdAlterarCampo(model, esc, "tipo", ("variante_inexistente", croqui_pb2.Boulder()))


def test_serializacao_e_deserializacao_mensagens_aninhadas_e_homonimas_mapa():
    """
    Valida que mensagens aninhadas (`Mapa.PontoDeInteresse`, `Mapa.Referencia`, `Mapa.AjusteDeCamera`)
    e mensagens de navegação (`TrechoNavegacao`) são serializadas com
    nomes qualificados, deserializadas sem colisão (inclusive registros legados com nomes curtos) e
    executam `undo()` e `redo()` sem TypeError no MergeFrom.
    """
    from aresta_api.proto.generated import indice_pb2

    croqui = croqui_pb2.Croqui(nome="Croqui Mapas")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_mapa_01"
    mapa = setor.mapas.add(caminho_imagem_mapa="imagens/mapa.webp")
    mapa_nav = croqui.mapa_navegacao.conteudo
    mapa_nav.SetInParent()
    model = CroquiModel(croqui)

    # 1. Mapa.PontoDeInteresse em CmdAdicionarRepeated, CmdAlterarCampo e CmdRemoverRepeated
    poi_mapa_1 = croqui_pb2.Mapa.PontoDeInteresse(uid="poi_m1", rotulo="P1")
    poi_mapa_1.circulo.x = 100
    poi_mapa_1.circulo.y = 200
    poi_mapa_1.circulo.raio = 15

    cmd_add_poi = CmdAdicionarRepeated(
        model=model,
        alvo=mapa,
        campo_nome="pontos_de_interesse",
        index=0,
        valor=poi_mapa_1,
    )
    cmd_add_poi.executar_redo()
    dados_add_poi = cmd_add_poi.serializar()
    assert dados_add_poi["valor"]["__tipo_protobuf__"] == "Mapa.PontoDeInteresse"

    cmd_add_poi_recriado = deserializar_comando(dados_add_poi, model)
    cmd_add_poi_recriado.undo()
    assert len(mapa.pontos_de_interesse) == 0
    cmd_add_poi_recriado.executar_redo()
    assert len(mapa.pontos_de_interesse) == 1
    assert mapa.pontos_de_interesse[0].rotulo == "P1"

    poi_mapa_2 = croqui_pb2.Mapa.PontoDeInteresse(uid="poi_m1", rotulo="P1 Editado")
    poi_mapa_2.circulo.x = 120
    poi_mapa_2.circulo.y = 220
    poi_mapa_2.circulo.raio = 20
    cmd_alt_poi = CmdAlterarCampo(
        model=model,
        alvo=mapa,
        campo_nome="pontos_de_interesse.0",
        valor_novo=poi_mapa_2,
    )
    cmd_alt_poi.executar_redo()
    dados_alt_poi = cmd_alt_poi.serializar()
    assert dados_alt_poi["valor_novo"]["__tipo_protobuf__"] == "Mapa.PontoDeInteresse"

    # Simula diário legado onde __tipo_protobuf__ foi gravado sem o prefixo "Mapa."
    dados_alt_poi_legado = {
        **dados_alt_poi,
        "valor_antigo": {
            "__tipo_protobuf__": "PontoDeInteresse",
            "__bytes__": dados_alt_poi["valor_antigo"]["__bytes__"],
        },
        "valor_novo": {
            "__tipo_protobuf__": "PontoDeInteresse",
            "__bytes__": dados_alt_poi["valor_novo"]["__bytes__"],
        },
    }
    cmd_alt_poi_legado = deserializar_comando(dados_alt_poi_legado, model)
    cmd_alt_poi_legado.undo()
    assert mapa.pontos_de_interesse[0].rotulo == "P1"
    cmd_alt_poi_legado.executar_redo()
    assert mapa.pontos_de_interesse[0].rotulo == "P1 Editado"

    # CmdRemoverRepeated com Mapa.PontoDeInteresse (inclusive formato legado no diário)
    cmd_rem_poi = CmdRemoverRepeated(
        model=model,
        alvo=mapa,
        campo_nome="pontos_de_interesse",
        index=0,
    )
    cmd_rem_poi.executar_redo()
    assert len(mapa.pontos_de_interesse) == 0

    dados_rem_poi = cmd_rem_poi.serializar()
    dados_rem_poi_legado = {
        **dados_rem_poi,
        "valor_removido": {
            "__tipo_protobuf__": "PontoDeInteresse",
            "__bytes__": dados_rem_poi["valor_removido"]["__bytes__"],
        },
    }
    cmd_rem_poi_recriado = deserializar_comando(dados_rem_poi_legado, model)
    cmd_rem_poi_recriado.undo()
    assert len(mapa.pontos_de_interesse) == 1
    assert mapa.pontos_de_interesse[0].rotulo == "P1 Editado"

    # 2. Mapa.Referencia e Mapa.AjusteDeCamera (inclusive formato legado no diário)
    ref = croqui_pb2.Mapa.Referencia(alvo_uid="esc_01", pontos_uids=["poi_m1"])
    ref.ajuste_de_camera.foco_id_indice = 0
    ref.ajuste_de_camera.zoom = 1.5
    cmd_add_ref = CmdAdicionarRepeated(
        model=model,
        alvo=mapa,
        campo_nome="referencias",
        index=0,
        valor=ref,
    )
    cmd_add_ref.executar_redo()
    dados_add_ref = cmd_add_ref.serializar()
    assert dados_add_ref["valor"]["__tipo_protobuf__"] == "Mapa.Referencia"

    dados_add_ref_legado = {
        **dados_add_ref,
        "valor": {
            "__tipo_protobuf__": "Referencia",
            "__bytes__": dados_add_ref["valor"]["__bytes__"],
        },
    }
    cmd_add_ref_legado = deserializar_comando(dados_add_ref_legado, model)
    cmd_add_ref_legado.undo()
    assert len(mapa.referencias) == 0
    cmd_add_ref_legado.executar_redo()
    assert len(mapa.referencias) == 1
    assert mapa.referencias[0].alvo_uid == "esc_01"

    ajuste_novo = croqui_pb2.Mapa.AjusteDeCamera(
        foco_id_indice=0, posicao_horizontal=50, posicao_vertical=50, zoom=2.0
    )
    cmd_alt_ajuste = CmdAlterarCampo(
        model=model,
        alvo=mapa.referencias[0],
        campo_nome="ajuste_de_camera",
        valor_novo=ajuste_novo,
    )
    cmd_alt_ajuste.executar_redo()
    dados_ajuste = cmd_alt_ajuste.serializar()
    assert dados_ajuste["valor_novo"]["__tipo_protobuf__"] == "Mapa.AjusteDeCamera"
    dados_ajuste_legado = {
        **dados_ajuste,
        "valor_antigo": {
            "__tipo_protobuf__": "AjusteDeCamera",
            "__bytes__": dados_ajuste["valor_antigo"]["__bytes__"],
        },
        "valor_novo": {
            "__tipo_protobuf__": "AjusteDeCamera",
            "__bytes__": dados_ajuste["valor_novo"]["__bytes__"],
        },
    }
    cmd_ajuste_legado = deserializar_comando(dados_ajuste_legado, model)
    cmd_ajuste_legado.undo()
    assert round(mapa.referencias[0].ajuste_de_camera.zoom, 2) == 1.5
    cmd_ajuste_legado.executar_redo()
    assert round(mapa.referencias[0].ajuste_de_camera.zoom, 2) == 2.0

    # 3. TrechoNavegacao resolve para croqui_pb2.TrechoNavegacao
    trecho_nav = TrechoNavegacao(nome="Trecho Principal")
    cmd_add_trecho = CmdAdicionarRepeated(
        model=model,
        alvo=mapa_nav,
        campo_nome="trechos",
        index=0,
        valor=trecho_nav,
    )
    cmd_add_trecho.executar_redo()
    dados_trecho = cmd_add_trecho.serializar()
    assert dados_trecho["valor"]["__tipo_protobuf__"] == "TrechoNavegacao"
    cmd_trecho_recriado = deserializar_comando(dados_trecho, model)
    cmd_trecho_recriado.undo()
    assert len(mapa_nav.trechos) == 0
    cmd_trecho_recriado.executar_redo()
    assert mapa_nav.trechos[0].nome == "Trecho Principal"

    # 4. Resolução de mensagem de indice_pb2 e rejeição de tipo Protobuf inexistente
    from editor.commands.comandos_protobuf import _deserializar_valor, _serializar_valor

    resumo = indice_pb2.ResumoCroqui(id="crq_1", nome="Croqui Indice")
    resumo_ser = _serializar_valor(resumo)
    resumo_deser = _deserializar_valor(resumo_ser)
    assert isinstance(resumo_deser, indice_pb2.ResumoCroqui)
    assert resumo_deser.id == "crq_1"

    with pytest.raises(ValueError, match="Tipo Protobuf desconhecido"):
        _deserializar_valor({"__tipo_protobuf__": "MensagemInexistente", "__bytes__": b""})

    # 5. Validação fail-fast de tipos em CmdAdicionarRepeated e CmdRemoverRepeated
    with pytest.raises(TypeError, match="Mapa.PontoDeInteresse"):
        CmdAdicionarRepeated(
            model=model,
            alvo=mapa,
            campo_nome="pontos_de_interesse",
            index=0,
            valor=TrechoNavegacao(nome="Errado de Navegacao"),
        )

    with pytest.raises(TypeError, match="Mapa.PontoDeInteresse"):
        CmdRemoverRepeated(
            model=model,
            alvo=mapa,
            campo_nome="pontos_de_interesse",
            index=0,
            valor_removido=TrechoNavegacao(nome="Errado de Navegacao"),
        )


def test_cmd_alterar_campo_poda_submensagem_singular_vazia_no_undo_e_redo() -> None:
    """Garante simetria binária determinística ao editar e desfazer campo em submensagem singular inicialmente ausente."""
    croqui = croqui_pb2.Croqui(id="crq_simetria", nome="Croqui Simetria")

    model = CroquiModel(croqui)
    assert not croqui.HasField("localizacao")
    bytes_iniciais = croqui.SerializeToString(deterministic=True)

    # Acessar getattr na submensagem não ativa HasField no pai
    sub_coord = croqui.localizacao
    assert not croqui.HasField("localizacao")

    sinais_pai: list[tuple[object, str]] = []
    model.dado_alterado.connect(lambda m, c: sinais_pai.append((m, c)))

    cmd = CmdAlterarCampo(
        model=model,
        alvo=sub_coord,
        campo_nome="latitude",
        valor_novo=31415927,
    )
    cmd.executar_redo()
    assert croqui.HasField("localizacao")
    assert croqui.localizacao.latitude == 31415927

    # Ao desfazer, deve limpar o campo escalar E podar a submensagem vazia no Croqui pai
    cmd.undo()
    assert not croqui.HasField("localizacao")
    assert croqui.SerializeToString(deterministic=True) == bytes_iniciais
    assert any(c == "localizacao" for _, c in sinais_pai)

    # Ao refazer após ClearField no pai, deve re-resolver a nova submensagem viva e aplicar o valor
    cmd.executar_redo()
    assert croqui.HasField("localizacao")
    assert croqui.localizacao.latitude == 31415927


def test_cmd_alterar_campo_nao_poda_submensagem_pertencente_a_oneof_quando_vazia() -> None:
    """Garante que limpar todos os campos de uma variante ativa de oneof não desativa a variante no pai."""
    croqui = croqui_pb2.Croqui(id="crq_oneof", nome="Croqui Oneof")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_00000002"
    esc = setor.escaladas.add(uid="esc_0000000001")
    esc.boulder.nome = "Boulder Vazio"

    model = CroquiModel(croqui)
    assert esc.WhichOneof("tipo") == "boulder"

    cmd = CmdAlterarCampo(
        model=model,
        alvo=esc.boulder,
        campo_nome="nome",
        valor_novo=None,
    )
    cmd.executar_redo()
    assert len(esc.boulder.ListFields()) == 0
    assert esc.WhichOneof("tipo") == "boulder"


def test_comandos_canonicos_definem_texto_descritivo_nao_vazio() -> None:
    """Garante que todos os 6 comandos folha canônicos definem QUndoCommand.text() descritivo."""
    croqui = croqui_pb2.Croqui(id="crq_txt", nome="Croqui Texto")
    p1 = croqui.patrocinadores.add(nome="Patrocinador 1")
    croqui.patrocinadores.add(nome="Patrocinador 2")
    model = CroquiModel(croqui)

    cmd_campo = CmdAlterarCampo(
        model=model, alvo=p1, campo_nome="nome", valor_novo="Patrocinador Editado"
    )
    cmd_add = CmdAdicionarRepeated(
        model=model,
        alvo=croqui,
        campo_nome="patrocinadores",
        index=2,
        valor=croqui_pb2.Patrocinador(nome="Patrocinador 3"),
    )
    cmd_rem = CmdRemoverRepeated(model=model, alvo=croqui, campo_nome="patrocinadores", index=1)
    cmd_mov = CmdMoverRepeated(
        model=model, alvo=croqui, campo_nome="patrocinadores", index_from=0, index_to=1
    )
    cmd_img = CmdAlterarImagem(model=model, nome_arquivo="imagens/teste.webp", bytes_novos=b"123")
    cmd_anx = CmdAlterarAnexo(model=model, nome_arquivo="anexos/guia.pdf", bytes_novos=b"pdf")

    for cmd in (cmd_campo, cmd_add, cmd_rem, cmd_mov, cmd_img, cmd_anx):
        assert cmd.text().strip() != ""


def test_validar_campo_inexistente_lista_campos_validos_no_erro() -> None:
    """Garante que erros de campo inexistente listam em ordem alfabética os campos válidos do DESCRIPTOR."""
    croqui = croqui_pb2.Croqui(id="crq_err", nome="Croqui Erro")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_err_1"
    esc = setor.escaladas.add(uid="esc_err_1")
    esc.via_esportiva.nome = "Via 1"
    model = CroquiModel(croqui)

    with pytest.raises(ValueError, match=r"Campos válidos: \[.*nome.*\]"):
        CmdAlterarCampo(model=model, alvo="esc_err_1", campo_nome="protecao_fixa", valor_novo=5)

    with pytest.raises(ValueError, match=r"Campos válidos: \[.*creditos.*\]"):
        CmdAlterarCampo(model=model, alvo=croqui, campo_nome="inexistente.0", valor_novo="x")


def test_deserializar_todos_comandos_canonicos_100_por_cento_lazy_sem_tocar_modelo(caplog) -> None:
    """
    Garante que deserializar e empilhar silenciosamente os 7 comandos canônicos não realiza
    NENHUMA consulta ao CroquiModel, não gera UIDs novos em mensagens sem UID, não canoniza
    caminho_msg e não emite nenhum log de erro ou aviso.
    """
    from PySide6.QtGui import QUndoStack

    from editor.commands.comandos_protobuf import _serializar_valor

    class _ModeloProibidoNaDeserializacao:
        def __getattr__(self, nome: str):
            raise AssertionError(
                f"Proibido acessar '{nome}' no CroquiModel durante deserialização/carga silenciosa!"
            )

    modelo_sentinela = _ModeloProibidoNaDeserializacao()
    esc_sem_uid = croqui_pb2.Escalada()
    esc_sem_uid.via_esportiva.nome = "Via Histórica Sem UID"
    assert esc_sem_uid.uid == ""

    boulder_sem_uid = croqui_pb2.Boulder(nome="Boulder Sem UID")
    coord = croqui_pb2.Coordenada(latitude=-200000000, longitude=-430000000)

    payloads = [
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "setores_ou_grupos.2.setor.conteudo.escaladas.21.via_esportiva",
            "campo_nome": "nome",
            "valor_antigo": "Antiga",
            "valor_novo": "Nova",
            "context_path": None,
            "pode_mesclar": False,
            "session_id": None,
        },
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "",
            "campo_nome": "localizacao",
            "valor_antigo": None,
            "valor_novo": _serializar_valor(coord),
        },
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "setores_ou_grupos.0.setor.conteudo.escaladas.0",
            "campo_nome": "boulder",
            "modalidade": "oneof",
            "var_antiga": "via_esportiva",
            "valor_variante_antiga": _serializar_valor(esc_sem_uid.via_esportiva),
            "var_nova": "boulder",
            "valor_variante_nova": _serializar_valor(boulder_sem_uid),
            "valor_antigo": None,
            "valor_novo": _serializar_valor(boulder_sem_uid),
        },
        {
            "classe": "CmdAlterarImagem",
            "nome_arquivo": "imagens/inexistente.webp",
            "bytes_antigos": None,
            "bytes_novos": b"webp",
            "context_path": None,
        },
        {
            "classe": "CmdAlterarAnexo",
            "nome_arquivo": "anexos/inexistente.pdf",
            "bytes_antigos": None,
            "bytes_novos": b"pdf",
            "context_path": None,
        },
        {
            "classe": "CmdAdicionarRepeated",
            "caminho_msg": "setores_ou_grupos.0.setor.conteudo",
            "campo_nome": "escaladas",
            "index": 0,
            "valor": _serializar_valor(esc_sem_uid),
            "context_path": None,
        },
        {
            "classe": "CmdRemoverRepeated",
            "caminho_msg": "setores_ou_grupos.0.setor.conteudo",
            "campo_nome": "escaladas",
            "index": 0,
            "valor_removido": _serializar_valor(esc_sem_uid),
            "imagens_removidas_ram": None,
            "context_path": None,
        },
        {
            "classe": "CmdMoverRepeated",
            "caminho_msg": "setores_ou_grupos.0.setor.conteudo",
            "campo_nome": "escaladas",
            "index_from": 0,
            "index_to": 1,
            "context_path": None,
        },
    ]
    payloads.append({"classe": "CmdMacro", "texto": "Macro Lazy", "comandos": list(payloads)})

    pilha = QUndoStack()
    with caplog.at_level(logging.WARNING):
        comandos = []
        for dados in payloads:
            cmd = deserializar_comando(dados, modelo_sentinela)  # type: ignore[arg-type]
            cmd.armar_carregamento_silencioso()
            pilha.push(cmd)
            comandos.append(cmd)

    assert caplog.records == []
    assert pilha.count() == len(payloads)

    # Verifica que o comando criado sem UID permanece sem UID enquanto não for executado
    cmd_add_deser = comandos[5]
    assert isinstance(cmd_add_deser, CmdAdicionarRepeated)
    assert cmd_add_deser.valor.uid == ""
    assert cmd_add_deser.caminho_msg == "setores_ou_grupos.0.setor.conteudo"


def test_cmd_alterar_campo_oneof_serializacao_deserializacao_e_inferencia_tardia(caplog) -> None:
    """
    Garante que CmdAlterarCampo preserva integralmente o estado anterior/novo de oneof na
    serialização/deserialização e infere modalidade tardiamente para diários legados sem modalidade.
    """
    from editor.commands.comandos_protobuf import _serializar_valor

    croqui_orig = Croqui()
    setor_orig = croqui_orig.setores_ou_grupos.add().setor.conteudo
    setor_orig.uid = "set_oneof_ser"
    esc_orig = setor_orig.escaladas.add(uid="esc_oneof_ser")
    esc_orig.via_esportiva.nome = "Via Original"
    esc_orig.via_esportiva.extensao = 28
    model_orig = CroquiModel(croqui_orig)

    # 1. Troca por variante direta ("boulder") e serializa
    cmd_direto = CmdAlterarCampo(
        model=model_orig,
        alvo="esc_oneof_ser",
        campo_nome="boulder",
        valor_novo=Boulder(nome="Bloco Novo"),
    )
    cmd_direto.executar_redo()
    dados_direto = cmd_direto.serializar()

    # 2. Troca por tupla no oneof "tipo" e serializa
    cmd_tupla = CmdAlterarCampo(
        model=model_orig,
        alvo="esc_oneof_ser",
        campo_nome="tipo",
        valor_novo=("highline", croqui_pb2.Highline(nome="Linha Alta", distancia=50)),
    )
    cmd_tupla.executar_redo()
    dados_tupla = cmd_tupla.serializar()

    # 3. Novo modelo simulando reabertura do editor no estado final (com a escalada removida primeiro!)
    croqui_reaberto = Croqui()
    setor_reaberto = croqui_reaberto.setores_ou_grupos.add().setor.conteudo
    setor_reaberto.uid = "set_oneof_ser"
    model_reaberto = CroquiModel(croqui_reaberto)

    with caplog.at_level(logging.WARNING):
        cmd_dir_recriado = deserializar_comando(dados_direto, model_reaberto)
        cmd_tup_recriado = deserializar_comando(dados_tupla, model_reaberto)
    assert caplog.records == []

    # Restaura a escalada no estado final ("highline") e desfaz os 2 comandos em ordem reversa!
    esc_reaberta = setor_reaberto.escaladas.add(uid="esc_oneof_ser")
    esc_reaberta.highline.nome = "Linha Alta"
    esc_reaberta.highline.distancia = 50
    model_reaberto.indice_uids.carregar_do_croqui(croqui_reaberto)

    cmd_tup_recriado.undo()
    assert esc_reaberta.WhichOneof("tipo") == "boulder"
    assert esc_reaberta.boulder.nome == "Bloco Novo"

    cmd_dir_recriado.undo()
    assert esc_reaberta.WhichOneof("tipo") == "via_esportiva"
    assert esc_reaberta.via_esportiva.nome == "Via Original"
    assert esc_reaberta.via_esportiva.extensao == 28

    cmd_dir_recriado.executar_redo()
    assert esc_reaberta.WhichOneof("tipo") == "boulder"
    cmd_tup_recriado.executar_redo()
    assert esc_reaberta.WhichOneof("tipo") == "highline"
    assert esc_reaberta.highline.distancia == 50

    # 4. Diários antigos sem chave 'modalidade' (inferência tardia para submensagem, extensão e oneof)
    dados_ext_sem_mod = {
        "classe": "CmdAlterarCampo",
        "caminho_msg": "setores_ou_grupos.0.setor",
        "campo_nome": "ext_metadados_arquivo",
        "valor_antigo": "antigo.md",
        "valor_novo": "novo.md",
    }
    cmd_ext_lazy = deserializar_comando(dados_ext_sem_mod, model_reaberto)
    cmd_ext_lazy.executar_redo()
    arq_setor = croqui_reaberto.setores_ou_grupos[0].setor
    assert (
        arq_setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo].caminho_novo
        == "novo.md"
    )
    cmd_ext_lazy.undo()
    assert (
        arq_setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo].caminho_novo
        == "antigo.md"
    )

    dados_oneof_legado_sem_mod = {
        "classe": "CmdAlterarCampo",
        "caminho_msg": "esc_oneof_ser",
        "campo_nome": "boulder",
        "valor_antigo": None,
        "valor_novo": _serializar_valor(Boulder(nome="Bloco Legado")),
    }
    cmd_oneof_lazy = deserializar_comando(dados_oneof_legado_sem_mod, model_reaberto)
    cmd_oneof_lazy.executar_redo()
    assert esc_reaberta.WhichOneof("tipo") == "boulder"
    assert esc_reaberta.boulder.nome == "Bloco Legado"
    cmd_oneof_lazy.undo()
    assert esc_reaberta.WhichOneof("tipo") is None

    dados_oneof_tupla_sem_mod = {
        "classe": "CmdAlterarCampo",
        "caminho_msg": "esc_oneof_ser",
        "campo_nome": "tipo",
        "valor_antigo": None,
        "valor_novo": _serializar_valor(("boulder", Boulder(nome="Bloco Tupla Legado"))),
    }
    cmd_tupla_lazy = deserializar_comando(dados_oneof_tupla_sem_mod, model_reaberto)
    cmd_tupla_lazy.executar_redo()
    assert esc_reaberta.boulder.nome == "Bloco Tupla Legado"

    dados_sub_sem_mod = {
        "classe": "CmdAlterarCampo",
        "caminho_msg": "",
        "campo_nome": "localizacao",
        "valor_antigo": None,
        "valor_novo": _serializar_valor(Coordenada(latitude=-210000000, longitude=-440000000)),
    }
    cmd_sub_lazy = deserializar_comando(dados_sub_sem_mod, model_reaberto)
    cmd_sub_lazy.executar_redo()
    assert croqui_reaberto.localizacao.latitude == -210000000
    cmd_sub_lazy.undo()
    assert not croqui_reaberto.HasField("localizacao")


def test_canonizacao_permanente_lazy_somente_ao_executar_undo_ou_redo() -> None:
    """
    Garante que comandos carregados com caminho posicional NÃO são canonizados na carga,
    mas canonizam permanentemente seu caminho_msg para UID no exato instante em que
    undo(), executar_redo() ou mergeWith() é executado.
    """
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_canon_0001"
    esc = setor.escaladas.add(uid="esc_canon_0001")
    esc.via_esportiva.nome = "Via Antes"
    model = CroquiModel(croqui)

    caminho_posicional = "setores_ou_grupos.0.setor.conteudo.escaladas.0.via_esportiva"
    cmd = deserializar_comando(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": caminho_posicional,
            "campo_nome": "nome",
            "valor_antigo": "Via Antes",
            "valor_novo": "Via Depois",
        },
        model,
    )

    # Enquanto não for executado, permanece estritamente posicional
    assert cmd.caminho_msg == caminho_posicional

    # Ao executar redo, resolve a mensagem viva e canoniza permanentemente para UID
    cmd.executar_redo()
    assert esc.via_esportiva.nome == "Via Depois"
    assert cmd.caminho_msg == "esc_canon_0001.via_esportiva"

    # Mesmo se inserirmos outro setor na posição 0 (quebrando o caminho posicional antigo),
    # o comando já canonizado continua funcionando no undo!
    sg_novo = croqui_pb2.SetorOuGrupo()
    sg_novo.setor.conteudo.uid = "set_intruso_01"
    croqui.setores_ou_grupos.insert(0, sg_novo)
    model.indice_uids.carregar_do_croqui(croqui)

    cmd.undo()
    assert esc.via_esportiva.nome == "Via Antes"


def test_deserializar_comando_suporta_mensagens_curadoria_beta_pb2() -> None:
    """
    Garante que comandos envolvendo mensagens definidas em beta_pb2 (como CandidatoMidiaBeta
    e MidiaBeta, gerados pela curadoria de betas) serializam e deserializam sem ValueError.
    """
    from aresta_api.proto.generated import beta_pb2

    croqui = Croqui(nome="Croqui Betas")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "set_beta_0001"
    esc = setor.escaladas.add(uid="esc_beta_0001")
    esc.via_esportiva.nome = "Via com Beta"
    cur_esc = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_beta_0001")
    cand = cur_esc.betas_nao_revisados.add()
    cand.midia.url = "https://www.youtube.com/watch?v=beta123"
    cand.midia.titulo = "Beta Oficial"
    cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    cand.resultado_llm.llm_confidence_score = 95

    model = CroquiModel(croqui)

    cmd_remover_cand = CmdRemoverRepeated(
        model=model,
        alvo=cur_esc,
        campo_nome="betas_nao_revisados",
        index=0,
    )
    cmd_remover_cand.executar_redo()

    midia_aprovada = beta_pb2.MidiaBeta(
        url="https://www.youtube.com/watch?v=beta123",
        titulo="Beta Oficial",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )
    cmd_adicionar_beta = CmdAdicionarRepeated(
        model=model,
        alvo=esc,
        campo_nome="betas",
        index=0,
        valor=midia_aprovada,
    )
    cmd_adicionar_beta.executar_redo()

    cmd_rem_des = deserializar_comando(cmd_remover_cand.serializar(), model)
    cmd_add_des = deserializar_comando(cmd_adicionar_beta.serializar(), model)

    cmd_add_des.undo()
    cmd_rem_des.undo()
    assert len(esc.betas) == 0
    assert len(cur_esc.betas_nao_revisados) == 1
    assert cur_esc.betas_nao_revisados[0].midia.url == "https://www.youtube.com/watch?v=beta123"


def test_cmd_remover_repeated_remove_imagem_orfa_do_disco_e_restaura_no_undo_pos_salvamento(
    tmp_path,
) -> None:
    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir()
    arq_mapa = pasta_img / "mapa_no_disco.webp"
    arq_mapa.write_bytes(b"bytes_disco_reversivel")

    croqui = Croqui(nome="Croqui Disco")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "set_disco_01"
    setor.mapas.add(caminho_imagem_mapa="imagens/mapa_no_disco.webp")

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)

    cmd_rem = CmdRemoverRepeated(model, setor, "mapas", 0, setor.mapas[0])
    assert cmd_rem.imagens_removidas_ram == {
        "imagens/mapa_no_disco.webp": b"bytes_disco_reversivel"
    }

    cmd_rem.redo()
    assert len(setor.mapas) == 0
    assert model.obter_bytes_imagem("imagens/mapa_no_disco.webp") is None
    assert "imagens/mapa_no_disco.webp" in model.obter_imagens_removidas()

    model.extrair_arquivos_e_serializar(tmp_path)
    assert not arq_mapa.exists()

    cmd_rem.undo()
    assert len(setor.mapas) == 1
    assert model.obter_bytes_imagem("imagens/mapa_no_disco.webp") == b"bytes_disco_reversivel"

    model.extrair_arquivos_e_serializar(tmp_path)
    assert arq_mapa.read_bytes() == b"bytes_disco_reversivel"


def test_cmd_alterar_campo_oneof_poda_submensagem_singular_vazia_no_undo_e_redo() -> None:
    """Garante simetria binária ao editar e desfazer campo oneof (ArquivoMarkdown.conteudo) em submensagem ausente."""
    croqui = croqui_pb2.Croqui(id="crq_md_sim", uid="uid_crq_md_001", nome="Croqui Markdown")
    sub = croqui.paginas.explorar.subpaginas.add(uid="uid_sub_000001", titulo="Subpágina")
    sub.conteudo.conteudo = "# Sub"

    model = CroquiModel(croqui)
    assert not croqui.paginas.explorar.HasField("conteudo")
    bytes_iniciais = croqui.SerializeToString(deterministic=True)

    sinais_pai: list[tuple[object, str]] = []
    model.dado_alterado.connect(lambda m, c: sinais_pai.append((m, c)))

    cmd = CmdAlterarCampo(
        model=model,
        alvo=croqui.paginas.explorar.conteudo,
        campo_nome="conteudo",
        valor_novo="# Explorar",
    )
    cmd.executar_redo()
    assert croqui.paginas.explorar.HasField("conteudo")
    assert croqui.paginas.explorar.conteudo.conteudo == "# Explorar"

    # Undo deve limpar a variante oneof E podar a submensagem ArquivoMarkdown vazia no pai explorar
    cmd.undo()
    assert not croqui.paginas.explorar.HasField("conteudo")
    assert croqui.SerializeToString(deterministic=True) == bytes_iniciais
    assert any(c == "conteudo" for _, c in sinais_pai)

    # Redo após ClearField deve re-resolver a nova submensagem viva e restaurar o conteúdo
    cmd.executar_redo()
    assert croqui.paginas.explorar.HasField("conteudo")
    assert croqui.paginas.explorar.conteudo.conteudo == "# Explorar"


def test_cmd_alterar_campo_extensao_poda_submensagens_vazias_no_undo_e_restaura_no_redo() -> None:
    """Garante simetria binária ao editar e desfazer ext_metadados_arquivo em submensagem inicialmente ausente."""
    croqui = croqui_pb2.Croqui(id="crq_ext_sim", uid="uid_crq_ext001", nome="Croqui Extensão")
    model = CroquiModel(croqui)
    assert not croqui.HasField("paginas")
    bytes_iniciais = croqui.SerializeToString(deterministic=True)

    ext_desc = croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    cmd = CmdAlterarCampo(
        model=model,
        alvo=croqui.paginas.regras.conteudo,
        campo_nome="ext_metadados_arquivo",
        valor_novo="regras.md",
        field_ext=ext_desc,
    )
    cmd.executar_redo()
    assert croqui.HasField("paginas")
    assert croqui.paginas.HasField("regras")
    assert croqui.paginas.regras.HasField("conteudo")
    assert croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_novo == "regras.md"

    # Undo deve limpar a extensão vazia e podar conteudo -> regras -> paginas
    cmd.undo()
    assert not croqui.HasField("paginas")
    assert croqui.SerializeToString(deterministic=True) == bytes_iniciais

    # Redo após poda multi-nível deve re-resolver o alvo vivo e restaurar caminho_novo
    cmd.executar_redo()
    assert croqui.HasField("paginas")
    assert croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_novo == "regras.md"


def test_cmd_alterar_campo_extensao_preserva_submensagem_quando_caminho_original_existe() -> None:
    """Ao desfazer caminho_novo com caminho_original preenchido, preserva a extensão e a simetria binária."""
    croqui = croqui_pb2.Croqui(id="crq_ext_irm", uid="uid_crq_ext002", nome="Croqui Ext Irmã")
    ext_desc = croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_original = "regras_orig.md"
    model = CroquiModel(croqui)
    bytes_iniciais = croqui.SerializeToString(deterministic=True)

    cmd = CmdAlterarCampo(
        model=model,
        alvo=croqui.paginas.regras.conteudo,
        campo_nome="ext_metadados_arquivo",
        valor_novo="regras_novo.md",
        field_ext=ext_desc,
    )
    cmd.executar_redo()
    assert croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_novo == "regras_novo.md"

    cmd.undo()
    assert croqui.paginas.regras.HasField("conteudo")
    assert croqui.paginas.regras.conteudo.HasExtension(ext_desc)
    assert croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_original == "regras_orig.md"
    assert croqui.SerializeToString(deterministic=True) == bytes_iniciais


def test_cmd_adicionar_repeated_poda_submensagens_singulares_vazias_no_undo_e_restaura_no_redo() -> (
    None
):
    """Garante simetria binária ao adicionar e desfazer a primeira subpágina em SecaoPaginas inicialmente ausente."""
    croqui = croqui_pb2.Croqui(id="crq_rep_add", uid="uid_crq_rep001", nome="Croqui Rep Add")
    model = CroquiModel(croqui)
    assert not croqui.HasField("paginas")
    bytes_iniciais = croqui.SerializeToString(deterministic=True)

    cmd = CmdAdicionarRepeated(
        model=model,
        alvo=croqui.paginas.regras,
        campo_nome="subpaginas",
        index=0,
        valor=croqui_pb2.PaginaTexto(titulo="Regra 1"),
    )
    cmd.executar_redo()
    assert croqui.HasField("paginas")
    assert len(croqui.paginas.regras.subpaginas) == 1
    uid_gerado = croqui.paginas.regras.subpaginas[0].uid
    bytes_com_item = croqui.SerializeToString(deterministic=True)

    # Undo deve remover o item e podar regras -> paginas vazios
    cmd.undo()
    assert not croqui.HasField("paginas")
    assert croqui.SerializeToString(deterministic=True) == bytes_iniciais

    # Redo após poda deve restaurar exatamente o mesmo estado e UID
    cmd.executar_redo()
    assert croqui.HasField("paginas")
    assert len(croqui.paginas.regras.subpaginas) == 1
    assert croqui.paginas.regras.subpaginas[0].uid == uid_gerado
    assert croqui.SerializeToString(deterministic=True) == bytes_com_item


def test_cmd_remover_repeated_poda_submensagens_singulares_vazias_no_redo_e_restaura_no_undo() -> (
    None
):
    """Remover a última subpágina de uma SecaoPaginas vazia poda os ancestrais e Undo restaura exatamente."""
    croqui = croqui_pb2.Croqui(id="crq_rep_rem", uid="uid_crq_rep002", nome="Croqui Rep Rem")
    sub = croqui.paginas.regras.subpaginas.add(uid="uid_sub_rem001", titulo="Única Regra")
    sub.conteudo.conteudo = "# Regra"
    model = CroquiModel(croqui)
    bytes_com_item = croqui.SerializeToString(deterministic=True)

    cmd = CmdRemoverRepeated(
        model=model,
        alvo=croqui.paginas.regras,
        campo_nome="subpaginas",
        index=0,
    )
    cmd.executar_redo()
    assert not croqui.HasField("paginas")

    cmd.undo()
    assert croqui.HasField("paginas")
    assert len(croqui.paginas.regras.subpaginas) == 1
    assert croqui.paginas.regras.subpaginas[0].uid == "uid_sub_rem001"
    assert croqui.SerializeToString(deterministic=True) == bytes_com_item


def test_cmd_remover_repeated_poda_e_restaura_traducoes_orfas_com_diario_e_anonimizacao() -> None:
    """CmdRemoverRepeated poda traduções órfãs de toda a subárvore no redo, restaura no undo e serializa no diário."""
    from editor.core.traducoes_croqui import EntradaTraducao, SidecarTraducao, calcular_hash_origem

    croqui = Croqui(uid="CrqTradRem0001", nome="Croqui Trad", resumo="Resumo vivo")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "SetTradRem0001"
    setor.nome = "Setor Alvo"
    esc = setor.escaladas.add()
    esc.uid = "EscTradRem0001"
    enf = esc.via_multiplas_enfiadas.enfiadas.add()
    enf.uid = "EnfTradRem0001"

    model = CroquiModel(croqui)
    h = calcular_hash_origem("texto")
    model.definir_sidecar_traducao_memoria(
        "en",
        SidecarTraducao(
            idioma="en",
            entidades={
                "CrqTradRem0001": {
                    "resumo": EntradaTraducao(texto="Live summary", hash_origem=h, origem="humano")
                },
                "SetTradRem0001": {
                    "descricao": EntradaTraducao(texto="Target sector", hash_origem=h, origem="ia")
                },
                "EnfTradRem0001": {
                    "descricao": EntradaTraducao(
                        texto="First pitch", hash_origem=h, origem="humano"
                    )
                },
            },
        ),
    )
    model.definir_sidecar_traducao_memoria(
        "es",
        SidecarTraducao(
            idioma="es",
            entidades={
                "SetTradRem0001": {
                    "descricao": EntradaTraducao(
                        texto="Sector objetivo", hash_origem=h, origem="ia"
                    )
                }
            },
        ),
    )

    # 1. Supressão explícita (contrato usado por migrações) não captura nem poda traduções
    cmd_sem_poda = CmdRemoverRepeated(
        model,
        croqui,
        "setores_ou_grupos",
        0,
        traducoes_removidas_memoria={},
    )
    assert cmd_sem_poda.traducoes_removidas_memoria == {}

    # 2. Remoção normal captura subárvore inteira em todos os idiomas, poda no redo e restaura no undo
    cmd_rem = CmdRemoverRepeated(model, croqui, "setores_ou_grupos", 0)
    assert set(cmd_rem.traducoes_removidas_memoria.keys()) == {"en", "es"}
    assert set(cmd_rem.traducoes_removidas_memoria["en"].keys()) == {
        "EnfTradRem0001",
        "SetTradRem0001",
    }

    cmd_rem.executar_redo()
    assert model.obter_entrada_traducao_memoria("en", "CrqTradRem0001", "resumo") is not None
    assert model.obter_entrada_traducao_memoria("en", "SetTradRem0001", "descricao") is None
    assert model.obter_entrada_traducao_memoria("en", "EnfTradRem0001", "descricao") is None
    assert model.obter_sidecar_traducao("es") is None

    cmd_rem.undo()
    assert model.obter_entrada_traducao_memoria("en", "SetTradRem0001", "descricao") == (
        EntradaTraducao(texto="Target sector", hash_origem=h, origem="ia")
    )
    assert model.obter_entrada_traducao_memoria("en", "EnfTradRem0001", "descricao") == (
        EntradaTraducao(texto="First pitch", hash_origem=h, origem="humano")
    )
    assert model.obter_entrada_traducao_memoria("es", "SetTradRem0001", "descricao") == (
        EntradaTraducao(texto="Sector objetivo", hash_origem=h, origem="ia")
    )

    # 3. Serialização normal, anonimizada e deserialização passiva (sem tocar no model)
    dados = cmd_rem.serializar(anonimizado=False)
    assert dados["traducoes_removidas_memoria"]["en"]["SetTradRem0001"]["descricao"]["texto"] == (
        "Target sector"
    )
    dados_anon = cmd_rem.serializar(anonimizado=True)
    assert (
        dados_anon["traducoes_removidas_memoria"]["en"]["SetTradRem0001"]["descricao"]["texto"]
        == f"<str len={len('Target sector')}>"
    )

    class _ModeloSentinela:
        def __getattr__(self, nome: str) -> object:
            raise AssertionError(f"Deserialização não deve acessar model.{nome}")

    cmd_passivo = deserializar_comando(dados, _ModeloSentinela())  # type: ignore[arg-type]
    assert isinstance(cmd_passivo, CmdRemoverRepeated)
    assert cmd_passivo.traducoes_removidas_memoria == cmd_rem.traducoes_removidas_memoria

    cmd_reconst = deserializar_comando(dados, model)
    assert isinstance(cmd_reconst, CmdRemoverRepeated)
    cmd_reconst.executar_redo()
    assert model.obter_entrada_traducao_memoria("en", "SetTradRem0001", "descricao") is None
    assert model.obter_sidecar_traducao("es") is None
    cmd_reconst.undo()
    assert model.obter_entrada_traducao_memoria("es", "SetTradRem0001", "descricao") is not None


def test_cmd_alterar_campo_poda_traducoes_em_submensagem_e_oneof_e_preserva_primitivo() -> None:
    """CmdAlterarCampo poda traduções ao remover/trocar submensagem ou oneof, e preserva ao limpar primitivo."""
    from editor.core.traducoes_croqui import EntradaTraducao, SidecarTraducao, calcular_hash_origem

    croqui = Croqui(uid="CrqAltTrad0001", nome="Croqui Alt", resumo="Texto original")
    est = croqui.mapa_navegacao.conteudo.estacionamentos.add(
        uid="EstAltTrad0001", nome="Estacionamento A"
    )
    marco = croqui.mapa_navegacao.conteudo.marcos.add(uid="MrcAltTrad0001", titulo="Marco 1")
    assert est.uid == "EstAltTrad0001" and marco.uid == "MrcAltTrad0001"

    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "SetAltTrad0001"
    esc = setor.escaladas.add(uid="EscAltTrad0001")
    esc.via_multiplas_enfiadas.nome = "Parede"
    enf = esc.via_multiplas_enfiadas.enfiadas.add(uid="EnfAltTrad0001")
    enf.via_esportiva.descricao = "L1"

    model = CroquiModel(croqui)
    h = calcular_hash_origem("orig")
    model.definir_sidecar_traducao_memoria(
        "en",
        SidecarTraducao(
            idioma="en",
            entidades={
                "CrqAltTrad0001": {
                    "resumo": EntradaTraducao(texto="Original text", hash_origem=h, origem="humano")
                },
                "EstAltTrad0001": {
                    "nome": EntradaTraducao(texto="Parking A", hash_origem=h, origem="ia")
                },
                "MrcAltTrad0001": {
                    "titulo": EntradaTraducao(texto="Waypoint 1", hash_origem=h, origem="ia")
                },
                "EscAltTrad0001": {
                    "descricao": EntradaTraducao(texto="Wall", hash_origem=h, origem="ia")
                },
                "EnfAltTrad0001": {
                    "descricao": EntradaTraducao(texto="Pitch 1", hash_origem=h, origem="humano")
                },
            },
        ),
    )

    # 1. Limpar campo primitivo (resumo -> "") NÃO poda tradução em memória
    cmd_prim = CmdAlterarCampo(model, croqui, "resumo", "")
    assert cmd_prim.traducoes_removidas_memoria == {}
    cmd_prim.executar_redo()
    assert model.obter_entrada_traducao_memoria("en", "CrqAltTrad0001", "resumo") is not None
    assert "traducoes_removidas_memoria" not in cmd_prim.serializar()

    # 2. Substituir submensagem (mapa_navegacao) preservando EstAltTrad0001 poda apenas MrcAltTrad0001
    mapa_novo = croqui_pb2.ArquivoMapaNavegacao()
    mapa_novo.conteudo.estacionamentos.add(uid="EstAltTrad0001", nome="Estacionamento A")
    cmd_sub = CmdAlterarCampo(model, croqui, "mapa_navegacao", mapa_novo)
    assert list(cmd_sub.traducoes_removidas_memoria["en"].keys()) == ["MrcAltTrad0001"]
    cmd_sub.executar_redo()
    assert model.obter_entrada_traducao_memoria("en", "EstAltTrad0001", "nome") is not None
    assert model.obter_entrada_traducao_memoria("en", "MrcAltTrad0001", "titulo") is None
    cmd_sub.undo()
    assert model.obter_entrada_traducao_memoria("en", "MrcAltTrad0001", "titulo") is not None

    # Serialização + anonimização + round-trip no diário para CmdAlterarCampo
    dados_sub = cmd_sub.serializar(anonimizado=False)
    assert dados_sub["traducoes_removidas_memoria"]["en"]["MrcAltTrad0001"]["titulo"]["texto"] == (
        "Waypoint 1"
    )
    dados_sub_anon = cmd_sub.serializar(anonimizado=True)
    assert (
        dados_sub_anon["traducoes_removidas_memoria"]["en"]["MrcAltTrad0001"]["titulo"]["texto"]
        == f"<str len={len('Waypoint 1')}>"
    )
    cmd_sub_reconst = deserializar_comando(dados_sub, model)
    assert isinstance(cmd_sub_reconst, CmdAlterarCampo)
    cmd_sub_reconst.executar_redo()
    assert model.obter_entrada_traducao_memoria("en", "MrcAltTrad0001", "titulo") is None
    cmd_sub_reconst.undo()
    assert model.obter_entrada_traducao_memoria("en", "MrcAltTrad0001", "titulo") is not None

    # 3. Trocar variante oneof de Escalada (via_multiplas_enfiadas -> via_esportiva) poda enfiada e preserva escalada
    nova_esp = croqui_pb2.ViaEsportiva(nome="Parede", descricao="Agora esportiva")
    cmd_oneof = CmdAlterarCampo(model, esc, "via_esportiva", nova_esp)
    assert list(cmd_oneof.traducoes_removidas_memoria["en"].keys()) == ["EnfAltTrad0001"]
    cmd_oneof.executar_redo()
    assert model.obter_entrada_traducao_memoria("en", "EscAltTrad0001", "descricao") is not None
    assert model.obter_entrada_traducao_memoria("en", "EnfAltTrad0001", "descricao") is None
    cmd_oneof.undo()
    assert model.obter_entrada_traducao_memoria("en", "EnfAltTrad0001", "descricao") is not None


def test_cmd_alterar_campo_idioma_original_poda_sidecar_conflitante_reversivelmente() -> None:
    """
    Alterar `Croqui.idioma_original` para um idioma com sidecar existente poda apenas
    o idioma conflitante de forma reversível (Undo/Redo + diário + anonimização).
    """
    from editor.core.traducoes_croqui import EntradaTraducao, SidecarTraducao, calcular_hash_origem

    croqui = Croqui(
        uid="CrqIdioma00001",
        nome="Croqui Idioma",
        idioma_original="pt-BR",
        resumo="Texto base",
    )
    model = CroquiModel(croqui)
    h = calcular_hash_origem("Texto base")
    model.definir_sidecar_traducao_memoria(
        "en",
        SidecarTraducao(
            idioma="en",
            entidades={
                "CrqIdioma00001": {
                    "resumo": EntradaTraducao(texto="Base text", hash_origem=h, origem="humano")
                }
            },
        ),
    )
    model.definir_sidecar_traducao_memoria(
        "es",
        SidecarTraducao(
            idioma="es",
            entidades={
                "CrqIdioma00001": {
                    "resumo": EntradaTraducao(texto="Texto base es", hash_origem=h, origem="ia")
                }
            },
        ),
    )

    # 1. Trocar para idioma sem conflito ("fr") não remove nada
    cmd_sem_conflito = CmdAlterarCampo(model, croqui, "idioma_original", "fr")
    assert cmd_sem_conflito.traducoes_removidas_memoria == {}

    # 2. Trocar para "en" captura e remove reversivelmente o sidecar "en", mantendo "es"
    cmd_conflito = CmdAlterarCampo(model, croqui, "idioma_original", "en")
    assert list(cmd_conflito.traducoes_removidas_memoria.keys()) == ["en"]
    cmd_conflito.executar_redo()
    assert croqui.idioma_original == "en"
    assert model.obter_sidecar_traducao("en") is None
    assert model.obter_sidecar_traducao("es") is not None

    cmd_conflito.undo()
    assert croqui.idioma_original == "pt-BR"
    ent_rest = model.obter_entrada_traducao_memoria("en", "CrqIdioma00001", "resumo")
    assert ent_rest is not None and ent_rest.texto == "Base text" and ent_rest.origem == "humano"

    # 3. Serialização / anonimização / deserialização do diário preservam a poda reversível
    dados_anon = cmd_conflito.serializar(anonimizado=True)
    assert (
        dados_anon["traducoes_removidas_memoria"]["en"]["CrqIdioma00001"]["resumo"]["texto"]
        == f"<str len={len('Base text')}>"
    )
    cmd_reconst = deserializar_comando(cmd_conflito.serializar(anonimizado=False), model)
    assert isinstance(cmd_reconst, CmdAlterarCampo)
    cmd_reconst.executar_redo()
    assert model.obter_sidecar_traducao("en") is None
    cmd_reconst.undo()
    assert model.obter_sidecar_traducao("en") is not None

    # 4. Negociação hierárquica ("en-US") também poda o sidecar "en"
    cmd_bcp47 = CmdAlterarCampo(model, croqui, "idioma_original", "en-US")
    assert list(cmd_bcp47.traducoes_removidas_memoria.keys()) == ["en"]

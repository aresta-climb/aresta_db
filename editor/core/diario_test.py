# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import pytest

from editor.core.diario import GerenciadorDiario


def test_gerenciador_diario_gravar_e_ler_pendente(tmp_path):
    # DADO um diretório de croqui
    diario = GerenciadorDiario(tmp_path)
    assert not diario.tem_alteracoes_pendentes()

    # QUANDO gravar comandos no diário pendente
    cmd1 = {"classe": "CmdAlterarCampo", "campo": "nome", "valor": "A"}
    cmd2 = {"classe": "CmdAlterarCampo", "campo": "nome", "valor": "B"}

    diario.gravar_comando_pendente(cmd1)
    diario.gravar_comando_pendente(cmd2)

    # ENTÃO deve acusar alterações pendentes
    assert diario.tem_alteracoes_pendentes()

    # E a leitura deve retornar os comandos na mesma ordem
    comandos = diario.ler_diario_pendente()
    assert len(comandos) == 2
    assert comandos[0] == cmd1
    assert comandos[1] == cmd2


def test_gerenciador_diario_consolidar_salvamento(tmp_path):
    diario = GerenciadorDiario(tmp_path)

    # Grava 2 comandos pendentes
    cmd1 = {"classe": "Cmd1"}
    cmd2 = {"classe": "Cmd2"}
    diario.gravar_comando_pendente(cmd1)
    diario.gravar_comando_pendente(cmd2)

    # QUANDO consolidar salvamento
    diario.consolidar_salvamento()

    # ENTÃO o pendente deve ser esvaziado
    assert not diario.tem_alteracoes_pendentes()
    assert len(diario.ler_diario_pendente()) == 0

    # E o diário salvo deve conter os comandos
    salvos = diario.ler_diario_salvo()
    assert len(salvos) == 2
    assert salvos[0] == cmd1
    assert salvos[1] == cmd2

    # Ao adicionar mais um e consolidar novamente, deve concatenar no salvo
    cmd3 = {"classe": "Cmd3"}
    diario.gravar_comando_pendente(cmd3)
    diario.consolidar_salvamento()

    salvos_apos = diario.ler_diario_salvo()
    assert len(salvos_apos) == 3
    assert salvos_apos[2] == cmd3


def test_gerenciador_diario_descartar_pendente(tmp_path):
    diario = GerenciadorDiario(tmp_path)

    diario.gravar_comando_pendente({"classe": "CmdX"})
    assert diario.tem_alteracoes_pendentes()

    # QUANDO descartar
    diario.descartar_pendente()

    # ENTÃO não deve mais ter alterações pendentes
    assert not diario.tem_alteracoes_pendentes()
    assert len(diario.ler_diario_pendente()) == 0


def test_gerenciador_diario_leitura_resiliente_arquivo_corrompido(tmp_path):
    diario = GerenciadorDiario(tmp_path)

    cmd1 = {"classe": "CmdValido1"}
    cmd2 = {"classe": "CmdValido2"}
    diario.gravar_comando_pendente(cmd1)
    diario.gravar_comando_pendente(cmd2)

    # Simula corte de energia corrompendo o final do arquivo
    caminho_pendente = tmp_path / "diario_pendente.bin"
    with open(caminho_pendente, "ab") as f:
        f.write(b"lixo_binario_corrompido_incompleto")

    # QUANDO ler o arquivo com final corrompido
    comandos = diario.ler_diario_pendente()

    # ENTÃO os comandos válidos anteriores devem ser recuperados sem lançar exceção
    assert len(comandos) == 2
    assert comandos[0] == cmd1
    assert comandos[1] == cmd2


def test_gerenciador_diario_exportar_anonimizado(tmp_path):
    diario = GerenciadorDiario(tmp_path)

    import io

    from PIL import Image

    img = Image.new("RGB", (200, 150), color="green")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img_bytes = buf.getvalue()

    cmd_com_imagem = {
        "classe": "CmdAlterarImagem",
        "campo_nome": "caminho_thumbnail",
        "bytes_novo": img_bytes,
        "caminho_novo": "thumb.webp",
    }
    diario.gravar_comando_pendente(cmd_com_imagem)

    # QUANDO exportar versão anonimizada
    exportados = diario.exportar_diario_anonimizado()

    # ENTÃO a imagem deve ser substituída por dummy WebP reduzido
    assert len(exportados) == 1
    bytes_anon = exportados[0]["bytes_novo"]
    assert bytes_anon != img_bytes
    assert len(bytes_anon) < 1024

    with Image.open(io.BytesIO(bytes_anon)) as img_out:
        assert img_out.format == "WEBP"
        assert img_out.size == (200, 150)


def test_gerenciador_diario_apenas_pendente(tmp_path):
    diario = GerenciadorDiario(tmp_path, apenas_pendente=True)
    diario.gravar_comando_pendente({"classe": "CmdLocal"})
    assert diario.tem_alteracoes_pendentes()

    diario.consolidar_salvamento()
    assert not diario.tem_alteracoes_pendentes()
    # No modo apenas_pendente, diario_salvo.bin não deve ser criado
    assert not diario.caminho_salvo.exists()
    assert len(diario.ler_diario_salvo()) == 0


def test_gerenciador_diario_preservacao_cache_salvo_ao_substituir_pendente(tmp_path):
    diario = GerenciadorDiario(tmp_path)
    cmd1 = {"classe": "CmdSalvo1", "valor": 1}
    cmd2 = {"classe": "CmdSalvo2", "valor": 2}
    diario.gravar_comando_pendente(cmd1)
    diario.gravar_comando_pendente(cmd2)
    diario.consolidar_salvamento()

    # Popula o cache chamando a exportação
    iniciais = diario.exportar_diario_anonimizado()
    assert len(iniciais) == 2

    # Remove o arquivo salvo do disco: se o cache salvo for preservado, não relemos do disco
    diario.caminho_salvo.unlink()

    # Substitui os comandos pendentes (ex.: após mesclagem de digitação)
    cmd_novo = {"classe": "CmdPendenteMesclado", "valor": 99}
    diario.substituir_comandos_pendentes([cmd_novo])

    # Exporta novamente e valida que os 2 salvos do cache + 1 novo pendente estão presentes
    exportados = diario.exportar_diario_anonimizado()
    assert len(exportados) == 3
    assert exportados[0]["valor"] == 1
    assert exportados[1]["valor"] == 2
    assert exportados[2]["valor"] == 99


def test_gerenciador_diario_cobertura_propriedades_e_conversoes(tmp_path):
    diario = GerenciadorDiario(tmp_path)

    # 1. Getter/Setter da propriedade legada _comandos_anonimizados_cache
    assert diario._comandos_anonimizados_cache is None
    diario._cache_salvo = [{"cmd": 1}]
    assert len(diario._comandos_anonimizados_cache) == 1
    diario._comandos_anonimizados_cache = None
    assert diario._cache_salvo is None
    assert diario._cache_pendente is None

    # 2. Objeto com serializar()
    class MockComandoSerializavel:
        def serializar(self, anonimizado=False):
            return {"classe": "MockCmd", "anonimizado": anonimizado}

    diario.gravar_comando_pendente(MockComandoSerializavel())
    assert len(diario.ler_diario_pendente()) == 1

    # 3. Objeto inválido para gravação
    with pytest.raises(TypeError):
        diario.gravar_comando_pendente(12345)

    # 4. substituir_comandos_pendentes com item inválido ignorado
    diario.substituir_comandos_pendentes([{"cmd": "ok"}, 99999])
    assert len(diario.ler_diario_pendente()) == 1

    # 5. consolidar_salvamento com arquivo vazio ou inexistente
    diario_vazio = GerenciadorDiario(tmp_path / "vazio")
    diario_vazio.consolidar_salvamento()  # Não deve falhar

    # 6. consolidar_salvamento com caches em memória ativos
    diario.exportar_diario_anonimizado()  # inicializa caches
    diario.gravar_comando_pendente({"cmd": "novo"})
    diario.consolidar_salvamento()
    assert len(diario.ler_diario_salvo()) >= 1
    assert len(diario.ler_diario_pendente()) == 0

    # 7. Anonimização com img_bytes e campos não-bytes via API pública
    diario_anon = GerenciadorDiario(tmp_path / "anon_img")
    diario_anon.gravar_comando_pendente({"img_bytes": b"fake_bytes", "bytes_novo": 123})
    anon = diario_anon.exportar_diario_anonimizado()[0]
    assert isinstance(anon["img_bytes"], bytes)
    assert anon["bytes_novo"] == 123


def test_gerenciador_diario_invalidar_historico_completo(tmp_path):
    """Garante que invalidar_historico_completo limpa diario_salvo.bin, diario_pendente.bin e caches."""
    diario = GerenciadorDiario(tmp_path)
    diario.gravar_comando_pendente({"classe": "CmdAlterarCampo", "valor_novo": "Salvo"})
    diario.consolidar_salvamento()
    diario.gravar_comando_pendente({"classe": "CmdAlterarCampo", "valor_novo": "Pendente"})

    # Popula caches em memória
    assert len(diario.exportar_diario_anonimizado()) == 2
    assert diario.caminho_salvo.stat().st_size > 0
    assert diario.caminho_pendente.stat().st_size > 0

    diario.invalidar_historico_completo()

    assert diario.ler_diario_salvo() == []
    assert diario.ler_diario_pendente() == []
    assert not diario.tem_alteracoes_pendentes()
    assert diario.exportar_diario_anonimizado() == []


def test_gerenciador_diario_consolidar_salvamento_com_recuo_salvo(tmp_path):
    """Garante que consolidar_salvamento trunca comandos salvos recuados via recuo_salvo e anexa o novo ramo."""
    diario = GerenciadorDiario(tmp_path)
    cmd1 = {"classe": "CmdAlterarCampo", "valor_novo": "Passo 1"}
    cmd2 = {"classe": "CmdAlterarCampo", "valor_novo": "Passo 2"}
    cmd3 = {"classe": "CmdAlterarCampo", "valor_novo": "Passo 3"}
    diario.substituir_comandos_pendentes([cmd1, cmd2, cmd3])
    diario.consolidar_salvamento()
    assert len(diario.exportar_diario_anonimizado()) == 3

    # Recua 2 comandos salvos e adiciona um novo comando real
    cmd_ramo = {"classe": "CmdAlterarCampo", "valor_novo": "Ramo Apos Passo 1"}
    diario.substituir_comandos_pendentes(
        [{"__controle_diario__": "recuo_salvo", "passos": 2}, cmd_ramo]
    )
    diario.consolidar_salvamento()

    salvos = diario.ler_diario_salvo()
    assert salvos == [cmd1, cmd_ramo]
    assert diario.ler_diario_pendente() == []
    assert len(diario.exportar_diario_anonimizado()) == 2

    # Recuo total dos 2 comandos restantes sem novos comandos
    diario.substituir_comandos_pendentes([{"__controle_diario__": "recuo_salvo", "passos": 2}])
    diario.consolidar_salvamento()
    assert diario.ler_diario_salvo() == []
    assert diario.ler_diario_pendente() == []


def test_gerenciador_diario_carimbo_e_validacao_versao_migracao(tmp_path):
    """
    Valida que o diário carimba ultima_migracao nos comandos persistidos e invalida
    integralmente diários de versões anteriores, posteriores ou legados sem carimbo.
    """
    import pickle

    # 1. Diário vazio aceita qualquer versão esperada e armazena a versão ativa
    diario = GerenciadorDiario(tmp_path)
    assert diario.validar_ou_invalidar_versao_migracao(7) is True

    # 2. Comandos gravados na versão 7 são preservados ao validar contra a versão 7
    cmd_salvo = {"classe": "CmdAlterarCampo", "campo_nome": "nome", "valor_novo": "V7"}
    cmd_pend = {"classe": "CmdAlterarCampo", "campo_nome": "cidade", "valor_novo": "Igarapé"}
    diario.gravar_comando_pendente(cmd_salvo)
    diario.consolidar_salvamento()
    diario.substituir_comandos_pendentes([cmd_pend])

    assert diario.validar_ou_invalidar_versao_migracao(7) is True
    assert diario.ler_diario_salvo() == [cmd_salvo]
    assert diario.ler_diario_pendente() == [cmd_pend]

    # 3. Divergência para versão posterior (7 -> 8) invalida salvo e pendente
    assert diario.validar_ou_invalidar_versao_migracao(8) is False
    assert diario.ler_diario_salvo() == []
    assert diario.ler_diario_pendente() == []

    # 4. Divergência para versão anterior (8 -> 7, downgrade/troca de branch) também invalida
    diario.gravar_comando_pendente({"classe": "CmdFuturo"})
    assert diario.validar_ou_invalidar_versao_migracao(7) is False
    assert diario.ler_diario_pendente() == []

    # 5. Arquivo legado gravado sem __ultima_migracao__ é invalidado ao exigir versão > 0
    with open(diario.caminho_salvo, "wb") as f:
        pickle.dump({"classe": "CmdLegadoSemCarimbo"}, f, protocol=5)
    assert diario.validar_ou_invalidar_versao_migracao(7) is False
    assert diario.ler_diario_salvo() == []

    # 6. Auto-detecção de ultima_migracao a partir de database/croqui.yaml (e croqui.yaml direto)
    pasta_ws = tmp_path / "ws_exp"
    (pasta_ws / "database").mkdir(parents=True)
    (pasta_ws / "database" / "croqui.yaml").write_text(
        "id: teste\nultima_migracao: 7\n", encoding="utf-8"
    )
    diario_ws = GerenciadorDiario(pasta_ws)
    diario_ws.gravar_comando_pendente({"classe": "CmdAuto"})
    assert diario_ws.validar_ou_invalidar_versao_migracao(7) is True
    assert len(diario_ws.ler_diario_pendente()) == 1

    pasta_direta = tmp_path / "ws_direto"
    pasta_direta.mkdir()
    (pasta_direta / "croqui.yaml").write_text("ultima_migracao: invalido\n", encoding="utf-8")
    diario_direto = GerenciadorDiario(pasta_direta)
    diario_direto.gravar_comando_pendente({"classe": "CmdSemInt"})
    assert diario_direto.validar_ou_invalidar_versao_migracao(7) is False


def test_gerenciador_diario_anonimiza_chaves_plurais_e_comandos_aninhados(tmp_path):
    import io

    from PIL import Image

    img = Image.new("RGB", (120, 80), color="red")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img_bytes = buf.getvalue()

    diario = GerenciadorDiario(tmp_path)
    cmd_macro = {
        "classe": "CmdMacro",
        "comandos": [
            {
                "classe": "CmdAlterarImagem",
                "nome_arquivo": "imagens/antiga.webp",
                "bytes_antigos": img_bytes,
                "bytes_novos": None,
            },
            {
                "classe": "CmdAlterarImagem",
                "nome_arquivo": "imagens/nova.webp",
                "bytes_antigos": None,
                "bytes_novos": img_bytes,
            },
            {
                "classe": "CmdRemoverRepeated",
                "imagens_removidas_ram": {"imagens/orfa.webp": img_bytes},
            },
        ],
    }
    diario.gravar_comando_pendente(cmd_macro)

    exportados = diario.exportar_diario_anonimizado()
    assert len(exportados) == 1
    subcmds = exportados[0]["comandos"]
    assert subcmds[0]["bytes_antigos"] != img_bytes
    assert subcmds[0]["bytes_antigos"].startswith(b"RIFF")
    assert subcmds[0]["bytes_novos"] is None
    assert subcmds[1]["bytes_novos"] != img_bytes
    assert subcmds[1]["bytes_novos"].startswith(b"RIFF")
    assert subcmds[2]["imagens_removidas_ram"]["imagens/orfa.webp"] != img_bytes
    assert subcmds[2]["imagens_removidas_ram"]["imagens/orfa.webp"].startswith(b"RIFF")

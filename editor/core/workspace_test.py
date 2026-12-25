# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from editor.core.croqui_experimental import GerenciadorCroquiExperimental
from editor.core.storage import GerenciadorCaminhos
from editor.core.workspace import (
    ExperimentalWorkspace,
    HeadlessWorkspace,
    LocalRepoWorkspace,
    capturar_saida,
)


class CaminhosTemp(GerenciadorCaminhos):
    def __init__(self, base: Path) -> None:
        super().__init__()
        self._base = base

    def obter_diretorio_base(self) -> Path:
        return self._base


def _criar_croqui_valido(pasta_db: Path, croqui_id: str) -> None:
    pasta_db.mkdir(parents=True, exist_ok=True)
    pasta_img = pasta_db / "imagens"
    pasta_img.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (24, 24), color="blue").save(pasta_img / "capa.webp", "WEBP")
    (pasta_db / "croqui.yaml").write_text(
        f"id: {croqui_id}\n"
        f"nome: Croqui {croqui_id}\n"
        "estado: MG\n"
        "publicar_croqui: true\n"
        "caminho_thumbnail: imagens/capa.webp\n"
        "ultima_migracao: 7\n",
        encoding="utf-8",
    )


def test_experimental_workspace_paths_e_commit_base(tmp_path: Path) -> None:
    raiz = tmp_path / "meu_croqui_exp"
    (raiz / "database").mkdir(parents=True)
    (raiz / "compilado").mkdir(parents=True)

    ws = ExperimentalWorkspace(raiz)
    assert ws.obter_caminho_database() == raiz / "database"
    assert ws.obter_caminho_compilado() == raiz / "compilado"
    assert ws.obter_pasta_servidor_celular() == raiz / "compilado"
    assert ws.can_publish_pr() is True
    assert ws.obter_tag_titulo() == ""
    assert ws.obter_diario() is not None
    assert ws.obter_commit_base_sha() == ""

    # Ignora metadados.json legado (corte limpo) e lê exclusivamente croqui_experimental.yaml
    (raiz / "metadados.json").write_text(
        json.dumps({"commit_base_sha": "legado_ignorado"}), encoding="utf-8"
    )
    assert ws.obter_commit_base_sha() == ""

    # Grava e lê via atualizar_commit_base_sha / obter_commit_base_sha em croqui_experimental.yaml
    (raiz / "croqui_experimental.yaml").write_text(
        "autores:\n  - Renato\nid_original: capelinha\n", encoding="utf-8"
    )
    ws.atualizar_commit_base_sha("abc123def456")
    assert ws.obter_commit_base_sha() == "abc123def456"
    conteudo_yaml = (raiz / "croqui_experimental.yaml").read_text(encoding="utf-8")
    assert "id_original: capelinha" in conteudo_yaml
    assert "commit_base_sha: abc123def456" in conteudo_yaml

    # Também funciona criando croqui_experimental.yaml quando ainda não existe e tolera YAML vazio
    raiz_nova = tmp_path / "sem_meta_inicial"
    raiz_nova.mkdir()
    ws_novo = ExperimentalWorkspace(raiz_nova)
    (raiz_nova / "croqui_experimental.yaml").write_text("", encoding="utf-8")
    assert ws_novo.obter_commit_base_sha() == ""
    ws_novo.atualizar_commit_base_sha("fedcba987654")
    assert ws_novo.obter_commit_base_sha() == "fedcba987654"


def test_experimental_workspace_processar_renomeacao_e_compilacao(tmp_path: Path) -> None:
    storage = CaminhosTemp(tmp_path / "appdata")
    gerenciador = GerenciadorCroquiExperimental(storage)
    caminho_exp = gerenciador.criar_novo_croqui("Croqui Inicial", "Ouro Preto", "MG", "Autor Teste")
    id_inicial = caminho_exp.name

    ws = ExperimentalWorkspace(caminho_exp)
    diario = ws.obter_diario()
    assert diario is not None
    diario.gravar_comando_pendente({"classe": "CmdTeste"})
    assert diario.tem_alteracoes_pendentes()

    # Renomeia e compila
    (ws.obter_caminho_database() / "croqui.yaml").write_text(
        "id: croqui_renomeado\nnome: Croqui Renomeado\nestado: MG\nultima_migracao: 7\n",
        encoding="utf-8",
    )
    novo_caminho, msgs, db_mod = ws.processar_renomeacao_e_compilacao(
        "croqui_renomeado", id_inicial, storage
    )
    assert novo_caminho == caminho_exp
    assert ws.caminho_raiz == caminho_exp
    assert isinstance(msgs, list)
    assert db_mod is True
    assert (novo_caminho / "compilado" / "compilado.binarypb").is_file()
    assert not ws.obter_diario().tem_alteracoes_pendentes()

    # Segunda compilação sem renomeação e já saneado -> db_mod False
    # Mesmo passando o nome UUID da pasta raiz como id_atual, não deve apagar compilado/
    marcador_preservado = novo_caminho / "compilado" / "marcador_sessao.txt"
    marcador_preservado.write_text("ativo", encoding="utf-8")
    assert ws.obter_id_croqui_atual() == "croqui_renomeado"

    caminho2, msgs2, db_mod2 = ws.processar_renomeacao_e_compilacao(
        "croqui_renomeado", novo_caminho.name, storage
    )
    assert caminho2 == novo_caminho
    assert isinstance(msgs2, list)
    assert db_mod2 is False
    assert marcador_preservado.is_file()


def test_obter_id_croqui_atual_experimental_e_local(tmp_path: Path) -> None:
    """Valida a resolução determinística do ID atual do croqui em ambos os tipos de workspace."""
    raiz_vazia = tmp_path / "41aea39b"
    raiz_vazia.mkdir(parents=True)
    ws_exp = ExperimentalWorkspace(raiz_vazia)
    assert ws_exp.obter_id_croqui_atual() == "41aea39b"

    # Com database/croqui.yaml sem compilado.binarypb
    (raiz_vazia / "database").mkdir()
    (raiz_vazia / "database" / "croqui.yaml").write_text(
        "id: br_mg_igarape_pedra_grande\nnome: Igarapé\n", encoding="utf-8"
    )
    assert ws_exp.obter_id_croqui_atual() == "br_mg_igarape_pedra_grande"

    # No LocalRepoWorkspace retorna o nome da pasta em database/<id>
    storage = CaminhosTemp(tmp_path / "appdata")
    croqui_local = tmp_path / "aresta_db" / "database" / "br_mg_local"
    croqui_local.mkdir(parents=True)
    ws_local = LocalRepoWorkspace(croqui_local, storage=storage)
    assert ws_local.obter_id_croqui_atual() == "br_mg_local"


def test_experimental_workspace_compilacao_com_erro_retorna_mensagens(
    tmp_path: Path,
) -> None:
    storage = CaminhosTemp(tmp_path / "appdata")
    raiz = storage.obter_caminho_croquis_experimentais() / "croqui_quebrado"
    (raiz / "database").mkdir(parents=True)
    # croqui.yaml inválido (sem 'id')
    (raiz / "database" / "croqui.yaml").write_text("nome: Sem ID\n", encoding="utf-8")

    ws = ExperimentalWorkspace(raiz)
    ws.obter_diario().gravar_comando_pendente({"classe": "CmdErro"})

    caminho, msgs, db_mod = ws.processar_renomeacao_e_compilacao(
        "croqui_quebrado", "croqui_quebrado", storage
    )
    assert caminho == raiz
    assert db_mod is False
    assert any("Erro" in m for m in msgs)
    assert not ws.obter_diario().tem_alteracoes_pendentes()


def test_local_repo_workspace_paths_e_processar_em_memoria(tmp_path: Path) -> None:
    storage = CaminhosTemp(tmp_path / "appdata")
    aresta_db = tmp_path / "aresta_db"
    croqui_dir = aresta_db / "database" / "meu_croqui"
    _criar_croqui_valido(croqui_dir, "meu_croqui")

    ws = LocalRepoWorkspace(croqui_dir, storage=storage)
    assert ws.obter_caminho_database() == croqui_dir
    assert ws.obter_caminho_compilado() == aresta_db / "generated" / "meu_croqui"
    assert ws.obter_pasta_servidor_celular() == aresta_db / "generated"
    assert ws.can_publish_pr() is False
    assert ws.obter_tag_titulo() == "[Local Mode]"

    diario = ws.obter_diario()
    assert diario is not None
    assert diario.pasta_croqui == storage.obter_caminho_diarios_locais() / "meu_croqui"
    diario.gravar_comando_pendente({"classe": "CmdLocalTeste"})

    resultado, msgs, db_mod = ws.processar_renomeacao_e_compilacao(
        "meu_croqui", "meu_croqui", storage
    )
    assert resultado == croqui_dir
    assert isinstance(msgs, list)
    assert db_mod is True  # gerou UID inicial
    assert (aresta_db / "generated" / "meu_croqui" / "compilado.binarypb").is_file()
    # O relatório STATUS_CROQUIS.md deve ter sido gerado em memória na raiz do repo
    status_md = aresta_db / "STATUS_CROQUIS.md"
    assert status_md.is_file()
    assert "meu_croqui" in status_md.read_text(encoding="utf-8")

    # Diário consolidado sem criar diario_salvo.bin no modo local
    assert not diario.tem_alteracoes_pendentes()
    assert not diario.caminho_salvo.exists()


def test_local_repo_workspace_renomeacao_git_real_e_falha(tmp_path: Path) -> None:
    storage = CaminhosTemp(tmp_path / "appdata")
    aresta_db = tmp_path / "aresta_db"
    croqui_dir = aresta_db / "database" / "meu_croqui"
    _criar_croqui_valido(croqui_dir, "meu_croqui")

    ws_inexistente = LocalRepoWorkspace(aresta_db / "database" / "nao_existe", storage=storage)
    assert ws_inexistente.obter_commit_base_sha() == ""

    ws_sem_git = LocalRepoWorkspace(croqui_dir, storage=storage)
    assert ws_sem_git.obter_commit_base_sha() == ""

    # Sem repositório git inicializado, git mv deve falhar e lançar RuntimeError
    with pytest.raises(RuntimeError, match="Falha ao renomear"):
        ws_sem_git.processar_renomeacao_e_compilacao("novo_croqui", "meu_croqui", storage)
    assert ws_sem_git.caminho_raiz == croqui_dir

    # Inicializa repositório git real para testar git mv e obter_commit_base_sha
    subprocess.run(["git", "init"], cwd=str(aresta_db), check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "teste@aresta.local"],
        cwd=str(aresta_db),
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Teste"],
        cwd=str(aresta_db),
        check=True,
    )
    # Cria também pasta compilada para exercitar git mv do compilado
    comp_dir = aresta_db / "generated" / "meu_croqui"
    comp_dir.mkdir(parents=True)
    (comp_dir / "placeholder.txt").write_text("ok", encoding="utf-8")

    subprocess.run(["git", "add", "."], cwd=str(aresta_db), check=True)
    subprocess.run(
        ["git", "commit", "-m", "Inicial"],
        cwd=str(aresta_db),
        check=True,
        capture_output=True,
    )

    ws = LocalRepoWorkspace(croqui_dir, storage=storage)
    sha = ws.obter_commit_base_sha()
    assert len(sha) == 40

    # Atualiza o id no croqui.yaml antes de renomear
    _criar_croqui_valido(croqui_dir, "novo_croqui")
    novo_caminho, _msgs, _db_mod = ws.processar_renomeacao_e_compilacao(
        "novo_croqui", "meu_croqui", storage
    )
    assert novo_caminho == aresta_db / "database" / "novo_croqui"
    assert ws.caminho_raiz == novo_caminho
    assert (aresta_db / "generated" / "novo_croqui" / "compilado.binarypb").is_file()


def test_local_repo_workspace_compilacao_com_erro_retorna_mensagens(
    tmp_path: Path,
) -> None:
    storage = CaminhosTemp(tmp_path / "appdata")
    aresta_db = tmp_path / "aresta_db"
    croqui_dir = aresta_db / "database" / "croqui_invalido"
    croqui_dir.mkdir(parents=True)
    (croqui_dir / "croqui.yaml").write_text("yaml: [invalido", encoding="utf-8")

    ws = LocalRepoWorkspace(croqui_dir, storage=storage)
    ws.obter_diario().gravar_comando_pendente({"classe": "CmdErro"})

    caminho, msgs, db_mod = ws.processar_renomeacao_e_compilacao(
        "croqui_invalido", "croqui_invalido", storage
    )
    assert caminho == croqui_dir
    assert db_mod is False
    assert any("Erro" in m for m in msgs)
    assert not ws.obter_diario().tem_alteracoes_pendentes()


def test_capturar_saida_e_filtragem_de_mensagens(tmp_path: Path) -> None:
    from editor.core.workspace import _filtrar_mensagens

    with capturar_saida() as out:
        print("Isso é um print normal.")
        print("[br_mg_ferros_ferros] Compilado com sucesso.")
        print("  Gerando thumbnail: imagens/capa.webp -> thumbnails/br.webp")
        print("Aviso: ID duplicado.")
        print("Erro ao tentar fazer algo.")
        print("  Warning: isso falhou feio")

    msgs = _filtrar_mensagens(out.getvalue())
    assert "Aviso: ID duplicado." in msgs
    assert "Erro ao tentar fazer algo." in msgs
    assert "  Warning: isso falhou feio" in msgs
    assert "Isso é um print normal." not in msgs
    assert "[br_mg_ferros_ferros] Compilado com sucesso." not in msgs


def test_headless_workspace_compila_em_diretorio_temporario_sem_sujar_repo(tmp_path: Path) -> None:
    """Garante que HeadlessWorkspace compila de verdade em diretório temporário sem sujar generated/ nem STATUS_CROQUIS.md."""
    aresta_db = tmp_path / "aresta_db"
    croqui_dir = aresta_db / "database" / "meu_croqui_headless"
    _criar_croqui_valido(croqui_dir, "meu_croqui_headless")

    with HeadlessWorkspace(croqui_dir) as ws:
        assert ws.obter_caminho_database() == croqui_dir
        assert ws.can_publish_pr() is False
        assert ws.obter_tag_titulo() == "[Headless Mode]"
        assert ws.obter_diario() is None
        assert ws.obter_id_croqui_atual() == "meu_croqui_headless"
        assert ws.obter_commit_base_sha() == ""

        pasta_servidor = ws.obter_pasta_servidor_celular()
        caminho_comp = ws.obter_caminho_compilado()
        assert caminho_comp == pasta_servidor / "meu_croqui_headless"
        assert pasta_servidor.is_dir()

        caminho_ret, msgs, db_mod = ws.processar_renomeacao_e_compilacao(
            "meu_croqui_headless", "meu_croqui_headless", None
        )
        assert caminho_ret == croqui_dir
        assert msgs == []
        assert db_mod is True
        assert (caminho_comp / "compilado.binarypb").is_file()
        assert not (aresta_db / "generated").exists()
        assert not (aresta_db / "STATUS_CROQUIS.md").exists()

    # Ao sair do context manager, o diretório temporário gerenciado é limpo
    assert not pasta_servidor.exists()


def test_headless_workspace_renomeacao_erro_compilacao_e_diretorio_explicito(
    tmp_path: Path,
) -> None:
    """Valida renomeação de pasta, diretório compilado explícito, SHA Git e propagação de erros."""
    aresta_db = tmp_path / "aresta_db"
    croqui_dir = aresta_db / "database" / "croqui_antigo"
    _criar_croqui_valido(croqui_dir, "croqui_novo")

    subprocess.run(["git", "init"], cwd=str(aresta_db), check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "teste@aresta.local"],
        cwd=str(aresta_db),
        check=True,
    )
    subprocess.run(["git", "config", "user.name", "Teste"], cwd=str(aresta_db), check=True)
    subprocess.run(["git", "add", "."], cwd=str(aresta_db), check=True)
    subprocess.run(
        ["git", "commit", "-m", "Inicial"],
        cwd=str(aresta_db),
        check=True,
        capture_output=True,
    )

    dir_comp_explicito = tmp_path / "saida_compilada_custom"
    ws = HeadlessWorkspace(croqui_dir, diretorio_compilado=dir_comp_explicito)
    assert len(ws.obter_commit_base_sha()) == 40
    assert ws.obter_pasta_servidor_celular() == dir_comp_explicito

    novo_caminho, msgs, _ = ws.processar_renomeacao_e_compilacao(
        "croqui_novo", "croqui_antigo", None
    )
    assert novo_caminho == aresta_db / "database" / "croqui_novo"
    assert ws.caminho_raiz == novo_caminho
    assert msgs == []
    assert (dir_comp_explicito / "croqui_novo" / "compilado.binarypb").is_file()

    # fechar() com diretório explícito não apaga o diretório fornecido pelo chamador
    ws.fechar()
    assert dir_comp_explicito.is_dir()

    # Caminho inexistente em obter_commit_base_sha e erro de compilação
    ws_inexistente = HeadlessWorkspace(aresta_db / "database" / "inexistente")
    assert ws_inexistente.obter_commit_base_sha() == ""
    ws_inexistente.fechar()

    croqui_quebrado = aresta_db / "database" / "quebrado"
    croqui_quebrado.mkdir(parents=True)
    (croqui_quebrado / "croqui.yaml").write_text("yaml: [quebrado", encoding="utf-8")
    with HeadlessWorkspace(croqui_quebrado) as ws_err:
        _, msgs_err, mod_err = ws_err.processar_renomeacao_e_compilacao(
            "quebrado", "quebrado", None
        )
        assert mod_err is False
        assert any("Erro" in m for m in msgs_err)


def test_local_repo_workspace_serializa_compilacao_via_lock_fora_do_repo(tmp_path: Path) -> None:
    """Garante que LocalRepoWorkspace serializa compilação em compilacao_local.lock fora do repo Git."""
    import threading
    import time

    from editor.core.instancia_unica import trava_arquivo_operacao

    storage = CaminhosTemp(tmp_path / "appdata")
    aresta_db = tmp_path / "aresta_db"
    croqui_dir = aresta_db / "database" / "croqui_serial"
    _criar_croqui_valido(croqui_dir, "croqui_serial")

    lock_compilacao = storage.obter_diretorio_base() / "compilacao_local.lock"
    eventos: list[str] = []
    lock_adquirido = threading.Event()

    def _segurar_lock_compilacao() -> None:
        with trava_arquivo_operacao(lock_compilacao, timeout_s=5.0):
            eventos.append("lock_inicio")
            lock_adquirido.set()
            time.sleep(0.12)
            eventos.append("lock_fim")

    t = threading.Thread(target=_segurar_lock_compilacao)
    t.start()
    assert lock_adquirido.wait(timeout=1.0)

    ws = LocalRepoWorkspace(croqui_dir, storage=storage)
    ws.processar_renomeacao_e_compilacao("croqui_serial", "croqui_serial", storage)
    eventos.append("compilacao_fim")
    t.join()

    assert eventos == ["lock_inicio", "lock_fim", "compilacao_fim"]
    assert not lock_compilacao.exists()
    assert not list(aresta_db.rglob("*.lock"))


def test_workspace_diferencia_validacao_croqui_de_erro_interno_no_sentry(tmp_path: Path) -> None:
    """Apenas erros genuínos de validação ficam fora do Sentry; bugs internos sempre abrem evento."""
    import os

    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake
    from editor.core.workspace import eh_erro_validacao_compilacao_croqui
    from scripts.deploy_generated import ErroValidacaoCompilacao
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao
    from scripts.preparar_submissao_lib import ErroValidacaoCroqui

    # Classificação estritamente tipada (sem heurística de substring)
    assert eh_erro_validacao_compilacao_croqui(ErroValidacaoCroqui("PNG")) is True
    assert eh_erro_validacao_compilacao_croqui(ErroValidacaoCompilacao("validação")) is True
    assert (
        eh_erro_validacao_compilacao_croqui(
            RuntimeError("Erro durante a compilação do croqui: KeyError interno")
        )
        is False
    )
    assert (
        eh_erro_validacao_compilacao_croqui(
            RuntimeError("Ocorreram 1 erros durante o deploy: ext_metadados")
        )
        is False
    )

    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte) is True
    try:
        storage = CaminhosTemp(tmp_path / "appdata")

        # 1. ExperimentalWorkspace com erro genuíno de validação (PNG) -> 0 eventos Sentry
        raiz_png = storage.obter_caminho_croquis_experimentais() / "exp_png"
        (raiz_png / "database").mkdir(parents=True)
        (raiz_png / "database" / "croqui.yaml").write_text(
            f"uid: {gerar_uid()}\n"
            "id: exp_png\n"
            "nome: PNG\n"
            "caminho_thumbnail: imagens/capa.png\n"
            f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
            encoding="utf-8",
        )
        ws_exp_png = ExperimentalWorkspace(raiz_png)
        _, msgs_png, _ = ws_exp_png.processar_renomeacao_e_compilacao("exp_png", "exp_png", storage)
        assert any("PNG" in m for m in msgs_png)
        assert len(transporte.eventos) == 0

        # 2. ExperimentalWorkspace com erro interno (Shadow State) -> 1 evento Sentry
        raiz_bug = storage.obter_caminho_croquis_experimentais() / "exp_bug"
        (raiz_bug / "database").mkdir(parents=True)
        (raiz_bug / "database" / "croqui.yaml").write_text(
            f"uid: {gerar_uid()}\n"
            "id: exp_bug\n"
            "nome: Bug\n"
            "ext_metadados:\n  vazou: true\n"
            f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
            encoding="utf-8",
        )
        ws_exp_bug = ExperimentalWorkspace(raiz_bug)
        _, msgs_bug, _ = ws_exp_bug.processar_renomeacao_e_compilacao("exp_bug", "exp_bug", storage)
        assert any("Erro" in m for m in msgs_bug)
        assert len(transporte.eventos) == 1

        # 3. LocalRepoWorkspace: PNG -> 0 novos eventos; Shadow State -> +1 evento
        aresta_db = tmp_path / "aresta_db"
        local_png = aresta_db / "database" / "local_png"
        local_png.mkdir(parents=True)
        (local_png / "croqui.yaml").write_text(
            f"uid: {gerar_uid()}\n"
            "id: local_png\n"
            "nome: Local PNG\n"
            "caminho_thumbnail: imagens/capa.png\n"
            f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
            encoding="utf-8",
        )
        ws_loc_png = LocalRepoWorkspace(local_png, storage=storage)
        ws_loc_png.processar_renomeacao_e_compilacao("local_png", "local_png", storage)
        assert len(transporte.eventos) == 1

        local_bug = aresta_db / "database" / "local_bug"
        local_bug.mkdir(parents=True)
        (local_bug / "croqui.yaml").write_text(
            f"uid: {gerar_uid()}\n"
            "id: local_bug\n"
            "nome: Local Bug\n"
            "ext_metadados:\n  vazou: true\n"
            f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
            encoding="utf-8",
        )
        ws_loc_bug = LocalRepoWorkspace(local_bug, storage=storage)
        ws_loc_bug.processar_renomeacao_e_compilacao("local_bug", "local_bug", storage)
        assert len(transporte.eventos) == 2

        # 4. HeadlessWorkspace: PNG -> 0 novos eventos; Shadow State -> +1 evento
        with HeadlessWorkspace(local_png) as ws_hl_png:
            ws_hl_png.processar_renomeacao_e_compilacao("local_png", "local_png", None)
        assert len(transporte.eventos) == 2

        with HeadlessWorkspace(local_bug) as ws_hl_bug:
            ws_hl_bug.processar_renomeacao_e_compilacao("local_bug", "local_bug", None)
        assert len(transporte.eventos) == 3
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import gc
import logging
import os
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pygit2

from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
from editor.core.flags_experimentais import FlagsExperimentais
from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
from editor.core.servico_submissao import ResultadoSubmissao, StatusSincronizacao
from editor.core.servico_submissao_fake import ServicoSubmissaoFake
from editor.core.servidor_celular_fake import ServidorCelularFake
from editor.core.storage import GerenciadorCaminhos
from editor.core.sync import (
    ErroSincronizacaoGit,
    GerenciadorSincronizacao,
    ResultadoCompatibilidadeBase,
)
from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
from editor.core.telemetria_fake import TransporteSentryFake
from editor.core.traducoes_croqui import (
    EntradaTraducao,
    SidecarTraducao,
    calcular_hash_origem,
)
from editor.core.worker import (
    TarefaCarregamentoCroqui,
    TarefaDadosConexao,
    TarefaInicializacao,
    TarefaPreVerificacaoPublicacao,
    TarefaPublicacao,
    TarefaResolucaoConflitoPR,
    TarefaSalvamento,
    TarefaSincronizacaoPR,
)
from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao
from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
from scripts.deploy_generated import (
    ErroValidacaoCompilacao,
    obter_contexto_memoria_deploy,
    persistir_contexto_memoria_no_disco,
)
from scripts.gerenciar_uids_lib import gerar_uid
from scripts.migrador import obter_ultima_versao_migracao


class _SincronizadorGitFake:
    """Dublê determinístico em memória para GerenciadorSincronizacao em testes."""

    def __init__(
        self,
        *,
        erro_fetch: Exception | None = None,
        erro_clonar: Exception | None = None,
    ) -> None:
        self.erro_fetch = erro_fetch
        self.erro_clonar = erro_clonar
        self.remotes_configurados = 0
        self.chamadas_fetch = 0
        self.chamadas_checkout = 0
        self.chamadas_clone = 0
        self.chamadas_garantir_base = 0
        self.ultimos_usar_origin: list[bool] = []

    def obter_url_clone(self) -> str:
        return "https://github.com/aresta-climb/aresta_db.git"

    def obter_sha_main_se_compativel(self, versao_editor: int) -> str | None:
        _ = versao_editor
        return "sha_anterior"

    def clonar(
        self,
        url: str,
        progresso_callback: Any = None,
        fazer_checkout: bool = True,
    ) -> None:
        _ = (url, fazer_checkout)
        self.chamadas_clone += 1
        if progresso_callback:
            progresso_callback(50)
        if self.erro_clonar is not None:
            raise self.erro_clonar

    def configurar_remotes(self) -> None:
        self.remotes_configurados += 1

    def fazer_fetch(self, progresso_callback: Any = None) -> None:
        self.chamadas_fetch += 1
        if progresso_callback:
            progresso_callback(100)
        if self.erro_fetch is not None:
            raise self.erro_fetch

    def fazer_checkout_main_upstream(self) -> None:
        self.chamadas_checkout += 1

    def garantir_base_compativel(
        self,
        versao_editor: int,
        *,
        sha_anterior_compativel: str | None = None,
        cliente_commits_github: Any = None,
        usar_origin: bool = True,
    ) -> ResultadoCompatibilidadeBase:
        _ = (sha_anterior_compativel, cliente_commits_github)
        self.chamadas_garantir_base += 1
        self.ultimos_usar_origin.append(usar_origin)
        return ResultadoCompatibilidadeBase(
            compativel=True,
            origem="main" if usar_origin else "base_local_preservada",
            versao_editor=versao_editor,
            versao_repo=versao_editor,
            commit_sha="sha_main",
        )


class _ServicoSubmissaoAtualizacaoSemUrl(ServicoSubmissaoFake):
    """Subclasse local que retorna pr_url=None ao atualizar branch existente."""

    def submeter_sugestao(
        self,
        caminho_database_croqui: Path,
        id_croqui: str,
        titulo: str,
        descricao: str,
        sessao: SessaoUsuario,
        branch_existente: str | None = None,
        callback_progresso: Callable[[int, str], None] | None = None,
        commit_base_sha: str | None = None,
    ) -> ResultadoSubmissao:
        resultado = super().submeter_sugestao(
            caminho_database_croqui=caminho_database_croqui,
            id_croqui=id_croqui,
            titulo=titulo,
            descricao=descricao,
            sessao=sessao,
            branch_existente=branch_existente,
            callback_progresso=callback_progresso,
            commit_base_sha=commit_base_sha,
        )
        if branch_existente is not None and not resultado.sem_alteracoes:
            return ResultadoSubmissao(
                sucesso=resultado.sucesso,
                pr_number=None,
                pr_url=None,
                nome_branch=resultado.nome_branch,
                mensagem="Atualizado",
                houve_auto_merge=resultado.houve_auto_merge,
                commit_base_sha_atualizado=resultado.commit_base_sha_atualizado,
            )
        return resultado


class _WorkspaceSalvamentoFake:
    """Workspace em memória/disco temporário para testar TarefaSalvamento sem mocks."""

    def __init__(
        self,
        retorno: tuple[Any, ...] | None = None,
        erro: BaseException | None = None,
        ao_processar: Callable[[str, str, Any], tuple[Any, ...]] | None = None,
    ) -> None:
        self._retorno = retorno
        self._erro = erro
        self._ao_processar = ao_processar
        self.chamadas: list[tuple[str, str, Any]] = []

    def processar_renomeacao_e_compilacao(
        self, novo_id: str, id_atual: str, storage: Any
    ) -> tuple[Any, ...]:
        self.chamadas.append((novo_id, id_atual, storage))
        if self._erro is not None:
            raise self._erro
        if self._ao_processar is not None:
            return self._ao_processar(novo_id, id_atual, storage)
        assert self._retorno is not None
        return self._retorno


class _HandlerLogMemoria(logging.Handler):
    """Handler real de logging para inspecionar registros emitidos durante testes."""

    def __init__(self) -> None:
        super().__init__()
        self.registros: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.registros.append(record)


@contextmanager
def _telemetria_fake() -> Iterator[TransporteSentryFake]:
    """Inicializa telemetria com TransporteSentryFake e restaura ambiente ao final."""
    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
    try:
        yield transporte
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior


def _preparar_storage_com_repo(
    tmp_path: Path, subpasta: str, *, criar_repo: bool = True
) -> GerenciadorCaminhos:
    storage = GerenciadorCaminhos(diretorio_base=tmp_path / subpasta)
    storage.inicializar_diretorios()
    if criar_repo:
        pasta_repo = storage.obter_caminho_base_repo()
        pasta_repo.mkdir(parents=True, exist_ok=True)
        (pasta_repo / "README.md").write_text("ok", encoding="utf-8")
    return storage


def _criar_storage_loja_sync(
    tmp_path: Path, subpasta: str = "appdata"
) -> tuple[GerenciadorCaminhos, AdaptadorPlataformaFake, _SincronizadorGitFake]:
    storage = _preparar_storage_com_repo(tmp_path, subpasta, criar_repo=True)
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path / f"loja_{subpasta}")
    return storage, loja, _SincronizadorGitFake()


def _criar_sessao_autenticada_fake(
    *,
    email: str = "autor@arestaclimb.com",
    nome_autor: str = "Renato Autor",
    token_github: str | None = None,
    exclusao_agendada_em: str | None = None,
    idioma_preferido: str | None = "pt",
) -> tuple[ClienteAuthSupabaseFake, GerenciadorSessaoFake, SessaoUsuario]:
    fake = ClienteAuthSupabaseFake(
        nome_autor_inicial=nome_autor,
        exclusao_agendada_inicial=exclusao_agendada_em,
        idioma_preferido_inicial=idioma_preferido,
    )
    dados = fake.verificar_codigo_otp(email, "123456")
    uid = str(dados["user"]["id"])
    perfil = fake.perfis_por_user_id[uid]
    sessao = SessaoUsuario(
        email=email,
        nome_completo=nome_autor,
        jwt_supabase=str(dados["access_token"]),
        token_atualizacao=str(dados["refresh_token"]),
        token_github=token_github,
        user_id=uid,
        autor_id_publico=str(perfil["autor_id_publico"]),
        exclusao_agendada_em=exclusao_agendada_em,
    )
    return fake, GerenciadorSessaoFake(sessao_inicial=sessao), sessao


def test_tarefa_publicacao_nova_pr(tmp_path: Path) -> None:
    """Testa o fluxo de publicação de uma nova PR com sucesso via ServicoSubmissaoFake."""
    storage = _preparar_storage_com_repo(tmp_path, "pub_nova")
    caminho_database = tmp_path / "exp_teste" / "database"
    caminho_database.mkdir(parents=True)
    (caminho_database / "croqui.yaml").write_text("id: teste\nnome: Novo\n", encoding="utf-8")

    sessao = SessaoUsuario(
        email="autor@teste.com",
        nome_completo="Autor Teste",
        jwt_supabase="jwt_123",
        token_atualizacao="ref_123",
    )
    servico = ServicoSubmissaoFake(caminho_repo_base=storage.obter_caminho_base_repo())

    tarefa = TarefaPublicacao(
        sessao=sessao,
        storage=storage,
        caminho_database_croqui=caminho_database,
        id_croqui="teste",
        dados_pr={"titulo": "Meu Titulo", "descricao": "Minha Descricao"},
        modo_atualizacao=False,
        servico_submissao=servico,
    )

    sucessos: list[tuple[str, str, str]] = []
    avisos: list[str] = []
    erros: list[str] = []
    progressos: list[int] = []
    status_msgs: list[str] = []
    tarefa.sucesso.connect(lambda u, b, o: sucessos.append((u, b, o)))
    tarefa.aviso.connect(avisos.append)
    tarefa.erro.connect(erros.append)
    tarefa.progresso.connect(progressos.append)
    tarefa.status.connect(status_msgs.append)

    tarefa.run()

    assert len(servico.submissoes_registradas) == 1
    registro = servico.submissoes_registradas[0]
    assert registro["titulo"] == "Meu Titulo"
    assert registro["descricao"] == "Minha Descricao"
    assert registro["autor"] == "Autor Teste"
    assert registro["id_croqui"] == "teste"
    assert sucessos == [("http://127.0.0.1/pull/1", "edicao-teste-0001", "aresta-climb")]
    assert avisos == []
    assert erros == []
    assert 5 in progressos and 100 in progressos
    assert "Iniciando publicação..." in status_msgs


def test_tarefa_publicacao_modo_atualizacao(tmp_path: Path) -> None:
    """Testa o fluxo de atualização de uma PR existente emitindo 'atualizado' quando pr_url é None."""
    storage = _preparar_storage_com_repo(tmp_path, "pub_upd")
    caminho_database = tmp_path / "exp_upd" / "database"
    caminho_database.mkdir(parents=True)
    (caminho_database / "croqui.yaml").write_text("id: teste\nnome: Editado\n", encoding="utf-8")

    sessao = SessaoUsuario(
        email="autor@teste.com",
        nome_completo="Autor Teste",
        jwt_supabase="jwt_123",
        token_atualizacao="ref_123",
    )
    servico = _ServicoSubmissaoAtualizacaoSemUrl(
        caminho_repo_base=storage.obter_caminho_base_repo()
    )

    tarefa = TarefaPublicacao(
        sessao=sessao,
        storage=storage,
        caminho_database_croqui=caminho_database,
        id_croqui="teste",
        dados_pr=None,
        modo_atualizacao=True,
        pr_branch="sugestao-teste-existente",
        servico_submissao=servico,
    )

    sucessos: list[tuple[str, str, str]] = []
    tarefa.sucesso.connect(lambda u, b, o: sucessos.append((u, b, o)))
    tarefa.run()

    assert servico.submissoes_registradas[0]["branch"] == "sugestao-teste-existente"
    assert sucessos == [("atualizado", "sugestao-teste-existente", "aresta-climb")]


def test_tarefa_publicacao_sem_alteracoes(tmp_path: Path) -> None:
    """Quando o croqui no workspace é idêntico à base, emite aviso e não emite sucesso."""
    storage = _preparar_storage_com_repo(tmp_path, "pub_sem_alt")
    pasta_base_croqui = storage.obter_caminho_base_repo() / "database" / "teste"
    pasta_base_croqui.mkdir(parents=True)
    (pasta_base_croqui / "croqui.yaml").write_text("id: teste\nnome: Igual\n", encoding="utf-8")

    caminho_database = tmp_path / "exp_igual" / "database"
    caminho_database.mkdir(parents=True)
    (caminho_database / "croqui.yaml").write_text("id: teste\nnome: Igual\n", encoding="utf-8")

    sessao = SessaoUsuario(
        email="autor@teste.com",
        nome_completo="Autor Teste",
        jwt_supabase="jwt_123",
        token_atualizacao="ref_123",
    )
    servico = ServicoSubmissaoFake(caminho_repo_base=storage.obter_caminho_base_repo())

    tarefa = TarefaPublicacao(
        sessao=sessao,
        storage=storage,
        caminho_database_croqui=caminho_database,
        id_croqui="teste",
        servico_submissao=servico,
    )

    avisos: list[str] = []
    sucessos: list[tuple[str, str, str]] = []
    tarefa.aviso.connect(avisos.append)
    tarefa.sucesso.connect(lambda u, b, o: sucessos.append((u, b, o)))
    tarefa.run()

    assert len(avisos) == 1
    assert "Nenhuma alteração" in avisos[0]
    assert sucessos == []


def test_tarefa_publicacao_erro_emite_sinal_e_registra_telemetria(tmp_path: Path) -> None:
    """Testa emissão de sinal de erro, logging crítico e telemetria Sentry em caso de exceção."""
    from editor.core.registro_log import logger

    caminho_db = tmp_path / "db"
    caminho_db.mkdir()
    sessao = SessaoUsuario(
        email="dev@arestaclimb.com",
        nome_completo="Dev Aresta",
        jwt_supabase="jwt_valido",
        token_atualizacao="ref_valido",
    )
    servico_fake = ServicoSubmissaoFake(caminho_repo_base=tmp_path)
    servico_fake.configurar_falha_proxima_chamada("Falha de rede")

    handler = _HandlerLogMemoria()
    logger.addHandler(handler)
    try:
        with _telemetria_fake() as transporte:
            tarefa = TarefaPublicacao(
                sessao=sessao,
                caminho_database_croqui=caminho_db,
                id_croqui="teste",
                servico_submissao=servico_fake,
            )
            erros_emitidos: list[str] = []
            tarefa.erro.connect(erros_emitidos.append)
            tarefa.run()
    finally:
        logger.removeHandler(handler)

    assert erros_emitidos == ["Falha de rede"]
    criticos = [r for r in handler.registros if r.levelno == logging.CRITICAL]
    assert len(criticos) == 1
    assert "teste" in criticos[0].getMessage()
    assert any(
        e.get("tags", {}).get("etapa_falha") == "execucao_tarefa_publicacao"
        and e.get("tags", {}).get("categoria_erro") == "inesperado"
        and e.get("tags", {}).get("id_croqui") == "teste"
        for e in transporte.eventos
    )


def test_tarefa_inicializacao_detecta_atualizacao_store(tmp_path: Path) -> None:
    """Quando a Store tem atualização, TarefaInicializacao emite atualizacao_disponivel e interrompe."""
    storage = _preparar_storage_com_repo(tmp_path, "store_update")
    res = ResultadoAtualizacao(
        status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL, versao_disponivel="1.5.0.0"
    )
    loja = AdaptadorPlataformaFake(
        diretorio_dados=tmp_path / "loja_update",
        resultado_atualizacao_inicial=res,
    )
    fake_auth, ger_sessao, _sessao = _criar_sessao_autenticada_fake()
    sync_fake = _SincronizadorGitFake()

    tarefa = TarefaInicializacao(
        "test_client",
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_fake,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    atualizacoes: list[ResultadoAtualizacao] = []
    sucessos: list[bool] = []
    tarefa.atualizacao_disponivel.connect(atualizacoes.append)
    tarefa.sucesso.connect(lambda: sucessos.append(True))

    tarefa.run()

    assert atualizacoes == [res]
    assert sucessos == []
    assert sync_fake.chamadas_fetch == 0


def test_tarefa_inicializacao_bypass_fora_da_store(tmp_path: Path) -> None:
    """Quando fora da Store (NAO_APLICAVEL), TarefaInicializacao segue normalmente."""
    storage = _preparar_storage_com_repo(tmp_path, "bypass_store")
    loja = AdaptadorPlataformaFake(
        diretorio_dados=tmp_path / "loja_bypass",
        resultado_atualizacao_inicial=ResultadoAtualizacao(
            status=StatusAtualizacao.NAO_APLICAVEL, mensagem="Bypass ativo"
        ),
    )
    fake_auth, ger_sessao, _sessao = _criar_sessao_autenticada_fake(token_github="fake_token")
    sync_fake = _SincronizadorGitFake()

    tarefa = TarefaInicializacao(
        "test_client",
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_fake,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    atualizacoes: list[object] = []
    sucessos: list[bool] = []
    tarefa.atualizacao_disponivel.connect(atualizacoes.append)
    tarefa.sucesso.connect(lambda: sucessos.append(True))

    tarefa.run()

    assert atualizacoes == []
    assert sucessos == [True]
    assert sync_fake.chamadas_fetch == 1


def test_tarefa_inicializacao_com_sessao_supabase_valida(tmp_path: Path) -> None:
    """Valida que TarefaInicializacao utiliza SessaoUsuario válida do Supabase Auth e verifica perfil."""
    storage, loja, sync_fake = _criar_storage_loja_sync(tmp_path, "sessao_valida")
    fake_auth, ger_sessao, sessao = _criar_sessao_autenticada_fake(idioma_preferido=None)

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_fake,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))

    tarefa.run()

    assert sucessos == [True]
    assert tarefa.sessao_usuario is not None
    assert tarefa.sessao_usuario.nome_completo == "Renato Autor"
    assert fake_auth.chamadas_sincronizar_idioma == [(sessao.user_id, "pt")]


def test_tarefa_inicializacao_bloqueia_e_aborta_quando_login_cancelado(tmp_path: Path) -> None:
    """Valida que TarefaInicializacao para a execução se o login for cancelado na UI."""
    storage, loja, _sync_fake = _criar_storage_loja_sync(tmp_path, "login_cancelado")
    fake_auth = ClienteAuthSupabaseFake()
    ger_sessao = GerenciadorSessaoFake(sessao_inicial=None)

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    erros: list[str] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.erro.connect(erros.append)
    tarefa.solicitar_login_ui.connect(lambda: tarefa.definir_sessao_concluida(None))

    tarefa.run()

    assert sucessos == []
    assert erros == ["Autenticação necessária para utilizar o Aresta Editor."]


def test_tarefa_inicializacao_falha_fetch_com_base_existente_continua_offline(
    tmp_path: Path,
) -> None:
    """Quando o repositório já existe e o fetch falha, emite aviso e continua em modo offline."""
    storage = _preparar_storage_com_repo(tmp_path, "fetch_offline")
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja_off")
    fake_auth, ger_sessao, _sessao = _criar_sessao_autenticada_fake(token_github="fake_token")
    sync_fake = _SincronizadorGitFake(erro_fetch=ErroSincronizacaoGit("Tempo limite esgotado..."))

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_fake,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    erros: list[str] = []
    mensagens_status: list[str] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.erro.connect(erros.append)
    tarefa.status.connect(mensagens_status.append)

    tarefa.run()

    assert sync_fake.remotes_configurados == 1
    assert sync_fake.chamadas_fetch == 1
    assert sync_fake.chamadas_checkout == 0
    assert erros == []
    assert sucessos == [True]
    assert any("offline" in msg.lower() for msg in mensagens_status)


def test_tarefa_inicializacao_falha_clone_base_limpa_emite_erro_critico(tmp_path: Path) -> None:
    """Quando o repositório ainda não existe no disco e o clone falha, emite erro crítico."""
    storage = _preparar_storage_com_repo(tmp_path, "clone_erro", criar_repo=False)
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja_clone")
    fake_auth, ger_sessao, _sessao = _criar_sessao_autenticada_fake()
    sync_fake = _SincronizadorGitFake(erro_clonar=ErroSincronizacaoGit("Falha ao clonar repo"))

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_fake,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    erros: list[str] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.erro.connect(erros.append)

    tarefa.run()

    assert sync_fake.chamadas_clone == 1
    assert erros == ["Falha ao clonar repo"]
    assert sucessos == []


def test_tarefa_inicializacao_etapa_cofre_sucesso(tmp_path: Path) -> None:
    """Valida que TarefaInicializacao executa etapa de inicialização do cofre aos 15%."""
    storage, loja, sync_fake = _criar_storage_loja_sync(tmp_path, "cofre_ok")
    fake_auth, ger_sessao, _sessao = _criar_sessao_autenticada_fake()

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_fake,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.001,
        pre_aquecer_modulos=False,
    )
    progressos: list[int] = []
    status_msgs: list[str] = []
    sucessos: list[bool] = []
    tarefa.progresso.connect(progressos.append)
    tarefa.status.connect(status_msgs.append)
    tarefa.sucesso.connect(lambda: sucessos.append(True))

    tarefa.run()

    assert 15 in progressos
    assert "Acessando cofre de senhas do aplicativo..." in status_msgs
    assert sucessos == [True]


def test_tarefa_inicializacao_etapa_cofre_falha_ou_cancelado(tmp_path: Path) -> None:
    """Valida que falha ou cancelamento no cofre prossegue sem travar a inicialização."""
    storage, loja, sync_fake = _criar_storage_loja_sync(tmp_path, "cofre_falha")
    fake_auth, _ger, sessao = _criar_sessao_autenticada_fake()
    ger_sessao = GerenciadorSessaoFake(sessao_inicial=sessao, cofre_ativo=False)

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_fake,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.001,
        pre_aquecer_modulos=False,
    )
    progressos: list[int] = []
    status_msgs: list[str] = []
    sucessos: list[bool] = []
    tarefa.progresso.connect(progressos.append)
    tarefa.status.connect(status_msgs.append)
    tarefa.sucesso.connect(lambda: sucessos.append(True))

    tarefa.run()

    assert 15 in progressos
    assert "Acessando cofre de senhas do aplicativo..." in status_msgs
    assert sucessos == [True]


def test_tarefa_dados_conexao_emite_dados_completos(tmp_path: Path) -> None:
    """Valida que TarefaDadosConexao usa código existente e emite URL, QR PNG e código formatado."""
    servidor = ServidorCelularFake(tmp_path, codigo_sessao="f0zbudvq")
    servidor.iniciar()

    concluidos: list[tuple[str, bytes, str]] = []
    erros: list[str] = []
    tarefa = TarefaDadosConexao(servidor, intervalo_espera_porta=0.0, max_tentativas_porta=2)
    tarefa.concluido.connect(lambda u, q, c: concluidos.append((u, q, c)))
    tarefa.erro.connect(erros.append)

    tarefa.run()

    assert erros == []
    assert len(concluidos) == 1
    url, qr_bytes, codigo = concluidos[0]
    assert url == "http://127.0.0.1:8765/f0zbudvq"
    assert qr_bytes.startswith(b"\x89PNG")
    assert codigo == "f0zb-udvq"


def test_tarefa_dados_conexao_solicitar_parada_interrompe_execucao(tmp_path: Path) -> None:
    """Valida cancelamento cooperativo antes do loop, antes de concluir e durante falha."""
    # 1. Cancelamento prévio antes do bind da porta
    servidor = ServidorCelularFake(tmp_path)
    emissoes: list[tuple[str, bytes, str]] = []
    tarefa = TarefaDadosConexao(servidor, intervalo_espera_porta=0.0, max_tentativas_porta=2)
    tarefa.concluido.connect(lambda u, q, c: emissoes.append((u, q, c)))
    tarefa.solicitar_parada()
    tarefa.run()
    assert emissoes == []

    # 2. Cancelamento durante gerar_qr_code suprime sinal concluido
    class _ServidorCancelaNoQr(ServidorCelularFake):
        def __init__(self, pasta: Path, ao_gerar: Callable[[], None]) -> None:
            super().__init__(pasta)
            self._ao_gerar = ao_gerar

        def gerar_qr_code(self, conteudo: str) -> bytes:
            self._ao_gerar()
            return super().gerar_qr_code(conteudo)

    concluidos_qr: list[str] = []
    srv_qr = _ServidorCancelaNoQr(tmp_path, lambda: tarefa_qr.solicitar_parada())
    srv_qr.iniciar()
    tarefa_qr = TarefaDadosConexao(srv_qr, intervalo_espera_porta=0.0, max_tentativas_porta=2)
    tarefa_qr.concluido.connect(lambda u, _q, _c: concluidos_qr.append(u))
    tarefa_qr.run()
    assert concluidos_qr == []

    # 3. Cancelamento durante erro suprime sinal erro
    class _ServidorCancelaNoErro(ServidorCelularFake):
        def __init__(self, pasta: Path, ao_errar: Callable[[], None]) -> None:
            super().__init__(pasta)
            self._ao_errar = ao_errar

        def obter_url_previa_canonica(self) -> str:
            self._ao_errar()
            raise RuntimeError("Erro durante parada")

    erros_parada: list[str] = []
    srv_err = _ServidorCancelaNoErro(tmp_path, lambda: tarefa_err.solicitar_parada())
    srv_err.iniciar()
    tarefa_err = TarefaDadosConexao(srv_err, intervalo_espera_porta=0.0, max_tentativas_porta=2)
    tarefa_err.erro.connect(erros_parada.append)
    tarefa_err.run()
    assert erros_parada == []


def test_tarefa_dados_conexao_emite_erro_quando_obter_url_previa_falha(tmp_path: Path) -> None:
    """Valida que TarefaDadosConexao emite sinal erro quando obter_url_previa_canonica falha."""
    servidor = ServidorCelularFake(
        tmp_path,
        erro_previa=RuntimeError("Não foi possível iniciar sessão de prévia."),
    )
    servidor.iniciar()

    erros_recebidos: list[str] = []
    concluidos: list[str] = []

    tarefa = TarefaDadosConexao(servidor, intervalo_espera_porta=0.0, max_tentativas_porta=2)
    tarefa.erro.connect(erros_recebidos.append)
    tarefa.concluido.connect(lambda u, _q, _c: concluidos.append(u))

    tarefa.run()

    assert concluidos == []
    assert len(erros_recebidos) == 1
    assert "sessão de prévia" in erros_recebidos[0]


def test_tarefa_dados_conexao_emite_erro_quando_porta_nao_alocada(tmp_path: Path) -> None:
    """Valida que TarefaDadosConexao emite erro se o servidor não alocar porta após as tentativas."""
    servidor = ServidorCelularFake(tmp_path)
    erros_recebidos: list[str] = []

    tarefa = TarefaDadosConexao(servidor, intervalo_espera_porta=0.0, max_tentativas_porta=2)
    tarefa.erro.connect(erros_recebidos.append)

    tarefa.run()

    assert len(erros_recebidos) == 1
    assert "servidor" in erros_recebidos[0].lower()


def test_tarefa_dados_conexao_solicita_sessao_quando_codigo_ausente(tmp_path: Path) -> None:
    """Valida que TarefaDadosConexao chama solicitar_sessao_servidor quando codigo_sessao é None."""
    servidor = ServidorCelularFake(tmp_path)
    servidor.codigo_sessao = None
    servidor.iniciar()

    concluidos: list[tuple[str, str]] = []
    tarefa = TarefaDadosConexao(servidor, intervalo_espera_porta=0.0, max_tentativas_porta=2)
    tarefa.concluido.connect(lambda u, _q, c: concluidos.append((u, c)))

    tarefa.run()

    assert len(concluidos) == 1
    assert concluidos[0][1] == "abcd-2345"


def test_tarefa_salvamento_sucesso(tmp_path: Path) -> None:
    """Valida que TarefaSalvamento salva croqui.yaml, processa compilação e emite sucesso."""
    caminho_db = tmp_path / "db"
    caminho_db.mkdir()
    compilado_dir = tmp_path / "compilado"
    ws = _WorkspaceSalvamentoFake(retorno=(compilado_dir, []))

    tarefa = TarefaSalvamento(
        workspace=ws,
        storage=None,
        caminho_db=caminho_db,
        croqui_data={"id": "teste", "nome": "Teste"},
        novo_id="teste",
        id_atual="teste",
        undo_index=3,
    )
    sucessos: list[tuple[Any, ...]] = []
    erros: list[tuple[str, str]] = []
    tarefa.sucesso.connect(lambda *args: sucessos.append(args))
    tarefa.erro.connect(lambda msg, tb: erros.append((msg, tb)))

    tarefa.run()

    assert ws.chamadas == [("teste", "teste", None)]
    assert sucessos == [(compilado_dir, [], False, 3, False)]
    assert erros == []
    assert (caminho_db / "croqui.yaml").is_file()


def test_tarefa_salvamento_sucesso_com_database_modificado(tmp_path: Path) -> None:
    """Valida que TarefaSalvamento propaga database_modificado=True quando reportado pelo workspace."""
    caminho_db = tmp_path / "db"
    caminho_db.mkdir()
    compilado_dir = tmp_path / "compilado"
    ws = _WorkspaceSalvamentoFake(retorno=(compilado_dir, ["Aviso"], True))

    tarefa = TarefaSalvamento(
        workspace=ws,
        storage=None,
        caminho_db=caminho_db,
        croqui_data={"id": "teste", "nome": "Teste"},
        novo_id="teste",
        id_atual="teste",
        undo_index=3,
    )
    sucessos: list[tuple[Any, ...]] = []
    erros: list[tuple[str, str]] = []
    tarefa.sucesso.connect(lambda *args: sucessos.append(args))
    tarefa.erro.connect(lambda msg, tb: erros.append((msg, tb)))

    tarefa.run()

    assert sucessos == [(compilado_dir, ["Aviso"], False, 3, True)]
    assert erros == []


def test_tarefa_salvamento_erro_envia_sentry_e_emite_sinal(tmp_path: Path) -> None:
    """Valida que falhas reais de I/O em TarefaSalvamento são enviadas ao Sentry e emitem erro."""
    caminho_db = tmp_path / "db"
    caminho_db.mkdir()
    # Colisão de diretório no lugar do arquivo força OSError real no disco (Windows e Linux)
    (caminho_db / "croqui.yaml").mkdir()
    ws = _WorkspaceSalvamentoFake(retorno=(caminho_db, [], False))

    tarefa = TarefaSalvamento(
        workspace=ws,
        storage=None,
        caminho_db=caminho_db,
        croqui_data={"id": "teste"},
        novo_id="teste",
        id_atual="teste",
        undo_index=1,
    )
    sucessos: list[tuple[Any, ...]] = []
    erros: list[tuple[str, str]] = []
    tarefa.sucesso.connect(lambda *args: sucessos.append(args))
    tarefa.erro.connect(lambda msg, tb: erros.append((msg, tb)))

    with _telemetria_fake() as transporte:
        tarefa.run()

    assert sucessos == []
    assert len(erros) == 1
    assert erros[0][0]
    assert "croqui.yaml" in erros[0][1] or "OSError" in erros[0][1] or "Error" in erros[0][1]
    assert any(
        e.get("tags", {}).get("etapa_falha") == "tarefa_salvamento" for e in transporte.eventos
    )


def test_tarefa_salvamento_com_erros_de_compilacao_emite_sucesso(tmp_path: Path) -> None:
    """Valida que TarefaSalvamento emite sucesso com a lista de erros retornada pela compilação."""
    caminho_db = tmp_path / "db"
    caminho_db.mkdir()
    compilado_dir = tmp_path / "compilado"
    erros_compilacao = ["Erro: campo nome obrigatório", "Aviso: ID duplicado"]
    ws = _WorkspaceSalvamentoFake(retorno=(compilado_dir, erros_compilacao, False))

    tarefa = TarefaSalvamento(
        workspace=ws,
        storage=None,
        caminho_db=caminho_db,
        croqui_data={"id": "teste", "nome": "Teste"},
        novo_id="teste",
        id_atual="teste",
        undo_index=3,
    )
    sucessos: list[tuple[Any, ...]] = []
    erros: list[tuple[str, str]] = []
    tarefa.sucesso.connect(lambda *args: sucessos.append(args))
    tarefa.erro.connect(lambda msg, tb: erros.append((msg, tb)))

    tarefa.run()

    assert sucessos == [(compilado_dir, erros_compilacao, False, 3, False)]
    assert erros == []


def test_tarefa_salvamento_persiste_e_remove_traducoes_em_background(tmp_path: Path) -> None:
    """TarefaSalvamento persiste e remove i18n/*.yaml na thread de background."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir(parents=True)
    uid_c = "CrqWrkTrad0001"
    h = calcular_hash_origem("Resumo")
    sidecar_en = SidecarTraducao(
        idioma="en",
        entidades={
            uid_c: {
                "resumo": EntradaTraducao(texto="Summary bg", hash_origem=h, origem="humano"),
            }
        },
    )
    ws = _WorkspaceSalvamentoFake(retorno=(pasta_db.parent, [], False))

    resultados: list[tuple[Any, ...]] = []
    tarefa = TarefaSalvamento(
        workspace=ws,
        storage=None,
        caminho_db=pasta_db,
        croqui_data={"uid": uid_c, "id": "br_mg_wrk", "nome": "Worker Trad"},
        novo_id="br_mg_wrk",
        id_atual="br_mg_wrk",
        undo_index=1,
        traducoes_salvar={"en": sidecar_en},
        traducoes_remover=set(),
    )
    tarefa.sucesso.connect(lambda *args: resultados.append(args))
    tarefa.run()

    assert len(resultados) == 1
    assert (pasta_db / "i18n" / "en.yaml").is_file()

    tarefa_rem = TarefaSalvamento(
        workspace=ws,
        storage=None,
        caminho_db=pasta_db,
        croqui_data={"uid": uid_c, "id": "br_mg_wrk", "nome": "Worker Trad"},
        novo_id="br_mg_wrk",
        id_atual="br_mg_wrk",
        undo_index=2,
        traducoes_salvar={},
        traducoes_remover={"en"},
    )
    tarefa_rem.run()
    assert not (pasta_db / "i18n").exists()


def test_tarefa_salvamento_excecao_compilacao_emite_sucesso_com_mensagem_erro(
    tmp_path: Path,
) -> None:
    """Se a compilação levantar exceção inesperada, preserva o salvamento físico e emite sucesso com erro."""
    caminho_db = tmp_path / "db"
    caminho_db.mkdir()
    ws = _WorkspaceSalvamentoFake(erro=RuntimeError("Falha inesperada no deploy"))

    tarefa = TarefaSalvamento(
        workspace=ws,
        storage=None,
        caminho_db=caminho_db,
        croqui_data={"id": "teste", "nome": "Teste"},
        novo_id="teste",
        id_atual="teste",
        undo_index=5,
    )
    sucessos: list[tuple[Any, ...]] = []
    erros: list[tuple[str, str]] = []
    tarefa.sucesso.connect(lambda *args: sucessos.append(args))
    tarefa.erro.connect(lambda msg, tb: erros.append((msg, tb)))

    tarefa.run()

    assert len(sucessos) == 1
    assert any("Falha inesperada no deploy" in str(msg) for msg in sucessos[0][1])
    assert erros == []
    assert (caminho_db / "croqui.yaml").is_file()


def test_tarefa_salvamento_protege_contra_base_exception(tmp_path: Path) -> None:
    """Valida que BaseException (SystemExit) é capturada e reportada ao Sentry sem matar o Qt."""
    caminho_db = tmp_path / "db"
    caminho_db.mkdir()
    ws = _WorkspaceSalvamentoFake(erro=SystemExit(1))

    tarefa = TarefaSalvamento(
        workspace=ws,
        storage=None,
        caminho_db=caminho_db,
        croqui_data={"id": "teste"},
        novo_id="teste",
        id_atual="teste",
        undo_index=1,
    )
    sucessos: list[tuple[Any, ...]] = []
    erros: list[tuple[str, str]] = []
    tarefa.sucesso.connect(lambda *args: sucessos.append(args))
    tarefa.erro.connect(lambda msg, tb: erros.append((msg, tb)))

    with _telemetria_fake() as transporte:
        tarefa.run()

    assert sucessos == []
    assert len(erros) == 1
    assert any(
        e.get("tags", {}).get("etapa_falha") == "tarefa_salvamento" for e in transporte.eventos
    )


def test_tarefa_salvamento_grava_croqui_yaml_com_spdx_e_copyright(tmp_path: Path) -> None:
    """Valida que TarefaSalvamento salva croqui.yaml em LF com SPDX, Copyright e bloco multilinha."""
    caminho_db = tmp_path / "croqui_teste"
    caminho_db.mkdir()
    ws = _WorkspaceSalvamentoFake(retorno=(tmp_path, []))

    tarefa = TarefaSalvamento(
        workspace=ws,
        storage=None,
        caminho_db=caminho_db,
        croqui_data={
            "id": "08",
            "nome": "Croqui Teste",
            "descricao": "Linha 1\n\nLinha 2",
        },
        novo_id="08",
        id_atual="08",
        undo_index=1,
    )
    sucessos: list[tuple[Any, ...]] = []
    erros: list[tuple[str, str]] = []
    tarefa.sucesso.connect(lambda *args: sucessos.append(args))
    tarefa.erro.connect(lambda msg, tb: erros.append((msg, tb)))

    tarefa.run()

    assert erros == []
    assert len(sucessos) == 1
    yaml_salvo = caminho_db / "croqui.yaml"
    assert yaml_salvo.exists()
    raw_bytes = yaml_salvo.read_bytes()
    assert b"\r\n" not in raw_bytes
    conteudo = raw_bytes.decode("utf-8")
    linhas = conteudo.splitlines()
    assert len(linhas) >= 2
    assert linhas[0].strip() == "# SPDX-License-Identifier: ODbL-1.0"
    assert linhas[1].strip() == "# Copyright (C) 2026 Aresta Climb Contributors"
    assert "id: '08'" in conteudo
    assert "descricao: |-\n  Linha 1\n\n  Linha 2" in conteudo


def test_tarefa_salvamento_propaga_cache_md_e_cobre_persistencia_e_renomeacao(
    tmp_path: Path,
) -> None:
    """Valida contexto em RAM para deploy, persistência antecipada e renomeação parcial."""
    caminho_db = tmp_path / "old_id"
    caminho_db.mkdir()
    caminho_renomeado = tmp_path / "new_id"
    contextos_observados: list[tuple[Any, Any]] = []

    def _renomear(novo_id: str, id_atual: str, storage: Any) -> tuple[Any, ...]:
        _ = (novo_id, id_atual, storage)
        ctx_antigo = obter_contexto_memoria_deploy(caminho_db)
        ctx_novo = obter_contexto_memoria_deploy(caminho_renomeado)
        contextos_observados.append((ctx_antigo, ctx_novo))
        shutil.move(str(caminho_db), str(caminho_renomeado))
        return (caminho_renomeado, [], False)

    tarefa = TarefaSalvamento(
        workspace=_WorkspaceSalvamentoFake(ao_processar=_renomear),
        storage=None,
        caminho_db=caminho_db,
        croqui_data={"id": "new_id", "nome": "Croqui Novo"},
        novo_id="new_id",
        id_atual="old_id",
        undo_index=2,
        cache_md={"setor_a.md": ({"uid": "setr1234567890", "nome": "Setor A"}, "Corpo A")},
        corpos_brutos_md={"setor_a.md": "Corpo A\n"},
    )
    sucessos: list[tuple[Any, ...]] = []
    erros: list[tuple[str, str]] = []
    tarefa.sucesso.connect(lambda *args: sucessos.append(args))
    tarefa.erro.connect(lambda msg, tb: erros.append((msg, tb)))

    tarefa.run()

    assert erros == []
    assert len(contextos_observados) == 1
    ctx_antigo, ctx_novo = contextos_observados[0]
    assert ctx_antigo is not None
    assert ctx_antigo is ctx_novo
    assert (caminho_renomeado / "croqui.yaml").is_file()
    assert (caminho_renomeado / "setor_a.md").is_file()
    assert (caminho_renomeado / "setor_a.md").read_text(encoding="utf-8").endswith("---\nCorpo A\n")
    assert sucessos == [(caminho_renomeado, [], True, 2, False)]

    # 2. Quando workspace já persistiu no disco durante compilação, não reescreve no final
    pasta_ja = tmp_path / "ja_persistido"
    pasta_ja.mkdir()

    def _persistir_durante(_n: str, _a: str, _s: Any) -> tuple[Any, ...]:
        ctx = obter_contexto_memoria_deploy(pasta_ja)
        assert ctx is not None
        persistir_contexto_memoria_no_disco(pasta_ja, ctx)
        assert ctx.persistido_no_disco is True
        return (pasta_ja, [], False)

    t_ja = TarefaSalvamento(
        workspace=_WorkspaceSalvamentoFake(ao_processar=_persistir_durante),
        storage=None,
        caminho_db=pasta_ja,
        croqui_data={"id": "ja_persistido", "nome": "Já Persistido"},
        novo_id="ja_persistido",
        id_atual="ja_persistido",
        undo_index=3,
    )
    ok_ja: list[tuple[Any, ...]] = []
    t_ja.sucesso.connect(lambda *args: ok_ja.append(args))
    t_ja.run()
    assert len(ok_ja) == 1
    assert (pasta_ja / "croqui.yaml").is_file()

    # 3. Renomeação solicitada, mas pasta renomeada não chegou a ser criada -> persiste no caminho original
    pasta_orig = tmp_path / "id_origem"
    pasta_orig.mkdir()
    t_sem_mover = TarefaSalvamento(
        workspace=_WorkspaceSalvamentoFake(retorno=(pasta_orig, [], False)),
        storage=None,
        caminho_db=pasta_orig,
        croqui_data={"id": "id_destino_ausente", "nome": "Sem Mover"},
        novo_id="id_destino_ausente",
        id_atual="id_origem",
        undo_index=4,
    )
    ok_sem: list[tuple[Any, ...]] = []
    t_sem_mover.sucesso.connect(lambda *args: ok_sem.append(args))
    t_sem_mover.run()
    assert len(ok_sem) == 1
    assert (pasta_orig / "croqui.yaml").is_file()


def test_tarefa_sincronizacao_pr_sucesso(tmp_path: Path) -> None:
    """Testa que TarefaSincronizacaoPR emite sucesso ao mesclar alterações remotas."""
    servico = ServicoSubmissaoFake(caminho_repo_base=tmp_path)
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.MESCLADO,
        mensagem="Alterações remotas mescladas.",
    )
    caminho_db = tmp_path / "croqui"

    tarefa = TarefaSincronizacaoPR(
        servico_submissao=servico,
        id_croqui="bau",
        nome_branch="edicao-bau-1234",
        caminho_database_croqui=caminho_db,
    )
    sucessos: list[Any] = []
    conflitos: list[Any] = []
    avisos: list[str] = []
    erros: list[str] = []
    progressos: list[str] = []
    tarefa.sucesso.connect(sucessos.append)
    tarefa.conflito.connect(conflitos.append)
    tarefa.aviso.connect(avisos.append)
    tarefa.erro.connect(erros.append)
    tarefa.progresso.connect(progressos.append)

    tarefa.run()

    assert servico.sincronizacoes_registradas == [
        {"id_croqui": "bau", "nome_branch": "edicao-bau-1234", "commit_base_sha": None}
    ]
    assert len(sucessos) == 1
    assert sucessos[0].status == StatusSincronizacao.MESCLADO
    assert progressos == ["Buscando atualizações remotas..."]
    assert conflitos == []
    assert avisos == []
    assert erros == []


def test_tarefa_sincronizacao_pr_aviso_quando_atualizado(tmp_path: Path) -> None:
    """Testa que TarefaSincronizacaoPR emite aviso se já estiver atualizado."""
    servico = ServicoSubmissaoFake(caminho_repo_base=tmp_path)
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.ATUALIZADO,
        mensagem="Já está atualizado.",
    )
    tarefa = TarefaSincronizacaoPR(
        servico_submissao=servico,
        id_croqui="bau",
        nome_branch="edicao-bau-1234",
        caminho_database_croqui=tmp_path / "croqui",
    )
    sucessos: list[Any] = []
    conflitos: list[Any] = []
    avisos: list[str] = []
    erros: list[str] = []
    tarefa.sucesso.connect(sucessos.append)
    tarefa.conflito.connect(conflitos.append)
    tarefa.aviso.connect(avisos.append)
    tarefa.erro.connect(erros.append)

    tarefa.run()

    assert avisos == ["Já está atualizado."]
    assert sucessos == []
    assert conflitos == []
    assert erros == []


def test_tarefa_sincronizacao_pr_conflito(tmp_path: Path) -> None:
    """Testa que TarefaSincronizacaoPR emite conflito com os arquivos conflitantes."""
    servico = ServicoSubmissaoFake(caminho_repo_base=tmp_path)
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.CONFLITO,
        arquivos_conflito=["database/bau/croqui.yaml"],
        mensagem="Conflito detectado.",
    )
    tarefa = TarefaSincronizacaoPR(
        servico_submissao=servico,
        id_croqui="bau",
        nome_branch="edicao-bau-1234",
        caminho_database_croqui=tmp_path / "croqui",
    )
    sucessos: list[Any] = []
    conflitos: list[Any] = []
    avisos: list[str] = []
    erros: list[str] = []
    tarefa.sucesso.connect(sucessos.append)
    tarefa.conflito.connect(conflitos.append)
    tarefa.aviso.connect(avisos.append)
    tarefa.erro.connect(erros.append)

    tarefa.run()

    assert len(conflitos) == 1
    assert conflitos[0].arquivos_conflito == ["database/bau/croqui.yaml"]
    assert sucessos == []
    assert avisos == []
    assert erros == []


def test_tarefa_sincronizacao_pr_erro_excecao(tmp_path: Path) -> None:
    """Testa que TarefaSincronizacaoPR captura exceções e emite erro."""
    servico = ServicoSubmissaoFake(caminho_repo_base=tmp_path)
    servico.configurar_falha_proxima_chamada("Erro de conexão de rede")

    tarefa = TarefaSincronizacaoPR(
        servico_submissao=servico,
        id_croqui="bau",
        nome_branch="edicao-bau-1234",
        caminho_database_croqui=tmp_path / "croqui",
    )
    sucessos: list[Any] = []
    conflitos: list[Any] = []
    avisos: list[str] = []
    erros: list[str] = []
    tarefa.sucesso.connect(sucessos.append)
    tarefa.conflito.connect(conflitos.append)
    tarefa.aviso.connect(avisos.append)
    tarefa.erro.connect(erros.append)

    tarefa.run()

    assert len(erros) == 1
    assert "Erro de conexão de rede" in erros[0]
    assert sucessos == []
    assert conflitos == []
    assert avisos == []


def test_tarefa_sincronizacao_pr_emite_schema_incompativel_e_repassa_commit_base_sha(
    tmp_path: Path,
) -> None:
    """TarefaSincronizacaoPR emite schema_incompativel e repassa commit_base_sha ao serviço."""
    servico = ServicoSubmissaoFake(caminho_repo_base=tmp_path)
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.SCHEMA_INCOMPATIVEL,
        mensagem="Migração 99 incompatível",
    )
    tarefa = TarefaSincronizacaoPR(
        servico_submissao=servico,
        id_croqui="bau",
        nome_branch="edicao-bau-1234",
        caminho_database_croqui=tmp_path / "db",
        commit_base_sha="a" * 40,
    )
    incompativeis: list[Any] = []
    tarefa.schema_incompativel.connect(incompativeis.append)
    tarefa.run()

    assert len(incompativeis) == 1
    assert incompativeis[0].status == StatusSincronizacao.SCHEMA_INCOMPATIVEL
    assert servico.sincronizacoes_registradas[0]["commit_base_sha"] == "a" * 40


def test_tarefa_publicacao_repassa_commit_base_sha_e_expoe_houve_auto_merge(
    tmp_path: Path,
) -> None:
    """TarefaPublicacao repassa commit_base_sha e expõe houve_auto_merge e commit_base_sha_atualizado."""
    db = tmp_path / "db"
    db.mkdir()
    (db / "croqui.yaml").write_text("id: bau\n", encoding="utf-8")
    servico = ServicoSubmissaoFake(caminho_repo_base=tmp_path)
    servico.configurar_proximo_auto_merge(
        houve_auto_merge=True, commit_base_sha_atualizado="b" * 40
    )
    sessao = SessaoUsuario(
        email="a@a.com",
        nome_completo="Autor",
        jwt_supabase="jwt_ok",
        token_atualizacao="ref_ok",
    )
    tarefa = TarefaPublicacao(
        caminho_database_croqui=db,
        id_croqui="bau",
        dados_pr={"titulo": "T", "descricao": "D"},
        sessao=sessao,
        servico_submissao=servico,
        commit_base_sha="a" * 40,
    )
    sucessos: list[tuple[str, str, str]] = []
    tarefa.sucesso.connect(lambda u, b, o: sucessos.append((u, b, o)))
    tarefa.run()

    assert len(sucessos) == 1
    assert tarefa.houve_auto_merge is True
    assert tarefa.commit_base_sha_atualizado == "b" * 40
    assert servico.submissoes_registradas[0]["commit_base_sha"] == "a" * 40


def test_tarefa_pre_verificacao_publicacao_fechada_aberta_sem_servico_e_erro_sentry(
    tmp_path: Path,
) -> None:
    """TarefaPreVerificacaoPublicacao trata PR fechada, aberta, sem serviço e reporta falha ao Sentry."""
    servico = ServicoSubmissaoFake(caminho_repo_base=tmp_path)

    # 1. PR fechada -> não chama sincronizar_pr_remota
    res_fechada: list[Any] = []
    t_fechada = TarefaPreVerificacaoPublicacao(
        verificador_pr_aberta=lambda _u: False,
        servico_submissao=servico,
        id_croqui="bau",
        pr_branch="edicao-bau-1",
        pr_url="https://github.com/aresta-climb/aresta_db/pull/1",
        caminho_database_croqui=tmp_path / "db",
    )
    t_fechada.concluido.connect(res_fechada.append)
    t_fechada.run()
    assert len(res_fechada) == 1
    assert res_fechada[0].pr_aberto is False
    assert servico.sincronizacoes_registradas == []

    # 2. PR aberta sem servico_submissao -> conclui com resultado_sync=None
    res_sem_srv: list[Any] = []
    t_sem_srv = TarefaPreVerificacaoPublicacao(
        verificador_pr_aberta=lambda _u: True,
        servico_submissao=None,
        id_croqui="bau",
        pr_branch="edicao-bau-1",
        pr_url="https://github.com/aresta-climb/aresta_db/pull/1",
        caminho_database_croqui=None,
    )
    t_sem_srv.concluido.connect(res_sem_srv.append)
    t_sem_srv.run()
    assert len(res_sem_srv) == 1
    assert res_sem_srv[0].pr_aberto is True
    assert res_sem_srv[0].resultado_sync is None

    # 3. PR aberta -> sincroniza e retorna resultado_sync
    servico.configurar_proxima_sincronizacao(StatusSincronizacao.MESCLADO)
    res_aberta: list[Any] = []
    t_aberta = TarefaPreVerificacaoPublicacao(
        verificador_pr_aberta=lambda _u: True,
        servico_submissao=servico,
        id_croqui="bau",
        pr_branch="edicao-bau-1",
        pr_url="https://github.com/aresta-climb/aresta_db/pull/1",
        caminho_database_croqui=tmp_path / "db",
        commit_base_sha="c" * 40,
    )
    t_aberta.concluido.connect(res_aberta.append)
    t_aberta.run()
    assert res_aberta[0].pr_aberto is True
    assert res_aberta[0].resultado_sync.status == StatusSincronizacao.MESCLADO
    assert servico.sincronizacoes_registradas[0]["commit_base_sha"] == "c" * 40

    # 4. Falha na sincronização -> captura no Sentry e emite erro
    servico.configurar_falha_proxima_chamada("Falha remota simulada")
    erros: list[str] = []
    with _telemetria_fake() as transporte:
        t_err = TarefaPreVerificacaoPublicacao(
            verificador_pr_aberta=lambda _u: True,
            servico_submissao=servico,
            id_croqui="bau",
            pr_branch="edicao-bau-1",
            pr_url="",
            caminho_database_croqui=tmp_path / "db",
        )
        t_err.erro.connect(erros.append)
        t_err.run()

    assert erros == ["Falha remota simulada"]
    assert any(
        e.get("tags", {}).get("etapa_falha") == "pre_verificacao_publicacao"
        for e in transporte.eventos
    )


def test_tarefa_resolucao_conflito_pr_sucesso_e_erro_sentry(tmp_path: Path) -> None:
    """TarefaResolucaoConflitoPR executa resolver_conflito_pr em background e reporta erros ao Sentry."""
    servico = ServicoSubmissaoFake(caminho_repo_base=tmp_path)
    sucessos: list[Any] = []
    t_ok = TarefaResolucaoConflitoPR(
        servico_submissao=servico,
        id_croqui="bau",
        nome_branch="edicao-bau-1",
        caminho_database_croqui=tmp_path / "db",
        manter_local=True,
        commit_base_sha="d" * 40,
    )
    t_ok.sucesso.connect(sucessos.append)
    t_ok.run()
    assert len(sucessos) == 1
    assert sucessos[0].status == StatusSincronizacao.MESCLADO
    assert servico.conflitos_resolvidos == [("bau", "edicao-bau-1", True)]

    servico.configurar_falha_proxima_chamada("Erro ao mesclar")
    erros: list[str] = []
    with _telemetria_fake() as transporte:
        t_err = TarefaResolucaoConflitoPR(
            servico_submissao=servico,
            id_croqui="bau",
            nome_branch="edicao-bau-1",
            caminho_database_croqui=tmp_path / "db",
            manter_local=False,
        )
        t_err.erro.connect(erros.append)
        t_err.run()

    assert erros == ["Erro ao mesclar"]
    assert any(
        e.get("tags", {}).get("etapa_falha") == "tarefa_resolucao_conflito_pr"
        for e in transporte.eventos
    )


def test_tarefa_inicializacao_aceita_dependencias_injetadas_no_construtor(tmp_path: Path) -> None:
    """Valida injeção de dependências no construtor e pré-aquecimento de módulos da UI."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "injecao_ctor")
    auth_cli, sessao_mgr, _sessao = _criar_sessao_autenticada_fake(
        email="caos@arestaclimb.com",
        nome_autor="Robô Caótico",
    )

    tarefa = TarefaInicializacao(
        id_cliente="cli_caos",
        storage=storage,
        gerenciador_sessao=sessao_mgr,
        cliente_auth=auth_cli,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
    )
    sucesso_emitido: list[bool] = []
    tarefa.sucesso.connect(lambda: sucesso_emitido.append(True))
    tarefa.run()

    assert sync_git.remotes_configurados == 1
    assert sync_git.chamadas_fetch == 1
    assert sync_git.chamadas_garantir_base == 1
    assert sucesso_emitido == [True]


def test_tarefa_inicializacao_modo_local_sem_sincronizar_git_valida_sessao_e_renova_token(
    tmp_path: Path,
) -> None:
    """Valida que sincronizar_git=False autentica/renova sessão no Supabase sem loja nem sync Git."""

    class _StorageLocal:
        def __init__(self, raiz: Path) -> None:
            self.raiz = raiz
            self.inicializado = False

        def inicializar_diretorios(self) -> None:
            self.inicializado = True

        def obter_caminho_base_repo(self) -> Path:
            raise AssertionError("Não deve consultar repositório base quando sincronizar_git=False")

    class _LojaProibida:
        def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
            raise AssertionError("Não deve verificar loja quando sincronizar_git=False")

    cliente_auth = ClienteAuthSupabaseFake(nome_autor_inicial="Autor Local")
    dados = cliente_auth.verificar_codigo_otp("local@arestaclimb.com", "123456")
    uid = str(dados["user"]["id"])
    sessao_expirada = SessaoUsuario(
        email="local@arestaclimb.com",
        nome_completo="Autor Local",
        jwt_supabase=str(dados["access_token"]),
        token_atualizacao=str(dados["refresh_token"]),
        user_id=uid,
    )
    gerenciador_sessao = GerenciadorSessaoFake(sessao_inicial=sessao_expirada)
    cliente_auth.configurar_falha_proxima_chamada(
        "JWT expirado", codigo_status=401, metodo="obter_usuario_atual"
    )

    storage = _StorageLocal(tmp_path)
    tarefa = TarefaInicializacao(
        storage=storage,  # type: ignore[arg-type]
        gerenciador_sessao=gerenciador_sessao,
        cliente_auth=cliente_auth,
        servico_loja=_LojaProibida(),  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        sincronizar_git=False,
        pre_aquecer_modulos=False,
    )

    sucesso_emitido: list[bool] = []
    tarefa.sucesso.connect(lambda: sucesso_emitido.append(True))
    tarefa.run()

    assert storage.inicializado is True
    assert sucesso_emitido == [True]
    assert tarefa.sessao_usuario is not None
    assert tarefa.sessao_usuario.jwt_supabase == "jwt_fake_2"
    sessao_salva = gerenciador_sessao.obter_sessao()
    assert sessao_salva is not None
    assert sessao_salva.jwt_supabase == "jwt_fake_2"


def test_tarefa_inicializacao_preserva_campos_quando_renovacao_e_perfil_sao_minimos(
    tmp_path: Path,
) -> None:
    """Quando renovar_sessao não inclui user e perfil retorna dict mínimo, preserva dados locais."""

    class _AuthMinimo(ClienteAuthSupabaseFake):
        def renovar_sessao(self, token_atualizacao: str) -> dict[str, Any]:
            dados = super().renovar_sessao(token_atualizacao)
            dados.pop("user", None)
            return dados

        def consultar_perfil_publico(self, jwt: str, user_id: str) -> dict[str, Any] | None:
            _ = (jwt, user_id)
            return {"idioma_preferido": "pt"}

    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "perfil_minimo")
    auth = _AuthMinimo(nome_autor_inicial="Autor Minimo")
    dados = auth.verificar_codigo_otp("min@arestaclimb.com", "123456")
    uid = str(dados["user"]["id"])
    sessao = SessaoUsuario(
        email="min@arestaclimb.com",
        nome_completo="Nome Local Preservado",
        jwt_supabase=str(dados["access_token"]),
        token_atualizacao=str(dados["refresh_token"]),
        user_id=uid,
        autor_id_publico="autor-local",
    )
    auth.configurar_falha_proxima_chamada(
        "JWT expirado", codigo_status=401, metodo="obter_usuario_atual"
    )
    ger = GerenciadorSessaoFake(sessao_inicial=sessao)

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger,
        cliente_auth=auth,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.run()

    assert sucessos == [True]
    assert tarefa.sessao_usuario is not None
    assert tarefa.sessao_usuario.user_id == uid
    assert tarefa.sessao_usuario.nome_completo == "Nome Local Preservado"
    assert tarefa.sessao_usuario.autor_id_publico == "autor-local"


def test_tarefa_inicializacao_modo_local_solicita_login_quando_renovacao_falha(
    tmp_path: Path,
) -> None:
    """Quando validação e renovação falham no modo local, solicita login na UI e conclui após autenticar."""
    storage = _preparar_storage_com_repo(tmp_path, "modo_local_login", criar_repo=False)
    sessao_invalida = SessaoUsuario(
        email="invalido@arestaclimb.com",
        nome_completo="Invalido",
        jwt_supabase="jwt_invalido",
        token_atualizacao="refresh_invalido",
        user_id="uuid-invalido",
    )
    gerenciador_sessao = GerenciadorSessaoFake(sessao_inicial=sessao_invalida)
    cliente_auth = ClienteAuthSupabaseFake(nome_autor_inicial="Novo Escalador")
    dados_novos = cliente_auth.verificar_codigo_otp("novo@arestaclimb.com", "123456")
    uid_novo = str(dados_novos["user"]["id"])
    perfil_novo = cliente_auth.perfis_por_user_id[uid_novo]
    nova_sessao = SessaoUsuario(
        email="novo@arestaclimb.com",
        nome_completo="Novo Escalador",
        jwt_supabase=str(dados_novos["access_token"]),
        token_atualizacao=str(dados_novos["refresh_token"]),
        user_id=uid_novo,
        autor_id_publico=str(perfil_novo["autor_id_publico"]),
    )

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=gerenciador_sessao,
        cliente_auth=cliente_auth,
        intervalo_espera_cofre=0.0,
        sincronizar_git=False,
        pre_aquecer_modulos=False,
    )
    tarefa.solicitar_login_ui.connect(lambda: tarefa.definir_sessao_concluida(nova_sessao))

    sucesso_emitido: list[bool] = []
    tarefa.sucesso.connect(lambda: sucesso_emitido.append(True))
    tarefa.run()

    assert sucesso_emitido == [True]
    assert tarefa.sessao_usuario is not None
    assert tarefa.sessao_usuario.email == "novo@arestaclimb.com"
    assert tarefa.sessao_usuario.user_id == uid_novo


def test_tarefa_publicacao_falha_explicitamente_sem_sessao_autenticada(tmp_path: Path) -> None:
    """Sem sessão autenticada válida, TarefaPublicacao falha explicitamente sem sessão anônima."""
    caminho_db = tmp_path / "db"
    caminho_db.mkdir()
    servico_fake = ServicoSubmissaoFake(caminho_repo_base=tmp_path)
    erros: list[str] = []
    sucessos: list[tuple[str, str, str]] = []

    tarefa = TarefaPublicacao(
        sessao=None,
        gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=None),
        caminho_database_croqui=caminho_db,
        id_croqui="teste",
        servico_submissao=servico_fake,
    )
    tarefa.erro.connect(erros.append)
    tarefa.sucesso.connect(lambda u, b, o: sucessos.append((u, b, o)))
    tarefa.run()

    assert tarefa.sessao is None
    assert len(erros) == 1
    assert "Autenticação necessária" in erros[0]
    assert sucessos == []
    assert servico_fake.submissoes_registradas == []

    erros_sem_jwt: list[str] = []
    sessao_sem_jwt = SessaoUsuario(
        email="dev@arestaclimb.com",
        nome_completo="Dev",
        jwt_supabase="",
        token_atualizacao="",
    )
    tarefa_sem_jwt = TarefaPublicacao(
        sessao=sessao_sem_jwt,
        caminho_database_croqui=caminho_db,
        id_croqui="teste",
        servico_submissao=servico_fake,
    )
    tarefa_sem_jwt.erro.connect(erros_sem_jwt.append)
    tarefa_sem_jwt.run()
    assert len(erros_sem_jwt) == 1
    assert "Autenticação necessária" in erros_sem_jwt[0]


def test_tarefa_publicacao_callback_progresso_e_validacao_caminho_ausente(tmp_path: Path) -> None:
    """Valida emissão de erro quando caminho_database_croqui é None e repasse do callback_progresso."""
    sessao = SessaoUsuario(
        email="dev@arestaclimb.com",
        nome_completo="Dev Aresta",
        jwt_supabase="jwt_valido",
        token_atualizacao="ref_valido",
    )
    erros: list[str] = []
    tarefa_sem_caminho = TarefaPublicacao(
        sessao=sessao,
        caminho_database_croqui=None,
        id_croqui="teste",
    )
    tarefa_sem_caminho.erro.connect(erros.append)
    tarefa_sem_caminho.run()
    assert len(erros) == 1
    assert "Caminho do banco de dados" in erros[0]

    caminho_db = tmp_path / "db"
    caminho_db.mkdir()
    (caminho_db / "croqui.yaml").write_text("id: teste\n", encoding="utf-8")
    servico_fake = ServicoSubmissaoFake(caminho_repo_base=tmp_path / "repo")
    progressos: list[tuple[int, str]] = []
    tarefa_prog = TarefaPublicacao(
        sessao=sessao,
        caminho_database_croqui=caminho_db,
        id_croqui="teste",
        servico_submissao=servico_fake,
    )
    tarefa_prog.progresso.connect(lambda p: progressos.append((p, "")))
    tarefa_prog.status.connect(lambda s: progressos.append((-1, s)))
    tarefa_prog.run()
    assert (50, "") in progressos
    assert (-1, "Verificando arquivos modificados...") in progressos


def test_tarefa_inicializacao_pre_carrega_pacote_croqui_local_e_tarefa_carregamento(
    tmp_path: Path,
) -> None:
    """Valida pré-carregamento em background na TarefaInicializacao (modo CLI) e TarefaCarregamentoCroqui."""
    pasta_repo = tmp_path / "aresta_db"
    pasta_croqui = pasta_repo / "database" / "br_mg_local"
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    (pasta_croqui / "croqui.yaml").write_text(
        f"id: br_mg_local\nuid: {gerar_uid()}\nnome: Local CLI\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    cli_auth, ger_sessao, _sessao = _criar_sessao_autenticada_fake(
        email="cli@arestaclimb.com",
        nome_autor="Dev CLI",
    )
    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "dados_app")

    tarefa_init = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=cli_auth,
        intervalo_espera_cofre=0.0,
        sincronizar_git=False,
        caminho_croqui_local=pasta_croqui,
        pre_aquecer_modulos=False,
    )
    mensagens_status: list[str] = []
    tarefa_init.status.connect(mensagens_status.append)
    tarefa_init.run()

    assert tarefa_init.pacote_croqui_inicial is not None
    assert tarefa_init.pacote_croqui_inicial.croqui_data["nome"] == "Local CLI"
    assert any("Carregando dados do croqui" in m for m in mensagens_status)

    pacotes: list[Any] = []
    tarefa_carga = TarefaCarregamentoCroqui(
        pasta_croqui,
        obter_commit_sha=lambda: "sha_teste",
        flags_experimentais=FlagsExperimentais(navegacao=True),
    )
    tarefa_carga.sucesso.connect(pacotes.append)
    tarefa_carga.run()
    assert len(pacotes) == 1
    ids_carga = {
        t.id_tarefa for e in pacotes[0].resultado_qualidade_inicial.etapas for t in e.tarefas
    }
    assert "etapa2_coordenadas_setores" in ids_carga
    assert "etapa2_traducoes_croqui" in ids_carga

    ids_init_padrao = {
        t.id_tarefa
        for e in tarefa_init.pacote_croqui_inicial.resultado_qualidade_inicial.etapas
        for t in e.tarefas
    }
    assert "etapa2_coordenadas_setores" not in ids_init_padrao
    assert "etapa2_traducoes_croqui" in ids_init_padrao

    erros_carga: list[str] = []

    def _falhar_sha() -> str:
        raise RuntimeError("Falha git determinística")

    tarefa_erro = TarefaCarregamentoCroqui(pasta_croqui, obter_commit_sha=_falhar_sha)
    tarefa_erro.erro.connect(erros_carga.append)
    tarefa_erro.run()
    assert len(erros_carga) == 1
    assert "Falha git determinística" in erros_carga[0]


def test_tarefa_salvamento_reporta_erro_interno_compilacao_e_ignora_validacao_no_sentry(
    tmp_path: Path,
) -> None:
    """Valida que TarefaSalvamento envia bug interno ao Sentry mas silencia ErroValidacaoCompilacao."""
    caminho_db = tmp_path / "db"
    caminho_db.mkdir()

    with _telemetria_fake() as transporte:
        tarefa_val = TarefaSalvamento(
            workspace=_WorkspaceSalvamentoFake(erro=ErroValidacaoCompilacao("PNG proibido")),
            storage=None,
            caminho_db=caminho_db,
            croqui_data={"id": "teste", "nome": "Teste"},
            novo_id="teste",
            id_atual="teste",
            undo_index=1,
        )
        tarefa_val.run()
        assert len(transporte.eventos) == 0

        tarefa_bug = TarefaSalvamento(
            workspace=_WorkspaceSalvamentoFake(
                erro=RuntimeError("Erro durante a compilação do croqui: KeyError interno")
            ),
            storage=None,
            caminho_db=caminho_db,
            croqui_data={"id": "teste", "nome": "Teste"},
            novo_id="teste",
            id_atual="teste",
            undo_index=1,
        )
        tarefa_bug.run()
        assert len(transporte.eventos) == 1


def test_tarefa_inicializacao_garante_base_compativel_via_tag_schema_com_repo_real(
    tmp_path: Path,
) -> None:
    """Com repo remoto bare em v11 + tag schema-v10 e editor v10, posiciona base_repo em v10."""
    remoto_bare = tmp_path / "remoto.git"
    pygit2.init_repository(str(remoto_bare), bare=True)
    staging = tmp_path / "staging"
    repo_st = pygit2.init_repository(str(staging), initial_head="main")
    repo_st.remotes.create("origin", str(remoto_bare))

    autor = pygit2.Signature("Bot", "bot@aresta.local")
    (staging / "migracoes").mkdir()
    (staging / "migracoes" / "0010_a.py").write_text("def migrar(p): pass\n", encoding="utf-8")
    repo_st.index.add_all()
    repo_st.index.write()
    oid_v10 = repo_st.create_commit(
        "refs/heads/main", autor, autor, "v10", repo_st.index.write_tree(), []
    )
    repo_st.create_tag("schema-v10", oid_v10, pygit2.enums.ObjectType.COMMIT, autor, "schema v10")
    (staging / "migracoes" / "0011_b.py").write_text("def migrar(p): pass\n", encoding="utf-8")
    repo_st.index.add_all()
    repo_st.index.write()
    repo_st.create_commit(
        "refs/heads/main", autor, autor, "v11", repo_st.index.write_tree(), [oid_v10]
    )
    repo_st.remotes["origin"].push(
        ["refs/heads/main:refs/heads/main", "refs/tags/schema-v10:refs/tags/schema-v10"]
    )

    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "app_data")
    storage.inicializar_diretorios()
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja_tag")
    auth_fake, sessao_fake, _sessao = _criar_sessao_autenticada_fake(
        email="autor@arestaclimb.com",
        nome_autor="Autor Real",
    )

    sync_real = GerenciadorSincronizacao(
        storage.obter_caminho_base_repo(),
        url_upstream=str(remoto_bare),
    )
    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=sessao_fake,
        cliente_auth=auth_fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_real,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        versao_schema_editor=10,
    )
    sucesso: list[bool] = []
    tarefa.sucesso.connect(lambda: sucesso.append(True))
    tarefa.run()

    assert sucesso == [True]
    assert tarefa.resultado_compatibilidade_base is not None
    assert tarefa.resultado_compatibilidade_base.compativel is True
    assert tarefa.resultado_compatibilidade_base.origem == "tag_schema"
    assert tarefa.resultado_compatibilidade_base.commit_sha == str(oid_v10)
    repo_st.free()
    del repo_st
    gc.collect()


def test_telemetria_diferenciada_schema_incompativel_modo_local_vs_experimental(
    tmp_path: Path,
) -> None:
    """Modo Local não reporta ErroSchemaIncompativel ao Sentry; ExperimentalWorkspace reporta."""
    versao_futura = obter_ultima_versao_migracao() + 5
    pasta_croqui = tmp_path / "database" / "croqui_futuro"
    pasta_croqui.mkdir(parents=True)
    (pasta_croqui / "croqui.yaml").write_text(
        f"id: croqui_futuro\nnome: Futuro\nultima_migracao: {versao_futura}\n",
        encoding="utf-8",
    )

    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "app_local")
    storage.inicializar_diretorios()
    auth_fake, sessao_fake, _sessao = _criar_sessao_autenticada_fake(
        email="dev@arestaclimb.com",
        nome_autor="Dev",
    )

    with _telemetria_fake() as transporte:
        erros_local: list[str] = []
        erros_genericos: list[str] = []
        tarefa_local = TarefaInicializacao(
            storage=storage,
            gerenciador_sessao=sessao_fake,
            cliente_auth=auth_fake,
            sincronizar_git=False,
            intervalo_espera_cofre=0.0,
            pre_aquecer_modulos=False,
            caminho_croqui_local=pasta_croqui,
        )
        tarefa_local.schema_incompativel.connect(erros_local.append)
        tarefa_local.erro.connect(erros_genericos.append)
        tarefa_local.run()
        assert len(erros_local) == 1
        assert erros_genericos == []
        assert "Atualize" in erros_local[0]
        assert len(transporte.eventos) == 0

        erros_exp: list[str] = []
        tarefa_exp = TarefaCarregamentoCroqui(pasta_croqui)
        tarefa_exp.erro.connect(erros_exp.append)
        tarefa_exp.run()
        assert len(erros_exp) == 1
        assert "Atualize" in erros_exp[0]
        assert len(transporte.eventos) == 1
        assert (
            transporte.eventos[0].get("tags", {}).get("etapa_falha")
            == "schema_incompativel_experimental"
        )


def test_tarefa_inicializacao_offline_real_em_tmp_path_preserva_base_compativel(
    tmp_path: Path,
) -> None:
    """Com repositório Git real e remoto inacessível, valida base local em modo offline."""
    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "app_offline_real")
    storage.inicializar_diretorios()
    base_repo = storage.obter_caminho_base_repo()

    repo = pygit2.init_repository(str(base_repo), initial_head="main")
    (base_repo / "migracoes").mkdir(parents=True, exist_ok=True)
    (base_repo / "migracoes" / "0010_ok.py").write_text("def migrar(p): pass\n", encoding="utf-8")
    repo.index.add_all()
    repo.index.write()
    autor = pygit2.Signature("Autor", "autor@aresta.local")
    oid_v10 = repo.create_commit(
        "refs/heads/main", autor, autor, "base v10", repo.index.write_tree(), []
    )
    repo.set_head("refs/heads/main")
    repo.remotes.create("origin", str(tmp_path / "remoto_inexistente.git"))
    repo.free()
    del repo
    gc.collect()

    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja_off_real")
    auth_fake, sessao_fake, _sessao = _criar_sessao_autenticada_fake(
        email="autor@arestaclimb.com",
        nome_autor="Autor Offline",
    )
    sync_real = GerenciadorSincronizacao(
        base_repo, url_upstream=str(tmp_path / "remoto_inexistente.git")
    )
    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=sessao_fake,
        cliente_auth=auth_fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_real,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        versao_schema_editor=10,
    )
    sucessos: list[bool] = []
    status_msgs: list[str] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.status.connect(status_msgs.append)
    tarefa.run()

    assert sucessos == [True]
    assert any("offline" in m.lower() for m in status_msgs)
    assert tarefa.resultado_compatibilidade_base is not None
    assert tarefa.resultado_compatibilidade_base.compativel is True
    assert tarefa.resultado_compatibilidade_base.commit_sha == str(oid_v10)


def test_hidrata_exclusao_agendada_persiste_pula_git_e_nao_sincroniza_idioma(
    tmp_path: Path,
) -> None:
    """PEA-0036: hidrata exclusao_agendada_em, persiste no cofre, pula Git e não sincroniza idioma."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_excl")
    data_iso = "2027-01-10T04:15:00Z"
    fake, ger_sessao, sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com",
        nome_autor="Tonico",
        exclusao_agendada_em=None,
        idioma_preferido=None,
    )
    fake.definir_exclusao_agendada(sessao.user_id, data_iso)

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    erros: list[str] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.erro.connect(erros.append)

    tarefa.run()

    assert sucessos == [True]
    assert erros == []
    assert sync_git.chamadas_fetch == 0
    assert fake.chamadas_sincronizar_idioma == []
    assert tarefa.sessao_usuario is not None
    assert tarefa.sessao_usuario.exclusao_agendada_em == data_iso
    salva = ger_sessao.obter_sessao()
    assert salva is not None
    assert salva.exclusao_agendada_em == data_iso


def test_conta_ativa_sem_idioma_sincroniza_pt_via_upsert_canonico(tmp_path: Path) -> None:
    """PEA-0036: conta ativa sem idioma salvo sincroniza idioma_preferido='pt'."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_pt")
    fake, ger_sessao, sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com", nome_autor="Tonico", idioma_preferido=None
    )

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))

    tarefa.run()

    assert sucessos == [True]
    assert sync_git.chamadas_fetch == 1
    assert fake.chamadas_sincronizar_idioma == [(sessao.user_id, "pt")]
    assert fake.perfis_por_user_id[sessao.user_id].get("idioma_preferido") == "pt"


def test_conta_ativa_com_idioma_existente_nao_sobrescreve_idioma(tmp_path: Path) -> None:
    """PEA-0036: conta ativa com idioma já configurado não sobrescreve idioma_preferido."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_en")
    fake, ger_sessao, sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com", nome_autor="Tonico", idioma_preferido="en"
    )

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))

    tarefa.run()

    assert sucessos == [True]
    assert fake.chamadas_sincronizar_idioma == []
    assert fake.perfis_por_user_id[sessao.user_id].get("idioma_preferido") == "en"


def test_erro_http_500_na_leitura_de_perfil_falha_fechado_e_reporta_sentry(
    tmp_path: Path,
) -> None:
    """PEA-0036: erro HTTP 500 ao consultar public.perfis falha fechado e reporta ao Sentry."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_500")
    fake, ger_sessao, _sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com", nome_autor="Tonico"
    )
    fake.configurar_falha_proxima_chamada(
        "Erro 500 PostgREST", codigo_status=500, metodo="consultar_perfil_publico"
    )

    with _telemetria_fake() as transporte:
        tarefa = TarefaInicializacao(
            storage=storage,
            gerenciador_sessao=ger_sessao,
            cliente_auth=fake,
            servico_loja=loja,  # type: ignore[arg-type]
            sincronizador_git=sync_git,  # type: ignore[arg-type]
            intervalo_espera_cofre=0.0,
            pre_aquecer_modulos=False,
        )
        sucessos: list[bool] = []
        erros: list[str] = []
        tarefa.sucesso.connect(lambda: sucessos.append(True))
        tarefa.erro.connect(erros.append)
        tarefa.run()

    assert sucessos == []
    assert len(erros) == 1
    assert sync_git.chamadas_fetch == 0
    assert len(transporte.eventos) == 1


def test_erro_offline_na_consulta_preserva_carencia_em_cache_e_nao_sincroniza_idioma(
    tmp_path: Path,
) -> None:
    """PEA-0036: erro offline em consultar_perfil_publico preserva carência em cache."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_off_perf")
    data_iso = "2027-01-12T04:15:00Z"
    fake, ger_sessao, _sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com",
        nome_autor="Tonico",
        exclusao_agendada_em=data_iso,
        idioma_preferido=None,
    )
    fake.configurar_erro_offline_proxima_chamada("Sem rede", metodo="consultar_perfil_publico")

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    erros: list[str] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.erro.connect(erros.append)
    tarefa.run()

    assert sucessos == [True]
    assert erros == []
    assert sync_git.chamadas_fetch == 0
    assert tarefa.sessao_usuario is not None
    assert tarefa.sessao_usuario.exclusao_agendada_em == data_iso
    assert fake.chamadas_sincronizar_idioma == []


def test_erro_offline_em_obter_usuario_atual_preserva_sessao_em_carencia(tmp_path: Path) -> None:
    """PEA-0036: erro offline em obter_usuario_atual preserva sessão em carência."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_off_usr")
    data_iso = "2027-01-12T04:15:00Z"
    fake, ger_sessao, _sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com",
        nome_autor="Tonico",
        exclusao_agendada_em=data_iso,
    )
    fake.configurar_erro_offline_proxima_chamada("Sem rede", metodo="obter_usuario_atual")

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.run()

    assert sucessos == [True]
    assert sync_git.chamadas_fetch == 0
    assert tarefa.sessao_usuario is not None
    assert tarefa.sessao_usuario.exclusao_agendada_em == data_iso


def test_falha_nao_offline_ao_sincronizar_idioma_reporta_sentry_sem_travar_arranque(
    tmp_path: Path,
) -> None:
    """PEA-0036: erro 500 em sincronizar_idioma_preferido reporta ao Sentry sem abortar arranque."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_idioma_500")
    fake, ger_sessao, _sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com", nome_autor="Tonico", idioma_preferido=None
    )
    fake.configurar_falha_proxima_chamada(
        "Erro 500 upsert idioma",
        codigo_status=500,
        metodo="sincronizar_idioma_preferido",
    )

    with _telemetria_fake() as transporte:
        tarefa = TarefaInicializacao(
            storage=storage,
            gerenciador_sessao=ger_sessao,
            cliente_auth=fake,
            servico_loja=loja,  # type: ignore[arg-type]
            sincronizador_git=sync_git,  # type: ignore[arg-type]
            intervalo_espera_cofre=0.0,
            pre_aquecer_modulos=False,
        )
        sucessos: list[bool] = []
        erros: list[str] = []
        tarefa.sucesso.connect(lambda: sucessos.append(True))
        tarefa.erro.connect(erros.append)
        tarefa.run()

    assert sucessos == [True]
    assert erros == []
    assert sync_git.chamadas_fetch == 1
    assert len(transporte.eventos) == 1


def test_consulta_perfil_401_tenta_renovar_uma_vez_e_conclui_com_novo_jwt(tmp_path: Path) -> None:
    """PEA-0036: 401 em consultar_perfil_publico renova sessão uma vez e conclui com novo JWT."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_401")
    fake, ger_sessao, _sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com", nome_autor="Tonico", idioma_preferido="pt"
    )
    fake.configurar_falha_proxima_chamada(
        "JWT expirado na consulta",
        codigo_status=401,
        metodo="consultar_perfil_publico",
    )

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.run()

    assert sucessos == [True]
    assert tarefa.sessao_usuario is not None
    assert tarefa.sessao_usuario.jwt_supabase == "jwt_fake_2"


def test_recheca_perfil_apos_login_interativo_e_bloqueia_quando_em_carencia(
    tmp_path: Path,
) -> None:
    """PEA-0036: re-checagem pós-login detecta conta em carência no servidor e pula Git."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_pos_login")
    data_iso = "2027-01-15T04:15:00Z"
    fake = ClienteAuthSupabaseFake(
        nome_autor_inicial="Tonico",
        exclusao_agendada_inicial=data_iso,
    )
    dados = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    uid = str(dados["user"]["id"])
    perfil = fake.perfis_por_user_id[uid]
    sessao_login = SessaoUsuario(
        email="tonico@arestaclimb.com",
        nome_completo="Tonico",
        jwt_supabase=str(dados["access_token"]),
        token_atualizacao=str(dados["refresh_token"]),
        user_id=uid,
        autor_id_publico=str(perfil["autor_id_publico"]),
        exclusao_agendada_em=None,
    )

    ger_sessao = GerenciadorSessaoFake(sessao_inicial=None)
    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    tarefa.solicitar_login_ui.connect(lambda: tarefa.definir_sessao_concluida(sessao_login))
    sucessos: list[bool] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.run()

    assert sucessos == [True]
    assert sync_git.chamadas_fetch == 0
    assert tarefa.sessao_usuario is not None
    assert tarefa.sessao_usuario.exclusao_agendada_em == data_iso


def test_obter_usuario_500_e_renovar_sessao_500_falham_fechado(tmp_path: Path) -> None:
    """Erros 500 em obter_usuario_atual e renovar_sessao falham fechado com erro_ja_reportado=True."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_500_auth")
    fake, ger_sessao, _sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com", nome_autor="Tonico"
    )
    fake.configurar_falha_proxima_chamada(
        "Erro 500 auth/user", codigo_status=500, metodo="obter_usuario_atual"
    )
    tarefa1 = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    erros1: list[str] = []
    tarefa1.erro.connect(erros1.append)
    tarefa1.run()
    assert len(erros1) == 1
    assert tarefa1.erro_ja_reportado is True
    assert sync_git.chamadas_fetch == 0

    fake.configurar_falha_proxima_chamada(
        "invalid JWT: token is expired",
        codigo_status=403,
        codigo_erro="bad_jwt",
        metodo="obter_usuario_atual",
    )
    fake.configurar_falha_proxima_chamada(
        "Erro 500 refresh", codigo_status=500, metodo="renovar_sessao"
    )
    tarefa2 = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    erros2: list[str] = []
    tarefa2.erro.connect(erros2.append)
    tarefa2.run()
    assert len(erros2) == 1
    assert tarefa2.erro_ja_reportado is True


def test_conta_bloqueada_editor_purga_sessao_local_sem_abrir_issue_no_sentry(
    tmp_path: Path,
) -> None:
    """
    Quando uma sessão salva pertence a conta que passou a ter editor_bloqueado=True
    (tanto em obter_usuario_atual quanto em renovar_sessao), limpa a sessão local e
    não abre Issue de erro interno no Sentry.
    """
    import os

    from editor.core.cliente_auth_supabase import MENSAGEM_CONTA_BLOQUEADA_EDITOR
    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake

    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
    try:
        storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "editor_bloq_worker")

        # Caso 1: detectado diretamente em obter_usuario_atual
        fake1, ger1, sessao1 = _criar_sessao_autenticada_fake(
            email="moderado1@arestaclimb.com", nome_autor="Moderado 1"
        )
        fake1.definir_bloqueio_editor(sessao1.user_id, True)
        tarefa1 = TarefaInicializacao(
            storage=storage,
            gerenciador_sessao=ger1,
            cliente_auth=fake1,
            servico_loja=loja,  # type: ignore[arg-type]
            sincronizador_git=sync_git,  # type: ignore[arg-type]
            intervalo_espera_cofre=0.0,
            pre_aquecer_modulos=False,
        )
        erros1: list[str] = []
        tarefa1.erro.connect(erros1.append)
        tarefa1.run()
        assert erros1 == [MENSAGEM_CONTA_BLOQUEADA_EDITOR]
        assert tarefa1.erro_ja_reportado is True
        assert ger1.obter_sessao() is None
        assert sync_git.chamadas_fetch == 0

        # Caso 2: JWT expirado (403 bad_jwt) leva a renovar_sessao, que detecta editor_bloqueado
        fake2, ger2, sessao2 = _criar_sessao_autenticada_fake(
            email="moderado2@arestaclimb.com", nome_autor="Moderado 2"
        )
        fake2.configurar_falha_proxima_chamada(
            "invalid JWT: token is expired",
            codigo_status=403,
            codigo_erro="bad_jwt",
            metodo="obter_usuario_atual",
        )
        fake2.definir_bloqueio_editor(sessao2.user_id, True)
        tarefa2 = TarefaInicializacao(
            storage=storage,
            gerenciador_sessao=ger2,
            cliente_auth=fake2,
            servico_loja=loja,  # type: ignore[arg-type]
            sincronizador_git=sync_git,  # type: ignore[arg-type]
            intervalo_espera_cofre=0.0,
            pre_aquecer_modulos=False,
        )
        erros2: list[str] = []
        tarefa2.erro.connect(erros2.append)
        tarefa2.run()
        assert erros2 == [MENSAGEM_CONTA_BLOQUEADA_EDITOR]
        assert tarefa2.erro_ja_reportado is True
        assert ger2.obter_sessao() is None
        assert transporte.eventos == []
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior


def test_jwt_expirado_403_bad_jwt_renova_sessao_e_refresh_403_solicita_relogin(
    tmp_path: Path,
) -> None:
    """
    Regressão da issue #185:
    1. GET /auth/v1/user 403 bad_jwt renova sessão via refresh_token sem erro fatal.
    2. Refresh 403 session_not_found solicita relogin interativo de forma limpa.
    3. PostgREST 403 RLS (42501) em consultar_perfil_publico continua falhando fechado.
    """
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_403")
    fake, ger_sessao, sessao_antiga = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com", nome_autor="Tonico"
    )
    jwt_inicial = sessao_antiga.jwt_supabase

    fake.configurar_falha_proxima_chamada(
        "invalid JWT: unable to parse or verify signature, token has invalid claims: token is expired",
        codigo_status=403,
        codigo_erro="bad_jwt",
        metodo="obter_usuario_atual",
    )
    t_renova = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    erros: list[str] = []
    t_renova.sucesso.connect(lambda: sucessos.append(True))
    t_renova.erro.connect(erros.append)
    t_renova.run()

    assert sucessos == [True]
    assert erros == []
    assert t_renova.sessao_usuario is not None
    assert t_renova.sessao_usuario.jwt_supabase != jwt_inicial

    fake.configurar_falha_proxima_chamada(
        "invalid JWT: token is expired",
        codigo_status=403,
        codigo_erro="bad_jwt",
        metodo="obter_usuario_atual",
    )
    fake.configurar_falha_proxima_chamada(
        "Session from session_id claim in JWT does not exist",
        codigo_status=403,
        codigo_erro="session_not_found",
        metodo="renovar_sessao",
    )
    sessao_nova = t_renova.sessao_usuario
    t_relogin = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    logins_pedidos: list[bool] = []
    sucessos_relogin: list[bool] = []
    erros_relogin: list[str] = []
    t_relogin.solicitar_login_ui.connect(
        lambda: (logins_pedidos.append(True), t_relogin.definir_sessao_concluida(sessao_nova))
    )
    t_relogin.sucesso.connect(lambda: sucessos_relogin.append(True))
    t_relogin.erro.connect(erros_relogin.append)
    t_relogin.run()

    assert logins_pedidos == [True]
    assert sucessos_relogin == [True]
    assert erros_relogin == []

    fake.configurar_falha_proxima_chamada(
        "permission denied for table perfis",
        codigo_status=403,
        codigo_erro="42501",
        metodo="consultar_perfil_publico",
    )
    t_rls = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    erros_rls: list[str] = []
    t_rls.erro.connect(erros_rls.append)
    t_rls.run()
    assert len(erros_rls) == 1
    assert t_rls.erro_ja_reportado is True


def test_renovar_sessao_offline_preserva_carencia_em_cache(tmp_path: Path) -> None:
    """Erro offline durante renovação de token preserva estado em carência em cache."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_ren_off")
    data_iso = "2027-01-16T04:15:00Z"
    fake, ger_sessao, _sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com",
        nome_autor="Tonico",
        exclusao_agendada_em=data_iso,
    )
    fake.configurar_falha_proxima_chamada(
        "JWT expirado", codigo_status=401, metodo="obter_usuario_atual"
    )
    fake.configurar_erro_offline_proxima_chamada("Offline no refresh", metodo="renovar_sessao")

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    sucessos: list[bool] = []
    tarefa.sucesso.connect(lambda: sucessos.append(True))
    tarefa.run()

    assert sucessos == [True]
    assert tarefa.sessao_usuario is not None
    assert tarefa.sessao_usuario.exclusao_agendada_em == data_iso


def test_consulta_perfil_401_cobre_offline_500_e_401_recorrente_na_renovacao(
    tmp_path: Path,
) -> None:
    """Cobre ramificações de 401 na consulta de perfil com refresh offline, 500, 401 recorrente e 400."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_401_matrix")
    data_iso = "2027-01-16T04:15:00Z"

    # 1. 401 na consulta + refresh offline -> preserva carência em cache
    fake1, ger1, _ = _criar_sessao_autenticada_fake(
        email="t1@arestaclimb.com", nome_autor="T1", exclusao_agendada_em=data_iso
    )
    fake1.configurar_falha_proxima_chamada(
        "401", codigo_status=401, metodo="consultar_perfil_publico"
    )
    fake1.configurar_erro_offline_proxima_chamada("Offline", metodo="renovar_sessao")
    t1 = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger1,
        cliente_auth=fake1,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    ok1: list[bool] = []
    t1.sucesso.connect(lambda: ok1.append(True))
    t1.run()
    assert ok1 == [True]
    assert t1.sessao_usuario is not None
    assert t1.sessao_usuario.exclusao_agendada_em == data_iso

    # 2. 401 na consulta + refresh 500 -> fail-closed
    fake2, ger2, _ = _criar_sessao_autenticada_fake(email="t2@arestaclimb.com", nome_autor="T2")
    fake2.configurar_falha_proxima_chamada(
        "401", codigo_status=401, metodo="consultar_perfil_publico"
    )
    fake2.configurar_falha_proxima_chamada(
        "500 refresh", codigo_status=500, metodo="renovar_sessao"
    )
    t2 = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger2,
        cliente_auth=fake2,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    err2: list[str] = []
    t2.erro.connect(err2.append)
    t2.run()
    assert len(err2) == 1

    # 3. 401 na consulta + 401 após renovação -> exige login
    fake3, ger3, _ = _criar_sessao_autenticada_fake(email="t3@arestaclimb.com", nome_autor="T3")
    fake3.configurar_falha_proxima_chamada(
        "401-1", codigo_status=401, metodo="consultar_perfil_publico"
    )
    fake3.configurar_falha_proxima_chamada(
        "401-2", codigo_status=401, metodo="consultar_perfil_publico"
    )
    t3 = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger3,
        cliente_auth=fake3,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    pediu_login: list[bool] = []
    t3.solicitar_login_ui.connect(
        lambda: (pediu_login.append(True), t3.definir_sessao_concluida(None))
    )
    t3.run()
    assert pediu_login == [True]

    # 4. 401 na consulta + refresh 400 expirado -> exige login
    fake4, ger4, _ = _criar_sessao_autenticada_fake(email="t4@arestaclimb.com", nome_autor="T4")
    fake4.configurar_falha_proxima_chamada(
        "401", codigo_status=401, metodo="consultar_perfil_publico"
    )
    fake4.configurar_falha_proxima_chamada(
        "400 refresh", codigo_status=400, metodo="renovar_sessao"
    )
    t4 = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger4,
        cliente_auth=fake4,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    pediu_login4: list[bool] = []
    t4.solicitar_login_ui.connect(
        lambda: (pediu_login4.append(True), t4.definir_sessao_concluida(None))
    )
    t4.run()
    assert pediu_login4 == [True]


def test_idioma_offline_e_perfil_ausente_nao_bloqueiam_arranque(tmp_path: Path) -> None:
    """Erro offline ao sincronizar idioma e perfil ausente (conta purgada) não travam arranque."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_off_vazio")
    fake, ger_sessao, sessao = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com", nome_autor="Tonico", idioma_preferido=None
    )
    fake.configurar_erro_offline_proxima_chamada(
        "Offline idioma", metodo="sincronizar_idioma_preferido"
    )
    t_off = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    ok_off: list[bool] = []
    t_off.sucesso.connect(lambda: ok_off.append(True))
    t_off.run()
    assert ok_off == [True]

    fake.marcar_conta_purgada(sessao.user_id)
    t_vazio = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    ok_vazio: list[bool] = []
    t_vazio.sucesso.connect(lambda: ok_vazio.append(True))
    t_vazio.run()
    assert ok_vazio == [True]


def test_pos_login_500_e_401_e_cancelamento_cooperativo_da_tarefa(tmp_path: Path) -> None:
    """Cobre erros 500/401 pós-login e cancelamento cooperativo antes e durante espera de login."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_pos_cancel")
    fake, _ger, sessao_login = _criar_sessao_autenticada_fake(
        email="tonico@arestaclimb.com", nome_autor="Tonico"
    )

    fake.configurar_falha_proxima_chamada(
        "500 pos login", codigo_status=500, metodo="consultar_perfil_publico"
    )
    t500 = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=None),
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    t500.solicitar_login_ui.connect(lambda: t500.definir_sessao_concluida(sessao_login))
    err500: list[str] = []
    t500.erro.connect(err500.append)
    t500.run()
    assert len(err500) == 1

    fake.configurar_falha_proxima_chamada(
        "401 pos login", codigo_status=401, metodo="consultar_perfil_publico"
    )
    t401 = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=None),
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    t401.solicitar_login_ui.connect(lambda: t401.definir_sessao_concluida(sessao_login))
    err401: list[str] = []
    t401.erro.connect(err401.append)
    t401.run()
    assert len(err401) == 1

    t_pre = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=None),
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    t_pre.solicitar_cancelamento()
    err_pre: list[str] = []
    t_pre.erro.connect(err_pre.append)
    t_pre.run()
    assert err_pre == []

    t_dur = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=None),
        cliente_auth=fake,
        servico_loja=loja,  # type: ignore[arg-type]
        sincronizador_git=sync_git,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )
    t_dur.solicitar_login_ui.connect(t_dur.solicitar_cancelamento)
    err_dur: list[str] = []
    t_dur.erro.connect(err_dur.append)
    t_dur.run()
    assert err_dur == []


def test_sessao_sem_user_id_ou_sem_jwt_falha_fechado_e_reporta_sentry(tmp_path: Path) -> None:
    """Sessão incompleta (user_id ou jwt vazio) falha fechado, reporta ao Sentry e bloqueia Git."""
    storage, loja, sync_git = _criar_storage_loja_sync(tmp_path, "pea36_incompleta")

    with _telemetria_fake() as transporte:
        fake_sem_uid = ClienteAuthSupabaseFake(nome_autor_inicial="Tonico")
        fake_sem_uid.usuarios_por_jwt["jwt_sem_uid"] = {"email": "sem-uid@arestaclimb.com"}
        sessao_sem_uid = SessaoUsuario(
            email="sem-uid@arestaclimb.com",
            nome_completo="Sem UID",
            jwt_supabase="jwt_sem_uid",
            token_atualizacao="ref_sem_uid",
            user_id="",
        )
        t1 = TarefaInicializacao(
            storage=storage,
            gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=sessao_sem_uid),
            cliente_auth=fake_sem_uid,
            servico_loja=loja,  # type: ignore[arg-type]
            sincronizador_git=sync_git,  # type: ignore[arg-type]
            intervalo_espera_cofre=0.0,
            pre_aquecer_modulos=False,
        )
        ok1: list[bool] = []
        err1: list[str] = []
        t1.sucesso.connect(lambda: ok1.append(True))
        t1.erro.connect(err1.append)
        t1.run()

        assert ok1 == []
        assert len(err1) == 1
        assert sync_git.chamadas_fetch == 0

        sessao_sem_jwt = SessaoUsuario(
            email="sem-jwt@arestaclimb.com",
            nome_completo="Sem JWT",
            jwt_supabase="   ",
            token_atualizacao="",
            user_id="uuid-com-id",
        )
        t2 = TarefaInicializacao(
            storage=storage,
            gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=None),
            cliente_auth=fake_sem_uid,
            servico_loja=loja,  # type: ignore[arg-type]
            sincronizador_git=sync_git,  # type: ignore[arg-type]
            intervalo_espera_cofre=0.0,
            pre_aquecer_modulos=False,
        )
        t2.solicitar_login_ui.connect(lambda: t2.definir_sessao_concluida(sessao_sem_jwt))
        ok2: list[bool] = []
        err2: list[str] = []
        t2.sucesso.connect(lambda: ok2.append(True))
        t2.erro.connect(err2.append)
        t2.run()

        assert ok2 == []
        assert len(err2) == 1
        assert sync_git.chamadas_fetch == 0
        assert len(transporte.eventos) == 2

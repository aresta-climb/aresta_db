# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import contextlib
import io
import subprocess
import sys
import tempfile
from pathlib import Path
from types import TracebackType
from typing import Protocol

from editor.core.classificador_mensagens import filtrar_mensagens_de_log
from scripts.deploy_generated import ErroValidacaoCompilacao, atualizar_saude_croquis, deploy
from scripts.preparar_submissao_lib import ErroValidacaoCroqui


def eh_erro_validacao_compilacao_croqui(erro: BaseException) -> bool:
    """Identifica erros genuínos de validação de conteúdo/schema do croqui pela tipagem."""
    return isinstance(erro, (ErroValidacaoCroqui, ErroValidacaoCompilacao))


def _filtrar_mensagens(saida_str: str) -> list[str]:
    return filtrar_mensagens_de_log(saida_str)


from collections.abc import Iterator

from editor.core.croqui_experimental import GerenciadorCroquiExperimental
from editor.core.diario import GerenciadorDiario
from editor.core.instancia_unica import trava_arquivo_operacao
from editor.core.storage import GerenciadorCaminhos


@contextlib.contextmanager
def capturar_saida() -> Iterator[io.StringIO]:
    captura = io.StringIO()
    stdout_orig = sys.stdout
    stderr_orig = sys.stderr
    sys.stdout = captura
    sys.stderr = captura
    try:
        yield captura
    finally:
        sys.stdout = stdout_orig
        sys.stderr = stderr_orig


class EditorWorkspace(Protocol):
    caminho_raiz: Path
    diario: GerenciadorDiario | None

    def obter_caminho_database(self) -> Path: ...
    def obter_caminho_compilado(self) -> Path: ...
    def obter_pasta_servidor_celular(self) -> Path: ...
    def can_publish_pr(self) -> bool: ...
    def obter_tag_titulo(self) -> str: ...
    def obter_diario(self) -> GerenciadorDiario | None: ...
    def obter_commit_base_sha(self) -> str: ...
    def obter_id_croqui_atual(self) -> str: ...

    def processar_renomeacao_e_compilacao(
        self, novo_id: str, id_atual: str, storage: GerenciadorCaminhos | None
    ) -> tuple[Path, list[str], bool]:
        """Realiza rename se necessário, compila e retorna o caminho raiz, lista de msgs de warning/erro e se o database foi modificado."""
        ...


class ExperimentalWorkspace:
    """
    Modo padrão operando na pasta `croquis_experimentais/<id>`.
    A estrutura possui `database/` e `compilado/` dentro da raiz.
    O gerenciamento é feito com commits locais pelo GerenciadorCroquiExperimental.
    """

    def __init__(self, caminho_raiz: Path | str) -> None:
        self.caminho_raiz: Path = Path(caminho_raiz)
        self.diario: GerenciadorDiario | None = GerenciadorDiario(self.caminho_raiz)

    def obter_caminho_database(self) -> Path:
        return self.caminho_raiz / "database"

    def obter_caminho_compilado(self) -> Path:
        return self.caminho_raiz / "compilado"

    def obter_pasta_servidor_celular(self) -> Path:
        return self.obter_caminho_compilado()

    def can_publish_pr(self) -> bool:
        return True

    def obter_tag_titulo(self) -> str:
        return ""

    def obter_diario(self) -> GerenciadorDiario | None:
        return self.diario

    def ler_metadados_experimentais(self) -> dict[str, object]:
        """Lê `croqui_experimental.yaml` na raiz do workspace experimental (retorna `{}` se ausente)."""
        yaml_meta = self.caminho_raiz / "croqui_experimental.yaml"
        if not yaml_meta.is_file():
            return {}
        from editor.core.serializacao_util import carregar_yaml

        dados = carregar_yaml(yaml_meta.read_text(encoding="utf-8"))
        return dict(dados) if isinstance(dados, dict) else {}

    def obter_commit_base_sha(self) -> str:
        dados = self.ler_metadados_experimentais()
        return str(dados.get("commit_base_sha") or "").strip()

    def atualizar_commit_base_sha(self, novo_sha: str) -> None:
        """Atualiza `commit_base_sha` diretamente em `croqui_experimental.yaml` preservando os demais campos."""
        from editor.core.serializacao_util import (
            escrever_texto_se_modificado,
            serializar_yaml,
        )

        yaml_meta = self.caminho_raiz / "croqui_experimental.yaml"
        dados = self.ler_metadados_experimentais()
        dados["commit_base_sha"] = novo_sha.strip()
        escrever_texto_se_modificado(
            yaml_meta,
            serializar_yaml(dados, incluir_cabecalho_spdx=False),
        )

    def obter_id_croqui_atual(self) -> str:
        """Retorna o ID atual real do croqui persistido em disco (e não o UUID da pasta raiz)."""
        pb_compactado = self.obter_caminho_compilado() / "compilado.binarypb"
        if pb_compactado.is_file():
            from aresta_api.proto.generated import croqui_pb2

            croqui_pb = croqui_pb2.Croqui()
            croqui_pb.ParseFromString(pb_compactado.read_bytes())
            if croqui_pb.id:
                return str(croqui_pb.id)

        yaml_db = self.obter_caminho_database() / "croqui.yaml"
        if yaml_db.is_file():
            from editor.core.serializacao_util import carregar_yaml

            dados = carregar_yaml(yaml_db.read_text(encoding="utf-8"))
            if isinstance(dados, dict) and dados.get("id"):
                return str(dados["id"])

        return self.caminho_raiz.name

    def processar_renomeacao_e_compilacao(
        self, novo_id: str, id_atual: str, storage: GerenciadorCaminhos | None
    ) -> tuple[Path, list[str], bool]:
        gerenciador = GerenciadorCroquiExperimental(storage or GerenciadorCaminhos())
        caminho = self.caminho_raiz

        id_anterior = (
            self.obter_id_croqui_atual() if id_atual == self.caminho_raiz.name else id_atual
        )
        if novo_id and id_anterior and novo_id != id_anterior:
            caminho = gerenciador.renomear_pasta_croqui(caminho, novo_id)
            self.caminho_raiz = caminho
            from editor.core.diario import GerenciadorDiario

            self.diario = GerenciadorDiario(self.caminho_raiz)

        database_modificado = False
        with capturar_saida() as out:
            try:
                resultado_compilacao = gerenciador.compilar_croqui(caminho)
                database_modificado = bool(resultado_compilacao)
            except Exception as e:
                if eh_erro_validacao_compilacao_croqui(e):
                    from editor.core.registro_log import obter_logger

                    obter_logger("workspace").warning(
                        "Compilação do croqui experimental encontrou erros de validação: %s", e
                    )
                else:
                    from editor.core.telemetria import reportar_erro

                    reportar_erro(
                        e,
                        etapa="compilacao_croqui_experimental",
                        mensagem=f"Erro ao compilar croqui experimental: {e}",
                    )
                out.write(f"Erro ao compilar croqui: {e}\n")

        mensagens = _filtrar_mensagens(out.getvalue())
        if self.diario:
            self.diario.consolidar_salvamento()
        return caminho, mensagens, database_modificado


class LocalRepoWorkspace:
    """
    Modo operando diretamente no clone do repositório `aresta_db`.
    O `caminho_raiz` é `aresta_db/database/<id>`.
    A saída compilada é `aresta_db/generated/<id>`.
    O rename usa `git mv` nativo.
    """

    def __init__(
        self, caminho_raiz: Path | str, storage: GerenciadorCaminhos | None = None
    ) -> None:
        self.caminho_raiz: Path = Path(caminho_raiz)
        self.storage: GerenciadorCaminhos | None = storage

        # Registra caminho raiz do repo para sanitização de privacidade (<aresta_db>)
        from editor.core.telemetria import registrar_caminho_repo_local

        raiz_repo = self.caminho_raiz.parent.parent
        registrar_caminho_repo_local(raiz_repo)
        gerenciador_caminhos = storage or GerenciadorCaminhos()
        pasta_diario = gerenciador_caminhos.obter_caminho_diarios_locais() / self.caminho_raiz.name
        self.diario: GerenciadorDiario | None = GerenciadorDiario(
            pasta_diario, apenas_pendente=True
        )

    def obter_commit_base_sha(self) -> str:
        if not self.caminho_raiz.is_dir():
            return ""
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(self.caminho_raiz),
            capture_output=True,
            text=True,
            timeout=2,
        )
        if res.returncode == 0:
            return res.stdout.strip()
        return ""

    def obter_caminho_database(self) -> Path:
        # A própria raiz já é a pasta do database neste modo
        return self.caminho_raiz

    def obter_caminho_compilado(self) -> Path:
        nome_pasta = self.caminho_raiz.name
        # Caminho sobe database, sobe aresta_db, entra em generated e adiciona a pasta
        return self.caminho_raiz.parent.parent / "generated" / nome_pasta

    def obter_pasta_servidor_celular(self) -> Path:
        # No modo local, o servidor deve servir a raiz da pasta generated para que
        # o indice.binarypb seja encontrado na raiz do servidor
        return self.obter_caminho_compilado().parent

    def can_publish_pr(self) -> bool:
        # O usuário já está em seu repo local. Deve usar o terminal para PR.
        return False

    def obter_tag_titulo(self) -> str:
        return "[Local Mode]"

    def obter_diario(self) -> GerenciadorDiario | None:
        return self.diario

    def obter_id_croqui_atual(self) -> str:
        """No modo repositório local, o ID atual é o nome do diretório em database/<id>."""
        return self.caminho_raiz.name

    def processar_renomeacao_e_compilacao(
        self, novo_id: str, id_atual: str, storage: GerenciadorCaminhos | None
    ) -> tuple[Path, list[str], bool]:
        gerenciador_caminhos = storage or self.storage or GerenciadorCaminhos()
        caminho_lock = gerenciador_caminhos.obter_diretorio_base() / "compilacao_local.lock"
        caminho = self.caminho_raiz

        with trava_arquivo_operacao(caminho_lock, timeout_s=60.0):
            if novo_id and id_atual and novo_id != id_atual:
                novo_caminho_db = caminho.parent / novo_id

                caminho_compilado_atual = self.obter_caminho_compilado()
                novo_caminho_compilado = caminho_compilado_atual.parent / novo_id

                try:
                    raiz_repo_git = str(caminho.parent.parent)
                    # Renomeia database/<id>
                    subprocess.run(
                        ["git", "mv", str(caminho), str(novo_caminho_db)],
                        cwd=raiz_repo_git,
                        check=True,
                    )

                    # Renomeia generated/<id> se existir
                    if caminho_compilado_atual.is_dir():
                        subprocess.run(
                            [
                                "git",
                                "mv",
                                str(caminho_compilado_atual),
                                str(novo_caminho_compilado),
                            ],
                            cwd=raiz_repo_git,
                            check=True,
                        )

                    caminho = novo_caminho_db
                    self.caminho_raiz = caminho
                    pasta_diario = (
                        gerenciador_caminhos.obter_caminho_diarios_locais() / self.caminho_raiz.name
                    )
                    self.diario = GerenciadorDiario(pasta_diario, apenas_pendente=True)
                except subprocess.CalledProcessError as e:
                    raise RuntimeError(f"Falha ao renomear as pastas via git: {e}")

            # No modo local, invocamos a compilação local de forma explícita, sem o wrapper que commita
            # is_producao=False gera HTMLs que apontam para imagens e assets locais

            caminho_compilado = self.obter_caminho_compilado().parent
            caminho_base = self.obter_caminho_database()
            database_modificado = False

            with capturar_saida() as out:
                try:
                    database_modificado = bool(
                        deploy(
                            output_dir=caminho_compilado,
                            target_paths=[caminho_base],
                            force_thumbnails=False,
                            is_producao=False,
                            sair_ao_falhar=False,
                        )
                    )
                except Exception as e:
                    if eh_erro_validacao_compilacao_croqui(e):
                        from editor.core.registro_log import obter_logger

                        obter_logger("workspace").warning(
                            "Compilação do croqui local encontrou erros de validação: %s", e
                        )
                    else:
                        from editor.core.telemetria import reportar_erro

                        reportar_erro(
                            e,
                            etapa="compilacao_croqui_local",
                            mensagem=f"Erro ao compilar croqui local: {e}",
                        )
                    out.write(f"Erro ao compilar croqui: {e}\n")

                # Atualiza a saúde dos croquis em memória sem invocar subprocesso
                raiz_repo = self.caminho_raiz.parent.parent
                atualizar_saude_croquis(
                    alvos=[caminho_base],
                    base_path=raiz_repo / "database",
                    output_path=raiz_repo / "STATUS_CROQUIS.md",
                )

            mensagens = _filtrar_mensagens(out.getvalue())
            if self.diario:
                self.diario.consolidar_salvamento()
            return caminho, mensagens, database_modificado


class HeadlessWorkspace:
    """
    Terceiro modo oficial de entrada do Editor Aresta (Modo Headless MCP).
    Opera sobre `database/<id>` persistindo apenas os arquivos-fonte do croqui
    e compilando `compilado.binarypb` em um diretório temporário isolado, sem
    tocar em `generated/`, `STATUS_CROQUIS.md` ou diários locais.
    """

    def __init__(
        self,
        caminho_raiz: Path | str,
        diretorio_compilado: Path | None = None,
    ) -> None:
        self.caminho_raiz: Path = Path(caminho_raiz)
        self.diario: GerenciadorDiario | None = None
        self._temp_dir: tempfile.TemporaryDirectory[str] | None = None
        if diretorio_compilado is not None:
            self._raiz_compilado = Path(diretorio_compilado)
            self._raiz_compilado.mkdir(parents=True, exist_ok=True)
        else:
            self._temp_dir = tempfile.TemporaryDirectory(
                prefix=f"aresta_headless_{self.caminho_raiz.name}_"
            )
            self._raiz_compilado = Path(self._temp_dir.name)

    def __enter__(self) -> "HeadlessWorkspace":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.fechar()

    def fechar(self) -> None:
        """Remove o diretório temporário de compilação quando gerenciado internamente."""
        if self._temp_dir is not None:
            self._temp_dir.cleanup()
            self._temp_dir = None

    def obter_caminho_database(self) -> Path:
        return self.caminho_raiz

    def obter_caminho_compilado(self) -> Path:
        return self._raiz_compilado / self.caminho_raiz.name

    def obter_pasta_servidor_celular(self) -> Path:
        return self._raiz_compilado

    def can_publish_pr(self) -> bool:
        return False

    def obter_tag_titulo(self) -> str:
        return "[Headless Mode]"

    def obter_diario(self) -> GerenciadorDiario | None:
        return None

    def obter_commit_base_sha(self) -> str:
        if not self.caminho_raiz.is_dir():
            return ""
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(self.caminho_raiz),
            capture_output=True,
            text=True,
            timeout=2,
        )
        if res.returncode == 0:
            return res.stdout.strip()
        return ""

    def obter_id_croqui_atual(self) -> str:
        return self.caminho_raiz.name

    def processar_renomeacao_e_compilacao(
        self, novo_id: str, id_atual: str, storage: GerenciadorCaminhos | None
    ) -> tuple[Path, list[str], bool]:
        _ = storage
        caminho = self.caminho_raiz
        if novo_id and id_atual and novo_id != id_atual:
            novo_caminho_db = caminho.parent / novo_id
            caminho.rename(novo_caminho_db)
            caminho = novo_caminho_db
            self.caminho_raiz = caminho

        database_modificado = False
        with capturar_saida() as out:
            try:
                database_modificado = bool(
                    deploy(
                        output_dir=self.obter_pasta_servidor_celular(),
                        target_paths=[caminho],
                        database_dir=caminho.resolve().parent,
                        force_thumbnails=False,
                        gerar_arquivos_de_debug=False,
                        is_producao=False,
                        verbose=False,
                        sair_ao_falhar=False,
                    )
                )
            except Exception as e:
                if eh_erro_validacao_compilacao_croqui(e):
                    from editor.core.registro_log import obter_logger

                    obter_logger("workspace").warning(
                        "Compilação headless do croqui encontrou erros de validação: %s", e
                    )
                else:
                    from editor.core.telemetria import reportar_erro

                    reportar_erro(
                        e,
                        etapa="compilacao_croqui_local_unitario",
                        mensagem=f"Erro ao compilar croqui local: {e}",
                    )
                out.write(f"Erro ao compilar croqui: {e}\n")

        mensagens = _filtrar_mensagens(out.getvalue())
        return caminho, mensagens, database_modificado

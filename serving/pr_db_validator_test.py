# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes de integração e comportamento para `serving/pr_db_validator.py`.
Segue estritamente os Princípios III, IV, V e VII do AGENTS.md (zero mocks para código interno,
utilizando arquivos reais em `tmp_path` e `ClienteR2Fake` para a fronteira externa R2).
"""

from pathlib import Path

from editor.core.serializacao_util import serializar_yaml
from scripts.gerenciar_uids_lib import gerar_uid
from scripts.migrador import obter_ultima_versao_migracao
from serving.cliente_r2_fake import ClienteR2Fake
from serving.pr_db_validator import (
    CODIGO_SAIDA_RECUSA_VALIDACAO,
    main,
    validar_cabecalhos_e_licencas,
    validar_pull_request,
    validar_versoes_migracao,
)
from serving.renderizador_resumo_pr_lib import ASSINATURA_COMENTARIO_PR


def _preparar_mini_repositorio(
    raiz: Path,
    *,
    cabecalho_py_valido: bool = True,
    ultima_migracao: int | None = None,
) -> Path:
    """Cria uma estrutura mínima de repositório real em `raiz` com cabeçalhos SPDX e um croqui."""
    raiz.mkdir(parents=True, exist_ok=True)
    if cabecalho_py_valido:
        (raiz / "modulo.py").write_text(
            "# SPDX-License-Identifier: MPL-2.0\n# Copyright (C) 2026 Aresta Climb Contributors\n",
            encoding="utf-8",
        )
    else:
        (raiz / "modulo.py").write_text("x = 1\n", encoding="utf-8")

    versao_mig = obter_ultima_versao_migracao() if ultima_migracao is None else ultima_migracao
    pasta_croqui = raiz / "database" / "cipo_teste"
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    dados_croqui = {
        "uid": gerar_uid(),
        "id": "cipo_teste",
        "nome": "Serra do Cipó Teste",
        "estado": "MG",
        "ultima_migracao": versao_mig,
        "publicar_croqui": False,
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "uid": "uidSetorFixo01",
                        "nome": "Setor Teste",
                        "escaladas": [
                            {
                                "uid": "uidViaFixa0001",
                                "via_esportiva": {
                                    "nome": "Via Teste",
                                    "dificuldade": "BR_6",
                                    "extensao": 20,
                                },
                            }
                        ],
                    }
                }
            }
        ],
    }
    conteudo_yaml = (
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n\n"
        + serializar_yaml(dados_croqui, incluir_cabecalho_spdx=False)
    )
    (pasta_croqui / "croqui.yaml").write_text(conteudo_yaml, encoding="utf-8")
    return pasta_croqui


def test_validar_cabecalhos_e_licencas_sucesso_e_falha(tmp_path: Path) -> None:
    """Deve retornar lista vazia quando cabeçalhos SPDX estão corretos e erros quando ausentes."""
    repo_ok = tmp_path / "repo_ok"
    _preparar_mini_repositorio(repo_ok, cabecalho_py_valido=True)
    assert validar_cabecalhos_e_licencas(raiz_repositorio=repo_ok) == []

    repo_ruim = tmp_path / "repo_ruim"
    _preparar_mini_repositorio(repo_ruim, cabecalho_py_valido=False)
    erros = validar_cabecalhos_e_licencas(raiz_repositorio=repo_ruim)
    assert len(erros) >= 1


def test_validar_versoes_migracao_cenarios(tmp_path: Path) -> None:
    """Deve validar versões de migração contra a versão esperada e tratar arquivos ausentes ou inválidos."""
    pasta_ok = tmp_path / "ok"
    pasta_ok.mkdir()
    (pasta_ok / "croqui.yaml").write_text("id: ok\nultima_migracao: 10\n", encoding="utf-8")
    assert validar_versoes_migracao([pasta_ok], versao_esperada=10) == []
    assert validar_versoes_migracao([pasta_ok], versao_esperada=0) == []

    pasta_vazia = tmp_path / "vazia"
    pasta_vazia.mkdir()
    assert validar_versoes_migracao([pasta_vazia], versao_esperada=10) == []

    pasta_lista = tmp_path / "lista"
    pasta_lista.mkdir()
    (pasta_lista / "croqui.yaml").write_text("- item1\n", encoding="utf-8")
    assert validar_versoes_migracao([pasta_lista], versao_esperada=10) == []

    pasta_defasada = tmp_path / "defasada"
    pasta_defasada.mkdir()
    (pasta_defasada / "croqui.yaml").write_text("id: v\nultima_migracao: 1\n", encoding="utf-8")
    erros_def = validar_versoes_migracao([pasta_defasada], versao_esperada=10)
    assert len(erros_def) == 1
    assert "desatualizada" in erros_def[0]

    pasta_corrompida = tmp_path / "corrompida"
    pasta_corrompida.mkdir()
    (pasta_corrompida / "croqui.yaml").write_text("chave: [invalido", encoding="utf-8")
    erros_corr = validar_versoes_migracao([pasta_corrompida], versao_esperada=10)
    assert len(erros_corr) == 1
    assert "Erro ao verificar versão de migração" in erros_corr[0]

    # Booleano, string, versão futura e UTF-8 inválido devem falhar estritamente
    pasta_bool = tmp_path / "bool"
    pasta_bool.mkdir()
    (pasta_bool / "croqui.yaml").write_text("id: b\nultima_migracao: true\n", encoding="utf-8")
    erros_bool = validar_versoes_migracao([pasta_bool], versao_esperada=10)
    assert len(erros_bool) == 1
    assert "inválido" in erros_bool[0]

    pasta_str = tmp_path / "str"
    pasta_str.mkdir()
    (pasta_str / "croqui.yaml").write_text('id: s\nultima_migracao: "10"\n', encoding="utf-8")
    assert len(validar_versoes_migracao([pasta_str], versao_esperada=10)) == 1

    pasta_futura = tmp_path / "futura"
    pasta_futura.mkdir()
    (pasta_futura / "croqui.yaml").write_text("id: f\nultima_migracao: 11\n", encoding="utf-8")
    erros_fut = validar_versoes_migracao([pasta_futura], versao_esperada=10)
    assert len(erros_fut) == 1
    assert "superior" in erros_fut[0]

    pasta_bin = tmp_path / "bin"
    pasta_bin.mkdir()
    (pasta_bin / "croqui.yaml").write_bytes(b"\xff\xfe\x00")
    assert len(validar_versoes_migracao([pasta_bin], versao_esperada=10)) == 1


def test_validar_versoes_migracao_bloqueia_bypass_refs_pull_merge_via_head_sha(
    tmp_path: Path,
) -> None:
    """
    Simula bypass via `refs/pull/N/merge`: o disco já tem `ultima_migracao` atualizada,
    mas o blob real no commit `head.sha` da PR ainda está defasado -> deve recusar com código 10.
    """
    import pygit2
    import pytest

    esperada = obter_ultima_versao_migracao()
    repo_dir = tmp_path / "repo_git_pr"
    pasta_croqui = _preparar_mini_repositorio(repo_dir, ultima_migracao=esperada)

    repo = pygit2.init_repository(str(repo_dir), initial_head="main")
    autor = pygit2.Signature("Autor PR", "autor@aresta.local")

    # 1. Commit head.sha da PR com ultima_migracao=1 (defasado), enquanto o disco fica com `esperada`
    idx_head = pygit2.Index()
    blob_defasado = repo.create_blob(b"id: cipo_teste\nultima_migracao: 1\n")
    idx_head.add(
        pygit2.IndexEntry(
            "database/cipo_teste/croqui.yaml", blob_defasado, pygit2.GIT_FILEMODE_BLOB
        )
    )
    sha_defasado = str(
        repo.create_commit(None, autor, autor, "PR defasada", idx_head.write_tree(repo), [])
    )

    erros_bypass = validar_versoes_migracao(
        [pasta_croqui],
        versao_esperada=esperada,
        commit_head_sha=sha_defasado,
        raiz_repositorio=repo_dir,
    )
    assert len(erros_bypass) == 1
    assert "desatualizada" in erros_bypass[0]
    assert f"head.sha ({sha_defasado[:8]})" in erros_bypass[0]

    # Via CLI main() com --commit-head-sha deve sair com CODIGO_SAIDA_RECUSA_VALIDACAO (10)
    assert (
        main(
            argv=["--pastas", str(pasta_croqui), "--commit-head-sha", sha_defasado],
            raiz_repositorio=repo_dir,
        )
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )

    # 2. Commit head.sha com YAML corrompido gera erro de validação
    idx_corrompido = pygit2.Index()
    idx_corrompido.add(
        pygit2.IndexEntry(
            "database/cipo_teste/croqui.yaml",
            repo.create_blob(b"chave: [quebrado"),
            pygit2.GIT_FILEMODE_BLOB,
        )
    )
    sha_corrompido = str(
        repo.create_commit(None, autor, autor, "YAML invalido", idx_corrompido.write_tree(repo), [])
    )
    assert (
        len(
            validar_versoes_migracao(
                [pasta_croqui],
                versao_esperada=esperada,
                commit_head_sha=sha_corrompido,
                raiz_repositorio=repo_dir,
            )
        )
        == 1
    )

    # 3. Commit head.sha válido (ultima_migracao == esperada) e pasta ausente no blob passam
    idx_ok = pygit2.Index()
    idx_ok.add(
        pygit2.IndexEntry(
            "database/cipo_teste/croqui.yaml",
            repo.create_blob(f"id: cipo_teste\nultima_migracao: {esperada}\n".encode()),
            pygit2.GIT_FILEMODE_BLOB,
        )
    )
    sha_ok = str(repo.create_commit(None, autor, autor, "PR ok", idx_ok.write_tree(repo), []))
    pasta_ausente_head = repo_dir / "database" / "nao_no_head"
    pasta_ausente_head.mkdir(parents=True)
    assert (
        validar_versoes_migracao(
            [pasta_croqui, pasta_ausente_head],
            versao_esperada=esperada,
            commit_head_sha=sha_ok,
            raiz_repositorio=repo_dir,
        )
        == []
    )

    # 4. Commit head.sha inexistente no repositório propaga RuntimeError (erro interno CI, não código 10)
    with pytest.raises(RuntimeError, match="não encontrado no repositório"):
        validar_versoes_migracao(
            [pasta_croqui],
            versao_esperada=esperada,
            commit_head_sha="a" * 40,
            raiz_repositorio=repo_dir,
        )


def test_validar_pull_request_compila_gera_diff_resumo_html_e_publica_no_r2(
    tmp_path: Path,
) -> None:
    """Deve compilar a base e a PR, gerar resumo.html, publicar no R2 via Fake e salvar o comentário."""
    repo_base = tmp_path / "repo_base"
    _preparar_mini_repositorio(repo_base)

    repo_pr = tmp_path / "repo_pr"
    pasta_pr = _preparar_mini_repositorio(repo_pr)
    # Modifica o nome da via na PR mantendo o mesmo UID
    texto_pr = (
        (pasta_pr / "croqui.yaml")
        .read_text(encoding="utf-8")
        .replace("Via Teste", "Via Teste Modificada")
    )
    (pasta_pr / "croqui.yaml").write_text(texto_pr, encoding="utf-8")

    fake_r2 = ClienteR2Fake()
    arquivo_comentario = tmp_path / "pr_comment.txt"
    dir_saida = tmp_path / "saida_pr"

    erros = validar_pull_request(
        pastas_modificadas=[str(pasta_pr)],
        diretorio_saida=str(dir_saida),
        diretorio_base_database=str(repo_base / "database"),
        numero_pr=42,
        commit_sha="1234567890abcdef",
        caminho_comentario_saida=str(arquivo_comentario),
        cliente_r2=fake_r2,
        bucket_r2="aresta-serving",
        raiz_repositorio=repo_pr,
    )

    assert erros == []
    assert (dir_saida / "resumo.html").is_file()
    assert (dir_saida / "qrcode.svg").is_file()
    html_gerado = (dir_saida / "resumo.html").read_text(encoding="utf-8")
    assert "pr00-0042" in html_gerado
    assert "Via Teste Modificada" in html_gerado

    # Verifica objetos publicados no ClienteR2Fake
    chaves_r2 = fake_r2.listar_chaves("aresta-serving", prefixo="pr/42/")
    assert "pr/42/resumo.html" in chaves_r2
    assert "pr/42/qrcode.svg" in chaves_r2
    assert "pr/42/indice.binarypb" in chaves_r2
    assert "pr/42/cipo_teste/compilado.binarypb" in chaves_r2

    # Verifica comentário gerado
    comentario = arquivo_comentario.read_text(encoding="utf-8")
    assert comentario.startswith(ASSINATURA_COMENTARIO_PR)
    assert "https://previa.arestaclimb.com/pr00-0042" in comentario
    assert "https://previa.arestaclimb.com/resumo/pr00-0042" in comentario
    assert "https://serving.arestaclimb.com/pr/42/qrcode.svg" in comentario


def test_validar_pull_request_migra_base_database_legada_antes_de_comparar_diff(
    tmp_path: Path,
) -> None:
    """
    Dado um `diretorio_base_database` ainda na migração 6 (com `picos` aninhado) e uma PR na migração 7,
    quando `validar_pull_request` compila a base para calcular o diff semântico,
    então aplica as migrações pendentes em cópia temporária da base (sem mutar `diretorio_base_database`)
    e não acusa falsos positivos de setores/vias adicionados.
    """
    uid_croqui = gerar_uid()
    repo_base = tmp_path / "repo_base_v6"
    pasta_base = repo_base / "database" / "cipo_teste"
    pasta_base.mkdir(parents=True, exist_ok=True)
    dados_base_v6 = {
        "uid": uid_croqui,
        "id": "cipo_teste",
        "nome": "Serra do Cipó Teste",
        "ultima_migracao": 6,
        "publicar_croqui": False,
        "picos": [
            {
                "nome": "Serra do Cipó Teste",
                "estado": "MG",
                "setores_ou_grupos": [
                    {
                        "setor": {
                            "conteudo": {
                                "uid": "uidSetorFixo01",
                                "nome": "Setor Teste",
                                "escaladas": [
                                    {
                                        "uid": "uidViaFixa0001",
                                        "via_esportiva": {
                                            "nome": "Via Teste",
                                            "dificuldade": "BR_6",
                                            "extensao": 20,
                                        },
                                    }
                                ],
                            }
                        }
                    }
                ],
            }
        ],
    }
    texto_base_original = serializar_yaml(dados_base_v6, incluir_cabecalho_spdx=True)
    (pasta_base / "croqui.yaml").write_text(texto_base_original, encoding="utf-8")

    repo_pr = tmp_path / "repo_pr_v7"
    pasta_pr = _preparar_mini_repositorio(repo_pr)
    texto_pr = (pasta_pr / "croqui.yaml").read_text(encoding="utf-8")
    # Garante o mesmo uid do croqui na PR
    import re

    texto_pr = re.sub(r"^uid:\s+\S+", f"uid: {uid_croqui}", texto_pr, count=1, flags=re.MULTILINE)
    (pasta_pr / "croqui.yaml").write_text(texto_pr, encoding="utf-8")

    dir_saida = tmp_path / "saida_pr_mig"
    erros = validar_pull_request(
        pastas_modificadas=[str(pasta_pr)],
        diretorio_saida=str(dir_saida),
        diretorio_base_database=str(repo_base / "database"),
        numero_pr=99,
        commit_sha="abcdef1234567890",
        ambiente={},
        raiz_repositorio=repo_pr,
    )

    assert erros == []
    # Base original não foi mutada no disco
    assert (pasta_base / "croqui.yaml").read_text(encoding="utf-8") == texto_base_original
    html_gerado = (dir_saida / "resumo.html").read_text(encoding="utf-8")
    # Como o conteúdo de setores/vias é idêntico pós-migração, Setor Teste não deve aparecer como novo setor adicionado
    assert "Novo setor" not in html_gerado
    assert "Nova escalada" not in html_gerado


def test_validar_pull_request_sem_credenciais_r2_e_sem_diretorio_saida_explicito(
    tmp_path: Path,
) -> None:
    """Deve executar validação em diretório temporário e registrar aviso quando sem credenciais R2."""
    repo_pr = tmp_path / "repo_pr"
    pasta_pr = _preparar_mini_repositorio(repo_pr)
    arquivo_comentario = tmp_path / "comentario_sem_r2.txt"

    erros = validar_pull_request(
        pastas_modificadas=[str(pasta_pr)],
        numero_pr=7,
        caminho_comentario_saida=str(arquivo_comentario),
        ambiente={},
        raiz_repositorio=repo_pr,
    )
    assert erros == []
    comentario = arquivo_comentario.read_text(encoding="utf-8")
    assert "pr00-0007" in comentario
    assert "Credenciais do R2 ausentes" in comentario

    # Lista de pastas vazia retorna sem erros
    assert validar_pull_request([], raiz_repositorio=repo_pr) == []


def test_validar_pull_request_erros_cabecalho_pasta_migracao_e_compilacao(
    tmp_path: Path,
) -> None:
    """Deve reportar erros e gravar comentário de falha com assinatura invisível em cada etapa."""
    comentario_falha = tmp_path / "falha.txt"

    # 1. Falha de cabeçalho SPDX
    repo_sem_spdx = tmp_path / "repo_sem_spdx"
    pasta_1 = _preparar_mini_repositorio(repo_sem_spdx, cabecalho_py_valido=False)
    erros_1 = validar_pull_request(
        [str(pasta_1)],
        caminho_comentario_saida=str(comentario_falha),
        raiz_repositorio=repo_sem_spdx,
    )
    assert len(erros_1) >= 1
    assert comentario_falha.read_text(encoding="utf-8").startswith(ASSINATURA_COMENTARIO_PR)

    # 2. Pasta inexistente
    repo_ok = tmp_path / "repo_ok"
    _preparar_mini_repositorio(repo_ok)
    erros_2 = validar_pull_request(
        [str(tmp_path / "pasta_inexistente")],
        caminho_comentario_saida=str(comentario_falha),
        raiz_repositorio=repo_ok,
    )
    assert len(erros_2) == 1
    assert "Pasta não encontrada" in erros_2[0]

    # 3. Migração desatualizada
    repo_mig = tmp_path / "repo_mig"
    pasta_mig = _preparar_mini_repositorio(repo_mig, ultima_migracao=0)
    erros_3 = validar_pull_request(
        [str(pasta_mig)],
        caminho_comentario_saida=str(comentario_falha),
        raiz_repositorio=repo_mig,
    )
    assert len(erros_3) == 1
    assert "desatualizada" in erros_3[0]

    # 4. Erro de compilação no deploy (croqui.yaml sem id válido)
    repo_comp = tmp_path / "repo_comp"
    pasta_comp = _preparar_mini_repositorio(repo_comp)
    (pasta_comp / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    erros_4 = validar_pull_request(
        [str(pasta_comp)],
        caminho_comentario_saida=str(comentario_falha),
        raiz_repositorio=repo_comp,
    )
    assert len(erros_4) == 1
    assert "Falha ao validar lote de croquis" in erros_4[0]


def test_main_cli_validacao_limpeza_pr_e_codigos_saida(tmp_path: Path) -> None:
    """Deve retornar códigos 0 (sucesso/limpeza), 10 (recusa de validação) e 2 (argumentos inválidos), propagando bugs internos."""
    repo_pr = tmp_path / "repo_cli"
    pasta_pr = _preparar_mini_repositorio(repo_pr)
    fake_r2 = ClienteR2Fake()

    # Sucesso na validação (código 0)
    cod_ok = main(
        argv=[
            "--pastas",
            str(pasta_pr),
            "--numero-pr",
            "42",
        ],
        cliente_r2=fake_r2,
        raiz_repositorio=repo_pr,
    )
    assert cod_ok == 0
    assert "pr/42/resumo.html" in fake_r2.listar_chaves("aresta-serving", prefixo="pr/42/")

    # Limpeza da PR no fechamento (--limpar-pr)
    cod_limpar = main(
        argv=["--limpar-pr", "42"],
        cliente_r2=fake_r2,
        raiz_repositorio=repo_pr,
    )
    assert cod_limpar == 0
    assert fake_r2.listar_chaves("aresta-serving", prefixo="pr/42/") == []

    # Limpeza sem credenciais R2 no ambiente
    assert main(argv=["--limpar-pr", "42"], ambiente={}, raiz_repositorio=repo_pr) == 0

    # Falha legítima de validação (código 10)
    cod_falha = main(
        argv=["--pastas", str(tmp_path / "inexistente")],
        raiz_repositorio=repo_pr,
    )
    assert cod_falha == CODIGO_SAIDA_RECUSA_VALIDACAO

    # Erro interno inesperado em deploy() (ex.: chave de shadow state ext_metadados) propaga sem virar código 10
    repo_bug = tmp_path / "repo_bug_interno"
    pasta_bug = _preparar_mini_repositorio(repo_bug)
    (pasta_bug / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "id: cipo_teste\n"
        "uid: u1234567890123\n"
        "nome: Croqui Shadow\n"
        "ext_metadados:\n  caminho: vazado\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    import pytest

    with pytest.raises(RuntimeError, match="ext_metadados|shadow|Shadow|desconhecido|Unknown"):
        validar_pull_request([str(pasta_bug)], raiz_repositorio=repo_bug)

    # Argumentos inválidos da CLI (código 2)
    assert main(argv=["--pastas"], raiz_repositorio=repo_pr) == 2
    assert main(argv=[], raiz_repositorio=repo_pr) == 2


def test_validar_pull_request_detecta_conflito_com_parceiros_e_aprova_promocao(
    tmp_path: Path,
) -> None:
    """PR de database/ falha (código 10) em colisão UID ou < 200 m com parceiros/ e aprova promoção limpa."""
    repo_dir = tmp_path / "repo_parceiros"
    pasta_croqui = _preparar_mini_repositorio(repo_dir)
    pasta_parceiros = repo_dir / "parceiros"
    pasta_parceiros.mkdir()

    # Lê UID gerado do croqui e publica o croqui com coordenada E7
    conteudo_atual = (pasta_croqui / "croqui.yaml").read_text(encoding="utf-8")
    uid_croqui = next(
        linha.split(":", 1)[1].strip()
        for linha in conteudo_atual.splitlines()
        if linha.startswith("uid:")
    )
    conteudo_publicado = conteudo_atual.replace(
        "publicar_croqui: false",
        "localizacao:\n  latitude: -202500000\n  longitude: -438000000\npublicar_croqui: true",
    )
    (pasta_croqui / "croqui.yaml").write_text(conteudo_publicado, encoding="utf-8")

    # 1. Mesmo UID ainda presente em parceiros/ -> recusado com código 10
    (pasta_parceiros / "dapraescalar.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "picos:\n"
        f"  - uid: {uid_croqui}\n"
        "    nome: Serra do Cipó Parceiro\n"
        "    cidade: Itabirito\n"
        "    estado: MG\n"
        "    pais_iso2: BR\n"
        "    latitude: -20.25\n"
        "    longitude: -43.80\n"
        "    altitude_m: 1200.0\n",
        encoding="utf-8",
    )
    comentario_erro = tmp_path / "comentario_conflito.md"
    assert (
        main(
            argv=["--pastas", str(pasta_croqui), "--comentario-saida", str(comentario_erro)],
            raiz_repositorio=repo_dir,
        )
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )
    assert uid_croqui in comentario_erro.read_text(encoding="utf-8")

    # 2. Outro UID a < 200 m -> recusado com código 10
    (pasta_parceiros / "dapraescalar.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "picos:\n"
        "  - uid: OutroParc00001\n"
        "    nome: Pico Vizinho\n"
        "    cidade: Itabirito\n"
        "    estado: MG\n"
        "    pais_iso2: BR\n"
        "    latitude: -20.2503\n"
        "    longitude: -43.8000\n"
        "    altitude_m: 1200.0\n",
        encoding="utf-8",
    )
    assert (
        main(argv=["--pastas", str(pasta_croqui)], raiz_repositorio=repo_dir)
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )

    # 3. Promoção limpa (removido de parceiros/ na mesma PR) -> aprova (código 0)
    (pasta_parceiros / "dapraescalar.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "picos: []\n",
        encoding="utf-8",
    )
    assert main(argv=["--pastas", str(pasta_croqui)], raiz_repositorio=repo_dir) == 0

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários para a biblioteca de publicação do Flatpak OSTree no Cloudflare R2
(editor.release_tools.publicar_flatpak_r2).
"""

import configparser
import json
from pathlib import Path
from typing import Any

import pytest

from editor.release_tools.publicar_flatpak_r2 import (
    PublicadorFlatpakR2,
    determinar_tipo_conteudo_flatpak,
    gerar_conteudo_flatpakref,
    gerar_conteudo_flatpakrepo,
    gerar_conteudo_version_json,
    verificar_estado_repositorio_remoto,
)
from editor.release_tools.servidor_http_release_fake import ServidorHttpReleaseFake
from serving.cliente_r2_fake import ClienteR2Fake

_ENV_CLOUDFLARE_R2 = (
    "R2_ENDPOINT_URL",
    "CLOUDFLARE_S3_API_URL",
    "AWS_ACCESS_KEY_ID",
    "CLOUDFLARE_S3_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "CLOUDFLARE_S3_SECRET_ACCESS_KEY",
    "CLOUDFLARE_ZONE_ID",
    "CLOUDFLARE_CACHE_PURGE_API_TOKEN",
    "CLOUDFLARE_API_TOKEN",
)


def _limpar_env_cloudflare(monkeypatch: pytest.MonkeyPatch) -> None:
    for nome in _ENV_CLOUDFLARE_R2:
        monkeypatch.delenv(nome, raising=False)


class _ClienteR2ComExtraArgs(ClienteR2Fake):
    """Extensão leve de ClienteR2Fake que registra ExtraArgs e suporta paginação em memória."""

    def __init__(self, *, tamanho_pagina: int | None = None) -> None:
        super().__init__()
        self.extra_args_por_chave: dict[str, dict[str, Any]] = {}
        self._tamanho_pagina = tamanho_pagina

    def upload_file(
        self,
        Filename: str,
        Bucket: str,
        Key: str,
        ExtraArgs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        self.extra_args_por_chave[Key] = dict(ExtraArgs or {})
        super().upload_file(Filename, Bucket, Key, ExtraArgs=ExtraArgs, **kwargs)


class _PaginadorListaFake:
    """Paginador S3 em memória sobre um ClienteR2Fake."""

    def __init__(self, cliente: ClienteR2Fake, tamanho_pagina: int) -> None:
        self._cliente = cliente
        self._tamanho_pagina = tamanho_pagina

    def paginate(self, *, Bucket: str, Prefix: str = "") -> list[dict[str, Any]]:
        chaves = self._cliente.listar_chaves(Bucket, Prefix)
        if not chaves:
            return [{}]
        paginas: list[dict[str, Any]] = []
        for idx in range(0, len(chaves), self._tamanho_pagina):
            lote = chaves[idx : idx + self._tamanho_pagina]
            paginas.append({"Contents": [{"Key": k} for k in lote]})
        return paginas


class _ClienteR2Paginado(_ClienteR2ComExtraArgs):
    """ClienteR2Fake com suporte a get_paginator('list_objects_v2')."""

    def __init__(self, *, tamanho_pagina: int = 2) -> None:
        super().__init__(tamanho_pagina=tamanho_pagina)
        self.tamanho_pagina = tamanho_pagina

    def get_paginator(self, nome_operacao: str) -> _PaginadorListaFake:
        assert nome_operacao == "list_objects_v2"
        return _PaginadorListaFake(self, self.tamanho_pagina)


class _ClienteSemListagem:
    """Objeto mínimo sem get_paginator nem list_objects_v2 para validar fallback defensivo."""


def test_verificar_estado_repositorio_remoto_existe_retorna_true() -> None:
    """Quando o summary remoto responder HTTP 200, retorna True (repositório existente)."""
    with ServidorHttpReleaseFake(status_resposta=200) as servidor:
        assert (
            verificar_estado_repositorio_remoto(f"{servidor.url_base}/flatpak/repo/summary") is True
        )
        assert servidor.requisicoes[0].metodo == "HEAD"


def test_verificar_estado_repositorio_remoto_novo_retorna_false() -> None:
    """Quando o summary remoto responder HTTP 404, retorna False (repositório novo / bootstrap)."""
    with ServidorHttpReleaseFake(status_resposta=404) as servidor:
        assert (
            verificar_estado_repositorio_remoto(f"{servidor.url_base}/flatpak/repo/summary")
            is False
        )


def test_verificar_estado_repositorio_remoto_erro_servidor_levanta_excecao() -> None:
    """Quando o summary responder status de erro diferente de 404, levanta RuntimeError."""
    with ServidorHttpReleaseFake(status_resposta=500) as servidor:
        with pytest.raises(RuntimeError, match="Falha ao checar repositório remoto.*500"):
            verificar_estado_repositorio_remoto(f"{servidor.url_base}/flatpak/repo/summary")


def test_verificar_estado_repositorio_remoto_erro_rede_levanta_excecao() -> None:
    """Falha de conexão / socket levanta RuntimeError explícito."""
    with pytest.raises(RuntimeError, match="Erro de rede ao verificar repositório remoto"):
        verificar_estado_repositorio_remoto("http://127.0.0.1:0/flatpak/repo/summary")


def test_gerar_conteudo_version_json() -> None:
    """Gera JSON válido com versao, obrigatoria, mensagem opcional e timestamp ISO."""
    conteudo = gerar_conteudo_version_json(
        "0.5.0", obrigatoria=True, mensagem="Atualização crítica"
    )
    dados = json.loads(conteudo)
    assert dados["versao"] == "0.5.0"
    assert dados["obrigatoria"] is True
    assert dados["mensagem"] == "Atualização crítica"
    assert "timestamp" in dados


def test_gerar_conteudo_flatpakref() -> None:
    """Gera arquivo .flatpakref estruturado no padrão INI do Flatpak."""
    conteudo = gerar_conteudo_flatpakref(
        nome_app="com.arestaclimb.Editor",
        branch="stable",
        titulo="Editor Aresta",
        url_repo="https://serving.arestaclimb.com/flatpak/repo",
        chave_gpg_base64="GPG_BASE64",
        url_icone="https://serving.arestaclimb.com/flatpak/logo.png",
    )
    parser = configparser.ConfigParser()
    parser.read_string(conteudo)
    assert parser.has_section("Flatpak Ref")
    assert parser.get("Flatpak Ref", "Name") == "com.arestaclimb.Editor"
    assert parser.get("Flatpak Ref", "Branch") == "stable"
    assert parser.get("Flatpak Ref", "Title") == "Editor Aresta"
    assert parser.get("Flatpak Ref", "Url") == "https://serving.arestaclimb.com/flatpak/repo"
    assert parser.get("Flatpak Ref", "SuggestRemoteName") == "aresta"
    assert parser.get("Flatpak Ref", "IsRuntime") == "false"
    assert parser.get("Flatpak Ref", "Icon") == "https://serving.arestaclimb.com/flatpak/logo.png"
    assert parser.get("Flatpak Ref", "Homepage") == "https://arestaclimb.com"
    assert parser.get("Flatpak Ref", "Comment") != ""
    assert parser.get("Flatpak Ref", "Description") != ""
    assert parser.get("Flatpak Ref", "GPGKey") == "GPG_BASE64"
    assert "flathub" in parser.get("Flatpak Ref", "RuntimeRepo")


def test_gerar_conteudo_flatpakrepo() -> None:
    """Gera arquivo .flatpakrepo no formato padrão aceito pelo flatpak remote-add."""
    conteudo = gerar_conteudo_flatpakrepo(
        titulo="Aresta Climb",
        url_repo="https://serving.arestaclimb.com/flatpak/repo",
        homepage="https://arestaclimb.com",
        comentario="Repositório oficial",
        descricao="Repositório do Editor",
        url_icone="https://serving.arestaclimb.com/flatpak/logo.png",
        chave_gpg_base64="GPG_BASE64",
    )
    parser = configparser.ConfigParser()
    parser.read_string(conteudo)
    assert parser.has_section("Flatpak Repo")
    assert parser.get("Flatpak Repo", "Title") == "Aresta Climb"
    assert parser.get("Flatpak Repo", "Url") == "https://serving.arestaclimb.com/flatpak/repo"
    assert parser.get("Flatpak Repo", "GPGKey") == "GPG_BASE64"
    assert parser.get("Flatpak Repo", "Icon") == "https://serving.arestaclimb.com/flatpak/logo.png"


def test_determinar_tipo_conteudo_flatpak() -> None:
    """Determina corretamente o Content-Type para artefatos do repositório OSTree e metadados."""
    assert determinar_tipo_conteudo_flatpak(Path("version.json")) == "application/json"
    assert (
        determinar_tipo_conteudo_flatpak(Path("com.arestaclimb.Editor.flatpakref"))
        == "application/vnd.flatpak.ref"
    )
    assert (
        determinar_tipo_conteudo_flatpak(Path("aresta.flatpakrepo"))
        == "application/vnd.flatpak.repo"
    )
    assert (
        determinar_tipo_conteudo_flatpak(Path("EditorAresta-0.5.0.flatpak"))
        == "application/vnd.flatpak"
    )
    assert determinar_tipo_conteudo_flatpak(Path("logo.png")) == "image/png"
    assert determinar_tipo_conteudo_flatpak(Path("summary")) == "application/octet-stream"
    assert determinar_tipo_conteudo_flatpak(Path("summary.sig")) == "application/octet-stream"
    assert (
        determinar_tipo_conteudo_flatpak(Path("objects/ab/1234.filez"))
        == "application/octet-stream"
    )


def test_publicador_flatpak_r2_inicializacao_cliente_s3(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testa inicialização do cliente S3 real e via fábrica a partir das variáveis de ambiente."""
    _limpar_env_cloudflare(monkeypatch)
    monkeypatch.setenv("CLOUDFLARE_S3_API_URL", "https://fake.r2.cloudflarestorage.com")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "fake_key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "fake_secret")
    monkeypatch.setenv("CLOUDFLARE_ZONE_ID", "fake_zone")
    monkeypatch.setenv("CLOUDFLARE_CACHE_PURGE_API_TOKEN", "fake_token")

    publicador_real = PublicadorFlatpakR2()
    cliente_real = publicador_real.cliente_s3
    assert cliente_real.meta.endpoint_url == "https://fake.r2.cloudflarestorage.com"
    assert cliente_real.meta.config.signature_version == "s3v4"
    assert publicador_real.zone_id == "fake_zone"
    assert publicador_real.api_token == "fake_token"

    chamadas: list[dict[str, Any]] = []

    def fabrica_captura(*args: Any, **kwargs: Any) -> ClienteR2Fake:
        chamadas.append({"args": args, "kwargs": kwargs})
        return ClienteR2Fake()

    publicador_fabrica = PublicadorFlatpakR2(fabrica_cliente_s3=fabrica_captura)
    _ = publicador_fabrica.cliente_s3
    assert chamadas[0]["args"] == ("s3",)
    assert chamadas[0]["kwargs"]["endpoint_url"] == "https://fake.r2.cloudflarestorage.com"
    assert chamadas[0]["kwargs"]["aws_access_key_id"] == "fake_key"
    assert chamadas[0]["kwargs"]["aws_secret_access_key"] == "fake_secret"


def test_publicador_flatpak_r2_listar_chaves_remotas_paginacao() -> None:
    """Verifica se listar_chaves_remotas pagina corretamente múltiplos blocos de chaves."""
    cliente_paginado = _ClienteR2Paginado(tamanho_pagina=2)
    for chave in (
        "flatpak/repo/objects/k1",
        "flatpak/repo/objects/k2",
        "flatpak/repo/objects/k3",
    ):
        cliente_paginado.put_object(Bucket="aresta-serving", Key=chave, Body=b"dados")

    publicador = PublicadorFlatpakR2(cliente_s3=cliente_paginado)
    chaves = publicador.listar_chaves_remotas("flatpak/repo/objects/")

    assert chaves == {
        "flatpak/repo/objects/k1",
        "flatpak/repo/objects/k2",
        "flatpak/repo/objects/k3",
    }


def test_publicador_flatpak_r2_listar_chaves_remotas_sem_paginador() -> None:
    """Verifica fallback para list_objects_v2 direto quando get_paginator não existir."""
    cliente_r2 = ClienteR2Fake()
    cliente_r2.put_object(Bucket="aresta-serving", Key="prefixo/direto_1", Body=b"x")

    publicador = PublicadorFlatpakR2(cliente_s3=cliente_r2)
    chaves = publicador.listar_chaves_remotas("prefixo/")

    assert chaves == {"prefixo/direto_1"}


def test_publicador_flatpak_r2_listar_chaves_remotas_sem_metodos_listagem() -> None:
    """Quando o cliente não expõe nenhum método de listagem, retorna conjunto vazio."""
    publicador = PublicadorFlatpakR2(cliente_s3=_ClienteSemListagem())
    assert publicador.listar_chaves_remotas("prefixo/") == set()


def test_publicador_flatpak_r2_listar_chaves_remotas_falha_ignora_excecao() -> None:
    """Quando list_objects falha com exceção, retorna conjunto vazio sem quebrar."""
    cliente_r2 = ClienteR2Fake()
    cliente_r2.configurar_falha("list_objects_v2", "Erro de conexão S3")

    publicador = PublicadorFlatpakR2(cliente_s3=cliente_r2)
    chaves = publicador.listar_chaves_remotas("prefixo/")

    assert chaves == set()


def test_publicador_flatpak_r2_sincronizar_diretorio_sem_arquivos(tmp_path: Path) -> None:
    """Diretório existente mas sem arquivos retorna lista vazia imediatamente."""
    dir_vazio = tmp_path / "vazio"
    dir_vazio.mkdir()

    cliente_r2 = ClienteR2Fake()
    publicador = PublicadorFlatpakR2(cliente_s3=cliente_r2)
    resultado = publicador.sincronizar_diretorio_ostree(dir_vazio)

    assert resultado == []
    assert cliente_r2.historico_uploads == []


def test_publicador_flatpak_r2_sincronizar_diretorio_ostree(tmp_path: Path) -> None:
    """Testa sincronização incremental e concorrente de arquivos do repositório local com o R2."""
    diretorio_repo = tmp_path / "repo"
    diretorio_repo.mkdir()

    (diretorio_repo / "config").write_text("[core]\nmode=archive-z2\n", encoding="utf-8")
    (diretorio_repo / "summary").write_bytes(b"summary_data")
    pasta_objects = diretorio_repo / "objects" / "ab"
    pasta_objects.mkdir(parents=True)
    (pasta_objects / "novo.filez").write_bytes(b"dados_novos")
    (pasta_objects / "existente.filez").write_bytes(b"dados_existentes")

    cliente_r2 = _ClienteR2Paginado()
    cliente_r2.put_object(
        Bucket="aresta-serving",
        Key="flatpak/repo/objects/ab/existente.filez",
        Body=b"dados_existentes",
    )

    publicador = PublicadorFlatpakR2(cliente_s3=cliente_r2)
    chaves_enviadas = publicador.sincronizar_diretorio_ostree(diretorio_repo, max_workers=4)

    assert "flatpak/repo/config" in chaves_enviadas
    assert "flatpak/repo/summary" in chaves_enviadas
    assert "flatpak/repo/objects/ab/novo.filez" in chaves_enviadas
    assert "flatpak/repo/objects/ab/existente.filez" not in chaves_enviadas

    for chave in chaves_enviadas:
        assert (
            cliente_r2.extra_args_por_chave[chave].get("CacheControl")
            == "public, max-age=31536000, immutable"
        )


def test_publicador_flatpak_r2_sincronizar_diretorio_inexistente(tmp_path: Path) -> None:
    """Sincronizar diretório inexistente levanta FileNotFoundError."""
    publicador = PublicadorFlatpakR2(cliente_s3=ClienteR2Fake())
    with pytest.raises(FileNotFoundError):
        publicador.sincronizar_diretorio_ostree(tmp_path / "caminho_inexistente")


def test_publicador_flatpak_r2_publicar_metadados(tmp_path: Path) -> None:
    """Testa geração local e envio para o R2 dos metadados incluindo logo.png padrão."""
    cliente_r2 = _ClienteR2ComExtraArgs()
    publicador = PublicadorFlatpakR2(cliente_s3=cliente_r2)

    arquivos = publicador.publicar_metadados(
        versao="0.5.0",
        chave_gpg_base64="GPG_VALIDA",
        diretorio_saida=tmp_path,
        obrigatoria=True,
    )

    assert "version.json" in arquivos
    assert "com.arestaclimb.Editor.flatpakref" in arquivos
    assert "aresta.flatpakrepo" in arquivos
    assert "logo.png" in arquivos

    for path in arquivos.values():
        assert path.exists()

    assert len(cliente_r2.historico_uploads) == 4
    extra_por_chave = cliente_r2.extra_args_por_chave
    assert extra_por_chave["flatpak/logo.png"].get("ContentType") == "image/png"
    assert (
        extra_por_chave["flatpak/com.arestaclimb.Editor.flatpakref"].get("ContentType")
        == "application/vnd.flatpak.ref"
    )
    assert (
        extra_por_chave["flatpak/com.arestaclimb.Editor.flatpakref"].get("ContentDisposition")
        == 'attachment; filename="com.arestaclimb.Editor.flatpakref"'
    )
    assert (
        extra_por_chave["flatpak/aresta.flatpakrepo"].get("ContentType")
        == "application/vnd.flatpak.repo"
    )
    assert (
        extra_por_chave["flatpak/aresta.flatpakrepo"].get("ContentDisposition")
        == 'attachment; filename="aresta.flatpakrepo"'
    )


def test_publicador_flatpak_r2_publicar_metadados_icone_customizado(tmp_path: Path) -> None:
    """Testa publicação de metadados especificando caminho customizado para o ícone."""
    cliente_r2 = ClienteR2Fake()
    publicador = PublicadorFlatpakR2(cliente_s3=cliente_r2)
    icone_custom = tmp_path / "icone_custom.png"
    icone_custom.write_bytes(b"\x89PNG\r\n\x1a\nfake_custom_icon")

    arquivos = publicador.publicar_metadados(
        versao="0.5.0",
        chave_gpg_base64="GPG_VALIDA",
        diretorio_saida=tmp_path / "saida",
        caminho_icone=icone_custom,
    )

    assert "logo.png" in arquivos
    assert (tmp_path / "saida" / "logo.png").read_bytes() == icone_custom.read_bytes()
    assert (
        cliente_r2.obter_conteudo("aresta-serving", "flatpak/logo.png") == icone_custom.read_bytes()
    )


def test_publicador_flatpak_r2_publicar_metadados_icone_inexistente_levanta_erro(
    tmp_path: Path,
) -> None:
    """Passar caminho de ícone inexistente levanta FileNotFoundError."""
    publicador = PublicadorFlatpakR2(cliente_s3=ClienteR2Fake())
    with pytest.raises(FileNotFoundError, match="Arquivo de ícone não encontrado"):
        publicador.publicar_metadados(
            versao="0.5.0",
            chave_gpg_base64="GPG_VALIDA",
            diretorio_saida=tmp_path,
            caminho_icone=tmp_path / "nao_existe.png",
        )


def test_publicador_flatpak_r2_publicar_metadados_sem_icone_disponivel(tmp_path: Path) -> None:
    """Quando o ícone padrão não existe e nenhum foi fornecido, publica os 3 metadados sem falhar."""
    cliente_r2 = ClienteR2Fake()
    publicador = PublicadorFlatpakR2(cliente_s3=cliente_r2)

    arquivos = publicador.publicar_metadados(
        versao="0.5.0",
        chave_gpg_base64="GPG_VALIDA",
        diretorio_saida=tmp_path,
        caminho_icone=None,
        caminho_icone_padrao=tmp_path / "icone_fantasma.png",
    )

    assert "logo.png" not in arquivos
    assert len(cliente_r2.historico_uploads) == 3


def test_publicador_flatpak_r2_publicar_metadados_sem_chave_gpg_levanta_erro(
    tmp_path: Path,
) -> None:
    """Testa que tentar publicar metadados sem chave pública GPG levanta ValueError."""
    publicador = PublicadorFlatpakR2(cliente_s3=ClienteR2Fake())
    with pytest.raises(ValueError, match="chave pública GPG"):
        publicador.publicar_metadados(
            versao="0.5.0",
            chave_gpg_base64="",
            diretorio_saida=tmp_path,
        )


def test_publicador_flatpak_r2_purgar_cache_sucesso() -> None:
    """Testa chamada real com sucesso à API de purgação da Cloudflare."""
    with ServidorHttpReleaseFake(status_resposta=200) as servidor_cf:
        publicador = PublicadorFlatpakR2(
            zone_id="fake_zone",
            api_token="fake_token",
            url_api_cloudflare=servidor_cf.url_base,
        )
        sucesso = publicador.purgar_cache(["https://serving.arestaclimb.com/flatpak/version.json"])
        assert sucesso is True
        assert len(servidor_cf.requisicoes) == 1
        req = servidor_cf.requisicoes[0]
        assert req.caminho == "/zones/fake_zone/purge_cache"
        assert req.cabecalhos["authorization"] == "Bearer fake_token"
        assert req.cabecalhos["content-type"] == "application/json"
        assert req.corpo_json["files"] == ["https://serving.arestaclimb.com/flatpak/version.json"]


def test_publicador_flatpak_r2_purgar_cache_credenciais_ausentes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tentativa de purgar sem zone_id ou api_token levanta ValueError."""
    _limpar_env_cloudflare(monkeypatch)
    publicador = PublicadorFlatpakR2(zone_id=None, api_token=None)
    with pytest.raises(ValueError, match="Credenciais da Cloudflare ausentes"):
        publicador.purgar_cache(["https://fake.url"])


def test_publicador_flatpak_r2_purgar_cache_erro_http() -> None:
    """Erro HTTP na API da Cloudflare levanta RuntimeError com detalhes."""
    with ServidorHttpReleaseFake(status_resposta=403) as servidor_cf:
        publicador = PublicadorFlatpakR2(
            zone_id="fake_zone",
            api_token="fake_token",
            url_api_cloudflare=servidor_cf.url_base,
        )
        with pytest.raises(RuntimeError, match="Falha ao purgar cache do Cloudflare.*403"):
            publicador.purgar_cache(["https://fake.url"])


def test_publicador_flatpak_r2_obter_urls_purga() -> None:
    """Verifica lista canônica de URLs mutáveis para purgação na Cloudflare."""
    publicador = PublicadorFlatpakR2(uri_base="https://serving.arestaclimb.com/flatpak")
    urls = publicador.obter_urls_purga()
    assert "https://serving.arestaclimb.com/flatpak/repo/summary" in urls
    assert "https://serving.arestaclimb.com/flatpak/repo/summary.sig" in urls
    assert "https://serving.arestaclimb.com/flatpak/version.json" in urls
    assert "https://serving.arestaclimb.com/flatpak/com.arestaclimb.Editor.flatpakref" in urls
    assert "https://serving.arestaclimb.com/flatpak/aresta.flatpakrepo" in urls
    assert "https://serving.arestaclimb.com/flatpak/logo.png" in urls

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import json
import subprocess
import sys
import threading
import urllib.error
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from botocore.exceptions import ClientError

from serving.cliente_r2_fake import ClienteR2Fake
from serving.update_serving import (
    CloudflarePurger,
    Deployer,
    get_db_version,
    load_arquivos_serving,
)


@contextmanager
def _servidor_http_local(
    status_resposta: int = 200,
) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """Sobe um servidor HTTP loopback real em porta efêmera para testar requisições urllib."""
    requisicoes: list[dict[str, Any]] = []

    class _Manipulador(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            tamanho = int(self.headers.get("Content-Length", "0"))
            corpo_bruto = self.rfile.read(tamanho) if tamanho > 0 else b""
            requisicoes.append(
                {
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": json.loads(corpo_bruto.decode("utf-8")) if corpo_bruto else None,
                }
            )
            self.send_response(status_resposta)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"success": true}')

        def log_message(self, format: str, *args: Any) -> None:
            del format, args

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Manipulador)
    porta = servidor.server_address[1]
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{porta}", requisicoes
    finally:
        servidor.shutdown()
        servidor.server_close()
        thread.join(timeout=2)


class _PurgerRegistrador(CloudflarePurger):
    """Subclasse leve em memória para observar purgas sem rede nos testes de Deployer."""

    def __init__(self) -> None:
        super().__init__()
        self.versoes_purgadas: list[str] = []
        self.tags_vitrine_purgadas: list[list[str]] = []

    def purge_manifests(self, db_version: str) -> None:
        self.versoes_purgadas.append(db_version)

    def purgar_vitrine_tags(self, slugs_croquis: list[str]) -> None:
        self.tags_vitrine_purgadas.append(list(slugs_croquis))


def criar_manifesto(arquivos_dict: dict[str, str]) -> str:
    lines = ["arquivos:"]
    for k, v in arquivos_dict.items():
        lines.append(f"- caminho_relativo: {k}")
        lines.append(f"  checksum_sha256: {v}")
    return "\n".join(lines)


def test_get_db_version_falha_rapido_em_sintaxe_invalida(tmp_path: Path) -> None:
    migracoes_dir = tmp_path / "migracoes"
    migracoes_dir.mkdir()
    (migracoes_dir / "0001_invalido.py").write_text("def quebrado(:\n", encoding="utf-8")

    with pytest.raises(SyntaxError):
        get_db_version(diretorio_migracoes=migracoes_dir)


def test_update_serving_importa_sem_google_protobuf_e_sem_gerar_malha_estrada_lib(
    tmp_path: Path,
) -> None:
    """Garante em processo isolado que o fluxo de deploy não depende de google.protobuf
    nem importa scripts.gerar_malha_estrada_lib."""
    caminho_db = tmp_path / "catalogo.db"
    codigo = (
        "import sys\n"
        "from pathlib import Path\n"
        "BLOQUEADOS = {\n"
        "    'google',\n"
        "    'google.protobuf',\n"
        "    'aresta_api.proto.generated.croqui_pb2',\n"
        "    'scripts.gerar_malha_estrada_lib',\n"
        "}\n"
        "class _Bloqueador:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname in BLOQUEADOS or any(fullname.startswith(b + '.') for b in BLOQUEADOS):\n"
        "            raise ModuleNotFoundError(f'Bloqueado no teste: {fullname}')\n"
        "        return None\n"
        "sys.meta_path.insert(0, _Bloqueador())\n"
        "import scripts.gerar_catalogo_sqlite_lib as mod_catalogo\n"
        "import scripts.gerar_deltas_catalogo\n"
        "import serving.sincronizar_d1_lib\n"
        "import serving.update_serving\n"
        f"caminho = Path({str(caminho_db)!r})\n"
        "con = mod_catalogo.inicializar_banco_catalogo(caminho)\n"
        "con.close()\n"
        "versao = mod_catalogo.obter_versao_catalogo(caminho)\n"
        "assert len(versao) == 16, f'Versão inesperada: {versao}'\n"
    )
    resultado = subprocess.run(
        [sys.executable, "-c", codigo],
        cwd=Path(__file__).resolve().parent.parent,
        capture_output=True,
        text=True,
        check=False,
    )
    assert resultado.returncode == 0, f"stderr: {resultado.stderr}\nstdout: {resultado.stdout}"


def test_get_db_version_escolhe_maior_migracao_e_ignora_testes_e_arquivos_sem_numero(
    tmp_path: Path,
) -> None:
    migracoes_dir = tmp_path / "migracoes"
    migracoes_dir.mkdir()
    (migracoes_dir / "0001_initial.py").write_text("# Migração inicial\nx = 1\n", encoding="utf-8")
    (migracoes_dir / "0002_add_field.py").write_text(
        "# Outra migração\nAFETA_VERSAO_SERVING: int = 1\n", encoding="utf-8"
    )
    (migracoes_dir / "0003_algo_test.py").write_text("", encoding="utf-8")
    (migracoes_dir / "ignore.py").write_text("# Sem dígito\n", encoding="utf-8")
    (migracoes_dir / "0010_latest.py").write_text("# Última migração\n", encoding="utf-8")

    assert get_db_version(diretorio_migracoes=migracoes_dir) == "v10"


def test_get_db_version_ignora_migracao_database_only(tmp_path: Path) -> None:
    """Garante que migrações que declaram AFETA_VERSAO_SERVING = False não incrementem a versão de serving."""
    migracoes_dir = tmp_path / "migracoes"
    migracoes_dir.mkdir()

    (migracoes_dir / "0004_adicionar_campos.py").write_text(
        "# Migração normal\nAFETA_VERSAO_SERVING = True\n", encoding="utf-8"
    )
    (migracoes_dir / "0005_migrar_uids_e_rotulos.py").write_text(
        "# Migração restrita ao banco de dados interno\nAFETA_VERSAO_SERVING: bool = False\n",
        encoding="utf-8",
    )
    (migracoes_dir / "0006_outra_migracao_interna.py").write_text(
        "AFETA_VERSAO_SERVING = False\n",
        encoding="utf-8",
    )
    (migracoes_dir / "0002_constante_dinamica.py").write_text(
        "OUTRO: int = 1\nFLAG_DINAMICA = True\nAFETA_VERSAO_SERVING = FLAG_DINAMICA\n",
        encoding="utf-8",
    )
    (migracoes_dir / "0003_anotacao_sem_constante.py").write_text(
        "AFETA_VERSAO_SERVING: bool\n",
        encoding="utf-8",
    )
    (migracoes_dir / "0001_anotacao_dinamica.py").write_text(
        "VALOR = True\nAFETA_VERSAO_SERVING: bool = VALOR\n",
        encoding="utf-8",
    )
    (migracoes_dir / "0005_migrar_uids_e_rotulos_test.py").write_text("", encoding="utf-8")

    assert get_db_version(diretorio_migracoes=migracoes_dir) == "v4"
    assert get_db_version().startswith("v")


def test_get_db_version_retorna_v0_quando_diretorio_inexistente(tmp_path: Path) -> None:
    assert get_db_version(diretorio_migracoes=tmp_path / "inexistente") == "v0"


def test_load_arquivos_serving() -> None:
    data = criar_manifesto({"a.txt": "hashA", "b.png": "hashB"})
    parsed = load_arquivos_serving(data)
    assert parsed["arquivos"][0]["caminho_relativo"] == "a.txt"
    assert parsed["arquivos"][0]["checksum_sha256"] == "hashA"
    assert parsed["arquivos"][1]["caminho_relativo"] == "b.png"
    assert parsed["arquivos"][1]["checksum_sha256"] == "hashB"


def test_deployer_init_repassa_endpoint_r2_para_fabrica_s3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chamadas: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def _fabrica_fake(*args: Any, **kwargs: Any) -> ClienteR2Fake:
        chamadas.append((args, kwargs))
        return ClienteR2Fake()

    monkeypatch.setenv("R2_ENDPOINT_URL", "https://fake-r2.cloudflarestorage.com")
    Deployer(generated_dir=tmp_path, db_version="v1", fabrica_cliente_s3=_fabrica_fake)
    assert chamadas[0][1]["endpoint_url"] == "https://fake-r2.cloudflarestorage.com"

    chamadas.clear()
    monkeypatch.delenv("R2_ENDPOINT_URL", raising=False)
    Deployer(generated_dir=tmp_path, db_version="v1", fabrica_cliente_s3=_fabrica_fake)
    assert "endpoint_url" not in chamadas[0][1]


def test_cloudflare_purger_sucesso_via_http_real(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLOUDFLARE_ZONE_ID", "fake-zone")
    monkeypatch.setenv("CLOUDFLARE_CACHE_PURGE_API_TOKEN", "fake-token")

    with _servidor_http_local(status_resposta=200) as (url_base, requisicoes):
        purger = CloudflarePurger(url_api_cloudflare=url_base)
        purger.purge_manifests("v1")

    assert len(requisicoes) == 1
    req = requisicoes[0]
    assert req["path"] == "/zones/fake-zone/purge_cache"
    assert req["headers"]["authorization"] == "Bearer fake-token"
    assert req["headers"]["content-type"] == "application/json"
    assert req["body"] == {
        "files": [
            "https://serving.arestaclimb.com/v1/indice.binarypb",
            "https://serving.arestaclimb.com/v1/indice.yaml",
            "https://serving.arestaclimb.com/v1/arquivos_serving.yaml",
            "https://serving.arestaclimb.com/v1/catalogo.db",
            "https://serving.arestaclimb.com/v1/picos_parceiros.binarypb",
        ]
    }


def test_cloudflare_purger_credenciais_ausentes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLOUDFLARE_ZONE_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_CACHE_PURGE_API_TOKEN", raising=False)
    purger = CloudflarePurger()

    with pytest.raises(ValueError, match="Credenciais do Cloudflare ausentes"):
        purger.purge_manifests("v1")


def test_cloudflare_purger_erro_http_propaga_excecao(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLOUDFLARE_ZONE_ID", "fake-zone")
    monkeypatch.setenv("CLOUDFLARE_CACHE_PURGE_API_TOKEN", "fake-token")

    with _servidor_http_local(status_resposta=403) as (url_base, _requisicoes):
        purger = CloudflarePurger(url_api_cloudflare=url_base)
        with pytest.raises(urllib.error.HTTPError) as exc:
            purger.purge_manifests("v1")
        assert exc.value.code == 403


def test_execute_propaga_client_error_inesperado_ao_ler_manifesto_remoto(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("R2_BUCKET", "aresta")
    fake_r2 = ClienteR2Fake()
    fake_r2.configurar_falha("get_object", "Denied", codigo="AccessDenied")
    deployer = Deployer(
        generated_dir=tmp_path,
        db_version="v1",
        cliente_s3=fake_r2,
        purger=_PurgerRegistrador(),
        executor_git=lambda _cmd: None,
        sincronizador_d1=lambda **_kw: None,
    )

    with pytest.raises(ClientError) as exc:
        deployer.execute()
    assert exc.value.response["Error"]["Code"] == "AccessDenied"


def test_execute_falha_quando_manifesto_local_inexistente(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("R2_BUCKET", "aresta")
    deployer = Deployer(
        generated_dir=tmp_path,
        db_version="v1",
        cliente_s3=ClienteR2Fake(),
        purger=_PurgerRegistrador(),
        executor_git=lambda _cmd: None,
        sincronizador_d1=lambda **_kw: None,
    )

    with pytest.raises(FileNotFoundError, match="Manifesto local não encontrado"):
        deployer.execute()


def test_full_deploy_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("R2_BUCKET", "aresta")
    gen_dir = tmp_path / "generated"
    gen_dir.mkdir()
    fake_r2 = ClienteR2Fake()
    purger = _PurgerRegistrador()
    comandos_git: list[list[str]] = []
    chamadas_d1: list[tuple[Path, Path | None]] = []

    local_arquivos = {
        "indice.binarypb": "hash1",
        "catalogo.db": "hash_cat",
        "pico/compilado.binarypb": "hash2",
    }
    (gen_dir / "arquivos_serving.yaml").write_bytes(criar_manifesto(local_arquivos).encode("utf-8"))
    (gen_dir / "indice.binarypb").write_bytes(b"content1")
    (gen_dir / "catalogo.db").write_bytes(b"sqlite-new")
    (gen_dir / "pico").mkdir()
    (gen_dir / "pico/compilado.binarypb").write_bytes(b"content2")

    deployer = Deployer(
        generated_dir=gen_dir,
        db_version="v1",
        cliente_s3=fake_r2,
        purger=purger,
        executor_git=comandos_git.append,
        sincronizador_d1=lambda *, caminho_catalogo_novo, caminho_catalogo_anterior_r2: (
            chamadas_d1.append((caminho_catalogo_novo, caminho_catalogo_anterior_r2))
        ),
    )
    deployer.execute()

    assert comandos_git == [
        ["git", "checkout", "HEAD", "--ignore-skip-worktree-bits", "--", "generated/"]
    ]
    assert chamadas_d1 == [(gen_dir / "catalogo.db", None)]
    assert set(fake_r2.listar_chaves("aresta")) == {
        "v1/arquivos_serving.yaml",
        "v1/indice.binarypb",
        "v1/catalogo.db",
        "v1/pico/compilado.binarypb",
    }
    assert purger.versoes_purgadas == ["v1"]
    assert purger.tags_vitrine_purgadas == [["pico"]]


def test_delta_deploy_sincroniza_d1_antes_do_upload_r2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("R2_BUCKET", "aresta")
    gen_dir = tmp_path / "generated"
    gen_dir.mkdir()
    fake_r2 = ClienteR2Fake()
    purger = _PurgerRegistrador()
    comandos_git: list[list[str]] = []

    remoto_arquivos = {
        "indice.binarypb": "hash_old",
        "catalogo.db": "hash_cat_old",
        "mantido.png": "hash_same",
        "deletado.txt": "hash_del",
    }
    fake_r2.put_object(
        Bucket="aresta",
        Key="v1/arquivos_serving.yaml",
        Body=criar_manifesto(remoto_arquivos).encode("utf-8"),
    )
    fake_r2.put_object(Bucket="aresta", Key="v1/catalogo.db", Body=b"sqlite-old-from-r2")
    fake_r2.put_object(Bucket="aresta", Key="v1/deletado.txt", Body=b"apagar")

    local_arquivos = {
        "indice.binarypb": "hash_new",
        "catalogo.db": "hash_cat_new",
        "mantido.png": "hash_same",
        "novo_pico/compilado.binarypb": "hash_add",
    }
    (gen_dir / "arquivos_serving.yaml").write_bytes(criar_manifesto(local_arquivos).encode("utf-8"))
    (gen_dir / "indice.binarypb").write_bytes(b"new1")
    (gen_dir / "catalogo.db").write_bytes(b"sqlite-new-local")
    (gen_dir / "novo_pico").mkdir()
    (gen_dir / "novo_pico/compilado.binarypb").write_bytes(b"new2")

    bytes_anterior_recebido: list[bytes] = []

    def _verificar_sync_d1(
        caminho_catalogo_novo: Path, caminho_catalogo_anterior_r2: Path | None
    ) -> str:
        assert caminho_catalogo_anterior_r2 is not None
        bytes_anterior_recebido.append(caminho_catalogo_anterior_r2.read_bytes())
        assert fake_r2.obter_conteudo("aresta", "v1/catalogo.db") == b"sqlite-old-from-r2"
        return "delta"

    deployer = Deployer(
        generated_dir=gen_dir,
        db_version="v1",
        cliente_s3=fake_r2,
        purger=purger,
        executor_git=comandos_git.append,
        sincronizador_d1=_verificar_sync_d1,
    )
    deployer.execute()

    assert bytes_anterior_recebido == [b"sqlite-old-from-r2"]
    assert comandos_git == [
        [
            "git",
            "checkout",
            "HEAD",
            "--ignore-skip-worktree-bits",
            "--",
            "generated/arquivos_serving.yaml",
            "generated/catalogo.db",
            "generated/indice.binarypb",
            "generated/novo_pico/compilado.binarypb",
        ]
    ]
    assert fake_r2.obter_conteudo("aresta", "v1/catalogo.db") == b"sqlite-new-local"
    assert fake_r2.obter_conteudo("aresta", "v1/deletado.txt") is None


def test_delta_deploy_falha_d1_aborta_antes_de_alterar_r2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("R2_BUCKET", "aresta")
    gen_dir = tmp_path / "generated"
    gen_dir.mkdir()
    fake_r2 = ClienteR2Fake()

    fake_r2.put_object(
        Bucket="aresta",
        Key="v1/arquivos_serving.yaml",
        Body=criar_manifesto({"indice.binarypb": "old", "catalogo.db": "old"}).encode("utf-8"),
    )
    fake_r2.put_object(Bucket="aresta", Key="v1/catalogo.db", Body=b"sqlite-old-from-r2")

    (gen_dir / "arquivos_serving.yaml").write_bytes(
        criar_manifesto({"indice.binarypb": "new", "catalogo.db": "new"}).encode("utf-8")
    )
    (gen_dir / "indice.binarypb").write_bytes(b"new1")
    (gen_dir / "catalogo.db").write_bytes(b"sqlite-new-local")

    def _falhar_d1(**_kw: Any) -> None:
        raise RuntimeError("Falha no D1")

    deployer = Deployer(
        generated_dir=gen_dir,
        db_version="v1",
        cliente_s3=fake_r2,
        purger=_PurgerRegistrador(),
        executor_git=lambda _cmd: None,
        sincronizador_d1=_falhar_d1,
    )
    with pytest.raises(RuntimeError, match="Falha no D1"):
        deployer.execute()

    assert fake_r2.obter_conteudo("aresta", "v1/catalogo.db") == b"sqlite-old-from-r2"


def test_execute_propaga_client_error_inesperado_ao_baixar_catalogo_anterior_d1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("R2_BUCKET", "aresta")
    gen_dir = tmp_path / "generated"
    gen_dir.mkdir()
    fake_r2 = ClienteR2Fake()
    fake_r2.configurar_falha(
        "get_object", "S3 error", codigo="InternalError", chave="v1/catalogo.db"
    )

    (gen_dir / "arquivos_serving.yaml").write_bytes(
        criar_manifesto({"catalogo.db": "h1"}).encode("utf-8")
    )
    (gen_dir / "catalogo.db").write_bytes(b"sqlite-local")

    deployer = Deployer(
        generated_dir=gen_dir,
        db_version="v1",
        cliente_s3=fake_r2,
        purger=_PurgerRegistrador(),
        executor_git=lambda _cmd: None,
        sincronizador_d1=lambda **_kw: None,
    )
    with pytest.raises(ClientError) as exc:
        deployer.execute()
    assert exc.value.response["Error"]["Code"] == "InternalError"


def test_delta_deploy_sem_alteracoes_pula_deploy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("R2_BUCKET", "aresta")
    gen_dir = tmp_path / "generated"
    gen_dir.mkdir()
    fake_r2 = ClienteR2Fake()
    arquivos = {"indice.binarypb": "same", "compilado.binarypb": "same"}
    data = criar_manifesto(arquivos).encode("utf-8")
    fake_r2.put_object(Bucket="aresta", Key="v1/arquivos_serving.yaml", Body=data)
    (gen_dir / "arquivos_serving.yaml").write_bytes(data)

    deployer = Deployer(
        generated_dir=gen_dir,
        db_version="v1",
        cliente_s3=fake_r2,
        purger=_PurgerRegistrador(),
        executor_git=lambda _cmd: None,
        sincronizador_d1=lambda **_kw: None,
    )
    deployer.execute()

    out, _ = capsys.readouterr()
    assert "Nenhum arquivo modificado. Deploy pulado." in out


def test_delta_deploy_apenas_compilado_inclui_indice_e_catalogo_no_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("R2_BUCKET", "aresta")
    gen_dir = tmp_path / "generated"
    gen_dir.mkdir()
    fake_r2 = ClienteR2Fake()
    comandos_git: list[list[str]] = []

    remoto = {"indice.binarypb": "same", "catalogo.db": "same", "compilado.binarypb": "old"}
    fake_r2.put_object(
        Bucket="aresta",
        Key="v1/arquivos_serving.yaml",
        Body=criar_manifesto(remoto).encode("utf-8"),
    )

    local = {"indice.binarypb": "same", "catalogo.db": "same", "compilado.binarypb": "new"}
    (gen_dir / "arquivos_serving.yaml").write_text(criar_manifesto(local), encoding="utf-8")
    (gen_dir / "compilado.binarypb").write_bytes(b"content")

    deployer = Deployer(
        generated_dir=gen_dir,
        db_version="v1",
        cliente_s3=fake_r2,
        purger=_PurgerRegistrador(),
        executor_git=comandos_git.append,
        sincronizador_d1=lambda **_kw: None,
    )
    deployer.execute()

    assert comandos_git == [
        [
            "git",
            "checkout",
            "HEAD",
            "--ignore-skip-worktree-bits",
            "--",
            "generated/arquivos_serving.yaml",
            "generated/catalogo.db",
            "generated/compilado.binarypb",
            "generated/indice.binarypb",
        ]
    ]


def test_upload_define_content_types_por_extensao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("R2_BUCKET", "aresta")
    gen_dir = tmp_path / "generated"
    gen_dir.mkdir()
    fake_r2 = ClienteR2Fake()

    arquivos_teste = {
        "doc.pdf": "application/pdf",
        "imagem.webp": "image/webp",
        "foto.jpg": "image/jpeg",
        "icone.png": "image/png",
        "texto.md": "text/markdown; charset=utf-8",
        "config.yaml": "text/yaml; charset=utf-8",
        "binario.bin": "application/octet-stream",
    }
    manifesto: dict[str, str] = {}
    for nome in arquivos_teste:
        (gen_dir / nome).write_bytes(b"dados")
        manifesto[nome] = f"hash_{nome}"
    (gen_dir / "arquivos_serving.yaml").write_bytes(criar_manifesto(manifesto).encode("utf-8"))

    deployer = Deployer(
        generated_dir=gen_dir,
        db_version="v1",
        cliente_s3=fake_r2,
        purger=_PurgerRegistrador(),
        executor_git=lambda _cmd: None,
        sincronizador_d1=lambda **_kw: None,
    )
    deployer.execute()

    for nome, content_type in arquivos_teste.items():
        assert fake_r2.obter_tipo_conteudo("aresta", f"v1/{nome}") == content_type


def test_deploy_envia_arquivos_em_tres_estagios_sequenciais_midias_compilados_manifestos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Garante que mídias cheguem ao R2 antes de compilado.binarypb, e compilado.binarypb antes dos manifestos."""
    monkeypatch.setenv("R2_BUCKET", "aresta")
    gen_dir = tmp_path / "generated"
    gen_dir.mkdir()
    fake_r2 = ClienteR2Fake()
    purger = _PurgerRegistrador()

    local_arquivos = {
        "arquivos_serving.yaml": "hash_manifest",
        "catalogo.db": "hash_cat",
        "indice.binarypb": "hash_ind_bin",
        "indice.yaml": "hash_ind_yaml",
        "picos_parceiros.binarypb": "hash_parc",
        "alfa_pico/compilado.binarypb": "hash_comp_alfa",
        "zed_pico/compilado.binarypb": "hash_comp_zed",
        "zed_pico/imagens/topo.webp": "hash_midia_topo",
        "thumbnails/zed_pico.webp": "hash_thumb",
    }

    for rel_path in local_arquivos:
        caminho = gen_dir / rel_path
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(f"conteudo:{rel_path}".encode())
    (gen_dir / "arquivos_serving.yaml").write_bytes(criar_manifesto(local_arquivos).encode("utf-8"))

    deployer = Deployer(
        generated_dir=gen_dir,
        db_version="v1",
        cliente_s3=fake_r2,
        purger=purger,
        executor_git=lambda _cmd: None,
        sincronizador_d1=lambda **_kw: None,
    )
    deployer.execute()
    assert purger.versoes_purgadas == ["v1"]

    chaves_midia = {"v1/zed_pico/imagens/topo.webp", "v1/thumbnails/zed_pico.webp"}
    chaves_compilados = {"v1/alfa_pico/compilado.binarypb", "v1/zed_pico/compilado.binarypb"}
    chaves_manifestos = {
        "v1/arquivos_serving.yaml",
        "v1/catalogo.db",
        "v1/indice.binarypb",
        "v1/indice.yaml",
        "v1/picos_parceiros.binarypb",
    }

    ordem = fake_r2.historico_uploads
    assert max(ordem.index(k) for k in chaves_midia) < min(
        ordem.index(k) for k in chaves_compilados
    )
    assert max(ordem.index(k) for k in chaves_compilados) < min(
        ordem.index(k) for k in chaves_manifestos
    )

    # Verifica também o caminho de Delta Deploy quando todos os arquivos sofrem atualização
    fake_r2.historico_uploads.clear()
    delta_arquivos = {k: f"{v}_v2" for k, v in local_arquivos.items()}
    (gen_dir / "arquivos_serving.yaml").write_bytes(criar_manifesto(delta_arquivos).encode("utf-8"))
    deployer.execute()
    assert purger.versoes_purgadas == ["v1", "v1"]

    ordem_delta = fake_r2.historico_uploads
    assert max(ordem_delta.index(k) for k in chaves_midia) < min(
        ordem_delta.index(k) for k in chaves_compilados
    )
    assert max(ordem_delta.index(k) for k in chaves_compilados) < min(
        ordem_delta.index(k) for k in chaves_manifestos
    )


def test_purgar_vitrine_tags_sucesso_em_lotes_skip_sem_token_e_erro_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    purger = CloudflarePurger()

    # Sem token: pula sem efetuar nenhuma chamada HTTP
    monkeypatch.delenv("VITRINE_CACHE_PURGE_TOKEN", raising=False)
    with _servidor_http_local(status_resposta=200) as (url_base, reqs_sem_token):
        monkeypatch.setenv("VITRINE_CACHE_PURGE_URL", f"{url_base}/croquis/purgar-cache")
        purger.purgar_vitrine_tags(["br_mg_cipo"])
    assert reqs_sem_token == []

    # Com token e 35 slugs: envia em lotes de até 30 tags com Bearer e User-Agent explícito
    monkeypatch.setenv("VITRINE_CACHE_PURGE_TOKEN", "segredo-vitrine")
    slugs = [f"pico_{i:02d}" for i in range(35)]

    with _servidor_http_local(status_resposta=200) as (url_base, requisicoes):
        monkeypatch.setenv("VITRINE_CACHE_PURGE_URL", f"{url_base}/croquis/purgar-cache")
        purger.purgar_vitrine_tags(slugs)

    assert len(requisicoes) == 2
    assert requisicoes[0]["path"] == "/croquis/purgar-cache"
    assert requisicoes[0]["headers"]["authorization"] == "Bearer segredo-vitrine"
    assert requisicoes[0]["headers"]["user-agent"] == "ArestaServingDeployer/1.0"
    tags_lote_1 = requisicoes[0]["body"]["tags"]
    tags_lote_2 = requisicoes[1]["body"]["tags"]
    assert len(tags_lote_1) == 30
    assert tags_lote_1[0] == "vitrine-indice"
    assert len(tags_lote_2) == 6
    assert [*tags_lote_1, *tags_lote_2] == [
        "vitrine-indice",
        *[f"croqui-pico_{i:02d}" for i in range(35)],
    ]

    # Erro HTTP propaga exceção
    with _servidor_http_local(status_resposta=401) as (url_base, _reqs_erro):
        monkeypatch.setenv("VITRINE_CACHE_PURGE_URL", f"{url_base}/croquis/purgar-cache")
        with pytest.raises(urllib.error.HTTPError) as exc:
            purger.purgar_vitrine_tags(["br_mg_cipo"])
        assert exc.value.code == 401


def test_execute_aciona_purgar_vitrine_tags_com_slugs_afetados_no_full_e_delta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("R2_BUCKET", "aresta")
    gen_dir = tmp_path / "generated"
    gen_dir.mkdir()
    fake_r2 = ClienteR2Fake()
    purger = _PurgerRegistrador()

    local_arquivos = {
        "indice.binarypb": "h1",
        "alfa_pico/compilado.binarypb": "h_alfa_1",
        "beta_pico/compilado.binarypb": "h_beta_1",
    }
    for rel_path in local_arquivos:
        caminho = gen_dir / rel_path
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(b"bin")
    (gen_dir / "arquivos_serving.yaml").write_bytes(criar_manifesto(local_arquivos).encode("utf-8"))

    deployer = Deployer(
        generated_dir=gen_dir,
        db_version="v1",
        cliente_s3=fake_r2,
        purger=purger,
        executor_git=lambda _cmd: None,
        sincronizador_d1=lambda **_kw: None,
    )
    deployer.execute()
    assert purger.tags_vitrine_purgadas == [["alfa_pico", "beta_pico"]]

    # Delta deploy: altera alfa_pico e remove beta_pico, mantém gama_pico intacto
    fake_r2.put_object(
        Bucket="aresta",
        Key="v1/arquivos_serving.yaml",
        Body=criar_manifesto(
            {
                **local_arquivos,
                "gama_pico/compilado.binarypb": "h_gama_fixo",
            }
        ).encode("utf-8"),
    )
    delta_local = {
        "indice.binarypb": "h2",
        "alfa_pico/compilado.binarypb": "h_alfa_2",
        "gama_pico/compilado.binarypb": "h_gama_fixo",
    }
    (gen_dir / "arquivos_serving.yaml").write_bytes(criar_manifesto(delta_local).encode("utf-8"))

    deployer.execute()
    assert purger.tags_vitrine_purgadas == [
        ["alfa_pico", "beta_pico"],
        ["alfa_pico", "beta_pico"],
    ]

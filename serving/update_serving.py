# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import ast
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

RAIZ_REPO = Path(__file__).resolve().parent.parent
sys.path[:] = list(dict.fromkeys([*sys.path, str(RAIZ_REPO)]))

from aresta_api.openapi.generated.python.serving import (
    ROTA_OBTER_CATALOGO_PICOS_PARCEIROS,
    ROTA_OBTER_INDICE_SERVING,
    URL_SERVIDOR_PADRAO,
)
from serving.sincronizar_d1_lib import sincronizar_catalogo_d1


def _migracao_afeta_serving(arquivo: Path) -> bool:
    """Verifica se o script de migração afeta a versão pública do serving de produção.

    Por padrão, toda migração afeta o serving, a menos que declare explicitamente
    AFETA_VERSAO_SERVING = False (para migrações exclusivas do banco de dados/croquis).
    """
    conteudo = arquivo.read_text(encoding="utf-8")
    arvore = ast.parse(conteudo)
    for nodo in arvore.body:
        if isinstance(nodo, ast.Assign):
            for alvo in nodo.targets:
                if isinstance(alvo, ast.Name) and alvo.id == "AFETA_VERSAO_SERVING":
                    if isinstance(nodo.value, ast.Constant):
                        return bool(nodo.value.value)
        elif isinstance(nodo, ast.AnnAssign):
            if isinstance(nodo.target, ast.Name) and nodo.target.id == "AFETA_VERSAO_SERVING":
                if nodo.value and isinstance(nodo.value, ast.Constant):
                    return bool(nodo.value.value)
    return True


def get_db_version(diretorio_migracoes: Path | None = None) -> str:
    base_dir = (
        diretorio_migracoes
        if diretorio_migracoes is not None
        else Path(__file__).resolve().parent.parent / "migracoes"
    )
    max_num = 0
    if base_dir.exists():
        for m in base_dir.glob("*.py"):
            if m.name.endswith("_test.py"):
                continue
            if not _migracao_afeta_serving(m):
                continue
            num_str = "".join(filter(str.isdigit, m.name.split("_")[0]))
            if num_str:
                num = int(num_str)
                if num > max_num:
                    max_num = num
    return f"v{max_num}"


def load_arquivos_serving(content: str) -> dict[str, list[dict[str, str]]]:
    """
    Faz o parse simplificado do arquivos_serving.yaml usando apenas Python nativo.
    Desse jeito não precisamos de instalar dependências pra rodar o script de deploy.
    """
    res: dict[str, str] = {}
    current_path: str | None = None
    for line in content.splitlines():
        line = line.strip()
        if line.startswith("- caminho_relativo:"):
            current_path = line.split(":", 1)[1].strip()
        elif line.startswith("checksum_sha256:") and current_path:
            res[current_path] = line.split(":", 1)[1].strip()
            current_path = None
    return {"arquivos": [{"caminho_relativo": k, "checksum_sha256": v} for k, v in res.items()]}


class CloudflarePurger:
    def __init__(self, *, url_api_cloudflare: str = "https://api.cloudflare.com/client/v4") -> None:
        self._url_api_cloudflare = url_api_cloudflare.rstrip("/")

    def purge_manifests(self, db_version: str) -> None:
        zone_id = os.environ.get("CLOUDFLARE_ZONE_ID")
        api_token = os.environ.get("CLOUDFLARE_CACHE_PURGE_API_TOKEN")

        if not zone_id or not api_token:
            raise ValueError(
                "Credenciais do Cloudflare ausentes (CLOUDFLARE_ZONE_ID ou CLOUDFLARE_CACHE_PURGE_API_TOKEN)."
            )

        base_serving = URL_SERVIDOR_PADRAO.rstrip("/")
        url = f"{self._url_api_cloudflare}/zones/{zone_id}/purge_cache"
        payload = json.dumps(
            {
                "files": [
                    f"{base_serving}{ROTA_OBTER_INDICE_SERVING.format(versao_serving=db_version)}",
                    f"{base_serving}/{db_version}/indice.yaml",
                    f"{base_serving}/{db_version}/arquivos_serving.yaml",
                    f"{base_serving}/{db_version}/catalogo.db",
                    f"{base_serving}{ROTA_OBTER_CATALOGO_PICOS_PARCEIROS.format(versao_serving=db_version)}",
                ]
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"},
            method="POST",
        )

        print("Purgando cache do Cloudflare para os manifestos...")
        try:
            with urllib.request.urlopen(req) as response:
                print(f"Cache purgado com sucesso. Status: {response.status}")
        except urllib.error.HTTPError as e:
            print(f"Erro ao purgar cache: {e.code} {e.reason}")
            raise

    def purgar_vitrine_tags(self, slugs_croquis: list[str]) -> None:
        token = os.environ.get("VITRINE_CACHE_PURGE_TOKEN", "").strip()
        if not token:
            print("VITRINE_CACHE_PURGE_TOKEN não definido; pulando purga de Cache-Tag da vitrine.")
            return

        url = os.environ.get(
            "VITRINE_CACHE_PURGE_URL",
            "https://arestaclimb.com/croquis/purgar-cache",
        ).strip()
        todas_tags = [
            "vitrine-indice",
            *[f"croqui-{slug}" for slug in sorted(set(slugs_croquis)) if slug],
        ]

        print(f"Purgando {len(todas_tags)} Cache-Tags na vitrine web...")
        for indice in range(0, len(todas_tags), 30):
            lote = todas_tags[indice : indice + 30]
            payload = json.dumps({"tags": lote}).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "User-Agent": "ArestaServingDeployer/1.0",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req) as response:
                    print(f"Lote de Cache-Tags da vitrine purgado. Status: {response.status}")
            except urllib.error.HTTPError as erro:
                print(f"Erro ao purgar Cache-Tags da vitrine: {erro.code} {erro.reason}")
                raise


class Deployer:
    def __init__(
        self,
        generated_dir: Path | None = None,
        *,
        db_version: str | None = None,
        cliente_s3: Any | None = None,
        purger: CloudflarePurger | None = None,
        executor_git: Callable[[list[str]], Any] | None = None,
        sincronizador_d1: Callable[..., Any] | None = None,
        fabrica_cliente_s3: Callable[..., Any] | None = None,
    ) -> None:
        self.generated_dir = generated_dir or (Path(__file__).resolve().parent.parent / "generated")
        self.db_version = db_version or get_db_version()
        self.bucket = os.environ.get("R2_BUCKET", "aresta")
        self.purger = purger or CloudflarePurger()
        self._executor_git = executor_git or (lambda cmd: subprocess.run(cmd, check=True))
        self._sincronizador_d1 = sincronizador_d1 or sincronizar_catalogo_d1

        if cliente_s3 is not None:
            self.s3 = cliente_s3
        else:
            fabrica = fabrica_cliente_s3 or boto3.client
            boto_config = Config(max_pool_connections=50)
            endpoint = os.environ.get("R2_ENDPOINT_URL")
            if endpoint:
                self.s3 = fabrica("s3", endpoint_url=endpoint, config=boto_config)
            else:
                self.s3 = fabrica("s3", config=boto_config)

    def _get_remote_manifest(self) -> dict[str, list[dict[str, str]]] | None:
        key = f"{self.db_version}/arquivos_serving.yaml"
        try:
            resp = self.s3.get_object(Bucket=self.bucket, Key=key)
            data = resp["Body"].read().decode("utf-8")
            return load_arquivos_serving(data)
        except ClientError as e:
            if e.response["Error"]["Code"] == "NoSuchKey":
                return None
            raise e

    def _get_local_manifest(self) -> dict[str, list[dict[str, str]]]:
        path = self.generated_dir / "arquivos_serving.yaml"
        if not path.exists():
            raise FileNotFoundError(f"Manifesto local não encontrado: {path}")
        return load_arquivos_serving(path.read_text(encoding="utf-8"))

    def _sincronizar_catalogo_d1(self) -> None:
        caminho_local = self.generated_dir / "catalogo.db"
        if not caminho_local.exists():
            return

        chave_remota = f"{self.db_version}/catalogo.db"
        with tempfile.TemporaryDirectory() as pasta_temp:
            caminho_temp = Path(pasta_temp) / "catalogo_anterior.db"
            caminho_anterior: Path | None = None
            try:
                resp = self.s3.get_object(Bucket=self.bucket, Key=chave_remota)
                caminho_temp.write_bytes(resp["Body"].read())
                caminho_anterior = caminho_temp
            except ClientError as erro:
                if erro.response["Error"]["Code"] != "NoSuchKey":
                    raise erro

            self._sincronizador_d1(
                caminho_catalogo_novo=caminho_local,
                caminho_catalogo_anterior_r2=caminho_anterior,
            )

    def _upload_file(self, rel_path: str) -> None:
        local_path = self.generated_dir / rel_path
        remote_key = f"{self.db_version}/{rel_path}"
        print(f"Uploading: {rel_path} -> s3://{self.bucket}/{remote_key}")

        content_type = "application/octet-stream"
        if rel_path.endswith(".webp"):
            content_type = "image/webp"
        elif rel_path.endswith(".jpg") or rel_path.endswith(".jpeg"):
            content_type = "image/jpeg"
        elif rel_path.endswith(".png"):
            content_type = "image/png"
        elif rel_path.endswith(".pdf"):
            content_type = "application/pdf"
        elif rel_path.endswith(".md"):
            content_type = "text/markdown; charset=utf-8"
        elif rel_path.endswith(".yaml") or rel_path.endswith(".yml"):
            content_type = "text/yaml; charset=utf-8"

        self.s3.upload_file(
            str(local_path), self.bucket, remote_key, ExtraArgs={"ContentType": content_type}
        )

    MANIFESTOS_RAIZ = {
        "indice.binarypb",
        "indice.yaml",
        "catalogo.db",
        "picos_parceiros.binarypb",
        "arquivos_serving.yaml",
    }

    @classmethod
    def _eh_compilado_croqui(cls, rel_path: str) -> bool:
        return rel_path == "compilado.binarypb" or rel_path.endswith("/compilado.binarypb")

    @classmethod
    def _extrair_slugs_croquis(cls, rel_paths: list[str]) -> list[str]:
        slugs = {
            rel_path.removesuffix("/compilado.binarypb")
            for rel_path in rel_paths
            if rel_path.endswith("/compilado.binarypb")
            and "/" not in rel_path.removesuffix("/compilado.binarypb")
        }
        slugs.discard("")
        return sorted(slugs)

    def _upload_files_parallel(self, files: list[str]) -> None:
        if not files:
            return
        with ThreadPoolExecutor(max_workers=50) as executor:
            list(executor.map(self._upload_file, files))

    def _upload_files_staged(self, files: list[str]) -> None:
        """Envia arquivos para o R2 em 3 estágios sequenciais para evitar condição de corrida na CDN.

        1º estágio: mídias, imagens e thumbnails (referenciados pelos croquis compilados).
        2º estágio: arquivos compilado.binarypb (referenciados pelo índice).
        3º estágio: manifestos raiz (indice.binarypb, indice.yaml, catalogo.db, arquivos_serving.yaml).
        """
        estagio_midias = [
            p for p in files if p not in self.MANIFESTOS_RAIZ and not self._eh_compilado_croqui(p)
        ]
        estagio_compilados = [p for p in files if self._eh_compilado_croqui(p)]
        estagio_manifestos = [p for p in files if p in self.MANIFESTOS_RAIZ]

        self._upload_files_parallel(estagio_midias)
        self._upload_files_parallel(estagio_compilados)
        self._upload_files_parallel(estagio_manifestos)

    def _delete_files_bulk(self, rel_paths: list[str]) -> None:
        if not rel_paths:
            return
        print(f"Deleting {len(rel_paths)} objects via bulk API...")
        objects = [{"Key": f"{self.db_version}/{p}"} for p in rel_paths]
        for i in range(0, len(objects), 1000):
            chunk = objects[i : i + 1000]
            self.s3.delete_objects(Bucket=self.bucket, Delete={"Objects": chunk})

    def execute(self) -> None:
        print(f"Iniciando deploy para banco de dados {self.db_version}")

        remote_manifest = self._get_remote_manifest()
        local_manifest = self._get_local_manifest()

        if not remote_manifest:
            print("=== FALLBACK FULL DEPLOY ===")
            print(f"Manifesto remoto {self.db_version}/arquivos_serving.yaml não encontrado.")
            print("Executando: git checkout HEAD -- generated/")
            self._executor_git(
                ["git", "checkout", "HEAD", "--ignore-skip-worktree-bits", "--", "generated/"]
            )

            self._sincronizar_catalogo_d1()

            paths = [item["caminho_relativo"] for item in local_manifest.get("arquivos", [])]
            if "arquivos_serving.yaml" not in paths:
                paths.append("arquivos_serving.yaml")

            print(f"Enviando {len(paths)} arquivos para R2 em 3 estágios...")
            self._upload_files_staged(paths)
            slugs_afetados = self._extrair_slugs_croquis(paths)
        else:
            print("=== DELTA DEPLOY ===")
            remote_map = {
                item["caminho_relativo"]: item["checksum_sha256"]
                for item in remote_manifest.get("arquivos", [])
            }
            local_map = {
                item["caminho_relativo"]: item["checksum_sha256"]
                for item in local_manifest.get("arquivos", [])
            }

            added = []
            modified = []
            deleted = []

            for path, checksum in local_map.items():
                if path not in remote_map:
                    added.append(path)
                elif remote_map[path] != checksum:
                    modified.append(path)
            for path in remote_map.keys():
                if path not in local_map:
                    deleted.append(path)

            to_upload = sorted(added + modified)
            if not to_upload and not deleted:
                print("Nenhum arquivo modificado. Deploy pulado.")
                return

            if "arquivos_serving.yaml" not in to_upload:
                to_upload.append("arquivos_serving.yaml")

            print(f"Adicionados: {len(added)}")
            print(f"Modificados: {len(modified)}")
            print(f"Deletados  : {len(deleted)}")

            checkout_paths = [f"generated/{p}" for p in to_upload]
            if "generated/indice.binarypb" not in checkout_paths:
                checkout_paths.append("generated/indice.binarypb")
            if "catalogo.db" in local_map and "generated/catalogo.db" not in checkout_paths:
                checkout_paths.append("generated/catalogo.db")
            checkout_paths.sort()

            print(f"Baixando {len(checkout_paths)} blobs pontuais via git checkout...")
            self._executor_git(
                ["git", "checkout", "HEAD", "--ignore-skip-worktree-bits", "--", *checkout_paths]
            )

            self._sincronizar_catalogo_d1()

            self._upload_files_staged(to_upload)
            self._delete_files_bulk(sorted(deleted))
            slugs_afetados = self._extrair_slugs_croquis([*to_upload, *deleted])

        # Purge cached manifest in Cloudflare
        self.purger.purge_manifests(self.db_version)
        self.purger.purgar_vitrine_tags(slugs_afetados)


if __name__ == "__main__":  # pragma: no cover
    d = Deployer()
    d.execute()

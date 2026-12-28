# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import base64
import json
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import keyring
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from editor.core.registro_log import obter_logger
from editor.core.storage import GerenciadorCaminhos
from editor.plataforma import configurar_cofre_credenciais


def token_jwt_expirado(token: str, margem_segundos: int = 60) -> bool:
    """Verifica se um token JWT está expirado com base no campo exp do payload."""
    try:
        partes = token.split(".")
        if len(partes) != 3:
            return True
        payload_b64 = partes[1]
        rem = len(payload_b64) % 4
        if rem > 0:
            payload_b64 += "=" * (4 - rem)
        payload_json = base64.urlsafe_b64decode(payload_b64.encode("ascii")).decode("utf-8")
        payload = json.loads(payload_json)
        exp = payload.get("exp")
        if exp and isinstance(exp, (int, float)):
            import time

            agora = time.time()
            return agora >= (exp - margem_segundos)
    except (ValueError, KeyError, TypeError):
        return True
    return False


def normalizar_exclusao_agendada_em(valor: Any) -> str | None:
    """Normaliza o campo `exclusao_agendada_em` removendo espaços vazios."""
    if valor is None:
        return None
    texto = str(valor).strip()
    return texto or None


@dataclass
class SessaoUsuario:
    """
    Representa a sessão unificada do usuário autenticado no Aresta Editor.
    """

    email: str
    nome_completo: str
    jwt_supabase: str
    token_atualizacao: str
    token_github: str | None = None
    user_id: str = ""
    autor_id_publico: str = ""
    avatar_url: str | None = None
    clube_associacao: str | None = None
    exclusao_agendada_em: str | None = None

    @property
    def eh_mantenedor(self) -> bool:
        """Retorna True se o usuário possui credencial de mantenedor do GitHub."""
        return bool(self.token_github)

    def para_dicionario(self) -> dict[str, Any]:
        """Serializa os dados da sessão em um dicionário."""
        return asdict(self)

    @classmethod
    def de_dicionario(cls, dados: dict[str, Any]) -> "SessaoUsuario":
        """Reconstrói uma instância de SessaoUsuario a partir de um dicionário."""
        nome = str(dados.get("autor_nome_publico") or dados.get("nome_completo") or "")
        exclusao_limpa = normalizar_exclusao_agendada_em(dados.get("exclusao_agendada_em"))
        return cls(
            email=str(dados.get("email", "")),
            nome_completo=nome,
            jwt_supabase=str(dados.get("jwt_supabase", "")),
            token_atualizacao=str(dados.get("token_atualizacao", "")),
            token_github=dados.get("token_github"),
            user_id=str(dados.get("user_id", "")),
            autor_id_publico=str(dados.get("autor_id_publico", "")),
            avatar_url=dados.get("avatar_url"),
            clube_associacao=dados.get("clube_associacao"),
            exclusao_agendada_em=exclusao_limpa,
        )


class GerenciadorSessao:
    """
    Gerencia o armazenamento persistente da sessão usando Envelope Encryption:
    - Chave mestra de 256 bits gerada aleatoriamente e armazenada no Keyring do SO.
    - Payload da sessão criptografado com AES-256-GCM (AEAD) gravado no AppData.
    """

    IDENTIFICADOR_CHAVE_CRIPTOGRAFIA = "chave_criptografia_sessao"

    def __init__(
        self,
        usar_memoria: bool = False,
        nome_servico: str = "editor_aresta",
        identificador_usuario: str = "sessao_atual",
        caminho_arquivo_sessao: Path | None = None,
        *,
        configurador_cofre: Callable[[], bool] = configurar_cofre_credenciais,
        fabrica_cliente_auth: Callable[[], Any] | None = None,
        removedor_arquivo: Callable[[Path], None] | None = None,
    ) -> None:
        self.usar_memoria: bool = usar_memoria
        self.nome_servico: str = nome_servico
        self.identificador_usuario: str = identificador_usuario
        self._configurador_cofre: Callable[[], bool] = configurador_cofre
        self._fabrica_cliente_auth: Callable[[], Any] | None = fabrica_cliente_auth
        self._removedor_arquivo: Callable[[Path], None] = removedor_arquivo or (
            lambda caminho: caminho.unlink()
        )
        self._sessao_memoria: str | None = None
        self._cofre_disponivel: bool | None = None
        if caminho_arquivo_sessao:
            self._caminho_arquivo: Path = caminho_arquivo_sessao
        else:
            self._caminho_arquivo = (
                GerenciadorCaminhos().obter_diretorio_base() / ".sessao_auth.enc"
            )

    def inicializar_cofre(self) -> bool:
        """
        Inicializa e valida a disponibilidade do cofre de credenciais do sistema operacional.
        Retorna True se o cofre estiver operacional e desbloqueado; False caso contrário.
        """
        if self.usar_memoria:
            self._cofre_disponivel = True
            return True
        self._cofre_disponivel = bool(self._configurador_cofre())
        return self._cofre_disponivel

    def cofre_disponivel(self) -> bool:
        """
        Verifica se o cofre de credenciais do sistema operacional está acessível e operacional.
        Retorna False se o chaveiro estiver trancado, indisponível ou retornar erro de D-Bus/IO.
        Se ainda não foi inicializado previamente, executa inicializar_cofre() de forma lazy.
        """
        if self._cofre_disponivel is not None:
            return self._cofre_disponivel
        return self.inicializar_cofre()

    def _obter_ou_criar_chave_criptografia(self) -> bytes:
        """Obtém a chave AES de 256 bits do Keyring do SO ou gera uma nova de forma segura."""
        try:
            chave_b64 = keyring.get_password(
                self.nome_servico, self.IDENTIFICADOR_CHAVE_CRIPTOGRAFIA
            )
            if chave_b64:
                try:
                    chave = base64.b64decode(chave_b64.encode("ascii"))
                    if len(chave) == 32:
                        return chave
                except Exception as exc_b64:
                    obter_logger("sessao").warning(
                        "Chave de sessão em formato inválido no keyring: %s", exc_b64
                    )
        except Exception as exc_kr:
            obter_logger("sessao").warning(
                "Falha ao consultar chave de sessão no keyring: %s", exc_kr
            )

        # Gera nova chave AES-256 (32 bytes) e armazena estritamente no Keyring do SO
        chave = AESGCM.generate_key(bit_length=256)
        chave_b64 = base64.b64encode(chave).decode("ascii")
        keyring.set_password(self.nome_servico, self.IDENTIFICADOR_CHAVE_CRIPTOGRAFIA, chave_b64)
        return chave

    def salvar_sessao(self, sessao: SessaoUsuario) -> None:
        """Salva a sessão do usuário criptografada com AES-256-GCM."""
        payload = json.dumps(sessao.para_dicionario())
        if self.usar_memoria:
            self._sessao_memoria = payload
            return

        try:
            chave = self._obter_ou_criar_chave_criptografia()
            aesgcm = AESGCM(chave)
            nonce = os.urandom(12)  # 96 bits nonce padrão para AES-GCM
            ciphertext_com_tag = aesgcm.encrypt(
                nonce, payload.encode("utf-8"), associated_data=None
            )

            self._caminho_arquivo.parent.mkdir(parents=True, exist_ok=True)
            self._caminho_arquivo.write_bytes(nonce + ciphertext_com_tag)
        except Exception as exc:
            obter_logger("sessao").warning(
                "Falha ao persistir sessão no cofre do sistema: %s. Sessão preservada em memória.",
                exc,
            )
            self._sessao_memoria = payload

    def obter_sessao(self) -> SessaoUsuario | None:
        """Recupera e decifra a sessão do usuário com validação de integridade."""
        if self._sessao_memoria:
            try:
                return SessaoUsuario.de_dicionario(json.loads(self._sessao_memoria))
            except Exception as exc_mem:
                obter_logger("sessao").warning(
                    "Sessão em memória corrompida; ignorando: %s", exc_mem
                )

        if self.usar_memoria:
            return None

        if not self._caminho_arquivo.exists():
            return None

        try:
            chave_b64 = keyring.get_password(
                self.nome_servico, self.IDENTIFICADOR_CHAVE_CRIPTOGRAFIA
            )
            if not chave_b64:
                self.limpar_sessao()
                return None
            chave = base64.b64decode(chave_b64.encode("ascii"))
            if len(chave) != 32:
                self.limpar_sessao()
                return None
        except Exception as exc_chave:
            obter_logger("sessao").warning(
                "Falha ao obter chave de criptografia da sessão: %s", exc_chave
            )
            self.limpar_sessao()
            return None

        try:
            dados = self._caminho_arquivo.read_bytes()
            if len(dados) < 28:  # 12 bytes nonce + 16 bytes auth tag mínima
                self.limpar_sessao()
                return None

            nonce = dados[:12]
            ciphertext_com_tag = dados[12:]

            aesgcm = AESGCM(chave)
            plaintext = aesgcm.decrypt(nonce, ciphertext_com_tag, associated_data=None)
            dados_sessao = json.loads(plaintext.decode("utf-8"))
            return SessaoUsuario.de_dicionario(dados_sessao)
        except Exception as exc_dec:
            # Qualquer falha de integridade, chave inválida ou arquivo corrompido limpa a sessão
            obter_logger("sessao").warning(
                "Falha ao decifrar sessão salva; limpando credenciais: %s", exc_dec
            )
            self.limpar_sessao()
            return None

    def carregar_sessao(self) -> SessaoUsuario | None:
        """Alias de compatibilidade para obter_sessao."""
        return self.obter_sessao()

    def recuperar_token(self, auto_renovar: bool = True) -> str | None:
        """Recupera o token JWT do Supabase da sessão ativa, renovando-o se expirado."""
        sessao = self.obter_sessao()
        if not sessao or not sessao.jwt_supabase:
            return None

        if auto_renovar and token_jwt_expirado(sessao.jwt_supabase):
            if sessao.token_atualizacao:
                try:
                    if self._fabrica_cliente_auth is not None:
                        cliente_auth = self._fabrica_cliente_auth()
                    else:
                        from editor.core.cliente_auth_supabase import ClienteAuthSupabase

                        cliente_auth = ClienteAuthSupabase()
                    novos_dados = cliente_auth.renovar_sessao(sessao.token_atualizacao)
                    if "access_token" in novos_dados:
                        novo_jwt = str(novos_dados["access_token"])
                        sessao.jwt_supabase = novo_jwt
                        sessao.token_atualizacao = novos_dados.get(
                            "refresh_token", sessao.token_atualizacao
                        )
                        self.salvar_sessao(sessao)
                        return novo_jwt
                except Exception as exc_ren:
                    obter_logger("sessao").warning(
                        "Falha ao auto-renovar JWT da sessão: %s", exc_ren
                    )

        return sessao.jwt_supabase

    def limpar_sessao(self) -> None:
        """Remove a chave mestra do Keyring e o arquivo criptografado do disco."""
        self._sessao_memoria = None
        if not self.usar_memoria:
            try:
                keyring.delete_password(self.nome_servico, self.IDENTIFICADOR_CHAVE_CRIPTOGRAFIA)
            except Exception as exc_del:
                obter_logger("sessao").warning(
                    "Chave principal ausente ou erro ao remover do keyring: %s", exc_del
                )

            # Limpeza preventiva de chaves e identificadores legados
            for chave_legada in (
                "chave_mestra_criptografia_sessao",
                "sessao_atual",
                "github_token",
            ):
                try:
                    keyring.delete_password(self.nome_servico, chave_legada)
                except Exception as exc_leg:
                    obter_logger("sessao").warning(
                        "Chave legada '%s' ausente no keyring: %s", chave_legada, exc_leg
                    )

            if self._caminho_arquivo.exists():
                try:
                    self._removedor_arquivo(self._caminho_arquivo)
                except OSError as exc_arq:
                    obter_logger("sessao").warning(
                        "Falha ao remover arquivo de sessão: %s", exc_arq
                    )

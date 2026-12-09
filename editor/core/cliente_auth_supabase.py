# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import os
import re
from typing import Any

import requests

from aresta_api.openapi.generated.python.perfil import (
    ROTA_ATUALIZAR_USUARIO_AUTH,
    ROTA_AUTORIZAR_OAUTH_AUTH,
    ROTA_OBTER_USUARIO_AUTH,
    ROTA_SOLICITAR_OTP_AUTH,
    ROTA_TROCAR_TOKEN_AUTH,
    ROTA_VERIFICAR_OTP_AUTH,
    URL_SERVIDOR_PADRAO,
    RequisicaoAtualizarUsuarioAuth,
    RequisicaoOtpEmailAuth,
    RequisicaoRefreshTokenAuth,
    RequisicaoVerificarOtpEmailAuth,
)

_URL_SUPABASE_FALLBACK = URL_SERVIDOR_PADRAO
_CHAVE_PUBLICA_FALLBACK = "sb_publishable_ZOrO8ix2EsWlSHEWrZr42A_JycWrAV3"

_URL_SUPABASE_PADRAO = (os.getenv("ARESTA_SUPABASE_URL") or "").strip() or _URL_SUPABASE_FALLBACK
_CHAVE_PUBLICA_PADRAO = (
    os.getenv("ARESTA_SUPABASE_PUBLISHABLE_KEY") or ""
).strip() or _CHAVE_PUBLICA_FALLBACK


def traduzir_mensagem_erro_supabase(mensagem: str) -> str:
    """Traduz mensagens técnicas comuns retornadas pelo Supabase Auth para português."""
    if not mensagem:
        return mensagem

    # For security purposes, you can only request this after X seconds.
    match_after = re.search(
        r"For security purposes, you can only request this after (\d+) seconds?",
        mensagem,
        re.IGNORECASE,
    )
    if match_after:
        segundos = int(match_after.group(1))
        unidade = "segundo" if segundos == 1 else "segundos"
        return f"Por motivos de segurança, você só pode solicitar um novo código após {segundos} {unidade}."

    # For security purposes, you can only request this once every X seconds.
    match_every = re.search(
        r"For security purposes, you can only request this once every (\d+) seconds?",
        mensagem,
        re.IGNORECASE,
    )
    if match_every:
        segundos = int(match_every.group(1))
        unidade = "segundo" if segundos == 1 else "segundos"
        return f"Por motivos de segurança, você só pode solicitar um novo código a cada {segundos} {unidade}."

    traducoes_exatas = {
        "token has expired or is invalid": "O código de acesso expirou ou é inválido.",
        "invalid login credentials": "Credenciais de login inválidas.",
        "email rate limit exceeded": "Limite de envio de e-mails atingido. Tente novamente mais tarde.",
        "user already registered": "Usuário já cadastrado.",
        "unsupported provider: provider is not enabled": "Provedor de autenticação não está habilitado no servidor.",
        "error getting user profile from external provider": "Não foi possível obter o perfil e e-mail da sua conta externa (GitHub).",
    }

    msg_lower = mensagem.strip().lower()
    for chave, traducao in traducoes_exatas.items():
        if chave in msg_lower:
            return traducao

    return mensagem


class ErroAutenticacaoSupabase(Exception):
    """Exceção lançada quando ocorre um erro na autenticação com o Supabase."""

    def __init__(self, mensagem: str, codigo_status: int | None = None) -> None:
        super().__init__(traduzir_mensagem_erro_supabase(mensagem))
        self.codigo_status = codigo_status


class ClienteAuthSupabase:
    """
    Biblioteca cliente REST para autenticação via Supabase Auth (OTP, Verify, User, Token).
    """

    def __init__(
        self,
        url_supabase: str | None = None,
        chave_publica: str | None = None,
        tempo_limite: int = 15,
    ) -> None:
        url = (url_supabase or os.getenv("ARESTA_SUPABASE_URL") or "").strip()
        if not url.startswith("http://") and not url.startswith("https://"):
            url = _URL_SUPABASE_PADRAO
        self.url_supabase: str = url.rstrip("/")
        chave = (
            chave_publica or os.getenv("ARESTA_SUPABASE_PUBLISHABLE_KEY") or ""
        ).strip() or _CHAVE_PUBLICA_PADRAO
        self.chave_publica: str = chave
        self.tempo_limite: int = tempo_limite

    def obter_url_autorizacao_github(self, url_redirecionamento: str) -> str:
        """
        Retorna a URL completa para início do fluxo OAuth com o GitHub via Supabase.
        """
        return (
            f"{self.url_supabase}{ROTA_AUTORIZAR_OAUTH_AUTH}?"
            f"provider=github&scopes=read:user,user:email,public_repo&redirect_to={url_redirecionamento}"
        )

    def _obter_cabecalhos(self, jwt: str | None = None) -> dict[str, str]:
        token_auth = jwt or self.chave_publica
        cabecalhos = {
            "apikey": self.chave_publica,
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token_auth}",
        }
        return cabecalhos

    def _tratar_resposta(self, resposta: requests.Response) -> dict[str, Any]:
        dados: dict[str, Any]
        try:
            res_json = resposta.json()
            dados = res_json if isinstance(res_json, dict) else {"resultado": res_json}
        except Exception:
            dados = {"msg": resposta.text}

        if not resposta.ok:
            mensagem_erro = (
                dados.get("msg")
                or dados.get("message")
                or dados.get("error_description")
                or dados.get("error")
                or f"Erro HTTP {resposta.status_code}"
            )
            raise ErroAutenticacaoSupabase(mensagem_erro, codigo_status=resposta.status_code)

        return dados

    def solicitar_codigo_otp(self, email: str) -> bool:
        """
        Envia uma solicitação de código OTP de 6 dígitos para o e-mail informado.
        """
        url = f"{self.url_supabase}{ROTA_SOLICITAR_OTP_AUTH}"
        payload: RequisicaoOtpEmailAuth = {"email": email.strip(), "create_user": True}

        resposta = requests.post(
            url,
            json=payload,
            headers=self._obter_cabecalhos(),
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta)
        return True

    def verificar_codigo_otp(self, email: str, token: str) -> dict[str, Any]:
        """
        Valida o código OTP de 6 dígitos e retorna os dados de sessão (access_token, user, etc.).
        """
        url = f"{self.url_supabase}{ROTA_VERIFICAR_OTP_AUTH}"
        payload: RequisicaoVerificarOtpEmailAuth = {
            "type": "email",
            "email": email.strip(),
            "token": token.strip(),
        }

        resposta = requests.post(
            url,
            json=payload,
            headers=self._obter_cabecalhos(),
            timeout=self.tempo_limite,
        )
        return self._tratar_resposta(resposta)

    def atualizar_nome_autor(self, jwt: str, nome_completo: str) -> bool:
        """
        Atualiza o nome completo do autor nos metadados da conta do Supabase Auth.
        """
        url = f"{self.url_supabase}{ROTA_ATUALIZAR_USUARIO_AUTH}"
        payload: RequisicaoAtualizarUsuarioAuth = {"data": {"nome_completo": nome_completo.strip()}}

        resposta = requests.put(
            url,
            json=payload,
            headers=self._obter_cabecalhos(jwt=jwt),
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta)
        return True

    def renovar_sessao(self, token_atualizacao: str) -> dict[str, Any]:
        """
        Renova a sessão expirada do usuário utilizando o refresh_token.
        """
        url = f"{self.url_supabase}{ROTA_TROCAR_TOKEN_AUTH}?grant_type=refresh_token"
        payload: RequisicaoRefreshTokenAuth = {"refresh_token": token_atualizacao.strip()}

        resposta = requests.post(
            url,
            json=payload,
            headers=self._obter_cabecalhos(),
            timeout=self.tempo_limite,
        )
        return self._tratar_resposta(resposta)

    def obter_usuario_atual(self, jwt: str) -> dict[str, Any]:
        """
        Obtém os dados do usuário autenticado a partir do token JWT.
        """
        url = f"{self.url_supabase}{ROTA_OBTER_USUARIO_AUTH}"
        resposta = requests.get(
            url, headers=self._obter_cabecalhos(jwt=jwt), timeout=self.tempo_limite
        )
        return self._tratar_resposta(resposta)

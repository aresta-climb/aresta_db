# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

import io
import os
import re
import secrets
from typing import Any, Literal
from urllib.parse import quote

import requests
from PIL import Image, ImageOps

from aresta_api.openapi.generated.python.identidade_perfil import (
    LIMITE_BYTES_AVATAR_WEBP,
    QUALIDADE_AVATAR_WEBP,
    TAMANHO_AVATAR_PX,
    URL_REDIRECT_OTP_EDITOR,
    extrair_endereco_midia_perfil_de_url,
    normalizar_clube_associacao,
    normalizar_idioma_preferido,
    validar_assinatura_webp,
    validar_autor_id_publico,
    validar_nome_publico_exibicao,
)
from aresta_api.openapi.generated.python.idiomas_oficiais import CATALOGO_IDIOMAS_OFICIAIS_ARESTA
from aresta_api.openapi.generated.python.midia_perfil import (
    ROTA_ENVIAR_AVATAR_MIDIA_PERFIL,
    ROTA_REMOVER_MIDIA_PERFIL,
)
from aresta_api.openapi.generated.python.midia_perfil import (
    URL_SERVIDOR_PADRAO as URL_SERVIDOR_MIDIA_PADRAO,
)
from aresta_api.openapi.generated.python.perfil import (
    ROTA_ATUALIZAR_USUARIO_AUTH,
    ROTA_AUTORIZAR_OAUTH_AUTH,
    ROTA_CANCELAR_EXCLUSAO_MINHA_CONTA,
    ROTA_CONSULTAR_PERFIS,
    ROTA_ENCERRAR_SESSAO_AUTH,
    ROTA_OBTER_USUARIO_AUTH,
    ROTA_SOLICITAR_OTP_AUTH,
    ROTA_TROCAR_TOKEN_AUTH,
    ROTA_UPSERT_PERFIL,
    ROTA_VERIFICAR_OTP_AUTH,
    URL_SERVIDOR_PADRAO,
    DadosOtpEmailAuth,
    LinhaPerfilPublico,
    MetadadosUsuarioAuth,
    RequisicaoAtualizarUsuarioAuth,
    RequisicaoOtpEmailAuth,
    RequisicaoRefreshTokenAuth,
    RequisicaoVerificarOtpEmailAuth,
)

IDIOMA_PREFERIDO_EDITOR: str = "pt"
IDIOMA_OTP_EDITOR_BCP47: str = next(
    item.codigo_bcp47
    for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA
    if item.codigo_base == IDIOMA_PREFERIDO_EDITOR
)
_ESCOPOS_LOGOUT_VALIDOS: frozenset[str] = frozenset({"local", "global", "others"})

_URL_SUPABASE_FALLBACK = URL_SERVIDOR_PADRAO
_CHAVE_PUBLICA_FALLBACK = "sb_publishable_ZOrO8ix2EsWlSHEWrZr42A_JycWrAV3"
_ALFABETO_BASE62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_REGEX_LOOPBACK = re.compile(r"^http://(127\.0\.0\.1|10\.0\.2\.2|localhost)(:|/|$)")

_URL_SUPABASE_PADRAO = (os.getenv("ARESTA_SUPABASE_URL") or "").strip() or _URL_SUPABASE_FALLBACK
_CHAVE_PUBLICA_PADRAO = (
    os.getenv("ARESTA_SUPABASE_PUBLISHABLE_KEY") or ""
).strip() or _CHAVE_PUBLICA_FALLBACK


def gerar_autor_id_publico_nanoid14() -> str:
    """Gera um identificador público NanoID Base62 de 14 caracteres criptograficamente seguro."""
    return "".join(secrets.choice(_ALFABETO_BASE62) for _ in range(14))


def converter_imagem_para_avatar_webp(dados_imagem: bytes) -> bytes:
    """
    Transcodifica qualquer imagem (PNG, JPEG, WebP, etc.) para WebP quadrado `512x512` (`q=80`)
    respeitando orientação EXIF e o teto de `512 KB` do contrato canônico `aresta_api`.
    """
    try:
        with Image.open(io.BytesIO(dados_imagem)) as img_bruta:
            if (
                validar_assinatura_webp(dados_imagem)
                and len(dados_imagem) <= LIMITE_BYTES_AVATAR_WEBP
                and img_bruta.size == (TAMANHO_AVATAR_PX, TAMANHO_AVATAR_PX)
            ):
                return dados_imagem
            img_corrigida = ImageOps.exif_transpose(img_bruta)
            img_rgba = img_corrigida.convert("RGBA")
            img_quadrada = ImageOps.fit(
                img_rgba,
                (TAMANHO_AVATAR_PX, TAMANHO_AVATAR_PX),
                method=Image.Resampling.LANCZOS,
            )
            buffer = io.BytesIO()
            img_quadrada.save(buffer, format="WEBP", quality=QUALIDADE_AVATAR_WEBP)
            webp_bytes = buffer.getvalue()
    except Exception as exc:
        raise ErroAutenticacaoSupabase(
            f"Não foi possível converter a imagem de perfil para WebP 512x512: {exc}"
        ) from exc

    return webp_bytes


CHAVE_METADADO_EDITOR_BLOQUEADO: str = "editor_bloqueado"
CODIGO_ERRO_CONTA_BLOQUEADA_EDITOR: str = "editor_bloqueado"
MENSAGEM_CONTA_BLOQUEADA_EDITOR: str = (
    "Esta conta não está habilitada para utilizar o Aresta Editor."
)


def usuario_possui_bloqueio_editor(dados_usuario: Any) -> bool:
    """
    Retorna True estritamente quando `dados_usuario.app_metadata.editor_bloqueado` é booleano `True`.
    """
    if not isinstance(dados_usuario, dict):
        return False
    app_meta = dados_usuario.get("app_metadata")
    if not isinstance(app_meta, dict):
        return False
    return app_meta.get(CHAVE_METADADO_EDITOR_BLOQUEADO) is True


def traduzir_mensagem_erro_supabase(mensagem: str) -> str:
    """Traduz mensagens técnicas comuns retornadas pelo Supabase Auth para português."""
    if not mensagem:
        return mensagem

    match_after = re.search(
        r"For security purposes, you can only request this after (\d+) seconds?",
        mensagem,
        re.IGNORECASE,
    )
    if match_after:
        segundos = int(match_after.group(1))
        unidade = "segundo" if segundos == 1 else "segundos"
        return (
            f"Por motivos de segurança, você só pode solicitar um novo código após "
            f"{segundos} {unidade}."
        )

    match_every = re.search(
        r"For security purposes, you can only request this once every (\d+) seconds?",
        mensagem,
        re.IGNORECASE,
    )
    if match_every:
        segundos = int(match_every.group(1))
        unidade = "segundo" if segundos == 1 else "segundos"
        return (
            f"Por motivos de segurança, você só pode solicitar um novo código a cada "
            f"{segundos} {unidade}."
        )

    traducoes_exatas = {
        "token has expired or is invalid": "O código de acesso expirou ou é inválido.",
        "invalid login credentials": "Credenciais de login inválidas.",
        "email rate limit exceeded": "Limite de envio de e-mails atingido. Tente novamente mais tarde.",
        "user already registered": "Usuário já cadastrado.",
        "unsupported provider: provider is not enabled": "Provedor de autenticação não está habilitado no servidor.",
        "error getting user profile from external provider": "Não foi possível obter o perfil e e-mail da sua conta externa (GitHub).",
        "user is banned": MENSAGEM_CONTA_BLOQUEADA_EDITOR,
    }

    msg_lower = mensagem.strip().lower()
    for chave, traducao in traducoes_exatas.items():
        if chave in msg_lower:
            return traducao

    return mensagem


class ErroRedeOfflineSupabase(ConnectionError):
    """Exceção determinística de indisponibilidade de rede/transporte sem resposta HTTP."""


_CODIGOS_ERRO_JWT_OU_SESSAO_INVALIDA: frozenset[str] = frozenset(
    {
        "bad_jwt",
        "session_expired",
        "session_not_found",
        "refresh_token_not_found",
        "refresh_token_already_used",
        "user_not_found",
        "invalid_grant",
        "PGRST301",
        "PGRST302",
        "PGRST303",
    }
)


def eh_erro_rede_offline(exc: BaseException) -> bool:
    """
    Retorna True estritamente para falhas de transporte/offline (`ConnectionError`, `Timeout`
    ou `ErroRedeOfflineSupabase`), diferenciando-as de erros HTTP 4xx/5xx ou quebra de contrato.
    """
    return isinstance(exc, (requests.ConnectionError, requests.Timeout, ErroRedeOfflineSupabase))


class ErroAutenticacaoSupabase(Exception):
    """Exceção lançada quando ocorre um erro na autenticação ou sincronização de perfil."""

    def __init__(
        self,
        mensagem: str,
        codigo_status: int | None = None,
        codigo_erro: str | None = None,
    ) -> None:
        super().__init__(traduzir_mensagem_erro_supabase(mensagem))
        self.codigo_status = codigo_status
        self.codigo_erro = codigo_erro


class ErroContaBloqueadaEditor(ErroAutenticacaoSupabase):
    """Exceção tipada lançada quando a conta está bloqueada para uso do Aresta Editor."""

    def __init__(
        self,
        mensagem: str = MENSAGEM_CONTA_BLOQUEADA_EDITOR,
        codigo_status: int | None = 403,
        codigo_erro: str | None = CODIGO_ERRO_CONTA_BLOQUEADA_EDITOR,
    ) -> None:
        super().__init__(mensagem, codigo_status=codigo_status, codigo_erro=codigo_erro)


def eh_erro_jwt_ou_sessao_expirada(
    exc: BaseException,
    *,
    permitir_403_auth: bool = False,
) -> bool:
    """
    Indica se `exc` representa token JWT ou sessão expirada, inválida ou revogada.

    - Em rotas do Supabase Auth (GoTrue, `permitir_403_auth=True`), `400`, `401` e `403`
      indicam token/sessão expirada ou revogada (ex.: `403` com `error_code='bad_jwt'`
      em `GET /auth/v1/user`), exceto `ErroContaBloqueadaEditor` (restrição deliberada).
    - Em rotas PostgREST (`permitir_403_auth=False`), apenas `401` ou códigos explícitos
      de JWT/sessão inválida indicam expiração, preservando `403` de RLS (`42501`) como
      falha *fail-closed*.
    """
    if not isinstance(exc, ErroAutenticacaoSupabase) or isinstance(exc, ErroContaBloqueadaEditor):
        return False
    if exc.codigo_erro in _CODIGOS_ERRO_JWT_OU_SESSAO_INVALIDA:
        return True
    if permitir_403_auth:
        return exc.codigo_status in (400, 401, 403)
    return exc.codigo_status == 401


class ClienteAuthSupabase:
    """
    Biblioteca cliente REST para autenticação via Supabase Auth (OTP 6-8 dígitos, GitHub OAuth),
    reconciliação de identidade pública unificada (`public.perfis`) e avatares WebP no Cloudflare R2.
    """

    def __init__(
        self,
        url_supabase: str | None = None,
        chave_publica: str | None = None,
        tempo_limite: float = 15,
        url_midia_perfil: str | None = None,
    ) -> None:
        url = (url_supabase or os.getenv("ARESTA_SUPABASE_URL") or "").strip()
        if not url.startswith("http://") and not url.startswith("https://"):
            url = _URL_SUPABASE_PADRAO
        self.url_supabase: str = url.rstrip("/")
        chave = (
            chave_publica or os.getenv("ARESTA_SUPABASE_PUBLISHABLE_KEY") or ""
        ).strip() or _CHAVE_PUBLICA_PADRAO
        self.chave_publica: str = chave
        self.tempo_limite: float = tempo_limite
        url_midia = (url_midia_perfil or os.getenv("ARESTA_MIDIA_PERFIL_URL") or "").strip()
        if url_midia.startswith("http://") or url_midia.startswith("https://"):
            self.url_midia_perfil: str = url_midia.rstrip("/")
        elif _REGEX_LOOPBACK.match(self.url_supabase):
            self.url_midia_perfil = self.url_supabase
        else:
            self.url_midia_perfil = URL_SERVIDOR_MIDIA_PADRAO.rstrip("/")

    def obter_url_autorizacao_github(self, url_redirecionamento: str) -> str:
        """Retorna a URL completa para início do fluxo OAuth com o GitHub via Supabase."""
        return (
            f"{self.url_supabase}{ROTA_AUTORIZAR_OAUTH_AUTH}?"
            f"provider=github&scopes=read:user,user:email,public_repo&redirect_to={url_redirecionamento}"
        )

    def _obter_cabecalhos(self, jwt: str | None = None) -> dict[str, str]:
        """
        Constrói os cabeçalhos HTTP do gateway Supabase.
        Não envia `Authorization: Bearer sb_publishable_...` em chamadas públicas não autenticadas.
        """
        cabecalhos: dict[str, str] = {
            "apikey": self.chave_publica,
            "Content-Type": "application/json",
        }
        token_limpo = (jwt or "").strip()
        if token_limpo:
            cabecalhos["Authorization"] = f"Bearer {token_limpo}"
        return cabecalhos

    def _tratar_resposta(self, resposta: requests.Response) -> dict[str, Any]:
        if not resposta.content:
            if not resposta.ok:
                raise ErroAutenticacaoSupabase(
                    f"Erro HTTP {resposta.status_code}",
                    codigo_status=resposta.status_code,
                )
            return {}

        dados: dict[str, Any]
        try:
            res_json = resposta.json()
            dados = res_json if isinstance(res_json, dict) else {"resultado": res_json}
        except Exception as exc:
            from editor.core.registro_log import obter_logger

            obter_logger("auth_supabase").warning("Resposta não-JSON do Supabase Auth: %s", exc)
            dados = {"msg": resposta.text}

        if not resposta.ok:
            mensagem_erro = (
                dados.get("msg")
                or dados.get("message")
                or dados.get("error_description")
                or dados.get("error")
                or f"Erro HTTP {resposta.status_code}"
            )
            codigo_bruto = dados.get("error_code") or dados.get("code")
            codigo_erro = (
                str(codigo_bruto).strip()
                if codigo_bruto is not None and str(codigo_bruto).strip()
                else None
            )
            texto_erro = str(mensagem_erro)
            if (codigo_erro and codigo_erro.lower() == "user_banned") or (
                "user is banned" in texto_erro.lower()
            ):
                raise ErroContaBloqueadaEditor(
                    texto_erro,
                    codigo_status=resposta.status_code,
                    codigo_erro=codigo_erro or "user_banned",
                )
            raise ErroAutenticacaoSupabase(
                texto_erro,
                codigo_status=resposta.status_code,
                codigo_erro=codigo_erro,
            )

        return dados

    def _revogar_e_bloquear_se_restrito(
        self,
        dados_usuario: Any,
        jwt_recem_emitido: str | None = None,
    ) -> None:
        """
        Verifica `app_metadata.editor_bloqueado`, revoga em *best-effort* o JWT recém-emitido
        (quando presente) e lança `ErroContaBloqueadaEditor`.
        """
        if not usuario_possui_bloqueio_editor(dados_usuario):
            return
        token_limpo = (jwt_recem_emitido or "").strip()
        if token_limpo:
            try:
                self.encerrar_sessao(token_limpo, escopo="local")
            except Exception as exc_logout:
                from editor.core.registro_log import obter_logger

                obter_logger("auth_supabase").warning(
                    "Não foi possível revogar sessão recém-emitida de conta bloqueada no Editor: %s",
                    exc_logout,
                )
        raise ErroContaBloqueadaEditor()

    def solicitar_codigo_otp(self, email: str) -> bool:
        """
        Envia solicitação de código OTP por e-mail com `data.idioma_preferido` canônico (`pt-BR`)
        e query `redirect_to` oficial do Aresta Editor para diferenciar o e-mail do aplicativo móvel.
        """
        url = (
            f"{self.url_supabase}{ROTA_SOLICITAR_OTP_AUTH}"
            f"?redirect_to={quote(URL_REDIRECT_OTP_EDITOR, safe='')}"
        )
        dados_otp: DadosOtpEmailAuth = {"idioma_preferido": IDIOMA_OTP_EDITOR_BCP47}
        payload: RequisicaoOtpEmailAuth = {
            "email": email.strip(),
            "create_user": True,
            "data": dados_otp,
        }

        resposta = requests.post(
            url,
            json=payload,
            headers=self._obter_cabecalhos(),
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta)
        return True

    def verificar_codigo_otp(self, email: str, token: str) -> dict[str, Any]:
        """Valida o código OTP de 6 a 8 dígitos e retorna os dados de sessão (`access_token`, `user`)."""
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
        dados = self._tratar_resposta(resposta)
        self._revogar_e_bloquear_se_restrito(
            dados.get("user"),
            str(dados.get("access_token") or ""),
        )
        return dados

    def consultar_perfil_publico(self, jwt: str, user_id: str) -> LinhaPerfilPublico | None:
        """
        Consulta a linha de `public.perfis` do usuário autenticado sob RLS.
        Retorna `None` quando o usuário ainda não completou o onboarding explícito de 1º login.
        Falha explicitamente (*Fail-Fast*) se o servidor retornar payload ou linha fora do contrato.
        """
        uid_limpo = user_id.strip()
        if not uid_limpo:
            return None
        url = (
            f"{self.url_supabase}{ROTA_CONSULTAR_PERFIS}"
            f"?user_id=eq.{quote(uid_limpo, safe='')}"
            "&select=user_id,autor_id_publico,autor_nome_publico,avatar_url,"
            "clube_associacao,exclusao_agendada_em,idioma_preferido"
        )
        resposta = requests.get(
            url,
            headers=self._obter_cabecalhos(jwt=jwt),
            timeout=self.tempo_limite,
        )
        dados = self._tratar_resposta(resposta)
        lista = dados.get("resultado")
        if not isinstance(lista, list):
            raise ErroAutenticacaoSupabase(
                "Resposta inválida de public.perfis (esperada lista JSON)."
            )
        if not lista:
            return None
        primeiro = lista[0]
        if not isinstance(primeiro, dict):
            raise ErroAutenticacaoSupabase("Registro de public.perfis fora do contrato esperado.")
        nome = str(primeiro.get("autor_nome_publico") or "").strip()
        autor_id = str(primeiro.get("autor_id_publico") or "").strip()
        if not nome or not validar_autor_id_publico(autor_id):
            raise ErroAutenticacaoSupabase(
                "Registro de public.perfis com identidade pública corrompida."
            )
        exclusao_bruta = primeiro.get("exclusao_agendada_em")
        if exclusao_bruta is not None and not isinstance(exclusao_bruta, str):
            raise ErroAutenticacaoSupabase(
                "Campo exclusao_agendada_em fora do contrato esperado em public.perfis."
            )
        idioma_bruto = primeiro.get("idioma_preferido")
        if idioma_bruto is not None and not isinstance(idioma_bruto, str):
            raise ErroAutenticacaoSupabase(
                "Campo idioma_preferido fora do contrato esperado em public.perfis."
            )
        avatar_bruto = primeiro.get("avatar_url")
        clube_bruto = primeiro.get("clube_associacao")
        return {
            "user_id": str(primeiro.get("user_id") or uid_limpo),
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome,
            "avatar_url": str(avatar_bruto).strip() if avatar_bruto else None,
            "clube_associacao": str(clube_bruto).strip() if clube_bruto else None,
            "exclusao_agendada_em": (
                exclusao_bruta.strip() or None if isinstance(exclusao_bruta, str) else None
            ),
            "idioma_preferido": (
                idioma_bruto.strip() or None if isinstance(idioma_bruto, str) else None
            ),
        }

    def enviar_avatar_r2(self, jwt: str, dados_imagem: bytes) -> str:
        """Converte a imagem para `512x512` WebP (`q=80`) e envia ao Cloudflare R2 autenticado."""
        bytes_webp = converter_imagem_para_avatar_webp(dados_imagem)
        url = f"{self.url_midia_perfil}{ROTA_ENVIAR_AVATAR_MIDIA_PERFIL}"
        resposta = requests.put(
            url,
            data=bytes_webp,
            headers={
                "Authorization": f"Bearer {jwt.strip()}",
                "Content-Type": "image/webp",
            },
            timeout=self.tempo_limite,
        )
        dados = self._tratar_resposta(resposta)
        avatar_url = str(dados.get("avatar_url") or "").strip()
        if not avatar_url:
            raise ErroAutenticacaoSupabase(
                "O serviço de mídia R2 não retornou a URL pública do avatar."
            )
        return avatar_url

    def remover_midia_perfil_r2(self, jwt: str) -> None:
        """Remove `{autor_id_publico}/*` no bucket dedicado `aresta-perfil` (*Fail-Fast*)."""
        url = f"{self.url_midia_perfil}{ROTA_REMOVER_MIDIA_PERFIL}"
        resposta = requests.delete(
            url,
            headers={"Authorization": f"Bearer {jwt.strip()}"},
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta)

    def _upsert_linha_perfis(self, jwt: str, linha: LinhaPerfilPublico) -> None:
        url = f"{self.url_supabase}{ROTA_UPSERT_PERFIL}?on_conflict=user_id"
        cabecalhos = self._obter_cabecalhos(jwt=jwt)
        cabecalhos["Prefer"] = "resolution=merge-duplicates,return=representation"
        resposta = requests.post(
            url,
            json=linha,
            headers=cabecalhos,
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta)

    def salvar_perfil_publico(
        self,
        jwt: str,
        user_id: str,
        autor_nome_publico: str,
        autor_id_publico: str | None = None,
        clube_associacao: str | None = None,
        bytes_avatar_webp: bytes | None = None,
        avatar_url_atual: str | None = None,
        remover_avatar: bool = False,
        idioma_preferido: str | None = None,
    ) -> LinhaPerfilPublico:
        """
        Salva o perfil unificado em `public.perfis`, processa upload/importação/remoção de avatar
        WebP `512x512` no Cloudflare R2 e sincroniza os metadados de `auth.users`.
        Omite explicitamente a chave `idioma_preferido` no upsert quando `None`, evitando
        sobrescrever o idioma já configurado pelo usuário em outro cliente (ex.: `aresta_app`).
        """
        try:
            nome_limpo = validar_nome_publico_exibicao(autor_nome_publico)
            clube_limpo = normalizar_clube_associacao(clube_associacao)
            idioma_limpo = normalizar_idioma_preferido(idioma_preferido)
        except ValueError as exc:
            raise ErroAutenticacaoSupabase(str(exc), codigo_status=400) from exc

        autor_id = (
            autor_id_publico.strip()
            if autor_id_publico and validar_autor_id_publico(autor_id_publico.strip())
            else gerar_autor_id_publico_nanoid14()
        )
        avatar_limpo = (avatar_url_atual or "").strip()
        endereco_existente = (
            extrair_endereco_midia_perfil_de_url(avatar_limpo, base_url=self.url_midia_perfil)
            if (not remover_avatar and avatar_limpo)
            else None
        )
        avatar_canonico_existente = (
            avatar_limpo
            if (endereco_existente is not None and endereco_existente.autor_id_publico == autor_id)
            else None
        )

        # 1. Garante linha em public.perfis sob RLS antes do Worker R2 consultar posse do NanoID
        linha_inicial: LinhaPerfilPublico = {
            "user_id": user_id.strip(),
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome_limpo,
            "avatar_url": avatar_canonico_existente,
            "clube_associacao": clube_limpo,
        }
        if idioma_limpo is not None:
            linha_inicial["idioma_preferido"] = idioma_limpo
        self._upsert_linha_perfis(jwt, linha_inicial)

        # 2. Upload, importação única de foto OAuth externa ou remoção no R2
        avatar_final = avatar_canonico_existente
        if remover_avatar:
            self.remover_midia_perfil_r2(jwt)
            avatar_final = None
        else:
            dados_upload = bytes_avatar_webp
            if (
                dados_upload is None
                and avatar_canonico_existente is None
                and avatar_url_atual
                and avatar_url_atual.strip().startswith(("http://", "https://"))
            ):
                res_ext = requests.get(avatar_url_atual.strip(), timeout=self.tempo_limite)
                if res_ext.ok and res_ext.content:
                    dados_upload = res_ext.content

            if dados_upload:
                avatar_final = self.enviar_avatar_r2(jwt, dados_upload)
                linha_inicial["avatar_url"] = avatar_final
                self._upsert_linha_perfis(jwt, linha_inicial)

        # 3. Sincroniza user_metadata no Supabase GoTrue sem gravar chaves legadas
        metadados: MetadadosUsuarioAuth = {
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome_limpo,
            "avatar_url": avatar_final,
            "clube_associacao": clube_limpo,
        }
        payload_auth: RequisicaoAtualizarUsuarioAuth = {"data": metadados}
        resposta_auth = requests.put(
            f"{self.url_supabase}{ROTA_ATUALIZAR_USUARIO_AUTH}",
            json=payload_auth,
            headers=self._obter_cabecalhos(jwt=jwt),
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta_auth)

        resultado: LinhaPerfilPublico = {
            "user_id": user_id.strip(),
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome_limpo,
            "avatar_url": avatar_final,
            "clube_associacao": clube_limpo,
        }
        if idioma_limpo is not None:
            resultado["idioma_preferido"] = idioma_limpo
        return resultado

    def sincronizar_idioma_preferido(
        self,
        jwt: str,
        perfil_atual: LinhaPerfilPublico,
        idioma_preferido: str = IDIOMA_PREFERIDO_EDITOR,
    ) -> LinhaPerfilPublico:
        """
        Atualiza `idioma_preferido` em `public.perfis` reutilizando exclusivamente a rota
        canônica `ROTA_UPSERT_PERFIL` (`POST /rest/v1/perfis?on_conflict=user_id`).
        """
        try:
            idioma_limpo = normalizar_idioma_preferido(idioma_preferido)
        except ValueError as exc:
            raise ErroAutenticacaoSupabase(str(exc), codigo_status=400) from exc

        uid = str(perfil_atual.get("user_id") or "").strip()
        autor_id = str(perfil_atual.get("autor_id_publico") or "").strip()
        nome = str(perfil_atual.get("autor_nome_publico") or "").strip()
        if not idioma_limpo or not uid or not nome or not validar_autor_id_publico(autor_id):
            raise ErroAutenticacaoSupabase(
                "Perfil incompleto para sincronização de idioma preferido.",
                codigo_status=400,
            )

        linha: LinhaPerfilPublico = {
            "user_id": uid,
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome,
            "avatar_url": perfil_atual.get("avatar_url"),
            "clube_associacao": perfil_atual.get("clube_associacao"),
            "idioma_preferido": idioma_limpo,
        }
        self._upsert_linha_perfis(jwt, linha)
        return {
            **linha,
            "exclusao_agendada_em": perfil_atual.get("exclusao_agendada_em"),
        }

    def cancelar_exclusao_minha_conta(self, jwt: str) -> None:
        """
        Cancela o agendamento de exclusão em carência da conta autenticada via RPC canônica
        `POST /rest/v1/rpc/cancelar_exclusao_minha_conta`.
        """
        url = f"{self.url_supabase}{ROTA_CANCELAR_EXCLUSAO_MINHA_CONTA}"
        resposta = requests.post(
            url,
            json={},
            headers=self._obter_cabecalhos(jwt=jwt),
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta)

    def encerrar_sessao(
        self,
        jwt: str,
        escopo: Literal["local", "global", "others"] = "local",
    ) -> None:
        """
        Revoga a sessão no Supabase Auth via `POST /auth/v1/logout?scope=<escopo>`.
        """
        if escopo not in _ESCOPOS_LOGOUT_VALIDOS:
            raise ValueError(f"Escopo de logout inválido: {escopo!r}")
        url = f"{self.url_supabase}{ROTA_ENCERRAR_SESSAO_AUTH}?scope={escopo}"
        resposta = requests.post(
            url,
            headers=self._obter_cabecalhos(jwt=jwt),
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta)

    def renovar_sessao(self, token_atualizacao: str) -> dict[str, Any]:
        """Renova a sessão expirada do usuário utilizando o `refresh_token`."""
        url = f"{self.url_supabase}{ROTA_TROCAR_TOKEN_AUTH}?grant_type=refresh_token"
        payload: RequisicaoRefreshTokenAuth = {"refresh_token": token_atualizacao.strip()}

        resposta = requests.post(
            url,
            json=payload,
            headers=self._obter_cabecalhos(),
            timeout=self.tempo_limite,
        )
        dados = self._tratar_resposta(resposta)
        self._revogar_e_bloquear_se_restrito(
            dados.get("user"),
            str(dados.get("access_token") or ""),
        )
        return dados

    def obter_usuario_atual(self, jwt: str) -> dict[str, Any]:
        """Obtém os dados do usuário autenticado a partir do token JWT."""
        url = f"{self.url_supabase}{ROTA_OBTER_USUARIO_AUTH}"
        resposta = requests.get(
            url, headers=self._obter_cabecalhos(jwt=jwt), timeout=self.tempo_limite
        )
        dados = self._tratar_resposta(resposta)
        self._revogar_e_bloquear_se_restrito(dados)
        return dados

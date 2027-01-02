# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

import io
from collections.abc import Iterator
from urllib.parse import parse_qs

import pytest
import requests
from PIL import Image

from aresta_api.openapi.generated.python.identidade_perfil import (
    TAMANHO_AVATAR_PX,
    URL_REDIRECT_OTP_EDITOR,
    validar_assinatura_webp,
    validar_autor_id_publico,
)
from aresta_api.openapi.generated.python.idiomas_oficiais import CATALOGO_IDIOMAS_OFICIAIS_ARESTA
from editor.core.cliente_auth_supabase import (
    IDIOMA_OTP_EDITOR_BCP47,
    IDIOMA_PREFERIDO_EDITOR,
    MENSAGEM_CONTA_BLOQUEADA_EDITOR,
    ClienteAuthSupabase,
    ErroAutenticacaoSupabase,
    ErroContaBloqueadaEditor,
    ErroRedeOfflineSupabase,
    converter_imagem_para_avatar_webp,
    eh_erro_jwt_ou_sessao_expirada,
    eh_erro_rede_offline,
    gerar_autor_id_publico_nanoid14,
    traduzir_mensagem_erro_supabase,
    usuario_possui_bloqueio_editor,
)
from editor.core.servidor_http_core_fake import (
    RequisicaoHttpCore,
    RespostaHttpCore,
    ServidorHttpCoreFake,
)


@pytest.fixture
def servidor_http() -> Iterator[ServidorHttpCoreFake]:
    with ServidorHttpCoreFake() as srv:
        yield srv


@pytest.fixture
def cliente(servidor_http: ServidorHttpCoreFake) -> ClienteAuthSupabase:
    return ClienteAuthSupabase(
        url_supabase=servidor_http.url_base,
        chave_publica="sb_publishable_chave_teste",
    )


def _criar_png_teste(largura: int = 800, altura: int = 600) -> bytes:
    img = Image.new("RGBA", (largura, altura), (255, 107, 0, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TesteClienteAuthSupabase:
    """Testes comportamentais para o cliente REST do Supabase Auth, public.perfis e Cloudflare R2."""

    def teste_gerar_autor_id_publico_nanoid14_e_converter_imagem_para_webp_512(self) -> None:
        nanoid = gerar_autor_id_publico_nanoid14()
        assert validar_autor_id_publico(nanoid)

        png_bytes = _criar_png_teste(900, 500)
        webp_bytes = converter_imagem_para_avatar_webp(png_bytes)
        assert validar_assinatura_webp(webp_bytes)
        with Image.open(io.BytesIO(webp_bytes)) as img_webp:
            assert img_webp.format == "WEBP"
            assert img_webp.size == (TAMANHO_AVATAR_PX, TAMANHO_AVATAR_PX)

        # Bytes WebP 512x512 já válidos permanecem WebP 512x512
        webp_reconvertido = converter_imagem_para_avatar_webp(webp_bytes)
        assert validar_assinatura_webp(webp_reconvertido)

        with pytest.raises(ErroAutenticacaoSupabase):
            converter_imagem_para_avatar_webp(b"nao-e-imagem")

    def teste_solicitar_codigo_otp_sem_bearer_publishable_key(
        self, servidor_http: ServidorHttpCoreFake, cliente: ClienteAuthSupabase
    ) -> None:
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/otp",
            corpo_json={"message": "OTP enviado com sucesso"},
            status=200,
        )

        resultado = cliente.solicitar_codigo_otp("escalador@arestaclimb.com")
        assert resultado is True

        chamada = servidor_http.requisicoes[0]
        assert chamada.cabecalhos["apikey"] == "sb_publishable_chave_teste"
        assert "authorization" not in chamada.cabecalhos
        assert parse_qs(chamada.query).get("redirect_to") == [URL_REDIRECT_OTP_EDITOR]
        assert IDIOMA_PREFERIDO_EDITOR == "pt"
        assert IDIOMA_OTP_EDITOR_BCP47 == next(
            item.codigo_bcp47
            for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA
            if item.codigo_base == IDIOMA_PREFERIDO_EDITOR
        )
        assert IDIOMA_OTP_EDITOR_BCP47 == "pt-BR"
        assert chamada.corpo_json == {
            "email": "escalador@arestaclimb.com",
            "create_user": True,
            "data": {"idioma_preferido": "pt-BR"},
        }

    def teste_instanciacao_padrao_possui_url_e_chave_publica_definidas(self) -> None:
        cliente_padrao = ClienteAuthSupabase()
        assert "supabase.co" in cliente_padrao.url_supabase
        assert len(cliente_padrao.chave_publica) > 20
        assert cliente_padrao.url_midia_perfil == "https://perfil.arestaclimb.com"

    def teste_solicitar_codigo_otp_falha_lanca_excecao(
        self, servidor_http: ServidorHttpCoreFake, cliente: ClienteAuthSupabase
    ) -> None:
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/otp",
            corpo_json={"msg": "Email rate limit exceeded"},
            status=429,
        )

        with pytest.raises(ErroAutenticacaoSupabase) as info_erro:
            cliente.solicitar_codigo_otp("escalador@arestaclimb.com")

        assert "Limite de envio de e-mails" in str(info_erro.value)

    def teste_verificar_codigo_otp_sucesso_6_a_8_digitos(
        self, servidor_http: ServidorHttpCoreFake, cliente: ClienteAuthSupabase
    ) -> None:
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/verify",
            corpo_json={
                "access_token": "jwt-token-123",
                "refresh_token": "refresh-token-456",
                "user": {
                    "id": "uuid-123",
                    "email": "escalador@arestaclimb.com",
                    "user_metadata": {"autor_nome_publico": "Tonico"},
                },
            },
            status=200,
        )

        resultado = cliente.verificar_codigo_otp("escalador@arestaclimb.com", "12345678")
        assert resultado["access_token"] == "jwt-token-123"
        assert "authorization" not in servidor_http.requisicoes[0].cabecalhos

    def teste_verificar_codigo_otp_invalido_lanca_excecao(
        self, servidor_http: ServidorHttpCoreFake, cliente: ClienteAuthSupabase
    ) -> None:
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/verify",
            corpo_json={"msg": "Token has expired or is invalid"},
            status=400,
        )

        with pytest.raises(ErroAutenticacaoSupabase) as info_erro:
            cliente.verificar_codigo_otp("escalador@arestaclimb.com", "000000")

        assert "código de acesso expirou ou é inválido" in str(info_erro.value)

    def teste_bloqueio_granular_editor_otp_refresh_obter_usuario_e_user_banned(
        self, servidor_http: ServidorHttpCoreFake, cliente: ClienteAuthSupabase
    ) -> None:
        assert usuario_possui_bloqueio_editor({"app_metadata": {"editor_bloqueado": True}}) is True
        assert (
            usuario_possui_bloqueio_editor({"app_metadata": {"editor_bloqueado": False}}) is False
        )
        assert (
            usuario_possui_bloqueio_editor({"app_metadata": {"editor_bloqueado": "true"}}) is False
        )
        assert usuario_possui_bloqueio_editor({"app_metadata": None}) is False
        assert usuario_possui_bloqueio_editor(None) is False
        assert traduzir_mensagem_erro_supabase("User is banned") == MENSAGEM_CONTA_BLOQUEADA_EDITOR

        exc_bloq = ErroContaBloqueadaEditor()
        assert eh_erro_jwt_ou_sessao_expirada(exc_bloq, permitir_403_auth=True) is False
        assert eh_erro_jwt_ou_sessao_expirada(exc_bloq, permitir_403_auth=False) is False

        # 1. GoTrue retorna User is banned diretamente
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/verify",
            corpo_json={"msg": "User is banned", "error_code": "user_banned"},
            status=400,
        )
        with pytest.raises(ErroContaBloqueadaEditor) as exc_ban:
            cliente.verificar_codigo_otp("moderado@arestaclimb.com", "123456")
        assert str(exc_ban.value) == MENSAGEM_CONTA_BLOQUEADA_EDITOR

        # 2. verificar_codigo_otp com app_metadata.editor_bloqueado=True revoga sessão local
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/verify",
            corpo_json={
                "access_token": "jwt-moderado-1",
                "refresh_token": "ref-moderado-1",
                "user": {
                    "id": "uuid-mod-1",
                    "email": "moderado@arestaclimb.com",
                    "app_metadata": {"editor_bloqueado": True},
                },
            },
            status=200,
        )
        servidor_http.adicionar_resposta("POST", "/auth/v1/logout?scope=local", status=204)
        with pytest.raises(ErroContaBloqueadaEditor):
            cliente.verificar_codigo_otp("moderado@arestaclimb.com", "123456")
        assert servidor_http.requisicoes[-1].caminho == "/auth/v1/logout"

        # 3. renovar_sessao com app_metadata.editor_bloqueado=True propaga ErroContaBloqueadaEditor mesmo se logout falhar
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/token?grant_type=refresh_token",
            corpo_json={
                "access_token": "jwt-moderado-2",
                "refresh_token": "ref-moderado-2",
                "user": {
                    "id": "uuid-mod-1",
                    "email": "moderado@arestaclimb.com",
                    "app_metadata": {"editor_bloqueado": True},
                },
            },
            status=200,
        )
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/logout?scope=local",
            corpo_json={"msg": "Falha logout"},
            status=500,
        )
        with pytest.raises(ErroContaBloqueadaEditor):
            cliente.renovar_sessao("ref-antigo")

        # 4. obter_usuario_atual com app_metadata.editor_bloqueado=True (sem access_token novo para revogar)
        servidor_http.adicionar_resposta(
            "GET",
            "/auth/v1/user",
            corpo_json={
                "id": "uuid-mod-1",
                "email": "moderado@arestaclimb.com",
                "app_metadata": {"editor_bloqueado": True},
            },
            status=200,
        )
        with pytest.raises(ErroContaBloqueadaEditor):
            cliente.obter_usuario_atual("jwt-existente")

    def teste_consultar_perfil_publico_existente_e_ausente(
        self, servidor_http: ServidorHttpCoreFake, cliente: ClienteAuthSupabase
    ) -> None:
        assert cliente.consultar_perfil_publico("jwt-123", "   ") is None

        caminho_consulta = (
            "/rest/v1/perfis?user_id=eq.uuid-123"
            "&select=user_id,autor_id_publico,autor_nome_publico,avatar_url,"
            "clube_associacao,exclusao_agendada_em,idioma_preferido"
        )
        servidor_http.adicionar_resposta("GET", caminho_consulta, corpo_json=[], status=200)
        assert cliente.consultar_perfil_publico("jwt-123", "uuid-123") is None
        assert servidor_http.requisicoes[0].cabecalhos["authorization"] == "Bearer jwt-123"

        servidor_http.adicionar_resposta(
            "GET", caminho_consulta, corpo_json=["invalido"], status=200
        )
        with pytest.raises(ErroAutenticacaoSupabase):
            cliente.consultar_perfil_publico("jwt-123", "uuid-123")

        servidor_http.adicionar_resposta(
            "GET",
            caminho_consulta,
            corpo_json=[
                {"user_id": "uuid-123", "autor_id_publico": "curto", "autor_nome_publico": ""}
            ],
            status=200,
        )
        with pytest.raises(ErroAutenticacaoSupabase):
            cliente.consultar_perfil_publico("jwt-123", "uuid-123")

        servidor_http.adicionar_resposta(
            "GET",
            caminho_consulta,
            corpo_json=[
                {
                    "user_id": "uuid-123",
                    "autor_id_publico": "x8siJek3FiG3aB",
                    "autor_nome_publico": "Tonico",
                    "avatar_url": None,
                    "clube_associacao": "FEMERJ",
                    "exclusao_agendada_em": None,
                    "idioma_preferido": "pt",
                }
            ],
            status=200,
        )
        perfil = cliente.consultar_perfil_publico("jwt-123", "uuid-123")
        assert perfil is not None
        assert perfil["autor_nome_publico"] == "Tonico"
        assert perfil["clube_associacao"] == "FEMERJ"
        assert perfil.get("exclusao_agendada_em") is None
        assert perfil.get("idioma_preferido") == "pt"

        # Valida falhas explícitas de validação e resposta R2 sem avatar_url
        with pytest.raises(ErroAutenticacaoSupabase):
            cliente.salvar_perfil_publico("jwt-123", "uuid-123", "   ")

        servidor_http.adicionar_resposta(
            "PUT",
            "/api/v1/perfil/midia/avatar.webp",
            corpo_json={"autor_id_publico": "x8siJek3FiG3aB"},
            status=200,
        )
        with pytest.raises(ErroAutenticacaoSupabase, match="não retornou a URL"):
            cliente.enviar_avatar_r2("jwt-123", _criar_png_teste(64, 64))

    def teste_salvar_perfil_publico_com_upload_r2_importacao_oauth_e_remocao(
        self, servidor_http: ServidorHttpCoreFake, cliente: ClienteAuthSupabase
    ) -> None:
        # 1. Upload de foto local convertida para WebP 512x512 no R2
        servidor_http.adicionar_resposta(
            "POST",
            "/rest/v1/perfis?on_conflict=user_id",
            corpo_json=[],
            status=201,
        )
        servidor_http.adicionar_resposta(
            "PUT",
            "/api/v1/perfil/midia/avatar.webp",
            corpo_json={
                "autor_id_publico": "x8siJek3FiG3aB",
                "avatar_url": f"https://perfil.arestaclimb.com/x8siJek3FiG3aB/avatar.webp?v={'a' * 64}",
                "sha256": "a" * 64,
                "tamanho_bytes": 1024,
            },
            status=200,
        )
        servidor_http.adicionar_resposta(
            "POST",
            "/rest/v1/perfis?on_conflict=user_id",
            corpo_json=[],
            status=201,
        )
        servidor_http.adicionar_resposta(
            "PUT",
            "/auth/v1/user",
            corpo_json={"id": "uuid-123"},
            status=200,
        )

        salvo = cliente.salvar_perfil_publico(
            jwt="jwt-123",
            user_id="uuid-123",
            autor_id_publico="x8siJek3FiG3aB",
            autor_nome_publico="Tonico",
            clube_associacao="Não sou associado",
            bytes_avatar_webp=_criar_png_teste(300, 300),
        )
        assert salvo["autor_nome_publico"] == "Tonico"
        assert salvo["clube_associacao"] is None
        assert salvo["avatar_url"] is not None
        assert salvo["avatar_url"].startswith(
            "https://perfil.arestaclimb.com/x8siJek3FiG3aB/avatar.webp"
        )
        assert b"nome_completo" not in servidor_http.requisicoes[-1].corpo_bytes

        # 2. Importação única de foto externa do GitHub OAuth e conversão para R2
        servidor_http.adicionar_resposta(
            "POST",
            "/rest/v1/perfis?on_conflict=user_id",
            corpo_json=[],
            status=201,
        )
        servidor_http.adicionar_resposta(
            "GET",
            "/oauth/avatars/u/12345",
            corpo_bytes=_criar_png_teste(200, 200),
            status=200,
            content_type="image/png",
        )
        servidor_http.adicionar_resposta(
            "PUT",
            "/api/v1/perfil/midia/avatar.webp",
            corpo_json={
                "autor_id_publico": "x8siJek3FiG3aB",
                "avatar_url": f"https://perfil.arestaclimb.com/x8siJek3FiG3aB/avatar.webp?v={'b' * 64}",
                "sha256": "b" * 64,
                "tamanho_bytes": 1024,
            },
            status=200,
        )
        servidor_http.adicionar_resposta(
            "POST",
            "/rest/v1/perfis?on_conflict=user_id",
            corpo_json=[],
            status=201,
        )
        servidor_http.adicionar_resposta(
            "PUT",
            "/auth/v1/user",
            corpo_json={"id": "uuid-123"},
            status=200,
        )

        importado = cliente.salvar_perfil_publico(
            jwt="jwt-123",
            user_id="uuid-123",
            autor_nome_publico="Tonico",
            clube_associacao="FEMERJ",
            avatar_url_atual=f"{servidor_http.url_base}/oauth/avatars/u/12345",
        )
        assert importado["clube_associacao"] == "FEMERJ"
        assert importado["avatar_url"] is not None
        assert "v=" + ("b" * 64) in importado["avatar_url"]

        # 3. Foto externa OAuth indisponível (404) segue sem falhar e mantém avatar_url=None
        servidor_http.adicionar_resposta(
            "POST",
            "/rest/v1/perfis?on_conflict=user_id",
            corpo_json=[],
            status=201,
        )
        servidor_http.adicionar_resposta(
            "GET",
            "/oauth/avatars/u/ausente",
            corpo_texto="nao encontrado",
            status=404,
        )
        servidor_http.adicionar_resposta(
            "PUT",
            "/auth/v1/user",
            corpo_json={"id": "uuid-123"},
            status=200,
        )

        sem_avatar_ext = cliente.salvar_perfil_publico(
            jwt="jwt-123",
            user_id="uuid-123",
            autor_id_publico="x8siJek3FiG3aB",
            autor_nome_publico="Tonico",
            avatar_url_atual=f"{servidor_http.url_base}/oauth/avatars/u/ausente",
        )
        assert sem_avatar_ext["avatar_url"] is None

        # 4. Reversão para avatar padrão Aresta remove mídia no R2
        servidor_http.adicionar_resposta(
            "POST",
            "/rest/v1/perfis?on_conflict=user_id",
            corpo_json=[],
            status=201,
        )
        servidor_http.adicionar_resposta(
            "DELETE",
            "/api/v1/perfil/midia",
            corpo_json={"autor_id_publico": "x8siJek3FiG3aB", "arquivos_removidos": 1},
            status=200,
        )
        servidor_http.adicionar_resposta(
            "PUT",
            "/auth/v1/user",
            corpo_json={"id": "uuid-123"},
            status=200,
        )

        revertido = cliente.salvar_perfil_publico(
            jwt="jwt-123",
            user_id="uuid-123",
            autor_id_publico="x8siJek3FiG3aB",
            autor_nome_publico="Tonico",
            remover_avatar=True,
        )
        assert revertido["avatar_url"] is None

    def teste_renovar_sessao_e_obter_usuario_atual(
        self, servidor_http: ServidorHttpCoreFake, cliente: ClienteAuthSupabase
    ) -> None:
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/token?grant_type=refresh_token",
            corpo_json={"access_token": "novo-jwt", "refresh_token": "novo-refresh"},
            status=200,
        )
        resultado = cliente.renovar_sessao("refresh-antigo")
        assert resultado["access_token"] == "novo-jwt"
        assert "authorization" not in servidor_http.requisicoes[0].cabecalhos

        servidor_http.adicionar_resposta(
            "GET",
            "/auth/v1/user",
            corpo_json={
                "id": "uuid-123",
                "email": "autor@arestaclimb.com",
                "user_metadata": {"full_name": "Nome GitHub"},
            },
            status=200,
        )
        usuario = cliente.obter_usuario_atual("jwt-valido")
        assert usuario["email"] == "autor@arestaclimb.com"
        assert servidor_http.requisicoes[1].cabecalhos["authorization"] == "Bearer jwt-valido"

    @pytest.mark.parametrize(
        ("msg_original", "msg_esperada"),
        [
            (
                "For security purposes, you can only request this after 21 seconds.",
                "Por motivos de segurança, você só pode solicitar um novo código após 21 segundos.",
            ),
            (
                "For security purposes, you can only request this after 1 second.",
                "Por motivos de segurança, você só pode solicitar um novo código após 1 segundo.",
            ),
            (
                "For security purposes, you can only request this once every 60 seconds.",
                "Por motivos de segurança, você só pode solicitar um novo código a cada 60 segundos.",
            ),
            (
                "For security purposes, you can only request this once every 1 second.",
                "Por motivos de segurança, você só pode solicitar um novo código a cada 1 segundo.",
            ),
            (
                "Token has expired or is invalid",
                "O código de acesso expirou ou é inválido.",
            ),
            (
                "Email rate limit exceeded",
                "Limite de envio de e-mails atingido. Tente novamente mais tarde.",
            ),
            (
                "Invalid login credentials",
                "Credenciais de login inválidas.",
            ),
            (
                "Unsupported provider: provider is not enabled",
                "Provedor de autenticação não está habilitado no servidor.",
            ),
            (
                "Error getting user profile from external provider",
                "Não foi possível obter o perfil e e-mail da sua conta externa (GitHub).",
            ),
        ],
    )
    def teste_traduzir_mensagem_erro_supabase(self, msg_original: str, msg_esperada: str) -> None:
        assert traduzir_mensagem_erro_supabase(msg_original) == msg_esperada

    def teste_cliente_urls_fallbacks_loopback_e_variaveis_ambiente(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        assert traduzir_mensagem_erro_supabase("") == ""
        assert traduzir_mensagem_erro_supabase("Erro desconhecido") == "Erro desconhecido"
        cliente1 = ClienteAuthSupabase(url_supabase="   ")
        assert cliente1.url_supabase == "https://yzkhiaoqtxvvcyyuwmqg.supabase.co"
        cliente2 = ClienteAuthSupabase(
            url_supabase="invalido_sem_http",
            url_midia_perfil="https://cdn-teste.arestaclimb.com/",
        )
        assert cliente2.url_supabase == "https://yzkhiaoqtxvvcyyuwmqg.supabase.co"
        assert cliente2.url_midia_perfil == "https://cdn-teste.arestaclimb.com"

        cliente3 = ClienteAuthSupabase(
            url_supabase="invalido_sem_http",
            url_midia_perfil="http://127.0.0.1:29999/",
        )
        assert cliente3.url_midia_perfil == "http://127.0.0.1:29999"

        monkeypatch.setenv("ARESTA_SUPABASE_URL", "http://127.0.0.1:19999/")
        monkeypatch.setenv("ARESTA_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_dinamica")
        cliente_loopback = ClienteAuthSupabase()
        assert cliente_loopback.url_supabase == "http://127.0.0.1:19999"
        assert cliente_loopback.url_midia_perfil == "http://127.0.0.1:19999"
        assert cliente_loopback.chave_publica == "sb_publishable_dinamica"

        url_gh = cliente1.obter_url_autorizacao_github("http://localhost:55887/callback")
        assert "provider=github" in url_gh

    def teste_resposta_erro_nao_json_propaga_texto_bruto(
        self, servidor_http: ServidorHttpCoreFake, cliente: ClienteAuthSupabase
    ) -> None:
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/otp",
            corpo_texto="502 Bad Gateway",
            status=502,
            content_type="text/plain",
        )
        with pytest.raises(ErroAutenticacaoSupabase, match="502 Bad Gateway") as info_erro:
            cliente.solicitar_codigo_otp("escalador@arestaclimb.com")
        assert info_erro.value.codigo_status == 502

    def teste_falha_rede_desconexao_e_timeout_reais(self) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta("POST", "/auth/v1/otp", fechar_conexao=True)
            srv.adicionar_resposta(
                "GET",
                "/auth/v1/user",
                corpo_json={"id": "u1"},
                status=200,
                atraso_segundos=2.0,
            )

            cli = ClienteAuthSupabase(
                url_supabase=srv.url_base,
                chave_publica="sb_pub_local",
                tempo_limite=0.05,
            )

            with pytest.raises(requests.ConnectionError) as exc_conn:
                cli.solicitar_codigo_otp("escalador@arestaclimb.com")
            assert eh_erro_rede_offline(exc_conn.value) is True

            with pytest.raises(requests.Timeout) as exc_timeout:
                cli.obter_usuario_atual("jwt-valido")
            assert eh_erro_rede_offline(exc_timeout.value) is True


class TesteClienteAuthSupabasePea0036ServidorReal:
    """Testes comportamentais via servidor HTTP loopback real (`127.0.0.1:0`) para PEA-0036."""

    def teste_consultar_perfil_le_exclusao_agendada_e_idioma_preferido(self) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "GET",
                "/rest/v1/perfis",
                corpo_json=[
                    {
                        "user_id": "uuid-1",
                        "autor_id_publico": "x8siJek3FiG3aB",
                        "autor_nome_publico": "Tonico",
                        "avatar_url": None,
                        "clube_associacao": "FEMERJ",
                        "exclusao_agendada_em": "2027-01-05T04:15:00+00:00",
                        "idioma_preferido": "pt-BR",
                    }
                ],
                status=200,
            )
            cli = ClienteAuthSupabase(url_supabase=srv.url_base, chave_publica="sb_pub_local")
            perfil = cli.consultar_perfil_publico("jwt-real", "uuid-1")

        assert perfil is not None
        assert perfil.get("exclusao_agendada_em") == "2027-01-05T04:15:00+00:00"
        assert perfil.get("idioma_preferido") == "pt-BR"
        assert "exclusao_agendada_em" in srv.requisicoes[0].caminho_completo
        assert "idioma_preferido" in srv.requisicoes[0].caminho_completo

    def teste_consultar_perfil_falha_fast_quando_payload_nao_eh_lista_ou_campos_invalidos(
        self,
    ) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta("GET", "/rest/v1/perfis", corpo_json={"inesperado": True})
            srv.adicionar_resposta(
                "GET",
                "/rest/v1/perfis",
                corpo_json=[
                    {
                        "user_id": "uuid-1",
                        "autor_id_publico": "x8siJek3FiG3aB",
                        "autor_nome_publico": "Tonico",
                        "exclusao_agendada_em": 12345,
                    }
                ],
            )
            srv.adicionar_resposta(
                "GET",
                "/rest/v1/perfis",
                corpo_json=[
                    {
                        "user_id": "uuid-1",
                        "autor_id_publico": "x8siJek3FiG3aB",
                        "autor_nome_publico": "Tonico",
                        "idioma_preferido": ["pt"],
                    }
                ],
            )

            cli = ClienteAuthSupabase(url_supabase=srv.url_base, chave_publica="sb_pub_local")
            for _ in range(3):
                with pytest.raises(ErroAutenticacaoSupabase):
                    cli.consultar_perfil_publico("jwt-real", "uuid-1")

    def teste_salvar_perfil_omite_idioma_preferido_quando_none_e_envia_quando_informado(
        self,
    ) -> None:
        def _responder(req: RequisicaoHttpCore) -> RespostaHttpCore:
            if req.caminho == "/rest/v1/perfis":
                return RespostaHttpCore.de_json([], status=201)
            return RespostaHttpCore.de_json({"id": "uuid-1"}, status=200)

        with ServidorHttpCoreFake() as srv:
            srv.registrar_manipulador("*", "/", _responder, por_prefixo=True)
            cli = ClienteAuthSupabase(url_supabase=srv.url_base, chave_publica="sb_pub_local")
            cli.salvar_perfil_publico(
                jwt="jwt-real",
                user_id="uuid-1",
                autor_id_publico="x8siJek3FiG3aB",
                autor_nome_publico="Tonico",
            )
            cli.salvar_perfil_publico(
                jwt="jwt-real",
                user_id="uuid-1",
                autor_id_publico="x8siJek3FiG3aB",
                autor_nome_publico="Tonico",
                idioma_preferido=IDIOMA_PREFERIDO_EDITOR,
            )

        upserts = [r.corpo_json for r in srv.requisicoes if r.caminho == "/rest/v1/perfis"]
        assert len(upserts) == 2
        assert "idioma_preferido" not in upserts[0]
        assert upserts[1]["idioma_preferido"] == "pt"

    def teste_sincronizar_idioma_preferido_usa_rota_upsert_canonica_preservando_perfil(
        self,
    ) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/rest/v1/perfis?on_conflict=user_id",
                corpo_json=[],
                status=201,
            )
            cli = ClienteAuthSupabase(url_supabase=srv.url_base, chave_publica="sb_pub_local")
            atualizado = cli.sincronizar_idioma_preferido(
                jwt="jwt-real",
                perfil_atual={
                    "user_id": "uuid-1",
                    "autor_id_publico": "x8siJek3FiG3aB",
                    "autor_nome_publico": "Tonico",
                    "avatar_url": "https://perfil.arestaclimb.com/x8siJek3FiG3aB/avatar.webp",
                    "clube_associacao": "FEMERJ",
                    "exclusao_agendada_em": None,
                    "idioma_preferido": None,
                },
                idioma_preferido="pt",
            )

        assert atualizado.get("idioma_preferido") == "pt"
        assert len(srv.requisicoes) == 1
        assert srv.requisicoes[0].metodo == "POST"
        assert srv.requisicoes[0].caminho_completo == "/rest/v1/perfis?on_conflict=user_id"
        corpo = srv.requisicoes[0].corpo_json
        assert corpo["idioma_preferido"] == "pt"
        assert corpo["autor_id_publico"] == "x8siJek3FiG3aB"
        assert corpo["clube_associacao"] == "FEMERJ"

    def teste_sincronizar_idioma_preferido_rejeita_idioma_ou_perfil_invalido(self) -> None:
        cli = ClienteAuthSupabase(url_supabase="http://127.0.0.1:1", chave_publica="sb_pub_local")
        with pytest.raises(ErroAutenticacaoSupabase):
            cli.sincronizar_idioma_preferido(
                jwt="jwt-real",
                perfil_atual={
                    "user_id": "uuid-1",
                    "autor_id_publico": "x8siJek3FiG3aB",
                    "autor_nome_publico": "Tonico",
                    "avatar_url": None,
                    "clube_associacao": None,
                },
                idioma_preferido="invalido_123",
            )
        with pytest.raises(ErroAutenticacaoSupabase):
            cli.sincronizar_idioma_preferido(
                jwt="jwt-real",
                perfil_atual={
                    "user_id": "",
                    "autor_id_publico": "x8siJek3FiG3aB",
                    "autor_nome_publico": "Tonico",
                    "avatar_url": None,
                    "clube_associacao": None,
                },
            )

    def teste_cancelar_exclusao_minha_conta_sucesso_204_e_erros_estruturados(self) -> None:
        rota = "/rest/v1/rpc/cancelar_exclusao_minha_conta"
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta("POST", rota, status=204)
            srv.adicionar_resposta(
                "POST",
                rota,
                status=404,
                corpo_json={"code": "PT404", "message": "Perfil não encontrado"},
            )
            srv.adicionar_resposta(
                "POST",
                rota,
                status=404,
                corpo_json={"code": "PGRST202", "message": "Could not find the function"},
            )
            srv.adicionar_resposta(
                "POST",
                rota,
                status=401,
                corpo_json={"code": "PGRST301", "message": "JWT expired"},
            )
            srv.adicionar_resposta("POST", rota, status=500)

            cli = ClienteAuthSupabase(url_supabase=srv.url_base, chave_publica="sb_pub_local")
            cli.cancelar_exclusao_minha_conta("jwt-real")

            with pytest.raises(ErroAutenticacaoSupabase) as exc_pt404:
                cli.cancelar_exclusao_minha_conta("jwt-real")
            assert exc_pt404.value.codigo_status == 404
            assert exc_pt404.value.codigo_erro == "PT404"

            with pytest.raises(ErroAutenticacaoSupabase) as exc_pgrst:
                cli.cancelar_exclusao_minha_conta("jwt-real")
            assert exc_pgrst.value.codigo_status == 404
            assert exc_pgrst.value.codigo_erro == "PGRST202"

            with pytest.raises(ErroAutenticacaoSupabase) as exc_401:
                cli.cancelar_exclusao_minha_conta("jwt-real")
            assert exc_401.value.codigo_status == 401
            assert exc_401.value.codigo_erro == "PGRST301"

            with pytest.raises(ErroAutenticacaoSupabase) as exc_500:
                cli.cancelar_exclusao_minha_conta("jwt-real")
            assert exc_500.value.codigo_status == 500
            assert exc_500.value.codigo_erro is None

        assert srv.requisicoes[0].metodo == "POST"
        assert srv.requisicoes[0].caminho_completo == rota
        assert srv.requisicoes[0].cabecalhos["authorization"] == "Bearer jwt-real"

    def teste_encerrar_sessao_envia_scope_canonico_e_rejeita_escopo_invalido(self) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta("POST", "/auth/v1/logout?scope=local", status=204)
            srv.adicionar_resposta("POST", "/auth/v1/logout?scope=global", status=204)

            cli = ClienteAuthSupabase(url_supabase=srv.url_base, chave_publica="sb_pub_local")
            cli.encerrar_sessao("jwt-real")
            cli.encerrar_sessao("jwt-real", escopo="global")

            with pytest.raises(ValueError):
                cli.encerrar_sessao("jwt-real", escopo="invalido")  # type: ignore[arg-type]

        assert srv.requisicoes[0].metodo == "POST"
        assert srv.requisicoes[0].caminho_completo == "/auth/v1/logout?scope=local"
        assert srv.requisicoes[1].caminho_completo == "/auth/v1/logout?scope=global"

    def teste_eh_erro_rede_offline_distingue_transporte_de_erro_http(self) -> None:
        assert eh_erro_rede_offline(requests.ConnectionError("DNS fail")) is True
        assert eh_erro_rede_offline(requests.Timeout("Timeout")) is True
        assert eh_erro_rede_offline(ErroRedeOfflineSupabase("Offline")) is True
        assert (
            eh_erro_rede_offline(ErroAutenticacaoSupabase("Erro 500", codigo_status=500)) is False
        )
        assert eh_erro_rede_offline(RuntimeError("Outro erro")) is False

    def teste_tratar_resposta_prioriza_error_code_gotrue_e_classifica_jwt_expirado(self) -> None:
        """
        Regressão da issue #185: GoTrue retorna HTTP 403 com `{"code": 403, "error_code": "bad_jwt"}`
        em `GET /auth/v1/user` quando o JWT expira; `codigo_erro` deve preservar `"bad_jwt"`,
        e `eh_erro_jwt_ou_sessao_expirada` deve distinguir auth 403/bad_jwt de RLS 403/42501.
        """
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "GET",
                "/auth/v1/user",
                status=403,
                corpo_json={
                    "code": 403,
                    "error_code": "bad_jwt",
                    "msg": (
                        "invalid JWT: unable to parse or verify signature, "
                        "token has invalid claims: token is expired"
                    ),
                },
            )
            cli = ClienteAuthSupabase(url_supabase=srv.url_base, chave_publica="sb_pub_local")
            with pytest.raises(ErroAutenticacaoSupabase) as exc_403:
                cli.obter_usuario_atual("jwt-expirado")

        assert exc_403.value.codigo_status == 403
        assert exc_403.value.codigo_erro == "bad_jwt"
        assert eh_erro_jwt_ou_sessao_expirada(exc_403.value, permitir_403_auth=True) is True
        assert eh_erro_jwt_ou_sessao_expirada(exc_403.value, permitir_403_auth=False) is True

        # Em rotas GoTrue (permitir_403_auth=True), 400/401/403 indicam sessão inválida; 500 não
        assert (
            eh_erro_jwt_ou_sessao_expirada(
                ErroAutenticacaoSupabase("Forbidden", codigo_status=403), permitir_403_auth=True
            )
            is True
        )
        assert (
            eh_erro_jwt_ou_sessao_expirada(
                ErroAutenticacaoSupabase("Bad request", codigo_status=400), permitir_403_auth=True
            )
            is True
        )
        assert (
            eh_erro_jwt_ou_sessao_expirada(
                ErroAutenticacaoSupabase("Erro 500", codigo_status=500), permitir_403_auth=True
            )
            is False
        )
        # Em rotas PostgREST (permitir_403_auth=False), 401 ou PGRST301 é expirado, mas 403 RLS 42501 falha fechado
        assert (
            eh_erro_jwt_ou_sessao_expirada(
                ErroAutenticacaoSupabase("JWT expirado", codigo_status=401), permitir_403_auth=False
            )
            is True
        )
        assert (
            eh_erro_jwt_ou_sessao_expirada(
                ErroAutenticacaoSupabase(
                    "Permissão RLS negada", codigo_status=403, codigo_erro="42501"
                ),
                permitir_403_auth=False,
            )
            is False
        )
        assert eh_erro_jwt_ou_sessao_expirada(RuntimeError("Outro erro")) is False

    def teste_salvar_perfil_valida_origem_url_midia_perfil_posse_e_rejeita_legado(self) -> None:
        """
        Jornada HTTP local real da PMA-0057:
        1. Preserva avatar canônico do próprio autor na origem loopback `url_midia_perfil` (0 PUTs).
        2. Rejeita URL de outro `autor_id_publico` na mesma origem (reimporta para o próprio autor).
        3. Rejeita caminho legado `/perfil/{autor_id}/avatar.webp` no loopback (1º upsert zera e reimporta).
        4. Rejeita origem loopback divergente em outro servidor local (reimporta).
        5. Rejeita literal `https://serving.arestaclimb.com/perfil/...` sem tocar DNS externo.
        """
        hash_a = "a" * 64
        hash_b = "b" * 64
        png_bytes = _criar_png_teste(128, 128)
        autor_proprio = "x8siJek3FiG3aB"
        autor_alheio = "y9tkKfl4GjH4bC"

        with ServidorHttpCoreFake() as srv, ServidorHttpCoreFake() as srv_divergente:
            url_canonica_loopback = f"{srv.url_base}/{autor_proprio}/avatar.webp?v={hash_a}"
            url_reimportada = f"{srv.url_base}/{autor_proprio}/avatar.webp?v={hash_b}"

            def _responder_srv(req: RequisicaoHttpCore) -> RespostaHttpCore:
                if req.metodo == "POST" and req.caminho == "/rest/v1/perfis":
                    return RespostaHttpCore.de_json([], status=201)
                if req.metodo == "PUT" and req.caminho == "/auth/v1/user":
                    return RespostaHttpCore.de_json({"id": "uuid-1"}, status=200)
                if req.metodo == "PUT" and req.caminho == "/api/v1/perfil/midia/avatar.webp":
                    return RespostaHttpCore.de_json(
                        {
                            "autor_id_publico": autor_proprio,
                            "avatar_url": url_reimportada,
                            "sha256": hash_b,
                            "tamanho_bytes": 512,
                        },
                        status=200,
                    )
                if req.metodo == "DELETE" and req.caminho == "/api/v1/perfil/midia":
                    return RespostaHttpCore.de_json(
                        {"autor_id_publico": autor_proprio, "arquivos_removidos": 1},
                        status=200,
                    )
                if req.metodo == "GET" and req.caminho in {
                    f"/{autor_alheio}/avatar.webp",
                    f"/perfil/{autor_proprio}/avatar.webp",
                }:
                    return RespostaHttpCore(status=200, corpo=png_bytes, content_type="image/png")
                return RespostaHttpCore(status=404, corpo=b"nao encontrado")

            srv.registrar_manipulador("*", "/", _responder_srv, por_prefixo=True)
            srv_divergente.adicionar_resposta(
                "GET",
                f"/{autor_proprio}/avatar.webp",
                corpo_bytes=png_bytes,
                status=200,
                content_type="image/png",
            )

            cli = ClienteAuthSupabase(
                url_supabase=srv.url_base,
                chave_publica="sb_pub_local",
                url_midia_perfil=srv.url_base,
            )

            # 1. URL canônica do próprio autor na origem loopback é preservada sem download nem PUT
            preservado = cli.salvar_perfil_publico(
                jwt="jwt-1",
                user_id="uuid-1",
                autor_id_publico=autor_proprio,
                autor_nome_publico="Tonico",
                avatar_url_atual=url_canonica_loopback,
            )
            assert preservado["avatar_url"] == url_canonica_loopback
            assert not any(r.caminho == "/api/v1/perfil/midia/avatar.webp" for r in srv.requisicoes)

            # 2. URL da mesma origem porém pertencente a outro autor_id_publico NÃO é preservada
            srv.requisicoes.clear()
            outro_autor = cli.salvar_perfil_publico(
                jwt="jwt-1",
                user_id="uuid-1",
                autor_id_publico=autor_proprio,
                autor_nome_publico="Tonico",
                avatar_url_atual=f"{srv.url_base}/{autor_alheio}/avatar.webp?v={hash_a}",
            )
            upserts_outro = [
                r.corpo_json for r in srv.requisicoes if r.caminho == "/rest/v1/perfis"
            ]
            assert upserts_outro[0]["avatar_url"] is None
            assert outro_autor["avatar_url"] == url_reimportada

            # 3. Caminho legado de 3 segmentos (/perfil/{autor_id}/avatar.webp) no loopback é rejeitado e reimportado
            srv.requisicoes.clear()
            legado_loopback = cli.salvar_perfil_publico(
                jwt="jwt-1",
                user_id="uuid-1",
                autor_id_publico=autor_proprio,
                autor_nome_publico="Tonico",
                avatar_url_atual=f"{srv.url_base}/perfil/{autor_proprio}/avatar.webp",
            )
            upserts_legado = [
                r.corpo_json for r in srv.requisicoes if r.caminho == "/rest/v1/perfis"
            ]
            assert upserts_legado[0]["avatar_url"] is None
            assert legado_loopback["avatar_url"] == url_reimportada

            # 4. Origem divergente (outra porta loopback) NÃO é preservada e dispara reimportação
            srv.requisicoes.clear()
            origem_divergente = cli.salvar_perfil_publico(
                jwt="jwt-1",
                user_id="uuid-1",
                autor_id_publico=autor_proprio,
                autor_nome_publico="Tonico",
                avatar_url_atual=f"{srv_divergente.url_base}/{autor_proprio}/avatar.webp?v={hash_a}",
            )
            upserts_div = [r.corpo_json for r in srv.requisicoes if r.caminho == "/rest/v1/perfis"]
            assert upserts_div[0]["avatar_url"] is None
            assert origem_divergente["avatar_url"] == url_reimportada

            # 5. Literal legado https://serving.arestaclimb.com/perfil/... com upload local não é preservado no 1º upsert
            srv.requisicoes.clear()
            legado_host = cli.salvar_perfil_publico(
                jwt="jwt-1",
                user_id="uuid-1",
                autor_id_publico=autor_proprio,
                autor_nome_publico="Tonico",
                avatar_url_atual=f"https://serving.arestaclimb.com/perfil/{autor_proprio}/avatar.webp",
                bytes_avatar_webp=png_bytes,
            )
            upserts_host = [r.corpo_json for r in srv.requisicoes if r.caminho == "/rest/v1/perfis"]
            assert upserts_host[0]["avatar_url"] is None
            assert legado_host["avatar_url"] == url_reimportada

            # 6. Remoção de avatar quando avatar_url_atual já é canônica zera no 1º upsert e chama DELETE
            srv.requisicoes.clear()
            removido_com_atual = cli.salvar_perfil_publico(
                jwt="jwt-1",
                user_id="uuid-1",
                autor_id_publico=autor_proprio,
                autor_nome_publico="Tonico",
                avatar_url_atual=url_canonica_loopback,
                remover_avatar=True,
            )
            upserts_rem = [r.corpo_json for r in srv.requisicoes if r.caminho == "/rest/v1/perfis"]
            assert len(upserts_rem) == 1
            assert upserts_rem[0]["avatar_url"] is None
            assert any(
                r.metodo == "DELETE" and r.caminho == "/api/v1/perfil/midia"
                for r in srv.requisicoes
            )
            assert removido_com_atual["avatar_url"] is None

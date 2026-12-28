# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

from collections.abc import Iterator

import pytest

from editor.core.cliente_auth_supabase import (
    IDIOMA_PREFERIDO_EDITOR,
    ClienteAuthSupabase,
)
from editor.core.gerenciador_sessao import GerenciadorSessao, SessaoUsuario
from editor.core.servidor_http_core_fake import ServidorHttpCoreFake


@pytest.fixture
def servidor_http() -> Iterator[ServidorHttpCoreFake]:
    with ServidorHttpCoreFake() as srv:
        yield srv


@pytest.fixture
def chave_publica() -> str:
    return "chave-publica-teste"


@pytest.fixture
def cliente_auth(servidor_http: ServidorHttpCoreFake, chave_publica: str) -> ClienteAuthSupabase:
    return ClienteAuthSupabase(
        url_supabase=servidor_http.url_base,
        chave_publica=chave_publica,
    )


@pytest.fixture
def gerenciador_sessao() -> GerenciadorSessao:
    return GerenciadorSessao(usar_memoria=True)


class TesteIntegracaoAuthSupabase:
    """
    Testes de integração de fronteira (Princípio V) validando o ciclo completo
    de autenticação e persistência de sessão contra servidor HTTP loopback real.
    """

    def teste_fluxo_integrado_email_otp_com_definicao_de_nome(
        self,
        servidor_http: ServidorHttpCoreFake,
        cliente_auth: ClienteAuthSupabase,
        gerenciador_sessao: GerenciadorSessao,
    ) -> None:
        email_teste = "escalador@arestaclimb.com"
        codigo_otp = "123456"
        jwt_sessao = "jwt.supabase.teste"
        refresh_sessao = "refresh.token.teste"

        # 1. Envio de OTP
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/otp",
            corpo_json={"message": "OTP enviado"},
            status=200,
        )

        sucesso_envio = cliente_auth.solicitar_codigo_otp(email_teste)
        assert sucesso_envio is True
        assert servidor_http.requisicoes[0].caminho == "/auth/v1/otp"
        assert servidor_http.requisicoes[0].corpo_json == {
            "email": email_teste,
            "create_user": True,
            "data": {"idioma_preferido": "pt-BR"},
        }

        # 2. Verificação do OTP (sem nome cadastrado inicialmente)
        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/verify",
            corpo_json={
                "access_token": jwt_sessao,
                "refresh_token": refresh_sessao,
                "user": {
                    "id": "usuario-uuid-1",
                    "email": email_teste,
                    "user_metadata": {},
                },
            },
            status=200,
        )

        dados_sessao = cliente_auth.verificar_codigo_otp(email_teste, codigo_otp)
        assert dados_sessao["access_token"] == jwt_sessao
        assert dados_sessao["user"]["email"] == email_teste
        assert "nome_completo" not in dados_sessao["user"].get("user_metadata", {})

        # 3. Consulta inicial a public.perfis retorna vazio (1º login) e salva perfil público unificado
        servidor_http.adicionar_resposta(
            "GET",
            "/rest/v1/perfis?user_id=eq.usuario-uuid-1"
            "&select=user_id,autor_id_publico,autor_nome_publico,avatar_url,"
            "clube_associacao,exclusao_agendada_em,idioma_preferido",
            corpo_json=[],
            status=200,
        )
        assert cliente_auth.consultar_perfil_publico(jwt_sessao, "usuario-uuid-1") is None

        nome_publico_autor = "Tonico"
        servidor_http.adicionar_resposta(
            "POST",
            "/rest/v1/perfis?on_conflict=user_id",
            corpo_json=[],
            status=201,
        )
        servidor_http.adicionar_resposta(
            "PUT",
            "/auth/v1/user",
            corpo_json={
                "id": "usuario-uuid-1",
                "email": email_teste,
                "user_metadata": {"autor_nome_publico": nome_publico_autor},
            },
            status=200,
        )

        perfil_salvo = cliente_auth.salvar_perfil_publico(
            jwt=jwt_sessao,
            user_id="usuario-uuid-1",
            autor_nome_publico=nome_publico_autor,
            clube_associacao="FEMERJ",
            idioma_preferido=IDIOMA_PREFERIDO_EDITOR,
        )
        assert perfil_salvo["autor_nome_publico"] == nome_publico_autor
        assert perfil_salvo["clube_associacao"] == "FEMERJ"
        assert perfil_salvo["idioma_preferido"] == "pt"
        req_upsert = next(
            req
            for req in servidor_http.requisicoes
            if req.metodo == "POST"
            and req.caminho_completo == "/rest/v1/perfis?on_conflict=user_id"
        )
        assert req_upsert.corpo_json is not None
        assert req_upsert.corpo_json["idioma_preferido"] == "pt"

        # 4. Persistência na Sessão Unificada
        sessao = SessaoUsuario(
            email=email_teste,
            nome_completo=nome_publico_autor,
            jwt_supabase=jwt_sessao,
            token_atualizacao=refresh_sessao,
            token_github=None,
            user_id="usuario-uuid-1",
            autor_id_publico=perfil_salvo["autor_id_publico"],
            clube_associacao="FEMERJ",
        )
        gerenciador_sessao.salvar_sessao(sessao)

        sessao_recuperada = gerenciador_sessao.obter_sessao()
        assert sessao_recuperada is not None
        assert sessao_recuperada.email == email_teste
        assert sessao_recuperada.nome_completo == nome_publico_autor
        assert sessao_recuperada.clube_associacao == "FEMERJ"
        assert sessao_recuperada.jwt_supabase == jwt_sessao
        assert sessao_recuperada.eh_mantenedor is False

    def teste_fluxo_integrado_login_github_com_preenchimento_automatico_nome(
        self,
        servidor_http: ServidorHttpCoreFake,
        cliente_auth: ClienteAuthSupabase,
        gerenciador_sessao: GerenciadorSessao,
    ) -> None:
        email_teste = "mantenedor@arestaclimb.com"
        jwt_sessao = "jwt.supabase.github"
        refresh_sessao = "refresh.github"
        token_git = "gho_token_mantenedor"
        nome_publico_github = "Mantenedor Aresta"

        dados_usuario_github = {
            "id": "usuario-github-uuid",
            "email": email_teste,
            "user_metadata": {
                "full_name": nome_publico_github,
                "user_name": "mantenedor_aresta",
            },
        }

        servidor_http.adicionar_resposta(
            "GET",
            "/auth/v1/user",
            corpo_json=dados_usuario_github,
            status=200,
        )

        usuario_obtido = cliente_auth.obter_usuario_atual(jwt_sessao)
        assert usuario_obtido["email"] == email_teste
        assert usuario_obtido["user_metadata"]["full_name"] == nome_publico_github

        sessao_git = SessaoUsuario(
            email=email_teste,
            nome_completo=nome_publico_github,
            jwt_supabase=jwt_sessao,
            token_atualizacao=refresh_sessao,
            token_github=token_git,
        )
        gerenciador_sessao.salvar_sessao(sessao_git)

        sessao_recuperada = gerenciador_sessao.obter_sessao()
        assert sessao_recuperada is not None
        assert sessao_recuperada.eh_mantenedor is True
        assert sessao_recuperada.token_github == token_git

    def teste_fluxo_integrado_renovacao_de_sessao_expirada(
        self,
        servidor_http: ServidorHttpCoreFake,
        cliente_auth: ClienteAuthSupabase,
        gerenciador_sessao: GerenciadorSessao,
    ) -> None:
        _ = gerenciador_sessao
        refresh_antigo = "refresh.antigo"
        jwt_novo = "jwt.renovado.novo"
        refresh_novo = "refresh.novo"

        servidor_http.adicionar_resposta(
            "POST",
            "/auth/v1/token?grant_type=refresh_token",
            corpo_json={
                "access_token": jwt_novo,
                "refresh_token": refresh_novo,
                "expires_in": 3600,
            },
            status=200,
        )

        novos_dados = cliente_auth.renovar_sessao(refresh_antigo)
        assert novos_dados["access_token"] == jwt_novo
        assert novos_dados["refresh_token"] == refresh_novo

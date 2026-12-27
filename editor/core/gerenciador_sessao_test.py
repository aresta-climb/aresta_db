# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import base64
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import keyring

from editor.core.gerenciador_sessao import GerenciadorSessao, SessaoUsuario, token_jwt_expirado
from editor.core.gerenciador_sessao_fake import CofreChaveiroFake


def _criar_jwt_com_payload(payload: dict[str, Any]) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256"}').decode().rstrip("=")
    corpo = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"{header}.{corpo}.signature"


def _criar_sessao_exemplo(
    email: str = "teste@arestaclimb.com",
    jwt_supabase: str = "jwt.valido",
    token_atualizacao: str = "refresh.valido",
) -> SessaoUsuario:
    return SessaoUsuario(
        email=email,
        nome_completo="Usuario Teste",
        jwt_supabase=jwt_supabase,
        token_atualizacao=token_atualizacao,
    )


class _ClienteAuthRenovacaoFake:
    """Dublê mínimo para simular resposta ou erro de renovação de sessão sem rede."""

    def __init__(
        self,
        resposta: dict[str, Any] | None = None,
        erro: Exception | None = None,
    ) -> None:
        self.resposta = resposta if resposta is not None else {}
        self.erro = erro
        self.chamadas: list[str] = []

    def renovar_sessao(self, refresh_token: str) -> dict[str, Any]:
        self.chamadas.append(refresh_token)
        if self.erro is not None:
            raise self.erro
        return dict(self.resposta)


class TesteSessaoUsuario:
    """Testes para o modelo de dados da sessão unificada."""

    def teste_criacao_sessao_e_propriedades(self) -> None:
        sessao = SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Carlos Escalador",
            jwt_supabase="jwt.token.123",
            token_atualizacao="refresh.token.456",
            token_github=None,
        )

        assert sessao.email == "autor@arestaclimb.com"
        assert sessao.nome_completo == "Carlos Escalador"
        assert sessao.jwt_supabase == "jwt.token.123"
        assert sessao.token_atualizacao == "refresh.token.456"
        assert sessao.token_github is None
        assert sessao.eh_mantenedor is False

    def teste_propriedade_eh_mantenedor_com_token_github(self) -> None:
        sessao = SessaoUsuario(
            email="mantenedor@arestaclimb.com",
            nome_completo="Ana Mantenedora",
            jwt_supabase="jwt.token.123",
            token_atualizacao="refresh.token.456",
            token_github="gho_token_123",
        )

        assert sessao.eh_mantenedor is True

    def teste_serializacao_para_dicionario_e_reconstrucao(self) -> None:
        sessao_original = SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Carlos Escalador",
            jwt_supabase="jwt.token.123",
            token_atualizacao="refresh.token.456",
            token_github="gho_teste",
        )

        dicionario = sessao_original.para_dicionario()
        assert isinstance(dicionario, dict)
        assert dicionario["email"] == "autor@arestaclimb.com"

        sessao_reconstruida = SessaoUsuario.de_dicionario(dicionario)
        assert sessao_reconstruida.email == sessao_original.email
        assert sessao_reconstruida.nome_completo == sessao_original.nome_completo
        assert sessao_reconstruida.jwt_supabase == sessao_original.jwt_supabase
        assert sessao_reconstruida.token_atualizacao == sessao_original.token_atualizacao
        assert sessao_reconstruida.token_github == sessao_original.token_github
        assert sessao_reconstruida.exclusao_agendada_em is None

    def teste_serializacao_preserva_exclusao_agendada_em_e_normaliza_vazio(self) -> None:
        data_iso = "2027-01-01T04:15:00+00:00"
        sessao = SessaoUsuario(
            email="carencia@arestaclimb.com",
            nome_completo="Escalador Carência",
            jwt_supabase="jwt.carencia",
            token_atualizacao="refresh.carencia",
            exclusao_agendada_em=data_iso,
        )

        dicionario = sessao.para_dicionario()
        reconstruida = SessaoUsuario.de_dicionario(dicionario)

        assert dicionario["exclusao_agendada_em"] == data_iso
        assert reconstruida.exclusao_agendada_em == data_iso

        reconstruida_vazia = SessaoUsuario.de_dicionario(
            {**dicionario, "exclusao_agendada_em": "   "}
        )
        assert reconstruida_vazia.exclusao_agendada_em is None


class TesteGerenciadorSessao:
    """Testes comportamentais para persistência de sessão com AES-256-GCM e Envelope Encryption."""

    def teste_salvar_obter_e_limpar_sessao_em_memoria(self) -> None:
        gerenciador = GerenciadorSessao(usar_memoria=True)
        assert gerenciador.obter_sessao() is None

        sessao = _criar_sessao_exemplo()
        gerenciador.salvar_sessao(sessao)
        sessao_recuperada = gerenciador.obter_sessao()
        assert sessao_recuperada is not None
        assert sessao_recuperada.email == "teste@arestaclimb.com"

        gerenciador.limpar_sessao()
        assert gerenciador.obter_sessao() is None

    def teste_salvar_e_obter_sessao_aes256gcm_sucesso(self, tmp_path: Path) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        sessao = SessaoUsuario(
            email="escalador@arestaclimb.com",
            nome_completo="João da Silva",
            jwt_supabase="jwt.supabase.payload",
            token_atualizacao="refresh.token.123",
            token_github="gho_github_token",
        )

        gerenciador.salvar_sessao(sessao)

        assert caminho_arquivo.exists()
        dados_gravados = caminho_arquivo.read_bytes()
        assert b"escalador@arestaclimb.com" not in dados_gravados
        assert "João da Silva".encode() not in dados_gravados

        registros = cofre.obter_registros()
        assert ("editor_aresta", "chave_criptografia_sessao") in registros
        chave_b64 = registros[("editor_aresta", "chave_criptografia_sessao")]
        assert len(chave_b64) == 44

        sessao_recuperada = gerenciador.obter_sessao()
        assert sessao_recuperada is not None
        assert sessao_recuperada.email == "escalador@arestaclimb.com"
        assert sessao_recuperada.nome_completo == "João da Silva"
        assert sessao_recuperada.jwt_supabase == "jwt.supabase.payload"
        assert sessao_recuperada.token_github == "gho_github_token"

        gerenciador.limpar_sessao()
        assert not caminho_arquivo.exists()
        assert ("editor_aresta", "chave_criptografia_sessao") not in cofre.obter_registros()
        assert gerenciador.obter_sessao() is None

    def teste_sessao_com_payload_longo_jwt_e_tokens(self, tmp_path: Path) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        jwt_gigante = "jwt." + ("a" * 2048)
        sessao = SessaoUsuario(
            email="longo@arestaclimb.com",
            nome_completo="Usuario Token Longo",
            jwt_supabase=jwt_gigante,
            token_atualizacao="refresh_token_gigante_" + ("b" * 256),
            token_github="gho_token_longo_" + ("c" * 256),
        )

        gerenciador.salvar_sessao(sessao)
        sessao_recuperada = gerenciador.obter_sessao()

        assert sessao_recuperada is not None
        assert sessao_recuperada.jwt_supabase == jwt_gigante
        assert sessao_recuperada.token_github == sessao.token_github

    def teste_arquivo_adulterado_falha_na_autenticacao_gcm_e_limpa_sessao(
        self, tmp_path: Path
    ) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        gerenciador.salvar_sessao(_criar_sessao_exemplo(email="vitima@arestaclimb.com"))
        assert caminho_arquivo.exists()

        dados = bytearray(caminho_arquivo.read_bytes())
        dados[-1] ^= 0xFF
        caminho_arquivo.write_bytes(bytes(dados))

        assert gerenciador.obter_sessao() is None
        assert not caminho_arquivo.exists()

    def teste_chave_perdida_no_keyring_limpa_arquivo_e_retorna_none(self, tmp_path: Path) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        gerenciador.salvar_sessao(_criar_sessao_exemplo())
        assert caminho_arquivo.exists()

        cofre.limpar()

        assert gerenciador.obter_sessao() is None
        assert not caminho_arquivo.exists()

    def teste_recuperar_token(self) -> None:
        gerenciador = GerenciadorSessao(usar_memoria=True)
        assert gerenciador.recuperar_token() is None

        sessao = _criar_sessao_exemplo(jwt_supabase="jwt.supabase.123", token_atualizacao="ref.123")
        gerenciador.salvar_sessao(sessao)
        assert gerenciador.recuperar_token(auto_renovar=False) == "jwt.supabase.123"
        carregada = gerenciador.carregar_sessao()
        assert carregada is not None
        assert carregada.email == "teste@arestaclimb.com"

    def teste_token_jwt_expirado(self) -> None:
        agora = int(time.time())
        jwt_expirado = _criar_jwt_com_payload({"exp": agora - 100})
        jwt_valido = _criar_jwt_com_payload({"exp": agora + 3600})

        assert token_jwt_expirado(jwt_expirado) is True
        assert token_jwt_expirado(jwt_valido) is False
        assert token_jwt_expirado("invalido") is True

    def teste_recuperar_token_com_auto_renovacao_via_servidor_http_local(
        self, monkeypatch: Any
    ) -> None:
        """Valida auto-renovação do JWT expirado via ClienteAuthSupabase real contra HTTP loopback."""
        agora = int(time.time())
        jwt_expirado = _criar_jwt_com_payload({"exp": agora - 500})
        requisicoes: list[tuple[str, str]] = []

        class _HandlerRenovacao(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                tamanho = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(tamanho)
                requisicoes.append((self.command, self.path))
                corpo = json.dumps(
                    {
                        "access_token": "jwt_novo_renovado_456",
                        "refresh_token": "refresh_novo_789",
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, format: str, *args: object) -> None:
                _ = (format, args)

        servidor = ThreadingHTTPServer(("127.0.0.1", 0), _HandlerRenovacao)
        porta = servidor.server_address[1]
        thread = threading.Thread(target=servidor.serve_forever, daemon=True)
        thread.start()
        monkeypatch.setenv("ARESTA_SUPABASE_URL", f"http://127.0.0.1:{porta}")

        try:
            gerenciador = GerenciadorSessao(usar_memoria=True)
            gerenciador.salvar_sessao(
                _criar_sessao_exemplo(
                    email="expirado@arestaclimb.com",
                    jwt_supabase=jwt_expirado,
                    token_atualizacao="refresh.token.valido",
                )
            )

            token_obtido = gerenciador.recuperar_token(auto_renovar=True)
            assert token_obtido == "jwt_novo_renovado_456"
            assert requisicoes == [("POST", "/auth/v1/token?grant_type=refresh_token")]

            sessao_atualizada = gerenciador.obter_sessao()
            assert sessao_atualizada is not None
            assert sessao_atualizada.jwt_supabase == "jwt_novo_renovado_456"
            assert sessao_atualizada.token_atualizacao == "refresh_novo_789"
        finally:
            servidor.shutdown()
            servidor.server_close()
            thread.join(timeout=2.0)

    def teste_chave_corrompida_ou_invalida_no_keyring_gera_nova(self, tmp_path: Path) -> None:
        """Valida pela API pública que uma chave corrompida no Keyring é substituída ao salvar."""
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        cofre.set_password("editor_aresta", "chave_criptografia_sessao", "!!!base64_invalido!!!")

        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        gerenciador.salvar_sessao(_criar_sessao_exemplo())
        chave_salva = cofre.obter_registros()[("editor_aresta", "chave_criptografia_sessao")]
        assert chave_salva != "!!!base64_invalido!!!"
        assert len(base64.b64decode(chave_salva)) == 32
        assert gerenciador.obter_sessao() is not None

    def teste_keyring_get_password_lanca_excecao_recupera_chave_ou_cria_nova(
        self, tmp_path: Path
    ) -> None:
        """Valida que exceção ao ler do Keyring durante salvamento gera nova chave no Keyring."""
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        cofre.erro_leitura = RuntimeError("Falha D-Bus temporária")

        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        gerenciador.salvar_sessao(_criar_sessao_exemplo())
        assert ("editor_aresta", "chave_criptografia_sessao") in cofre.obter_registros()
        chave_salva = cofre.obter_registros()[("editor_aresta", "chave_criptografia_sessao")]
        assert len(base64.b64decode(chave_salva)) == 32

    def teste_obter_sessao_com_excecao_no_keyring_limpa_sessao(self, tmp_path: Path) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        cofre.erro_leitura = RuntimeError("Chaveiro inacessível")

        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        caminho_arquivo.write_bytes(b"dados_cifrados_minimos_com_tamanho_suficiente_1234567890")
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        assert gerenciador.obter_sessao() is None
        assert not caminho_arquivo.exists()

    def teste_obter_sessao_com_chave_comprimento_invalido_limpa_sessao(
        self, tmp_path: Path
    ) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        chave_curta_b64 = base64.b64encode(b"chave_invalida").decode("ascii")
        cofre.set_password("editor_aresta", "chave_criptografia_sessao", chave_curta_b64)

        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        caminho_arquivo.write_bytes(b"dados_cifrados_minimos_com_tamanho_suficiente_1234567890")
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        assert gerenciador.obter_sessao() is None
        assert not caminho_arquivo.exists()

    def teste_sessao_em_memoria_json_invalido_retorna_none(self) -> None:
        gerenciador = GerenciadorSessao(usar_memoria=True)
        gerenciador._sessao_memoria = "{json_invalido"
        assert gerenciador.obter_sessao() is None

    def teste_arquivo_menor_que_tamanho_minimo_limpa_sessao(self, tmp_path: Path) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        chave_falsa_b64 = base64.b64encode(b"0" * 32).decode("ascii")
        cofre.set_password("editor_aresta", "chave_criptografia_sessao", chave_falsa_b64)

        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        caminho_arquivo.write_bytes(b"muito_pequeno")
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        assert gerenciador.obter_sessao() is None
        assert not caminho_arquivo.exists()

    def teste_renovar_sessao_excecao_retorna_jwt_antigo(self) -> None:
        jwt_expirado = _criar_jwt_com_payload({"exp": int(time.time()) - 500})
        cliente_fake = _ClienteAuthRenovacaoFake(erro=RuntimeError("Rede indisponível"))
        gerenciador = GerenciadorSessao(
            usar_memoria=True,
            fabrica_cliente_auth=lambda: cliente_fake,
        )
        gerenciador.salvar_sessao(
            _criar_sessao_exemplo(jwt_supabase=jwt_expirado, token_atualizacao="refresh.token")
        )

        assert gerenciador.recuperar_token(auto_renovar=True) == jwt_expirado
        assert cliente_fake.chamadas == ["refresh.token"]

    def teste_limpar_sessao_trata_excecoes_de_unlink_e_keyring(self, tmp_path: Path) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        cofre.erro_delecao = RuntimeError("Keyring erro")

        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        caminho_arquivo.write_bytes(b"dados")
        tentativas_remocao: list[Path] = []

        def _falhar_remocao(caminho: Path) -> None:
            tentativas_remocao.append(caminho)
            raise OSError("Arquivo em uso")

        gerenciador = GerenciadorSessao(
            usar_memoria=False,
            caminho_arquivo_sessao=caminho_arquivo,
            removedor_arquivo=_falhar_remocao,
        )

        gerenciador.limpar_sessao()
        assert tentativas_remocao == [caminho_arquivo]

    def teste_token_jwt_expirado_trata_excecoes_inesperadas(self) -> None:
        """Payload base64/JSON malformado dispara ValueError real na decodificação e retorna True."""
        assert token_jwt_expirado("a.!!!.c") is True
        payload_nao_json = base64.urlsafe_b64encode(b"nao-eh-json").decode().rstrip("=")
        assert token_jwt_expirado(f"a.{payload_nao_json}.c") is True

    def teste_token_jwt_sem_campo_exp_retorna_false(self) -> None:
        jwt_sem_exp = _criar_jwt_com_payload({"sub": "12345"})
        assert token_jwt_expirado(jwt_sem_exp) is False

    def teste_obter_ou_criar_chave_criptografia_reutiliza_existente(self, tmp_path: Path) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        chave_b64 = base64.b64encode(b"1" * 32).decode("ascii")
        cofre.set_password("editor_aresta", "chave_criptografia_sessao", chave_b64)

        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        gerenciador.salvar_sessao(_criar_sessao_exemplo())
        assert cofre.obter_registros()[("editor_aresta", "chave_criptografia_sessao")] == chave_b64
        assert gerenciador.obter_sessao() is not None

    def teste_gerenciador_sessao_init_puro_sem_acesso_a_cofre(self) -> None:
        chamadas: list[bool] = []
        gerenciador = GerenciadorSessao(
            usar_memoria=False,
            configurador_cofre=lambda: chamadas.append(True) or True,
        )
        assert chamadas == []
        assert gerenciador._cofre_disponivel is None

    def teste_salvar_sessao_falha_chaveiro_mantem_em_memoria_sem_crash(
        self, tmp_path: Path
    ) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        cofre.erro_leitura = RuntimeError("Keyring offline")
        cofre.erro_escrita = RuntimeError("Keyring offline")

        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)
        sessao = SessaoUsuario(
            email="resiliente@arestaclimb.com",
            nome_completo="Usuario Resiliente",
            jwt_supabase="jwt.resiliente.123",
            token_atualizacao="refresh.resiliente.123",
            token_github="gho_resiliente",
        )

        gerenciador.salvar_sessao(sessao)
        assert gerenciador._sessao_memoria is not None
        assert not caminho_arquivo.exists()

        sessao_recuperada = gerenciador.obter_sessao()
        assert sessao_recuperada is not None
        assert sessao_recuperada.email == "resiliente@arestaclimb.com"

    def teste_inicializar_cofre_sucesso_e_cache_em_cofre_disponivel(self) -> None:
        chamadas = {"n": 0}

        def _configurar_ok() -> bool:
            chamadas["n"] += 1
            return True

        gerenciador = GerenciadorSessao(usar_memoria=False, configurador_cofre=_configurar_ok)
        assert gerenciador.inicializar_cofre() is True
        assert chamadas["n"] == 1

        assert gerenciador.cofre_disponivel() is True
        assert chamadas["n"] == 1

    def teste_inicializar_cofre_falha_e_cache_em_cofre_disponivel(self) -> None:
        chamadas = {"n": 0}

        def _configurar_falha() -> bool:
            chamadas["n"] += 1
            return False

        gerenciador = GerenciadorSessao(usar_memoria=False, configurador_cofre=_configurar_falha)
        assert gerenciador.inicializar_cofre() is False
        assert chamadas["n"] == 1

        assert gerenciador.cofre_disponivel() is False
        assert chamadas["n"] == 1

    def teste_inicializar_cofre_quando_usar_memoria(self) -> None:
        chamadas = {"n": 0}

        def _configurar() -> bool:
            chamadas["n"] += 1
            return True

        gerenciador = GerenciadorSessao(usar_memoria=True, configurador_cofre=_configurar)
        assert gerenciador.inicializar_cofre() is True
        assert gerenciador.cofre_disponivel() is True
        assert chamadas["n"] == 0

    def teste_cofre_disponivel_lazy_quando_nao_inicializado_previamente(self) -> None:
        chamadas = {"n": 0}

        def _configurar() -> bool:
            chamadas["n"] += 1
            return True

        gerenciador = GerenciadorSessao(usar_memoria=False, configurador_cofre=_configurar)
        assert gerenciador._cofre_disponivel is None
        assert gerenciador.cofre_disponivel() is True
        assert chamadas["n"] == 1
        assert gerenciador._cofre_disponivel is True

    def teste_token_jwt_expirado_com_padding_necessario(self) -> None:
        header = base64.urlsafe_b64encode(b'{"alg":"HS256"}').decode().rstrip("=")
        payload_raw = json.dumps({"exp": 9999999999}).encode()
        payload_b64 = base64.urlsafe_b64encode(payload_raw).decode().rstrip("=")
        assert len(payload_b64) % 4 != 0
        assert token_jwt_expirado(f"{header}.{payload_b64}.sig") is False

    def teste_token_jwt_expirado_com_padding_multiplo_de_quatro(self) -> None:
        header = base64.urlsafe_b64encode(b'{"alg":"HS256"}').decode().rstrip("=")
        payload_raw = json.dumps({"exp": 9999999999, "extra": "x"}).encode()
        payload_b64 = base64.urlsafe_b64encode(payload_raw).decode().rstrip("=")
        assert len(payload_b64) % 4 == 0
        assert token_jwt_expirado(f"{header}.{payload_b64}.sig") is False

    def teste_obter_ou_criar_chave_com_base64_valido_mas_tamanho_diferente_de_32(
        self, tmp_path: Path
    ) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        chave_16_b64 = base64.b64encode(b"apenas_16_bytes!").decode("ascii")
        cofre.set_password("editor_aresta", "chave_criptografia_sessao", chave_16_b64)

        gerenciador = GerenciadorSessao(
            usar_memoria=False, caminho_arquivo_sessao=tmp_path / "k.enc"
        )
        gerenciador.salvar_sessao(_criar_sessao_exemplo())
        chave_nova = cofre.obter_registros()[("editor_aresta", "chave_criptografia_sessao")]
        assert chave_nova != chave_16_b64
        assert len(base64.b64decode(chave_nova)) == 32

    def teste_recuperar_token_expirado_sem_token_atualizacao(self) -> None:
        jwt_exp = _criar_jwt_com_payload({"exp": int(time.time()) - 500})
        cliente_fake = _ClienteAuthRenovacaoFake(resposta={"access_token": "nao_deve_ser_usado"})
        gerenciador = GerenciadorSessao(
            usar_memoria=True,
            fabrica_cliente_auth=lambda: cliente_fake,
        )
        gerenciador.salvar_sessao(_criar_sessao_exemplo(jwt_supabase=jwt_exp, token_atualizacao=""))

        assert gerenciador.recuperar_token(auto_renovar=True) == jwt_exp
        assert cliente_fake.chamadas == []

    def teste_obter_ou_criar_chave_quando_chave_b64_eh_none(self, tmp_path: Path) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)

        gerenciador = GerenciadorSessao(
            usar_memoria=False, caminho_arquivo_sessao=tmp_path / "k.enc"
        )
        gerenciador.salvar_sessao(_criar_sessao_exemplo())
        chave_b64 = cofre.obter_registros()[("editor_aresta", "chave_criptografia_sessao")]
        assert len(base64.b64decode(chave_b64)) == 32

    def teste_recuperar_token_jwt_valido_nao_expirado(self) -> None:
        jwt_valido = _criar_jwt_com_payload({"exp": int(time.time()) + 3600})
        gerenciador = GerenciadorSessao(usar_memoria=True)
        gerenciador.salvar_sessao(
            _criar_sessao_exemplo(email="valido@arestaclimb.com", jwt_supabase=jwt_valido)
        )
        assert gerenciador.recuperar_token(auto_renovar=True) == jwt_valido

    def teste_recuperar_token_renovacao_sem_access_token_retorna_jwt_atual(self) -> None:
        jwt_exp = _criar_jwt_com_payload({"exp": int(time.time()) - 500})
        cliente_fake = _ClienteAuthRenovacaoFake(resposta={"outra_coisa": 123})
        gerenciador = GerenciadorSessao(
            usar_memoria=True,
            fabrica_cliente_auth=lambda: cliente_fake,
        )
        gerenciador.salvar_sessao(
            _criar_sessao_exemplo(jwt_supabase=jwt_exp, token_atualizacao="refresh.valido")
        )

        assert gerenciador.recuperar_token(auto_renovar=True) == jwt_exp
        assert cliente_fake.chamadas == ["refresh.valido"]

    def teste_limpar_sessao_quando_arquivo_nao_existe(self, tmp_path: Path) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        caminho_inexistente = tmp_path / "nao_existe.enc"
        gerenciador = GerenciadorSessao(
            usar_memoria=False, caminho_arquivo_sessao=caminho_inexistente
        )
        gerenciador.limpar_sessao()
        assert not caminho_inexistente.exists()

    def teste_salvar_e_recuperar_exclusao_agendada_em_no_disco_aes256gcm(
        self, tmp_path: Path
    ) -> None:
        cofre = CofreChaveiroFake()
        keyring.set_keyring(cofre)
        caminho_arquivo = tmp_path / ".sessao_auth.enc"
        gerenciador = GerenciadorSessao(usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo)

        data_exclusao = "2027-01-02T12:00:00Z"
        sessao = SessaoUsuario(
            email="carencia@arestaclimb.com",
            nome_completo="Ana Escaladora",
            jwt_supabase="jwt.carencia.disco",
            token_atualizacao="refresh.carencia.disco",
            user_id="uuid-carencia-1",
            autor_id_publico="AbCdEfGhIjKl12",
            exclusao_agendada_em=data_exclusao,
        )

        gerenciador.salvar_sessao(sessao)

        novo_gerenciador = GerenciadorSessao(
            usar_memoria=False, caminho_arquivo_sessao=caminho_arquivo
        )
        recuperada = novo_gerenciador.obter_sessao()

        assert recuperada is not None
        assert recuperada.exclusao_agendada_em == data_exclusao
        assert recuperada.user_id == "uuid-carencia-1"
        assert recuperada.autor_id_publico == "AbCdEfGhIjKl12"

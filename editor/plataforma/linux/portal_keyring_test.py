# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais para o backend `PortalKeyring` (XDG Desktop Portal Secret),
utilizando Fakes determinísticos de D-Bus e pipe sem `unittest.mock` nem chamadas privadas.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import keyring.errors
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from jeepney.low_level import MessageType

from editor.plataforma.linux.portal_keyring import PortalKeyring, ProvedorDbusPortal
from editor.plataforma.linux.portal_keyring_fake import (
    ProvedorDbusPortalFake,
    ProvedorPipePortalFake,
)

CHAVE_MESTRA_TESTE: bytes = b"01234567890123456789012345678901"


@pytest.fixture
def caminho_cofre_temporario(tmp_path: Path) -> Path:
    """Fornece um caminho temporário para o arquivo cifrado do cofre."""
    return tmp_path / "test_keyring.enc"


@pytest.fixture
def portal_keyring(caminho_cofre_temporario: Path) -> PortalKeyring:
    """Inicializa `PortalKeyring` com caminho temporário e provedor D-Bus determinístico."""
    return PortalKeyring(
        storage_path=caminho_cofre_temporario,
        provedor_dbus=ProvedorDbusPortalFake(segredo=CHAVE_MESTRA_TESTE),
    )


def test_prioridade_disponivel_indisponivel_e_excecao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida que `priority` retorna 6.0 quando o portal responde e 0.0 em indisponibilidade ou erro."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    class _PortalDisponivel(PortalKeyring):
        provedor_dbus_padrao = ProvedorDbusPortalFake(tipo_resposta_ping=MessageType.method_return)

    class _PortalIndisponivel(PortalKeyring):
        provedor_dbus_padrao = ProvedorDbusPortalFake(erro_conexao=OSError("D-Bus indisponível"))

    class _PortalErroInesperado(PortalKeyring):
        @classmethod
        def is_available(cls, *, provedor_dbus: ProvedorDbusPortal | None = None) -> bool:
            _ = provedor_dbus
            raise RuntimeError("falha inesperada ao checar portal")

    assert _PortalDisponivel.priority == 6.0
    assert _PortalIndisponivel.priority == 0.0
    assert _PortalErroInesperado.priority == 0.0


def test_inicializacao_exige_xdg_data_home_quando_sem_storage_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante falha explícita quando nem `storage_path` nem `XDG_DATA_HOME` são informados."""
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    with pytest.raises(RuntimeError, match="XDG_DATA_HOME environment variable is required"):
        PortalKeyring()


def test_inicializacao_usa_xdg_data_home_para_persistir_cofre(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Garante que o arquivo `keyring.enc` é gravado sob `XDG_DATA_HOME` sem fallback global."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    backend = PortalKeyring(provedor_dbus=ProvedorDbusPortalFake(segredo=CHAVE_MESTRA_TESTE))

    backend.set_password("aresta", "escalador", "token_seguro")
    assert (tmp_path / "keyring.enc").is_file()
    assert backend.get_password("aresta", "escalador") == "token_seguro"


def test_is_available_sem_xdg_data_home_retorna_false(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fora de sandbox (sem `XDG_DATA_HOME`), `is_available` retorna False imediatamente."""
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    provedor = ProvedorDbusPortalFake()
    assert PortalKeyring.is_available(provedor_dbus=provedor) is False
    assert provedor.conexoes_abertas == 0


def test_is_available_respostas_ping_enum_inteiro_erro_e_conexao_real(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida respostas de Ping (MessageType e int), falha D-Bus e provedor de sistema real."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    # Sucesso com enum MessageType.method_return e com inteiro 2
    assert (
        PortalKeyring.is_available(
            provedor_dbus=ProvedorDbusPortalFake(tipo_resposta_ping=MessageType.method_return)
        )
        is True
    )
    assert PortalKeyring.is_available(provedor_dbus=ProvedorDbusPortalFake(tipo_resposta_ping=2))

    # Rejeição com MessageType.error e inteiro 3
    assert (
        PortalKeyring.is_available(
            provedor_dbus=ProvedorDbusPortalFake(tipo_resposta_ping=MessageType.error)
        )
        is False
    )
    assert (
        PortalKeyring.is_available(provedor_dbus=ProvedorDbusPortalFake(tipo_resposta_ping=3))
        is False
    )

    # Erro de conexão D-Bus no fake
    assert (
        PortalKeyring.is_available(
            provedor_dbus=ProvedorDbusPortalFake(erro_conexao=OSError("D-Bus fora do ar"))
        )
        is False
    )

    # Exercita o provedor de sistema real (`_ProvedorDbusSistema`) apontando para barramento inexistente
    monkeypatch.setenv(
        "DBUS_SESSION_BUS_ADDRESS",
        f"unix:path={tmp_path.as_posix()}/barramento_dbus_inexistente",
    )
    assert PortalKeyring.is_available() is False


def test_get_master_key_via_dbus_pipe_real_e_cache(tmp_path: Path) -> None:
    """Valida negociação RetrieveSecret com pipe real do SO, cache em memória e timeout=None."""
    provedor = ProvedorDbusPortalFake(
        unique_name=":1.100",
        segredo=CHAVE_MESTRA_TESTE,
        corpo_sinal_response=(0, {"token": "ok"}),
    )
    backend = PortalKeyring(storage_path=tmp_path / "k.enc", provedor_dbus=provedor)

    chave_primeira = backend.get_master_key()
    assert chave_primeira == CHAVE_MESTRA_TESTE
    assert len(chave_primeira) == 32
    assert provedor.conexoes_abertas == 1
    assert provedor.ultima_conexao is not None
    assert len(provedor.ultima_conexao.chamadas_recv) == 1
    assert provedor.ultima_conexao.chamadas_recv[0][1] is None

    # Segunda chamada deve retornar a chave em cache sem reabrir conexão D-Bus
    chave_segunda = backend.get_master_key()
    assert chave_segunda == CHAVE_MESTRA_TESTE
    assert provedor.conexoes_abertas == 1


def test_get_master_key_deriva_sha256_quando_tamanho_diferente_de_32_bytes(tmp_path: Path) -> None:
    """Segredos com tamanho diferente de 32 bytes são normalizados via SHA-256."""
    provedor = ProvedorDbusPortalFake(segredo=b"segredo_curto")
    backend = PortalKeyring(storage_path=tmp_path / "k.enc", provedor_dbus=provedor)

    chave = backend.get_master_key()
    assert len(chave) == 32
    assert chave == hashlib.sha256(b"segredo_curto").digest()


def test_get_master_key_rejeicao_cancelamento_erros_sinal_e_pipe(tmp_path: Path) -> None:
    """Valida todos os caminhos de erro na negociação RetrieveSecret e leitura/fechamento do pipe."""
    # 1. Portal rejeita chamada RetrieveSecret (message_type == 3)
    backend_rejeitado = PortalKeyring(
        storage_path=tmp_path / "k1.enc",
        provedor_dbus=ProvedorDbusPortalFake(
            tipo_resposta_retrieve=3,
            corpo_resposta_retrieve=("org.freedesktop.DBus.Error.Failed",),
        ),
    )
    with pytest.raises(keyring.errors.KeyringError, match="rejected request"):
        backend_rejeitado.get_master_key()

    # 2. Usuário cancela prompt (response code 1) e timeout=None preservado
    prov_cancelado = ProvedorDbusPortalFake(corpo_sinal_response=(1, {}))
    backend_cancelado = PortalKeyring(
        storage_path=tmp_path / "k2.enc", provedor_dbus=prov_cancelado
    )
    with pytest.raises(keyring.errors.KeyringError, match="failed with response code 1"):
        backend_cancelado.get_master_key()
    assert prov_cancelado.ultima_conexao is not None
    assert prov_cancelado.ultima_conexao.chamadas_recv[0][1] is None

    # 3. Erro no sinal Response (response code 2) e corpo vazio (fallback código 2)
    backend_erro_sinal = PortalKeyring(
        storage_path=tmp_path / "k3.enc",
        provedor_dbus=ProvedorDbusPortalFake(corpo_sinal_response=(2, {})),
    )
    with pytest.raises(keyring.errors.KeyringError, match="failed with response code 2"):
        backend_erro_sinal.get_master_key()

    backend_corpo_vazio = PortalKeyring(
        storage_path=tmp_path / "k4.enc",
        provedor_dbus=ProvedorDbusPortalFake(corpo_sinal_response=()),
    )
    with pytest.raises(keyring.errors.KeyringError, match="failed with response code 2"):
        backend_corpo_vazio.get_master_key()

    # 4. Erro de leitura no pipe -> KeyringError
    backend_erro_leitura = PortalKeyring(
        storage_path=tmp_path / "k5.enc",
        provedor_dbus=ProvedorDbusPortalFake(escrever_no_pipe=False),
        provedor_pipe=ProvedorPipePortalFake(erro_leitura=OSError("falha leitura pipe")),
    )
    with pytest.raises(keyring.errors.KeyringError, match="Error reading secret from portal pipe"):
        backend_erro_leitura.get_master_key()

    # 5. Segredo vazio retornado pelo portal -> KeyringError
    backend_segredo_vazio = PortalKeyring(
        storage_path=tmp_path / "k6.enc",
        provedor_dbus=ProvedorDbusPortalFake(escrever_no_pipe=False),
        provedor_pipe=ProvedorPipePortalFake(dados_leitura=b""),
    )
    with pytest.raises(keyring.errors.KeyringError, match="Empty secret returned"):
        backend_segredo_vazio.get_master_key()

    # 6. OSError ao fechar descritores do pipe não interrompe a recuperação da chave
    backend_erro_fechamento = PortalKeyring(
        storage_path=tmp_path / "k7.enc",
        provedor_dbus=ProvedorDbusPortalFake(escrever_no_pipe=False),
        provedor_pipe=ProvedorPipePortalFake(
            dados_leitura=CHAVE_MESTRA_TESTE,
            erro_fechamento=OSError("close failed"),
        ),
    )
    assert backend_erro_fechamento.get_master_key() == CHAVE_MESTRA_TESTE


def test_armazenar_recuperar_excluir_e_cifrar_credenciais(
    portal_keyring: PortalKeyring, caminho_cofre_temporario: Path
) -> None:
    """Valida CRUD de credenciais, cifragem AES-256-GCM em disco e tolerância a arquivo corrompido."""
    assert portal_keyring.get_password("servico_a", "usuario_1") is None
    assert portal_keyring.get_credential("servico_a", None) is None
    assert portal_keyring.get_credential("servico_a", "") is None

    portal_keyring.set_password("servico_a", "usuario_1", "token_super_secreto_123")
    portal_keyring.set_password("servico_b", "usuario_2", "outra_senha_456")

    assert portal_keyring.get_password("servico_a", "usuario_1") == "token_super_secreto_123"
    assert portal_keyring.get_password("servico_b", "usuario_2") == "outra_senha_456"

    # Confirma cifragem real em disco (sem texto plano e decifrável com AESGCM)
    dados_brutos = caminho_cofre_temporario.read_bytes()
    assert b"token_super_secreto_123" not in dados_brutos
    assert b"servico_a" not in dados_brutos
    decifrado = AESGCM(CHAVE_MESTRA_TESTE).decrypt(dados_brutos[:12], dados_brutos[12:], None)
    assert json.loads(decifrado.decode("utf-8"))["servico_a:usuario_1"] == "token_super_secreto_123"

    # Recuperação via get_credential
    credencial = portal_keyring.get_credential("servico_a", "usuario_1")
    assert credencial is not None
    assert credencial.username == "usuario_1"
    assert credencial.password == "token_super_secreto_123"
    assert portal_keyring.get_credential("desconhecido", "desconhecido") is None

    # Remoção de senha existente e erro ao remover inexistente
    portal_keyring.delete_password("servico_a", "usuario_1")
    assert portal_keyring.get_password("servico_a", "usuario_1") is None
    with pytest.raises(keyring.errors.PasswordDeleteError):
        portal_keyring.delete_password("servico_inexistente", "usuario_inexistente")

    # Arquivo corrompido curto (< 28 bytes) e longo (>= 28 bytes com ciphertext inválido)
    caminho_cofre_temporario.write_bytes(b"curto_corrompido")
    assert portal_keyring.get_password("servico_b", "usuario_2") is None

    caminho_cofre_temporario.write_bytes(b"A" * 40)
    assert portal_keyring.get_password("servico_b", "usuario_2") is None

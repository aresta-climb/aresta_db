# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Backend de cofre de credenciais integrado ao XDG Desktop Portal Secret.

Fornece um backend de chaveiro seguro para ambientes isolados (Flatpak) usando
a interface D-Bus `org.freedesktop.portal.Secret` e cifragem local AES-256-GCM.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any, Protocol, cast

import keyring.backend
import keyring.errors
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from jeepney import DBusAddress, MatchRule, new_method_call
from jeepney.io.blocking import open_dbus_connection
from keyring.compat import properties
from keyring.credentials import SimpleCredential

from editor.core.registro_log import obter_logger

log = obter_logger("plataforma.portal_keyring")

PORTAL_BUS_NAME = "org.freedesktop.portal.Desktop"
PORTAL_OBJECT_PATH = "/org/freedesktop/portal/desktop"
PORTAL_INTERFACE = "org.freedesktop.portal.Secret"


class ProvedorDbusPortal(Protocol):
    """Contrato para isolamento determinístico da conexão D-Bus de sessão com o Portal."""

    def abrir_conexao_sessao(self) -> Any:
        """Retorna um gerenciador de contexto de conexão D-Bus de sessão com suporte a FDs."""
        ...


class ProvedorPipePortal(Protocol):
    """Contrato para isolamento determinístico das operações de descritor de pipe do SO."""

    def criar_pipe(self) -> tuple[int, int]:
        """Cria um par de descritores `(read_fd, write_fd)`."""
        ...

    def ler_fd(self, fd: int, tamanho: int) -> bytes:
        """Lê até `tamanho` bytes do descritor informado."""
        ...

    def fechar_fd(self, fd: int) -> None:
        """Fecha o descritor de arquivo informado."""
        ...


class _ProvedorDbusSistema:
    """Implementação de produção que abre conexão D-Bus de sessão via `jeepney`."""

    def abrir_conexao_sessao(self) -> Any:
        return open_dbus_connection(bus="SESSION", enable_fds=True)


class _ProvedorPipeSistema:
    """Implementação de produção das operações de pipe sobre `os`."""

    def criar_pipe(self) -> tuple[int, int]:
        return os.pipe()

    def ler_fd(self, fd: int, tamanho: int) -> bytes:
        return os.read(fd, tamanho)

    def fechar_fd(self, fd: int) -> None:
        os.close(fd)


class PortalKeyring(keyring.backend.KeyringBackend):
    """
    Backend de keyring integrado ao serviço XDG Desktop Portal Secret.

    O portal devolve uma chave mestra específica da aplicação via descritor de pipe.
    As credenciais são cifradas com AES-256-GCM e persistidas no diretório de dados local.
    """

    provedor_dbus_padrao: ProvedorDbusPortal | None = None

    def __init__(
        self,
        storage_path: Path | None = None,
        *,
        provedor_dbus: ProvedorDbusPortal | None = None,
        provedor_pipe: ProvedorPipePortal | None = None,
    ) -> None:
        if storage_path is not None:
            self._storage_path = storage_path
        else:
            xdg_data = os.environ.get("XDG_DATA_HOME")
            if not xdg_data:
                raise RuntimeError(
                    "XDG_DATA_HOME environment variable is required for PortalKeyring "
                    "when storage_path is not explicitly provided"
                )
            self._storage_path = Path(xdg_data) / "keyring.enc"

        self._provedor_dbus: ProvedorDbusPortal = (
            provedor_dbus or type(self).provedor_dbus_padrao or _ProvedorDbusSistema()
        )
        self._provedor_pipe: ProvedorPipePortal = provedor_pipe or _ProvedorPipeSistema()
        self._cached_master_key: bytes | None = None

    @properties.classproperty
    def priority(cls) -> float:
        """Prioridade do backend: retorna 6.0 quando o portal está operacional e 0.0 caso contrário."""
        try:
            if cls.is_available():
                return 6.0
        except Exception as exc:
            log.warning("PortalKeyring availability check failed: %s", exc)
        return 0.0

    @classmethod
    def is_available(cls, *, provedor_dbus: ProvedorDbusPortal | None = None) -> bool:
        """Verifica se o portal de segredos está acessível no barramento de sessão e XDG_DATA_HOME está definido."""
        if not os.environ.get("XDG_DATA_HOME"):
            log.debug("PortalKeyring is unavailable: XDG_DATA_HOME is not set")
            return False

        provedor = provedor_dbus or cls.provedor_dbus_padrao or _ProvedorDbusSistema()
        try:
            with provedor.abrir_conexao_sessao() as conn:
                available = cls._ping_portal(conn)
                if not available:
                    log.warning(
                        "PortalKeyring: Desktop Portal did not respond with method return to ping"
                    )
                return available
        except Exception as exc:
            log.warning("PortalKeyring D-Bus connection failed: %s", exc)
            return False

    @classmethod
    def _ping_portal(cls, connection: Any, timeout: float = 2.0) -> bool:
        """Envia Ping D-Bus à interface Peer do portal de desktop."""
        peer_addr = DBusAddress(
            PORTAL_OBJECT_PATH, bus_name=PORTAL_BUS_NAME, interface="org.freedesktop.DBus.Peer"
        )
        msg = new_method_call(peer_addr, "Ping")
        reply = connection.send_and_get_reply(msg, timeout=timeout)
        msg_type = getattr(reply.header.message_type, "value", reply.header.message_type)
        return bool(msg_type == 2)  # Method return (MessageType.method_return)

    def _call_retrieve_secret(self, connection: Any, write_fd: int) -> None:
        """Invoca RetrieveSecret no portal e aguarda o sinal Response sem timeout de cliente."""
        token = f"k_{uuid.uuid4().hex[:12]}"
        unique_name = str(getattr(connection, "unique_name", ":1.0"))
        sender = unique_name.lstrip(":").replace(".", "_")
        expected_path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"

        rule = MatchRule(
            type="signal",
            interface="org.freedesktop.portal.Request",
            member="Response",
            path=expected_path,
        )

        portal_addr = DBusAddress(
            PORTAL_OBJECT_PATH, bus_name=PORTAL_BUS_NAME, interface=PORTAL_INTERFACE
        )
        msg = new_method_call(
            portal_addr, "RetrieveSecret", "ha{sv}", (write_fd, {"handle_token": ("s", token)})
        )

        with connection.filter(rule) as matches:
            reply = connection.send_and_get_reply(msg, timeout=10.0)
            msg_type = getattr(reply.header.message_type, "value", reply.header.message_type)
            if msg_type != 2:
                raise keyring.errors.KeyringError(
                    f"XDG Desktop Portal RetrieveSecret rejected request: {getattr(reply, 'body', None)}"
                )

            # Fecha o descritor de escrita neste processo para que apenas o portal o mantenha aberto
            try:
                self._provedor_pipe.fechar_fd(write_fd)
            except OSError:
                pass

            sig = connection.recv_until_filtered(matches, timeout=None)

            response_code = sig.body[0] if sig.body and len(sig.body) > 0 else 2
            if response_code != 0:
                raise keyring.errors.KeyringError(
                    f"XDG Desktop Portal Secret request failed with response code {response_code}"
                )

    def get_master_key(self) -> bytes:
        """Obtém e mantém em cache a chave mestra de 32 bytes fornecida pelo portal."""
        if self._cached_master_key is not None:
            return self._cached_master_key

        read_fd, write_fd = self._provedor_pipe.criar_pipe()
        try:
            try:
                with self._provedor_dbus.abrir_conexao_sessao() as conn:
                    self._call_retrieve_secret(conn, write_fd)
            finally:
                try:
                    self._provedor_pipe.fechar_fd(write_fd)
                except OSError:
                    pass

            try:
                raw_secret = self._provedor_pipe.ler_fd(read_fd, 1024)
            except OSError as exc:
                raise keyring.errors.KeyringError(
                    f"Error reading secret from portal pipe: {exc}"
                ) from exc
        finally:
            try:
                self._provedor_pipe.fechar_fd(read_fd)
            except OSError:
                pass

        if not raw_secret:
            raise keyring.errors.KeyringError("Empty secret returned from XDG Desktop Portal")

        if len(raw_secret) == 32:
            master_key = raw_secret
        else:
            master_key = hashlib.sha256(raw_secret).digest()

        self._cached_master_key = master_key
        return master_key

    def _load_storage(self) -> dict[str, str]:
        """Lê e decifra do disco o mapeamento de credenciais."""
        if not self._storage_path.exists():
            return {}

        try:
            data = self._storage_path.read_bytes()
            if len(data) < 28:  # Mínimo: 12 bytes de nonce + 16 bytes de tag de autenticação
                return {}

            nonce = data[:12]
            ciphertext = data[12:]
            key = self.get_master_key()
            aesgcm = AESGCM(key)
            decrypted_bytes = aesgcm.decrypt(nonce, ciphertext, associated_data=None)
            return cast(dict[str, str], json.loads(decrypted_bytes.decode("utf-8")))
        except Exception as exc:
            log.warning("Could not decrypt keyring store: %s", exc)
            return {}

    def _save_storage(self, mapping: dict[str, str]) -> None:
        """Cifra e persiste atomicamente o mapeamento de credenciais em disco."""
        key = self.get_master_key()
        aesgcm = AESGCM(key)
        nonce = os.urandom(12)
        payload = json.dumps(mapping).encode("utf-8")
        ciphertext = aesgcm.encrypt(nonce, payload, associated_data=None)

        self._storage_path.parent.mkdir(parents=True, exist_ok=True)

        temp_dir = self._storage_path.parent
        with tempfile.NamedTemporaryFile(dir=temp_dir, delete=False) as tf:
            tf.write(nonce + ciphertext)
            temp_path = Path(tf.name)

        temp_path.replace(self._storage_path)

    def get_password(self, service: str, username: str) -> str | None:
        """Obtém a senha armazenada para `username` em `service`."""
        storage = self._load_storage()
        return storage.get(f"{service}:{username}")

    def set_password(self, service: str, username: str, password: str) -> None:
        """Armazena a senha para `username` em `service`."""
        storage = self._load_storage()
        storage[f"{service}:{username}"] = password
        self._save_storage(storage)

    def delete_password(self, service: str, username: str) -> None:
        """Remove a senha armazenada para `username` em `service`."""
        storage = self._load_storage()
        key = f"{service}:{username}"
        if key not in storage:
            raise keyring.errors.PasswordDeleteError("No such password!")
        del storage[key]
        self._save_storage(storage)

    def get_credential(self, service: str, username: str | None) -> SimpleCredential | None:
        """Obtém a credencial (`SimpleCredential`) para o serviço e usuário informados."""
        if not username:
            return None
        password = self.get_password(service, username)
        if password is None:
            return None
        return SimpleCredential(username, password)


# Alias seguindo a convenção padrão de backends do keyring
Keyring = PortalKeyring

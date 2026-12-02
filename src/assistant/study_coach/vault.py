"""Authenticated encryption for the owner's study-coach data."""

from __future__ import annotations

import base64
import binascii
import json
import secrets
import sqlite3
import zlib
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

import keyring
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from assistant.core.db import Database

_KEYRING_SERVICE = "my-assistant.study-vault.v1"
_RECOVERY_INFO = b"my-assistant/study-vault/recovery/v1"
_MAX_DOCUMENT_BYTES = 25_000_000


class StudyVaultError(RuntimeError):
    """Base class for failures that must not be hidden or treated as empty data."""


class VaultUnavailable(StudyVaultError):
    pass


class VaultNotInitialized(StudyVaultError):
    pass


class VaultLocked(StudyVaultError):
    pass


class RecoveryKeyInvalid(StudyVaultError):
    pass


class VaultCorrupt(StudyVaultError):
    pass


class KeyStore(Protocol):
    def get(self, owner_id: str) -> bytes | None: ...

    def set(self, owner_id: str, key: bytes) -> None: ...

    def delete(self, owner_id: str) -> None: ...


class SystemKeyStore:
    """Store the data-encryption key in the operating system's credential store."""

    def _ensure_available(self) -> None:
        try:
            if keyring.get_keyring().priority <= 0:
                raise VaultUnavailable("No secure operating-system key store is available.")
        except VaultUnavailable:
            raise
        except keyring.errors.KeyringError as exc:
            raise VaultUnavailable("The operating-system key store is unavailable.") from exc

    def get(self, owner_id: str) -> bytes | None:
        self._ensure_available()
        try:
            encoded = keyring.get_password(_KEYRING_SERVICE, owner_id)
        except keyring.errors.KeyringError as exc:
            raise VaultUnavailable("The operating-system key store could not be read.") from exc
        if encoded is None:
            return None
        try:
            key = _decode(encoded)
        except VaultCorrupt:
            raise
        if len(key) != 32:
            raise VaultCorrupt("The operating-system key store contains an invalid vault key.")
        return key

    def set(self, owner_id: str, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("A study-vault data key must contain 32 bytes.")
        self._ensure_available()
        try:
            keyring.set_password(_KEYRING_SERVICE, owner_id, _encode(key))
        except keyring.errors.KeyringError as exc:
            raise VaultUnavailable(
                "The operating-system key store could not save the vault key."
            ) from exc

    def delete(self, owner_id: str) -> None:
        self._ensure_available()
        try:
            keyring.delete_password(_KEYRING_SERVICE, owner_id)
        except keyring.errors.PasswordDeleteError:
            return
        except keyring.errors.KeyringError as exc:
            raise VaultUnavailable(
                "The operating-system key store could not delete the vault key."
            ) from exc


class EncryptedStudyVault:
    def __init__(
        self,
        db: Database,
        keys: KeyStore,
        now: Callable[[], datetime],
    ) -> None:
        self.db = db
        self.keys = keys
        self.now = now

    def status(self, owner_id: str) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT recovery_confirmed_at, created_at FROM study_vaults WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()
        if row is None:
            return {"initialized": False, "unlocked": False, "recovery_confirmed": False}
        key = self.keys.get(owner_id)
        return {
            "initialized": True,
            "unlocked": key is not None,
            "recovery_confirmed": row["recovery_confirmed_at"] is not None,
            "created_at": row["created_at"],
        }

    def initialize(self, owner_id: str) -> tuple[dict, str]:
        data_key = secrets.token_bytes(32)
        recovery_key = _new_recovery_key()
        document = empty_document()
        now = self.now().isoformat()
        encrypted = _encrypt(data_key, _json_bytes(document), _data_aad(owner_id))
        salt = secrets.token_bytes(16)
        wrapped_nonce, wrapped_key = _wrap_key(data_key, recovery_key, salt, owner_id)
        with self.db.write() as conn:
            if conn.execute(
                "SELECT 1 FROM study_vaults WHERE owner_id = ?", (owner_id,)
            ).fetchone():
                raise StudyVaultError("The study vault is already initialized.")
            self.keys.set(owner_id, data_key)
            conn.execute(
                """INSERT INTO study_vaults
                   (owner_id, nonce, ciphertext, recovery_salt, wrapped_key_nonce,
                    wrapped_key, recovery_confirmed_at, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?)""",
                (
                    owner_id,
                    _encode(encrypted[0]),
                    _encode(encrypted[1]),
                    _encode(salt),
                    _encode(wrapped_nonce),
                    _encode(wrapped_key),
                    now,
                    now,
                ),
            )
        return self.status(owner_id), recovery_key

    def confirm_recovery(self, owner_id: str, recovery_key: str) -> dict:
        with self.db.write() as conn:
            row = _vault_row(conn, owner_id)
            data_key = self._unwrap(row, owner_id, recovery_key)
            _read_document(row, data_key, owner_id)
            saved_key = self.keys.get(owner_id)
            if saved_key is not None and not secrets.compare_digest(saved_key, data_key):
                raise RecoveryKeyInvalid("The recovery key does not match this vault.")
            if saved_key is None:
                self.keys.set(owner_id, data_key)
            now = self.now().isoformat()
            conn.execute(
                """UPDATE study_vaults SET recovery_confirmed_at = ?, updated_at = ?
                   WHERE owner_id = ?""",
                (now, now, owner_id),
            )
        return self.status(owner_id)

    def unlock(self, owner_id: str, recovery_key: str) -> dict:
        return self.confirm_recovery(owner_id, recovery_key)

    def rotate_recovery(self, owner_id: str) -> tuple[str, dict]:
        with self.db.write() as conn:
            row = _vault_row(conn, owner_id)
            data_key = self.keys.get(owner_id)
            if data_key is None:
                raise VaultLocked("Unlock the study vault before rotating its recovery key.")
            _read_document(row, data_key, owner_id)
            recovery_key = _new_recovery_key()
            salt = secrets.token_bytes(16)
            nonce, wrapped_key = _wrap_key(data_key, recovery_key, salt, owner_id)
            now = self.now().isoformat()
            conn.execute(
                """UPDATE study_vaults
                   SET recovery_salt = ?, wrapped_key_nonce = ?, wrapped_key = ?,
                       recovery_confirmed_at = NULL, updated_at = ?
                   WHERE owner_id = ?""",
                (_encode(salt), _encode(nonce), _encode(wrapped_key), now, owner_id),
            )
        return recovery_key, self.status(owner_id)

    def destroy(self, owner_id: str) -> None:
        with self.db.write() as conn:
            self.keys.delete(owner_id)
            conn.execute("DELETE FROM study_vaults WHERE owner_id = ?", (owner_id,))
            conn.execute("DELETE FROM study_traces WHERE owner_id = ?", (owner_id,))

    def read(self, owner_id: str) -> dict:
        with self.db.read() as conn:
            row = _vault_row(conn, owner_id)
            self._require_confirmed(row)
            data_key = self.keys.get(owner_id)
            if data_key is None:
                raise VaultLocked("The study vault is locked. Use its recovery key to unlock it.")
            return _read_document(row, data_key, owner_id)

    def update(self, owner_id: str, change: Callable[[dict], dict]) -> dict:
        with self.db.write() as conn:
            row = _vault_row(conn, owner_id)
            self._require_confirmed(row)
            data_key = self.keys.get(owner_id)
            if data_key is None:
                raise VaultLocked("The study vault is locked. Use its recovery key to unlock it.")
            document = _read_document(row, data_key, owner_id)
            changed = change(document)
            encrypted = _encrypt(data_key, _json_bytes(changed), _data_aad(owner_id))
            conn.execute(
                """UPDATE study_vaults SET nonce = ?, ciphertext = ?, updated_at = ?
                   WHERE owner_id = ?""",
                (_encode(encrypted[0]), _encode(encrypted[1]), self.now().isoformat(), owner_id),
            )
            return changed

    def seal(self, owner_id: str, value: dict) -> tuple[str, str]:
        """Encrypt a record kept outside the document, such as a coach trace."""
        data_key = self.keys.get(owner_id)
        if data_key is None:
            raise VaultLocked("The study vault is locked. Use its recovery key to unlock it.")
        raw = zlib.compress(json.dumps(value, ensure_ascii=False).encode("utf-8"), 6)
        nonce, ciphertext = _encrypt(data_key, raw, _record_aad(owner_id))
        return _encode(nonce), _encode(ciphertext)

    def unseal(self, owner_id: str, nonce: str, ciphertext: str) -> dict:
        data_key = self.keys.get(owner_id)
        if data_key is None:
            raise VaultLocked("The study vault is locked. Use its recovery key to unlock it.")
        try:
            raw = AESGCM(data_key).decrypt(
                _decode(nonce), _decode(ciphertext), _record_aad(owner_id),
            )
            return json.loads(zlib.decompress(raw))
        except (InvalidTag, zlib.error, json.JSONDecodeError, ValueError):
            raise VaultCorrupt("A sealed study record could not be decoded.") from None

    @staticmethod
    def _require_confirmed(row: sqlite3.Row) -> None:
        if row["recovery_confirmed_at"] is None:
            raise VaultLocked("Confirm and safely store the study-vault recovery key first.")

    @staticmethod
    def _unwrap(row: sqlite3.Row, owner_id: str, recovery_key: str) -> bytes:
        try:
            salt = _decode(row["recovery_salt"])
            nonce = _decode(row["wrapped_key_nonce"])
            wrapped = _decode(row["wrapped_key"])
            wrapping_key = _derive_recovery_key(recovery_key, salt)
            return AESGCM(wrapping_key).decrypt(nonce, wrapped, _wrap_aad(owner_id))
        except (InvalidTag, ValueError, VaultCorrupt):
            raise RecoveryKeyInvalid(
                "The recovery key is invalid or the vault is damaged."
            ) from None


def empty_document() -> dict:
    return {
        "version": 1,
        "subscriptions": [],
        "tracks": [],
        "sources": [],
        "practice_lists": [],
        "milestones": [],
        "checkins": [],
        "discussion": [],
        "deliveries": [],
        "assignments": [],
        "pending_replies": [],
        "prepared": {},
        "settings": {
            "enabled": False,
            "morning_time": "08:00",
            "evening_time": "20:00",
            "channels": {"telegram": False, "email": False},
            "email_address": None,
            "availability": dict.fromkeys(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), 0),
            "recovery": {"enabled": False, "allowed": [], "excluded": []},
        },
        "receipts": [],
    }


def _vault_row(conn: sqlite3.Connection, owner_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM study_vaults WHERE owner_id = ?", (owner_id,)
    ).fetchone()
    if row is None:
        raise VaultNotInitialized("Set up the study vault before using study-coach features.")
    return row


def _read_document(row: sqlite3.Row, data_key: bytes, owner_id: str) -> dict:
    try:
        nonce = _decode(row["nonce"])
        ciphertext = _decode(row["ciphertext"])
        raw = AESGCM(data_key).decrypt(nonce, ciphertext, _data_aad(owner_id))
        if len(raw) > _MAX_DOCUMENT_BYTES:
            raise VaultCorrupt("The encrypted study-vault document is too large.")
        document = json.loads(raw)
    except (InvalidTag, UnicodeDecodeError, json.JSONDecodeError, ValueError, VaultCorrupt):
        raise VaultCorrupt("The study vault could not be authenticated or decoded.") from None
    if not isinstance(document, dict) or document.get("version") != 1:
        raise VaultCorrupt("The study vault uses an unsupported or invalid data format.")
    for key in ("assignments", "pending_replies"):
        document.setdefault(key, [])
    document.setdefault("prepared", {})
    return document


def _json_bytes(document: dict) -> bytes:
    raw = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > _MAX_DOCUMENT_BYTES:
        raise StudyVaultError("Study-vault data exceeds the 25 MB encrypted document limit.")
    return raw


def _encrypt(data_key: bytes, plaintext: bytes, aad: bytes) -> tuple[bytes, bytes]:
    nonce = secrets.token_bytes(12)
    return nonce, AESGCM(data_key).encrypt(nonce, plaintext, aad)


def _wrap_key(
    data_key: bytes, recovery_key: str, salt: bytes, owner_id: str
) -> tuple[bytes, bytes]:
    nonce = secrets.token_bytes(12)
    wrapped = AESGCM(_derive_recovery_key(recovery_key, salt)).encrypt(
        nonce, data_key, _wrap_aad(owner_id)
    )
    return nonce, wrapped


def _derive_recovery_key(recovery_key: str, salt: bytes) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=_RECOVERY_INFO,
    ).derive(recovery_key.encode("utf-8"))


def _new_recovery_key() -> str:
    return base64.b32encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii")


def _decode(value: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(value.encode("ascii"))
    except (UnicodeEncodeError, binascii.Error, ValueError):
        raise VaultCorrupt("Encrypted study-vault data is malformed.") from None


def _data_aad(owner_id: str) -> bytes:
    return f"{_KEYRING_SERVICE}:data:{owner_id}".encode()


def _record_aad(owner_id: str) -> bytes:
    return f"{_KEYRING_SERVICE}:record:{owner_id}".encode()


def _wrap_aad(owner_id: str) -> bytes:
    return f"{_KEYRING_SERVICE}:wrapped-key:{owner_id}".encode()

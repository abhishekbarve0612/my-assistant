import sqlite3

import pytest

from assistant.core.db import Database
from assistant.study_coach.vault import (
    EncryptedStudyVault,
    RecoveryKeyInvalid,
    StudyVaultError,
    VaultCorrupt,
    VaultLocked,
    empty_document,
)


class MemoryKeys:
    def __init__(self):
        self.values = {}

    def get(self, owner_id):
        return self.values.get(owner_id)

    def set(self, owner_id, key):
        self.values[owner_id] = key


def vault(db, clock, keys=None):
    return EncryptedStudyVault(db, keys or MemoryKeys(), clock.now)


def test_study_vault_requires_recovery_confirmation_and_encrypts_data(db, clock, owner):
    keys = MemoryKeys()
    storage = vault(db, clock, keys)
    state, recovery_key = storage.initialize(owner.owner_id)

    assert state == {
        "initialized": True,
        "unlocked": True,
        "recovery_confirmed": False,
        "created_at": clock.now().isoformat(),
    }
    with pytest.raises(VaultLocked, match="Confirm"):
        storage.read(owner.owner_id)

    storage.confirm_recovery(owner.owner_id, recovery_key)
    private_text = "A confidential course plan"
    storage.update(
        owner.owner_id,
        lambda document: {**document, "sources": [{"text": private_text}]},
    )
    assert storage.read(owner.owner_id)["sources"] == [{"text": private_text}]

    with db.read() as conn:
        stored = conn.execute(
            "SELECT ciphertext FROM study_vaults WHERE owner_id = ?",
            (owner.owner_id,),
        ).fetchone()["ciphertext"]
    assert private_text not in stored


def test_recovery_key_unlocks_a_vault_after_losing_the_os_key(db, clock, owner):
    storage = vault(db, clock)
    _, recovery_key = storage.initialize(owner.owner_id)
    storage.confirm_recovery(owner.owner_id, recovery_key)
    expected = {**empty_document(), "tracks": [{"title": "System design"}]}
    storage.update(owner.owner_id, lambda _: expected)

    restored = vault(db, clock, MemoryKeys())
    with pytest.raises(VaultLocked):
        restored.read(owner.owner_id)
    status = restored.unlock(owner.owner_id, recovery_key)

    assert status["unlocked"] is True
    assert status["recovery_confirmed"] is True
    assert restored.read(owner.owner_id) == expected


def test_copied_database_restores_with_only_the_recovery_key(
    db, clock, owner, tmp_path
):
    original = vault(db, clock)
    _, recovery_key = original.initialize(owner.owner_id)
    original.confirm_recovery(owner.owner_id, recovery_key)
    expected = {
        **empty_document(),
        "tracks": [{"title": "Copied encrypted plan"}],
        "sources": [{"text": "Private captured material"}],
    }
    original.update(owner.owner_id, lambda _: expected)

    copied_path = tmp_path / "restored.sqlite3"
    with db.read() as source, sqlite3.connect(copied_path) as destination:
        source.backup(destination)

    restored_db = Database(copied_path)
    restored = vault(restored_db, clock, MemoryKeys())
    with pytest.raises(VaultLocked):
        restored.read(owner.owner_id)
    restored.unlock(owner.owner_id, recovery_key)
    assert restored.read(owner.owner_id) == expected


def test_invalid_recovery_key_and_authenticated_data_tampering_fail_closed(db, clock, owner):
    storage = vault(db, clock)
    _, recovery_key = storage.initialize(owner.owner_id)
    with pytest.raises(RecoveryKeyInvalid):
        storage.confirm_recovery(owner.owner_id, "not-the-recovery-key")
    storage.confirm_recovery(owner.owner_id, recovery_key)

    with db.write() as conn:
        conn.execute(
            "UPDATE study_vaults SET ciphertext = 'not-valid' WHERE owner_id = ?",
            (owner.owner_id,),
        )
    with pytest.raises(VaultCorrupt):
        storage.read(owner.owner_id)


def test_rotating_recovery_invalidates_the_old_key_without_reencrypting_the_data(
    db, clock, owner
):
    storage = vault(db, clock)
    _, old_recovery_key = storage.initialize(owner.owner_id)
    storage.confirm_recovery(owner.owner_id, old_recovery_key)
    storage.update(owner.owner_id, lambda document: {**document, "tracks": [{"id": "t1"}]})

    new_recovery_key, state = storage.rotate_recovery(owner.owner_id)
    assert state["recovery_confirmed"] is False
    with pytest.raises(VaultLocked):
        storage.read(owner.owner_id)
    with pytest.raises(RecoveryKeyInvalid):
        storage.confirm_recovery(owner.owner_id, old_recovery_key)

    storage.confirm_recovery(owner.owner_id, new_recovery_key)
    assert storage.read(owner.owner_id)["tracks"] == [{"id": "t1"}]


def test_reinitializing_does_not_replace_an_existing_data_key(db, clock, owner):
    storage = vault(db, clock)
    _, recovery_key = storage.initialize(owner.owner_id)
    storage.confirm_recovery(owner.owner_id, recovery_key)
    storage.update(owner.owner_id, lambda document: {**document, "tracks": [{"id": "kept"}]})
    original_key = storage.keys.get(owner.owner_id)

    with pytest.raises(StudyVaultError, match="already initialized"):
        storage.initialize(owner.owner_id)

    assert storage.keys.get(owner.owner_id) == original_key
    assert storage.read(owner.owner_id)["tracks"] == [{"id": "kept"}]

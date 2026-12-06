"""Tests for the in-memory password vault."""

import pytest

from mydba_tui.connection.vault import PasswordVault


@pytest.mark.parametrize("password", ["secret", "p@ss wörd ✓", "x" * 500])
def test_round_trip(password: str) -> None:
    vault = PasswordVault()
    vault.store(password)
    assert vault.reveal() == password
    assert vault.has_password


def test_blob_does_not_contain_the_password_bytes() -> None:
    vault = PasswordVault()
    vault.store("correct horse battery staple")
    assert b"correct horse" not in vault._blob
    assert b"staple" not in vault._blob


def test_no_attribute_holds_the_plain_text() -> None:
    vault = PasswordVault()
    vault.store("hunter2-hunter2")
    for name in vault.__slots__:
        value = getattr(vault, name)
        assert value != "hunter2-hunter2"
        assert b"hunter2" not in bytes(value)


def test_repr_and_str_hide_everything() -> None:
    vault = PasswordVault()
    vault.store("hunter2")
    assert "hunter2" not in repr(vault)
    assert "hunter2" not in str(vault)
    assert repr(vault) == "PasswordVault(<hidden>)"


def test_two_vaults_differ_for_the_same_password() -> None:
    a, b = PasswordVault(), PasswordVault()
    a.store("same")
    b.store("same")
    assert a._blob != b._blob


def test_store_again_uses_a_new_nonce() -> None:
    vault = PasswordVault()
    vault.store("same-password")
    first = vault._blob
    vault.store("same-password")
    assert vault._blob != first
    assert vault.reveal() == "same-password"


def test_clear_and_empty() -> None:
    vault = PasswordVault()
    assert vault.reveal() == ""
    vault.store("x")
    vault.clear()
    assert vault.reveal() == ""
    assert not vault.has_password
    vault.store("")
    assert vault.reveal() == ""

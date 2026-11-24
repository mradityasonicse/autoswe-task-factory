import pytest
from app.vault import AuthVault

def test_register_and_authenticate():
    vault = AuthVault()
    assert vault.register("alice", "P@ssw0rd123", role="developer") is True
    token = vault.authenticate("alice", "P@ssw0rd123")
    assert token is not None
    assert len(token) == 64

def test_invalid_credentials():
    vault = AuthVault()
    vault.register("bob", "Secret99")
    assert vault.authenticate("bob", "WrongSecret") is None

def test_rbac_permissions():
    vault = AuthVault()
    vault.register("admin_user", "Admin#2026", role="admin")
    token = vault.authenticate("admin_user", "Admin#2026")
    assert vault.check_permission(token, "admin") is True
    assert vault.check_permission(token, "super_root") is False

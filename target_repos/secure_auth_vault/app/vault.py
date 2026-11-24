import hashlib
import hmac
import time
from typing import Dict, Any, Optional, Set

class AuthVault:
    def __init__(self, secret_salt: str = "innodata_secure_master_salt"):
        self.secret_salt = secret_salt
        self._users: Dict[str, str] = {}  # username -> hashed_pw
        self._roles: Dict[str, Set[str]] = {}  # username -> set of roles
        self._tokens: Dict[str, Dict[str, Any]] = {}  # token -> metadata

    def register(self, username: str, password: str, role: str = "user") -> bool:
        if username in self._users or not username or not password:
            return False
        self._users[username] = self._hash_password(password)
        self._roles[username] = {role}
        return True

    def authenticate(self, username: str, password: str) -> Optional[str]:
        expected = self._users.get(username)
        if not expected or expected != self._hash_password(password):
            return None
        # Generate token
        token_data = f"{username}:{time.time()}"
        token = hmac.new(self.secret_salt.encode(), token_data.encode(), hashlib.sha256).hexdigest()
        self._tokens[token] = {
            "username": username,
            "created_at": time.time(),
            "roles": self._roles.get(username, set())
        }
        return token

    def check_permission(self, token: str, required_role: str) -> bool:
        session = self._tokens.get(token)
        if not session:
            return False
        return required_role in session.get("roles", set())

    def _hash_password(self, password: str) -> str:
        return hashlib.sha256((password + self.secret_salt).encode()).hexdigest()

"""
In-memory password vault.

A password typed at the prompt is needed again for every reconnect, and a
reconnect opens three connections. The vault keeps it for the life of the
process without holding it as plain text:

- The password is XOR-ed with a SHAKE-256 keystream derived from a random
  per-process key and a fresh nonce, and kept as bytes.
- :meth:`PasswordVault.reveal` decodes it only at the moment of connecting.
- It is never written to disk or to any log.

This is obfuscation, not encryption: the key lives in the same process, so it
keeps the password out of a simple ``strings``/``grep`` scan of a memory dump,
not from someone who analyses the dump. Hashing is not possible, because logging
in needs the real password. The MySQL driver also keeps a plain-text copy inside
each open connection, and Python cannot wipe a string once it exists. See
``docs/12-security.md``.
"""

from __future__ import annotations

import hashlib
import secrets

_NONCE_BYTES = 16
_KEY_BYTES = 32


class PasswordVault:
    """Holds one password in obfuscated form."""

    __slots__ = ("_blob", "_key", "_nonce")

    def __init__(self) -> None:
        self._key: bytes = secrets.token_bytes(_KEY_BYTES)
        self._nonce: bytes = b""
        self._blob: bytes = b""

    def _keystream(self, length: int) -> bytes:
        return hashlib.shake_256(self._key + self._nonce).digest(length)

    def store(self, password: str) -> None:
        """Keep a password (an empty string clears the vault)."""
        if not password:
            self.clear()
            return
        data = password.encode("utf-8")
        self._nonce = secrets.token_bytes(_NONCE_BYTES)
        stream = self._keystream(len(data))
        self._blob = bytes(a ^ b for a, b in zip(data, stream, strict=True))

    def reveal(self) -> str:
        """Return the password for immediate use ('' when nothing is stored).

        Callers pass it straight to the connector and must not keep it.
        """
        if not self._blob:
            return ""
        stream = self._keystream(len(self._blob))
        return bytes(a ^ b for a, b in zip(self._blob, stream, strict=True)).decode("utf-8")

    def clear(self) -> None:
        """Forget the password."""
        self._blob = b""
        self._nonce = b""

    @property
    def has_password(self) -> bool:
        """True when a password is stored."""
        return bool(self._blob)

    def __repr__(self) -> str:
        return "PasswordVault(<hidden>)"

    __str__ = __repr__

"""Encrypted at-rest storage for Telethon StringSession tokens."""

from __future__ import annotations

import json
import logging
import os
import stat
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app.core.exceptions import IntegrationError

logger = logging.getLogger("freight_intelligence.sessions")


def _restrict_permissions(path: Path, is_dir: bool = False) -> None:
    """Apply owner-only filesystem permissions on POSIX systems."""
    if os.name == "nt":
        return
    try:
        mode = (stat.S_IRWXU) if is_dir else (stat.S_IRUSR | stat.S_IWUSR)
        os.chmod(path, mode)
    except OSError:
        logger.debug("Unable to update permissions on %s", path)


class EncryptedSessionStore:
    """Encrypts and persists Telethon session strings per account."""

    def __init__(self, sessions_dir: Path) -> None:
        self._dir = sessions_dir
        self._dir.mkdir(parents=True, exist_ok=True)
        _restrict_permissions(self._dir, is_dir=True)
        self._key_file = self._dir / ".session.key"

    def _get_fernet(self) -> Fernet:
        if not self._key_file.exists():
            key = Fernet.generate_key()
            self._key_file.write_bytes(key)
            _restrict_permissions(self._key_file, is_dir=False)
        else:
            key = self._key_file.read_bytes().strip()
        try:
            return Fernet(key)
        except Exception as exc:
            raise IntegrationError("Invalid session encryption key.") from exc

    def _session_path(self, session_name: str) -> Path:
        safe_name = "".join(c for c in session_name if c.isalnum() or c in ("-", "_"))
        if not safe_name:
            raise IntegrationError("Invalid session identifier.")
        return self._dir / f"{safe_name}.enc"

    def save_session(self, session_name: str, session_string: str) -> Path:
        """Encrypt and save a Telethon StringSession to disk."""
        if not session_string:
            raise IntegrationError("Cannot store an empty session string.")
        fernet = self._get_fernet()
        token = fernet.encrypt(session_string.encode("utf-8"))
        target = self._session_path(session_name)
        target.write_bytes(token)
        _restrict_permissions(target, is_dir=False)
        return target

    def load_session(self, session_name: str) -> Optional[str]:
        """Decrypt and return the stored StringSession, or None if absent."""
        target = self._session_path(session_name)
        if not target.exists():
            return None
        fernet = self._get_fernet()
        try:
            raw = fernet.decrypt(target.read_bytes())
            return raw.decode("utf-8")
        except InvalidToken as exc:
            raise IntegrationError(
                "Stored Telegram session could not be decrypted. Please re-authorize."
            ) from exc

    def has_session(self, session_name: str) -> bool:
        return self._session_path(session_name).exists()

    def delete_session(self, session_name: str) -> bool:
        """Securely remove the encrypted session file from disk."""
        target = self._session_path(session_name)
        if not target.exists():
            return False
        try:
            # Overwrite with zeros before unlinking
            size = target.stat().st_size
            if size > 0:
                target.write_bytes(b"\x00" * size)
            target.unlink()
            return True
        except OSError as exc:
            raise IntegrationError(f"Failed to remove session file: {exc}") from exc

    def save_api_credentials(self, api_id: int, api_hash: str) -> None:
        """Encrypt and persist Telegram API ID and Hash locally (never plaintext)."""
        if not api_id or api_id <= 0 or not api_hash.strip():
            raise IntegrationError("Valid API ID and API Hash are required.")
        fernet = self._get_fernet()
        payload = json.dumps({"api_id": int(api_id), "api_hash": api_hash.strip()}).encode("utf-8")
        target = self._dir / ".api_creds.enc"
        target.write_bytes(fernet.encrypt(payload))
        _restrict_permissions(target, is_dir=False)

    def load_api_credentials(self) -> Optional[tuple[int, str]]:
        """Load decrypted Telegram API ID and Hash if stored locally."""
        target = self._dir / ".api_creds.enc"
        if not target.exists():
            return None
        fernet = self._get_fernet()
        try:
            raw = json.loads(fernet.decrypt(target.read_bytes()).decode("utf-8"))
            return int(raw["api_id"]), str(raw["api_hash"])
        except Exception:
            return None

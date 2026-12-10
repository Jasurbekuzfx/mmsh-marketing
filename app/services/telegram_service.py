"""Business logic service for Telegram Accounts and Groups Manager."""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from app.database.connection import DatabaseManager
from app.database.models import TelegramAccount, TelegramGroup
from app.database.telegram_repository import (
    TelegramAccountRepository,
    TelegramGroupFilter,
    TelegramGroupRepository,
)
from app.integrations.session_store import EncryptedSessionStore
from app.integrations.telegram_gateway import (
    SessionExpiredError,
    TelegramGateway,
    TelegramRateLimitError,
    validate_phone_number,
)


def mask_phone_number(phone: str) -> str:
    """Mask a phone number so full digits are never stored or shown in logs/tables."""
    digits = "".join(c for c in phone if c.isdigit() or c == "+")
    if len(digits) <= 6:
        return "***"
    return f"{digits[:4]} *** ** {digits[-2:]}"


def make_session_name(phone: str) -> str:
    """Create a deterministic, non-reversible session identifier from a phone number."""
    digest = hashlib.sha256(phone.encode("utf-8")).hexdigest()[:16]
    return f"tg_{digest}"


def resolve_api_credentials(
    api_id_input: Optional[int] = None,
    api_hash_input: Optional[str] = None,
    session_store: Optional[EncryptedSessionStore] = None,
) -> tuple[int, str]:
    """Resolve Telegram API credentials from input, encrypted store, env, or build secrets."""
    if api_id_input and api_id_input > 0 and (api_hash_input or "").strip():
        return int(api_id_input), api_hash_input.strip()

    if session_store is not None:
        stored = session_store.load_api_credentials()
        if stored is not None:
            return stored

    env_id = os.environ.get("TELEGRAM_API_ID", "").strip()
    env_hash = os.environ.get("TELEGRAM_API_HASH", "").strip()
    if env_id.isdigit() and env_hash:
        return int(env_id), env_hash

    try:
        from app.core import _build_secrets  # type: ignore[attr-defined]

        b_id = int(getattr(_build_secrets, "TELEGRAM_API_ID", 0) or 0)
        b_hash = str(getattr(_build_secrets, "TELEGRAM_API_HASH", "") or "").strip()
        if b_id > 0 and b_hash:
            return b_id, b_hash
    except ImportError:
        pass

    return 0, ""


class TelegramService:
    """Coordinates Telethon authorization, encrypted sessions, and group metadata."""

    def __init__(
        self,
        db: DatabaseManager,
        sessions_dir: Path,
        gateway: Optional[TelegramGateway] = None,
        session_store: Optional[EncryptedSessionStore] = None,
    ) -> None:
        self._accounts = TelegramAccountRepository(db)
        self._groups = TelegramGroupRepository(db)
        self._store = session_store or EncryptedSessionStore(sessions_dir)
        self._gateway = gateway or TelegramGateway()

    def list_accounts(self) -> list[TelegramAccount]:
        return self._accounts.list_accounts()

    def get_account(self, account_id: int) -> Optional[TelegramAccount]:
        return self._accounts.get_by_id(account_id)

    def has_api_credentials(self) -> bool:
        api_id, api_hash = resolve_api_credentials(session_store=self._store)
        return api_id > 0 and bool(api_hash)

    def save_api_credentials(self, api_id: int, api_hash: str) -> None:
        self._store.save_api_credentials(api_id, api_hash)

    def request_login_code(
        self,
        phone_number: str,
        label: str = "",
        api_id: Optional[int] = None,
        api_hash: Optional[str] = None,
    ) -> TelegramAccount:
        clean_phone = validate_phone_number(phone_number)
        resolved_id, resolved_hash = resolve_api_credentials(api_id, api_hash, self._store)
        if resolved_id > 0 and resolved_hash:
            self._store.save_api_credentials(resolved_id, resolved_hash)
        session_name = make_session_name(clean_phone)
        masked = mask_phone_number(clean_phone)
        display_label = label.strip() or masked

        # Record pending account state
        account = self._accounts.upsert_account(
            TelegramAccount(
                id=None,
                label=display_label,
                phone_masked=masked,
                session_name=session_name,
                status="pending_code",
            )
        )

        try:
            self._gateway.request_login_code(
                session_name=session_name,
                phone_number=clean_phone,
                api_id=resolved_id,
                api_hash=resolved_hash,
            )
            self._accounts.update_status(account.id, "awaiting_code")
            self._groups.log_activity(
                "Telegram Accounts",
                "INFO",
                f"Login code requested for {masked}.",
            )
            return self._accounts.get_by_id(account.id) or account
        except TelegramRateLimitError as exc:
            wait_until = (datetime.now(timezone.utc) + timedelta(seconds=exc.seconds)).strftime(
                "%Y-%m-%d %H:%M:%S UTC"
            )
            self._accounts.update_status(account.id, "flood_wait", str(exc), wait_until)
            raise
        except Exception as exc:
            self._accounts.update_status(account.id, "error", str(exc))
            raise

    def verify_login_code(
        self,
        session_name: str,
        code: str,
        password_2fa: Optional[str] = None,
    ) -> TelegramAccount:
        account = self._accounts.get_by_session_name(session_name)
        if account is None or account.id is None:
            raise ValueError("Account record not found for verification.")

        try:
            profile = self._gateway.verify_login_code(
                session_name=session_name,
                code=code,
                password_2fa=password_2fa,
            )
            self._store.save_session(session_name, profile.session_string)
            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            updated = self._accounts.upsert_account(
                TelegramAccount(
                    id=account.id,
                    label=account.label or profile.full_name,
                    phone_masked=account.phone_masked,
                    session_name=session_name,
                    status="connected",
                    flood_wait_until=None,
                    last_connected_at=now_str,
                    tg_user_id=profile.tg_user_id,
                    username=profile.username,
                    full_name=profile.full_name,
                    last_error="",
                )
            )
            self._groups.log_activity(
                "Telegram Accounts",
                "INFO",
                f"Authorized Telegram account {updated.phone_masked} (@{updated.username or 'n/a'}).",
            )
            return updated
        except TelegramRateLimitError as exc:
            wait_until = (datetime.now(timezone.utc) + timedelta(seconds=exc.seconds)).strftime(
                "%Y-%m-%d %H:%M:%S UTC"
            )
            self._accounts.update_status(account.id, "flood_wait", str(exc), wait_until)
            raise
        except Exception as exc:
            self._accounts.update_status(account.id, "error", str(exc))
            raise

    def start_qr_login(
        self,
        *,
        label: str = "",
        api_id: Optional[int] = None,
        api_hash: Optional[str] = None,
        on_qr_url,
        stop_event=None,
    ) -> tuple[TelegramAccount, str]:
        """Authorize an owned Telegram account via QR code scan."""
        resolved_id, resolved_hash = resolve_api_credentials(api_id, api_hash, self._store)
        if resolved_id > 0 and resolved_hash:
            self._store.save_api_credentials(resolved_id, resolved_hash)

        ts_digest = hashlib.sha256(datetime.now(timezone.utc).isoformat().encode("utf-8")).hexdigest()[:16]
        session_name = f"tg_qr_{ts_digest}"

        profile = self._gateway.start_qr_login(
            session_name=session_name,
            api_id=resolved_id,
            api_hash=resolved_hash,
            on_qr_url=on_qr_url,
            stop_event=stop_event,
        )
        return self._finalize_qr_profile(session_name, label, profile), session_name

    def complete_qr_2fa(
        self,
        session_name: str,
        password_2fa: str,
        label: str = "",
    ) -> TelegramAccount:
        profile = self._gateway.complete_qr_2fa(session_name, password_2fa)
        return self._finalize_qr_profile(session_name, label, profile)

    def _finalize_qr_profile(
        self,
        session_name: str,
        label: str,
        profile,
    ) -> TelegramAccount:
        self._store.save_session(session_name, profile.session_string)
        masked = mask_phone_number(f"+{profile.phone.lstrip('+')}") if profile.phone else f"ID:{profile.tg_user_id}"
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        saved = self._accounts.upsert_account(
            TelegramAccount(
                id=None,
                label=label.strip() or profile.full_name,
                phone_masked=masked,
                session_name=session_name,
                status="connected",
                flood_wait_until=None,
                last_connected_at=now_str,
                tg_user_id=profile.tg_user_id,
                username=profile.username,
                full_name=profile.full_name,
                last_error="",
            )
        )
        self._groups.log_activity(
            "Telegram Accounts",
            "INFO",
            f"Authorized Telegram account via QR ({saved.phone_masked}, @{saved.username or 'n/a'}).",
        )
        return saved

    def disconnect_account(self, account_id: int, remove_session: bool = False) -> bool:
        account = self._accounts.get_by_id(account_id)
        if account is None:
            return False
        self._store.delete_session(account.session_name)
        if remove_session:
            self._accounts.delete_account(account_id)
            self._groups.log_activity(
                "Telegram Accounts",
                "INFO",
                f"Removed account {account.phone_masked} and wiped encrypted session.",
            )
        else:
            self._accounts.update_status(account_id, "disconnected", "")
            self._groups.log_activity(
                "Telegram Accounts",
                "INFO",
                f"Disconnected account {account.phone_masked} and cleared session.",
            )
        return True

    def sync_account_groups(
        self,
        account_id: int,
        api_id: Optional[int] = None,
        api_hash: Optional[str] = None,
    ) -> int:
        account = self._accounts.get_by_id(account_id)
        if account is None or account.id is None:
            raise ValueError("Selected Telegram account does not exist.")

        resolved_id, resolved_hash = resolve_api_credentials(api_id, api_hash, self._store)
        session_str = self._store.load_session(account.session_name)
        if not session_str:
            self._accounts.update_status(account.id, "disconnected", "No active session.")
            raise SessionExpiredError("No encrypted session found. Please connect the account first.")

        try:
            profile, remote_groups = self._gateway.sync_groups(
                session_string=session_str,
                api_id=resolved_id,
                api_hash=resolved_hash,
            )
            # Refresh encrypted session & profile
            self._store.save_session(account.session_name, profile.session_string)
            self._accounts.upsert_account(
                TelegramAccount(
                    id=account.id,
                    label=account.label,
                    phone_masked=account.phone_masked,
                    session_name=account.session_name,
                    status="connected",
                    tg_user_id=profile.tg_user_id,
                    username=profile.username,
                    full_name=profile.full_name,
                )
            )
            count = self._groups.upsert_synced_groups(account.id, remote_groups)
            now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            self._accounts.mark_synced(account.id, now_str)
            self._groups.log_activity(
                "Groups Manager",
                "INFO",
                f"Synchronized {count} groups for {account.phone_masked}.",
            )
            return count
        except SessionExpiredError as exc:
            self._accounts.update_status(account.id, "expired", str(exc))
            raise
        except TelegramRateLimitError as exc:
            wait_until = (datetime.now(timezone.utc) + timedelta(seconds=exc.seconds)).strftime(
                "%Y-%m-%d %H:%M:%S UTC"
            )
            self._accounts.update_status(account.id, "flood_wait", str(exc), wait_until)
            raise
        except Exception as exc:
            self._accounts.update_status(account.id, "error", str(exc))
            raise

    def list_groups(self, filters: TelegramGroupFilter | None = None) -> list[TelegramGroup]:
        return self._groups.list_groups(filters)

    def get_group(self, group_id: int) -> Optional[TelegramGroup]:
        return self._groups.get_by_id(group_id)

    def set_group_selected(self, group_id: int, selected: bool) -> None:
        self._groups.set_selected(group_id, selected)

    def set_groups_selected(self, group_ids: list[int], selected: bool) -> None:
        self._groups.set_many_selected(group_ids, selected)

    def update_group_metadata(self, group_id: int, category: str, notes: str) -> None:
        self._groups.update_category_and_notes(group_id, category, notes)

    def get_group_categories(self) -> list[str]:
        return self._groups.get_distinct_categories()

"""Automated tests for Phase 3: Telegram Accounts & Groups Manager (mocked Telethon)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.database.connection import DatabaseManager
from app.database.models import TelegramAccount
from app.database.telegram_repository import (
    TelegramAccountRepository,
    TelegramGroupFilter,
    TelegramGroupRepository,
)
from app.integrations.session_store import EncryptedSessionStore
from app.integrations.telegram_gateway import (
    RemoteGroupInfo,
    SessionExpiredError,
    TelegramAuthError,
    TelegramNetworkError,
    TelegramProfile,
    TelegramRateLimitError,
    TwoFactorRequiredError,
)
from app.services.telegram_service import TelegramService, mask_phone_number


@pytest.fixture()
def tg_env(tmp_path: Path):
    db = DatabaseManager(tmp_path / "phase3_test.db")
    db.initialize()
    sessions_dir = tmp_path / "sessions"
    store = EncryptedSessionStore(sessions_dir)
    gateway = MagicMock()
    service = TelegramService(db=db, sessions_dir=sessions_dir, gateway=gateway, session_store=store)
    return db, store, gateway, service


def test_database_migration_preserves_existing_records(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    # Create a Phase 1-style database without Phase 3 columns
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE telegram_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT NOT NULL,
            phone_masked TEXT NOT NULL,
            session_name TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL DEFAULT 'disconnected',
            flood_wait_until TEXT,
            last_connected_at TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO telegram_accounts (label, phone_masked, session_name, status)
        VALUES ('Legacy Acc', '+998 *** ** 11', 'tg_legacy', 'disconnected');

        CREATE TABLE telegram_groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id INTEGER NOT NULL,
            tg_group_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            username TEXT,
            group_type TEXT NOT NULL DEFAULT 'group',
            member_count INTEGER NOT NULL DEFAULT 0,
            can_send_messages INTEGER NOT NULL DEFAULT 1,
            slow_mode_seconds INTEGER NOT NULL DEFAULT 0,
            category TEXT NOT NULL DEFAULT 'general',
            is_active INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO telegram_groups (account_id, tg_group_id, title)
        VALUES (1, 9001, 'Legacy Freight Group');
        """
    )
    conn.commit()
    conn.close()

    db = DatabaseManager(db_path)
    db.initialize()

    acc_repo = TelegramAccountRepository(db)
    grp_repo = TelegramGroupRepository(db)
    acc = acc_repo.get_by_session_name("tg_legacy")
    assert acc is not None
    assert acc.label == "Legacy Acc"
    groups = grp_repo.list_groups()
    assert len(groups) == 1
    assert groups[0].title == "Legacy Freight Group"
    assert groups[0].is_selected is False


def test_account_repository_and_connection_states(tg_env) -> None:
    _db, store, gateway, service = tg_env

    gateway.request_login_code.return_value = "+998901234567"
    acc = service.request_login_code(
        phone_number="+998 90 123-45-67",
        label="Dispatch Main",
        api_id=12345,
        api_hash="test_hash",
    )
    assert acc.status == "awaiting_code"
    assert acc.phone_masked == mask_phone_number("+998901234567")

    gateway.verify_login_code.return_value = TelegramProfile(
        tg_user_id=777001,
        username="dispatch_uz",
        full_name="Azizbek Logistics",
        session_string="secret_telethon_session_token_xyz",
    )
    connected = service.verify_login_code(acc.session_name, code="12345")
    assert connected.status == "connected"
    assert connected.tg_user_id == 777001
    assert connected.username == "dispatch_uz"
    assert store.has_session(acc.session_name) is True
    # Verify session file on disk is encrypted (does not contain plaintext token)
    enc_file = store._session_path(acc.session_name)
    assert b"secret_telethon_session_token_xyz" not in enc_file.read_bytes()
    assert store.load_session(acc.session_name) == "secret_telethon_session_token_xyz"


def test_session_cleanup_on_disconnect_and_remove(tg_env) -> None:
    _db, store, gateway, service = tg_env
    gateway.request_login_code.return_value = "+998901234567"
    acc = service.request_login_code("+998901234567", api_id=12345, api_hash="hash")
    gateway.verify_login_code.return_value = TelegramProfile(
        tg_user_id=111, username="u1", full_name="User 1", session_string="tok_1"
    )
    connected = service.verify_login_code(acc.session_name, "54321")
    assert store.has_session(connected.session_name) is True

    # Disconnect keeps DB record but wipes encrypted session
    assert service.disconnect_account(connected.id, remove_session=False) is True
    assert store.has_session(connected.session_name) is False
    after_disc = service.get_account(connected.id)
    assert after_disc is not None
    assert after_disc.status == "disconnected"

    # Remove deletes DB record too
    assert service.disconnect_account(connected.id, remove_session=True) is True
    assert service.get_account(connected.id) is None


def test_group_sync_filtering_and_categorization(tg_env) -> None:
    _db, store, gateway, service = tg_env
    gateway.request_login_code.return_value = "+998901234567"
    acc = service.request_login_code("+998901234567", api_id=12345, api_hash="hash")
    gateway.verify_login_code.return_value = TelegramProfile(
        tg_user_id=222, username="u2", full_name="User 2", session_string="tok_2"
    )
    connected = service.verify_login_code(acc.session_name, "11111")

    gateway.sync_groups.return_value = (
        TelegramProfile(tg_user_id=222, username="u2", full_name="User 2", session_string="tok_2_refreshed"),
        [
            RemoteGroupInfo(
                tg_group_id=1001,
                title="Uzbekistan Cargo Exchange",
                username="uz_cargo",
                invite_link="https://t.me/uz_cargo",
                group_type="supergroup",
                member_count=5400,
                can_send_messages=True,
                slow_mode_seconds=30,
            ),
            RemoteGroupInfo(
                tg_group_id=1002,
                title="Europe Cold Chain Announcements",
                username=None,
                invite_link="",
                group_type="channel",
                member_count=1200,
                can_send_messages=False,
                slow_mode_seconds=0,
            ),
        ],
    )

    synced_count = service.sync_account_groups(connected.id, api_id=12345, api_hash="hash")
    assert synced_count == 2
    assert store.load_session(connected.session_name) == "tok_2_refreshed"

    all_groups = service.list_groups()
    assert len(all_groups) == 2

    uz_group = next(g for g in all_groups if g.tg_group_id == 1001)
    service.set_group_selected(uz_group.id, True)
    service.update_group_metadata(uz_group.id, "Central Asia", "30s slow mode")

    # Re-sync must preserve user category, notes, and selection
    service.sync_account_groups(connected.id, api_id=12345, api_hash="hash")
    reloaded = service.get_group(uz_group.id)
    assert reloaded is not None
    assert reloaded.is_selected is True
    assert reloaded.category == "Central Asia"
    assert reloaded.notes == "30s slow mode"

    # Filtering checks
    assert len(service.list_groups(TelegramGroupFilter(selected_only=True))) == 1
    assert len(service.list_groups(TelegramGroupFilter(can_post_only=False))) == 1
    assert len(service.list_groups(TelegramGroupFilter(group_type="channel"))) == 1
    assert len(service.list_groups(TelegramGroupFilter(category="Central Asia"))) == 1
    assert len(service.list_groups(TelegramGroupFilter(search_text="slow mode"))) == 1


def test_error_handling_2fa_floodwait_expired_and_network(tg_env) -> None:
    _db, store, gateway, service = tg_env

    # Invalid phone format rejected before gateway call
    with pytest.raises(TelegramAuthError):
        service.request_login_code("901234567", api_id=12345, api_hash="hash")

    # FloodWait during request_login_code sets flood_wait status
    gateway.request_login_code.side_effect = TelegramRateLimitError(120)
    with pytest.raises(TelegramRateLimitError):
        service.request_login_code("+998901234567", api_id=12345, api_hash="hash")
    acc = service.list_accounts()[0]
    assert acc.status == "flood_wait"
    assert acc.flood_wait_until is not None

    # 2FA required during verify
    gateway.request_login_code.side_effect = None
    gateway.request_login_code.return_value = "+998901234567"
    acc = service.request_login_code("+998901234567", api_id=12345, api_hash="hash")
    gateway.verify_login_code.side_effect = TwoFactorRequiredError("2FA required")
    with pytest.raises(TwoFactorRequiredError):
        service.verify_login_code(acc.session_name, "12345")

    # Expired session during sync marks account expired
    store.save_session(acc.session_name, "expired_tok")
    gateway.sync_groups.side_effect = SessionExpiredError("Session expired")
    with pytest.raises(SessionExpiredError):
        service.sync_account_groups(acc.id, api_id=12345, api_hash="hash")
    assert service.get_account(acc.id).status == "expired"

    # Network error during sync marks account error
    gateway.sync_groups.side_effect = TelegramNetworkError("Timeout")
    with pytest.raises(TelegramNetworkError):
        service.sync_account_groups(acc.id, api_id=12345, api_hash="hash")
    assert service.get_account(acc.id).status == "error"


def test_encrypted_api_credentials_and_qr_login(tg_env) -> None:
    _db, store, gateway, service = tg_env

    assert service.has_api_credentials() is False
    service.save_api_credentials(987654, "secret_api_hash_value")
    assert service.has_api_credentials() is True
    assert store.load_api_credentials() == (987654, "secret_api_hash_value")

    # Verify stored API credentials file is encrypted (not plaintext)
    enc_api = (store._dir / ".api_creds.enc").read_bytes()
    assert b"secret_api_hash_value" not in enc_api

    gateway.start_qr_login.return_value = TelegramProfile(
        tg_user_id=555001,
        username="qr_user",
        full_name="QR Connected User",
        session_string="qr_session_tok",
        phone="998901234567",
    )
    acc, sname = service.start_qr_login(label="QR Main", on_qr_url=lambda _u: None)
    assert acc.status == "connected"
    assert acc.tg_user_id == 555001
    assert store.load_session(sname) == "qr_session_tok"

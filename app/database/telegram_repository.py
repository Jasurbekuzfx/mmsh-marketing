"""SQLite repositories for Telegram Accounts and Groups Manager."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

from app.database.connection import DatabaseManager
from app.database.models import TelegramAccount, TelegramGroup
from app.integrations.telegram_gateway import RemoteGroupInfo


@dataclass(slots=True)
class TelegramGroupFilter:
    """Filter criteria for querying managed Telegram groups."""

    search_text: str = ""
    account_id: Optional[int] = None
    group_type: str = "ALL"
    category: str = "ALL"
    can_post_only: Optional[bool] = None
    selected_only: Optional[bool] = None


def _row_to_account(row: sqlite3.Row) -> TelegramAccount:
    return TelegramAccount(
        id=int(row["id"]),
        label=str(row["label"]),
        phone_masked=str(row["phone_masked"]),
        session_name=str(row["session_name"]),
        status=str(row["status"]),
        flood_wait_until=str(row["flood_wait_until"]) if row["flood_wait_until"] else None,
        last_connected_at=str(row["last_connected_at"]) if row["last_connected_at"] else None,
        created_at=str(row["created_at"]) if row["created_at"] else None,
        tg_user_id=int(row["tg_user_id"]) if row["tg_user_id"] is not None else None,
        username=str(row["username"] or ""),
        full_name=str(row["full_name"] or ""),
        last_sync_at=str(row["last_sync_at"]) if row["last_sync_at"] else None,
        last_error=str(row["last_error"] or ""),
    )


def _row_to_group(row: sqlite3.Row) -> TelegramGroup:
    return TelegramGroup(
        id=int(row["id"]),
        account_id=int(row["account_id"]),
        tg_group_id=int(row["tg_group_id"]),
        title=str(row["title"]),
        username=str(row["username"]) if row["username"] else None,
        group_type=str(row["group_type"]),
        member_count=int(row["member_count"]),
        can_send_messages=bool(row["can_send_messages"]),
        slow_mode_seconds=int(row["slow_mode_seconds"]),
        category=str(row["category"]),
        is_active=bool(row["is_active"]),
        updated_at=str(row["updated_at"]) if row["updated_at"] else None,
        notes=str(row["notes"] or ""),
        invite_link=str(row["invite_link"] or ""),
        is_selected=bool(row["is_selected"]),
        permits_promotional=bool(row["permits_promotional"]),
    )


_ACCOUNT_COLS = """
    id, label, phone_masked, session_name, status,
    flood_wait_until, last_connected_at, created_at,
    tg_user_id, username, full_name, last_sync_at, last_error
"""

_GROUP_COLS = """
    id, account_id, tg_group_id, title, username, group_type,
    member_count, can_send_messages, slow_mode_seconds, category,
    is_active, updated_at, notes, invite_link, is_selected, permits_promotional
"""


class TelegramAccountRepository:
    """Data access for telegram_accounts."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def upsert_account(self, account: TelegramAccount) -> TelegramAccount:
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO telegram_accounts (
                    label, phone_masked, session_name, status,
                    flood_wait_until, last_connected_at,
                    tg_user_id, username, full_name, last_sync_at, last_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_name) DO UPDATE SET
                    label = excluded.label,
                    phone_masked = excluded.phone_masked,
                    status = excluded.status,
                    flood_wait_until = excluded.flood_wait_until,
                    last_connected_at = COALESCE(excluded.last_connected_at, telegram_accounts.last_connected_at),
                    tg_user_id = COALESCE(excluded.tg_user_id, telegram_accounts.tg_user_id),
                    username = CASE WHEN excluded.username != '' THEN excluded.username ELSE telegram_accounts.username END,
                    full_name = CASE WHEN excluded.full_name != '' THEN excluded.full_name ELSE telegram_accounts.full_name END,
                    last_error = excluded.last_error
                """,
                (
                    account.label,
                    account.phone_masked,
                    account.session_name,
                    account.status,
                    account.flood_wait_until,
                    account.last_connected_at,
                    account.tg_user_id,
                    account.username,
                    account.full_name,
                    account.last_sync_at,
                    account.last_error,
                ),
            )
            row = conn.execute(
                f"SELECT {_ACCOUNT_COLS} FROM telegram_accounts WHERE session_name = ?",
                (account.session_name,),
            ).fetchone()
        return _row_to_account(row)

    def get_by_id(self, account_id: int) -> Optional[TelegramAccount]:
        with self._db.connection() as conn:
            row = conn.execute(
                f"SELECT {_ACCOUNT_COLS} FROM telegram_accounts WHERE id = ?",
                (account_id,),
            ).fetchone()
        return _row_to_account(row) if row is not None else None

    def get_by_session_name(self, session_name: str) -> Optional[TelegramAccount]:
        with self._db.connection() as conn:
            row = conn.execute(
                f"SELECT {_ACCOUNT_COLS} FROM telegram_accounts WHERE session_name = ?",
                (session_name,),
            ).fetchone()
        return _row_to_account(row) if row is not None else None

    def list_accounts(self) -> list[TelegramAccount]:
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT {_ACCOUNT_COLS} FROM telegram_accounts ORDER BY id DESC"
            ).fetchall()
        return [_row_to_account(r) for r in rows]

    def update_status(
        self,
        account_id: int,
        status: str,
        last_error: str = "",
        flood_wait_until: Optional[str] = None,
    ) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                UPDATE telegram_accounts
                SET status = ?, last_error = ?, flood_wait_until = ?
                WHERE id = ?
                """,
                (status, last_error, flood_wait_until, account_id),
            )

    def mark_synced(self, account_id: int, sync_timestamp: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                UPDATE telegram_accounts
                SET last_sync_at = ?, last_error = '', status = 'connected'
                WHERE id = ?
                """,
                (sync_timestamp, account_id),
            )

    def delete_account(self, account_id: int) -> bool:
        with self._db.connection() as conn:
            cursor = conn.execute("DELETE FROM telegram_accounts WHERE id = ?", (account_id,))
            return cursor.rowcount > 0


class TelegramGroupRepository:
    """Data access for telegram_groups."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def upsert_synced_groups(
        self,
        account_id: int,
        groups: list[RemoteGroupInfo],
    ) -> int:
        """Upsert synced groups while preserving user category, notes, and selection."""
        with self._db.connection() as conn:
            for g in groups:
                conn.execute(
                    """
                    INSERT INTO telegram_groups (
                        account_id, tg_group_id, title, username, group_type,
                        member_count, can_send_messages, slow_mode_seconds,
                        invite_link, is_active, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, datetime('now'))
                    ON CONFLICT(account_id, tg_group_id) DO UPDATE SET
                        title = excluded.title,
                        username = excluded.username,
                        group_type = excluded.group_type,
                        member_count = excluded.member_count,
                        can_send_messages = excluded.can_send_messages,
                        slow_mode_seconds = excluded.slow_mode_seconds,
                        invite_link = excluded.invite_link,
                        is_active = 1,
                        updated_at = datetime('now')
                    """,
                    (
                        account_id,
                        g.tg_group_id,
                        g.title,
                        g.username,
                        g.group_type,
                        g.member_count,
                        1 if g.can_send_messages else 0,
                        g.slow_mode_seconds,
                        g.invite_link,
                    ),
                )
        return len(groups)

    def list_groups(self, filters: TelegramGroupFilter | None = None) -> list[TelegramGroup]:
        f = filters or TelegramGroupFilter()
        clauses: list[str] = []
        params: list[object] = []

        if f.search_text.strip():
            like = f"%{f.search_text.strip()}%"
            clauses.append("(title LIKE ? OR IFNULL(username, '') LIKE ? OR notes LIKE ? OR category LIKE ?)")
            params.extend([like, like, like, like])

        if f.account_id is not None:
            clauses.append("account_id = ?")
            params.append(int(f.account_id))

        if f.group_type.strip() and f.group_type.strip().upper() != "ALL":
            clauses.append("group_type = ?")
            params.append(f.group_type.strip().lower())

        if f.category.strip() and f.category.strip().upper() != "ALL":
            clauses.append("category = ?")
            params.append(f.category.strip())

        if f.can_post_only is True:
            clauses.append("can_send_messages = 1")
        elif f.can_post_only is False:
            clauses.append("can_send_messages = 0")

        if f.selected_only is True:
            clauses.append("is_selected = 1")
        elif f.selected_only is False:
            clauses.append("is_selected = 0")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT {_GROUP_COLS}
            FROM telegram_groups
            {where_sql}
            ORDER BY is_selected DESC, title COLLATE NOCASE ASC
        """
        with self._db.connection() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_group(r) for r in rows]

    def get_by_id(self, group_id: int) -> Optional[TelegramGroup]:
        with self._db.connection() as conn:
            row = conn.execute(
                f"SELECT {_GROUP_COLS} FROM telegram_groups WHERE id = ?",
                (group_id,),
            ).fetchone()
        return _row_to_group(row) if row is not None else None

    def set_selected(self, group_id: int, selected: bool) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE telegram_groups SET is_selected = ?, updated_at = datetime('now') WHERE id = ?",
                (1 if selected else 0, group_id),
            )

    def set_many_selected(self, group_ids: list[int], selected: bool) -> None:
        """Bulk-update selection and promotional permission in one transaction."""
        if not group_ids:
            return
        val = 1 if selected else 0
        with self._db.connection() as conn:
            placeholders = ",".join("?" for _ in group_ids)
            if selected:
                conn.execute(
                    f"""
                    UPDATE telegram_groups
                    SET is_selected = ?,
                        permits_promotional = CASE WHEN can_send_messages = 1 THEN 1 ELSE permits_promotional END,
                        updated_at = datetime('now')
                    WHERE id IN ({placeholders})
                    """,
                    [val, *group_ids],
                )
            else:
                conn.execute(
                    f"UPDATE telegram_groups SET is_selected = ?, updated_at = datetime('now') WHERE id IN ({placeholders})",
                    [val, *group_ids],
                )

    def set_promotional_permission(self, group_id: int, permits: bool) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE telegram_groups SET permits_promotional = ?, updated_at = datetime('now') WHERE id = ?",
                (1 if permits else 0, group_id),
            )

    def update_category_and_notes(self, group_id: int, category: str, notes: str) -> None:
        clean_cat = category.strip() or "general"
        with self._db.connection() as conn:
            conn.execute(
                """
                UPDATE telegram_groups
                SET category = ?, notes = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (clean_cat, notes.strip(), group_id),
            )

    def get_distinct_categories(self) -> list[str]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT DISTINCT category FROM telegram_groups WHERE category != '' ORDER BY category"
            ).fetchall()
        return [str(r[0]) for r in rows]

    def log_activity(self, module: str, level: str, message: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT INTO activity_logs (module, level, message) VALUES (?, ?, ?)",
                (module, level, message),
            )

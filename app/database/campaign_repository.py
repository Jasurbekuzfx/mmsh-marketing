"""SQLite repositories for Message Templates, Campaigns, and Sending History."""

from __future__ import annotations

import sqlite3
from typing import Optional

from app.database.connection import DatabaseManager
from app.database.models import Campaign, MessageTemplate, SendingRecord, TelegramGroup
from app.database.telegram_repository import _GROUP_COLS, _row_to_group


def _row_to_template(row: sqlite3.Row) -> MessageTemplate:
    return MessageTemplate(
        id=int(row["id"]),
        name=str(row["name"]),
        category=str(row["category"]),
        body=str(row["body"]),
        created_at=str(row["created_at"]) if row["created_at"] else None,
        updated_at=str(row["updated_at"]) if row["updated_at"] else None,
        description=str(row["description"] or ""),
    )


def _row_to_campaign(row: sqlite3.Row) -> Campaign:
    return Campaign(
        id=int(row["id"]),
        name=str(row["name"]),
        account_id=int(row["account_id"]) if row["account_id"] is not None else None,
        template_id=int(row["template_id"]) if row["template_id"] is not None else None,
        status=str(row["status"]),
        daily_limit=int(row["daily_limit"]),
        interval_seconds=int(row["interval_seconds"]),
        created_at=str(row["created_at"]) if row["created_at"] else None,
        last_executed_at=str(row["last_executed_at"]) if row["last_executed_at"] else None,
        payload_json=str(row["payload_json"] or "{}"),
        requires_manual_review=bool(row["requires_manual_review"]),
        pause_reason=str(row["pause_reason"] or ""),
    )


def _row_to_sending_record(row: sqlite3.Row) -> SendingRecord:
    return SendingRecord(
        id=int(row["id"]),
        campaign_id=int(row["campaign_id"]) if row["campaign_id"] is not None else None,
        account_id=int(row["account_id"]) if row["account_id"] is not None else None,
        group_id=int(row["group_id"]) if row["group_id"] is not None else None,
        status=str(row["status"]),
        error_code=str(row["error_code"]) if row["error_code"] else None,
        detail=str(row["detail"] or ""),
        sent_at=str(row["sent_at"]) if row["sent_at"] else None,
        group_name=str(row["group_name"] or ""),
        tg_message_id=int(row["tg_message_id"]) if row["tg_message_id"] is not None else None,
    )


class TemplateRepository:
    """Data access for message_templates."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def create(self, tpl: MessageTemplate) -> MessageTemplate:
        with self._db.connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO message_templates (name, description, category, body)
                VALUES (?, ?, ?, ?)
                """,
                (tpl.name, tpl.description, tpl.category, tpl.body),
            )
            row = conn.execute(
                "SELECT id, name, description, category, body, created_at, updated_at "
                "FROM message_templates WHERE id = ?",
                (int(cursor.lastrowid),),
            ).fetchone()
        return _row_to_template(row)

    def update(self, tpl: MessageTemplate) -> MessageTemplate:
        if tpl.id is None:
            raise ValueError("Template id is required for update.")
        with self._db.connection() as conn:
            conn.execute(
                """
                UPDATE message_templates
                SET name = ?, description = ?, category = ?, body = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (tpl.name, tpl.description, tpl.category, tpl.body, tpl.id),
            )
            row = conn.execute(
                "SELECT id, name, description, category, body, created_at, updated_at "
                "FROM message_templates WHERE id = ?",
                (tpl.id,),
            ).fetchone()
        if row is None:
            raise ValueError(f"Template id={tpl.id} not found.")
        return _row_to_template(row)

    def delete(self, template_id: int) -> bool:
        with self._db.connection() as conn:
            cursor = conn.execute("DELETE FROM message_templates WHERE id = ?", (template_id,))
            return cursor.rowcount > 0

    def get_by_id(self, template_id: int) -> Optional[MessageTemplate]:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT id, name, description, category, body, created_at, updated_at "
                "FROM message_templates WHERE id = ?",
                (template_id,),
            ).fetchone()
        return _row_to_template(row) if row is not None else None

    def list_all(self, search_text: str = "") -> list[MessageTemplate]:
        with self._db.connection() as conn:
            if search_text.strip():
                like = f"%{search_text.strip()}%"
                rows = conn.execute(
                    """
                    SELECT id, name, description, category, body, created_at, updated_at
                    FROM message_templates
                    WHERE name LIKE ? OR description LIKE ? OR category LIKE ? OR body LIKE ?
                    ORDER BY updated_at DESC, id DESC
                    """,
                    (like, like, like, like),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, name, description, category, body, created_at, updated_at
                    FROM message_templates
                    ORDER BY updated_at DESC, id DESC
                    """
                ).fetchall()
        return [_row_to_template(r) for r in rows]


_CAMPAIGN_COLS = """
    id, name, account_id, template_id, status,
    daily_limit, interval_seconds, created_at,
    last_executed_at, payload_json, requires_manual_review, pause_reason
"""


class CampaignRepository:
    """Data access for campaigns and campaign_groups."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def create(self, camp: Campaign) -> Campaign:
        with self._db.connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO campaigns (
                    name, account_id, template_id, status,
                    daily_limit, interval_seconds, payload_json,
                    requires_manual_review, pause_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    camp.name,
                    camp.account_id,
                    camp.template_id,
                    camp.status,
                    camp.daily_limit,
                    camp.interval_seconds,
                    camp.payload_json,
                    1 if camp.requires_manual_review else 0,
                    camp.pause_reason,
                ),
            )
            row = conn.execute(
                f"SELECT {_CAMPAIGN_COLS} FROM campaigns WHERE id = ?",
                (int(cursor.lastrowid),),
            ).fetchone()
        return _row_to_campaign(row)

    def update(self, camp: Campaign) -> Campaign:
        if camp.id is None:
            raise ValueError("Campaign id is required for update.")
        with self._db.connection() as conn:
            conn.execute(
                """
                UPDATE campaigns
                SET name = ?, account_id = ?, template_id = ?, status = ?,
                    daily_limit = ?, interval_seconds = ?, payload_json = ?,
                    requires_manual_review = ?, pause_reason = ?
                WHERE id = ?
                """,
                (
                    camp.name,
                    camp.account_id,
                    camp.template_id,
                    camp.status,
                    camp.daily_limit,
                    camp.interval_seconds,
                    camp.payload_json,
                    1 if camp.requires_manual_review else 0,
                    camp.pause_reason,
                    camp.id,
                ),
            )
            row = conn.execute(
                f"SELECT {_CAMPAIGN_COLS} FROM campaigns WHERE id = ?",
                (camp.id,),
            ).fetchone()
        if row is None:
            raise ValueError(f"Campaign id={camp.id} not found.")
        return _row_to_campaign(row)

    def update_execution_state(
        self,
        campaign_id: int,
        status: str,
        requires_manual_review: Optional[bool] = None,
        pause_reason: Optional[str] = None,
        touch_last_executed: bool = False,
    ) -> None:
        with self._db.connection() as conn:
            row = conn.execute(
                f"SELECT {_CAMPAIGN_COLS} FROM campaigns WHERE id = ?",
                (campaign_id,),
            ).fetchone()
            if row is None:
                return
            review_val = (
                (1 if requires_manual_review else 0)
                if requires_manual_review is not None
                else int(row["requires_manual_review"])
            )
            reason_val = pause_reason if pause_reason is not None else str(row["pause_reason"] or "")
            if touch_last_executed:
                conn.execute(
                    """
                    UPDATE campaigns
                    SET status = ?, requires_manual_review = ?, pause_reason = ?,
                        last_executed_at = datetime('now')
                    WHERE id = ?
                    """,
                    (status, review_val, reason_val, campaign_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE campaigns
                    SET status = ?, requires_manual_review = ?, pause_reason = ?
                    WHERE id = ?
                    """,
                    (status, review_val, reason_val, campaign_id),
                )

    def delete(self, campaign_id: int) -> bool:
        with self._db.connection() as conn:
            cursor = conn.execute("DELETE FROM campaigns WHERE id = ?", (campaign_id,))
            return cursor.rowcount > 0

    def get_by_id(self, campaign_id: int) -> Optional[Campaign]:
        with self._db.connection() as conn:
            row = conn.execute(
                f"SELECT {_CAMPAIGN_COLS} FROM campaigns WHERE id = ?",
                (campaign_id,),
            ).fetchone()
        return _row_to_campaign(row) if row is not None else None

    def list_all(self) -> list[Campaign]:
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT {_CAMPAIGN_COLS} FROM campaigns ORDER BY id DESC"
            ).fetchall()
        return [_row_to_campaign(r) for r in rows]

    def set_campaign_groups(
        self,
        campaign_id: int,
        included_group_ids: list[int],
        excluded_group_ids: list[int] | None = None,
    ) -> None:
        excluded_set = set(excluded_group_ids or [])
        with self._db.connection() as conn:
            conn.execute("DELETE FROM campaign_groups WHERE campaign_id = ?", (campaign_id,))
            for gid in included_group_ids:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO campaign_groups (campaign_id, group_id, is_excluded)
                    VALUES (?, ?, ?)
                    """,
                    (campaign_id, gid, 1 if gid in excluded_set else 0),
                )
            for gid in excluded_set:
                if gid not in included_group_ids:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO campaign_groups (campaign_id, group_id, is_excluded)
                        VALUES (?, ?, 1)
                        """,
                        (campaign_id, gid),
                    )

    def get_campaign_group_links(self, campaign_id: int) -> list[tuple[TelegramGroup, bool]]:
        """Return list of (TelegramGroup, is_excluded) for the campaign."""
        prefixed_cols = ", ".join(f"g.{c.strip()}" for c in _GROUP_COLS.split(","))
        with self._db.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT {prefixed_cols}, cg.is_excluded
                FROM campaign_groups cg
                JOIN telegram_groups g ON g.id = cg.group_id
                WHERE cg.campaign_id = ?
                ORDER BY g.title COLLATE NOCASE ASC
                """,
                (campaign_id,),
            ).fetchall()
        return [(_row_to_group(r), bool(r["is_excluded"])) for r in rows]


class SendingHistoryRepository:
    """Data access for sending_history."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def record(
        self,
        *,
        campaign_id: Optional[int],
        account_id: Optional[int],
        group_id: Optional[int],
        group_name: str,
        status: str,
        tg_message_id: Optional[int] = None,
        error_code: Optional[str] = None,
        detail: str = "",
    ) -> SendingRecord:
        with self._db.connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO sending_history (
                    campaign_id, account_id, group_id, group_name,
                    tg_message_id, status, error_code, detail
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    campaign_id,
                    account_id,
                    group_id,
                    group_name,
                    tg_message_id,
                    status,
                    error_code,
                    detail,
                ),
            )
            row = conn.execute(
                """
                SELECT id, campaign_id, account_id, group_id, status,
                       error_code, detail, sent_at, group_name, tg_message_id
                FROM sending_history WHERE id = ?
                """,
                (int(cursor.lastrowid),),
            ).fetchone()
        return _row_to_sending_record(row)

    def has_sent_to_group(self, campaign_id: int, group_id: int) -> bool:
        """Check whether a campaign has already successfully sent to this group."""
        with self._db.connection() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM sending_history
                WHERE campaign_id = ? AND group_id = ? AND status = 'SENT'
                LIMIT 1
                """,
                (campaign_id, group_id),
            ).fetchone()
        return row is not None

    def list_history(
        self,
        campaign_id: Optional[int] = None,
        status: str = "ALL",
        search_text: str = "",
    ) -> list[SendingRecord]:
        clauses: list[str] = []
        params: list[object] = []

        if campaign_id is not None:
            clauses.append("campaign_id = ?")
            params.append(campaign_id)
        if status.strip() and status.strip().upper() != "ALL":
            clauses.append("status = ?")
            params.append(status.strip().upper())
        if search_text.strip():
            like = f"%{search_text.strip()}%"
            clauses.append("(group_name LIKE ? OR detail LIKE ? OR IFNULL(error_code, '') LIKE ?)")
            params.extend([like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT id, campaign_id, account_id, group_id, status,
                   error_code, detail, sent_at, group_name, tg_message_id
            FROM sending_history
            {where_sql}
            ORDER BY id DESC
        """
        with self._db.connection() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_sending_record(r) for r in rows]

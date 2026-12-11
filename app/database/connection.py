"""SQLite connection management and schema initialization."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.core.exceptions import DatabaseError

logger = logging.getLogger("freight_intelligence.database")

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS telegram_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    phone_masked TEXT NOT NULL,
    session_name TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'disconnected',
    flood_wait_until TEXT,
    last_connected_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS telegram_groups (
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
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (account_id) REFERENCES telegram_accounts(id) ON DELETE CASCADE,
    UNIQUE(account_id, tg_group_id)
);

CREATE TABLE IF NOT EXISTS freight_rates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    vehicle_type TEXT NOT NULL,
    cargo_type TEXT NOT NULL,
    weight_tons REAL NOT NULL DEFAULT 0.0,
    volume_m3 REAL NOT NULL DEFAULT 0.0,
    price REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    rate_date TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS message_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL DEFAULT 'general',
    body TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    account_id INTEGER,
    template_id INTEGER,
    status TEXT NOT NULL DEFAULT 'draft',
    daily_limit INTEGER NOT NULL DEFAULT 30,
    interval_seconds INTEGER NOT NULL DEFAULT 120,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (account_id) REFERENCES telegram_accounts(id) ON DELETE SET NULL,
    FOREIGN KEY (template_id) REFERENCES message_templates(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS campaign_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER NOT NULL,
    schedule_type TEXT NOT NULL DEFAULT 'daily',
    cron_or_time TEXT NOT NULL,
    next_run_at TEXT,
    is_enabled INTEGER NOT NULL DEFAULT 0,
    last_run_at TEXT,
    FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sending_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER,
    account_id INTEGER,
    group_id INTEGER,
    status TEXT NOT NULL,
    error_code TEXT,
    detail TEXT NOT NULL DEFAULT '',
    sent_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE SET NULL,
    FOREIGN KEY (account_id) REFERENCES telegram_accounts(id) ON DELETE SET NULL,
    FOREIGN KEY (group_id) REFERENCES telegram_groups(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    module TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'INFO',
    message TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_freight_rates_date ON freight_rates(rate_date);
CREATE INDEX IF NOT EXISTS idx_freight_rates_route ON freight_rates(origin, destination);
CREATE INDEX IF NOT EXISTS idx_sending_history_sent_at ON sending_history(sent_at);
CREATE INDEX IF NOT EXISTS idx_activity_logs_created_at ON activity_logs(created_at);
"""


class DatabaseManager:
    """Manages SQLite connections and schema initialization."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a configured SQLite connection with automatic commit/rollback."""
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(self.db_path, timeout=15.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            yield conn
            conn.commit()
        except sqlite3.Error as exc:
            if conn is not None:
                conn.rollback()
            logger.exception("SQLite error on %s", self.db_path)
            raise DatabaseError(f"Database operation failed: {exc}") from exc
        finally:
            if conn is not None:
                conn.close()

    def _migrate_freight_rates(self, conn: sqlite3.Connection) -> None:
        """Safely add Phase 2 columns to freight_rates without deleting existing records."""
        existing = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(freight_rates)").fetchall()
        }
        migrations: tuple[tuple[str, str], ...] = (
            ("origin_country", "TEXT NOT NULL DEFAULT ''"),
            ("origin_region", "TEXT NOT NULL DEFAULT ''"),
            ("origin_city", "TEXT NOT NULL DEFAULT ''"),
            ("destination_country", "TEXT NOT NULL DEFAULT ''"),
            ("destination_region", "TEXT NOT NULL DEFAULT ''"),
            ("destination_city", "TEXT NOT NULL DEFAULT ''"),
            ("price_per_ton", "REAL NOT NULL DEFAULT 0.0"),
        )
        for col_name, col_def in migrations:
            if col_name not in existing:
                conn.execute(f"ALTER TABLE freight_rates ADD COLUMN {col_name} {col_def};")
                logger.info("Migrated freight_rates: added column %s", col_name)

        # Backfill price_per_ton for any pre-existing records where it was not yet computed
        conn.execute(
            """
            UPDATE freight_rates
            SET price_per_ton = ROUND(price / weight_tons, 2)
            WHERE price_per_ton = 0.0 AND weight_tons > 0 AND price > 0
            """
        )

    def _migrate_telegram_tables(self, conn: sqlite3.Connection) -> None:
        """Safely add Phase 3 columns to telegram_accounts and telegram_groups."""
        acc_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(telegram_accounts)").fetchall()
        }
        acc_migrations: tuple[tuple[str, str], ...] = (
            ("tg_user_id", "INTEGER"),
            ("username", "TEXT NOT NULL DEFAULT ''"),
            ("full_name", "TEXT NOT NULL DEFAULT ''"),
            ("last_sync_at", "TEXT"),
            ("last_error", "TEXT NOT NULL DEFAULT ''"),
        )
        for col_name, col_def in acc_migrations:
            if col_name not in acc_cols:
                conn.execute(f"ALTER TABLE telegram_accounts ADD COLUMN {col_name} {col_def};")
                logger.info("Migrated telegram_accounts: added column %s", col_name)

        grp_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(telegram_groups)").fetchall()
        }
        grp_migrations: tuple[tuple[str, str], ...] = (
            ("notes", "TEXT NOT NULL DEFAULT ''"),
            ("invite_link", "TEXT NOT NULL DEFAULT ''"),
            ("is_selected", "INTEGER NOT NULL DEFAULT 0"),
            ("permits_promotional", "INTEGER NOT NULL DEFAULT 0"),
        )
        for col_name, col_def in grp_migrations:
            if col_name not in grp_cols:
                conn.execute(f"ALTER TABLE telegram_groups ADD COLUMN {col_name} {col_def};")
                logger.info("Migrated telegram_groups: added column %s", col_name)

        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tg_groups_selected_title ON telegram_groups(is_selected, title);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tg_groups_account ON telegram_groups(account_id);"
        )

    def _migrate_campaign_tables(self, conn: sqlite3.Connection) -> None:
        """Safely add Phase 4 columns and campaign_groups table."""
        tpl_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(message_templates)").fetchall()
        }
        if "description" not in tpl_cols:
            conn.execute("ALTER TABLE message_templates ADD COLUMN description TEXT NOT NULL DEFAULT '';")
            logger.info("Migrated message_templates: added column description")

        camp_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(campaigns)").fetchall()
        }
        camp_migrations: tuple[tuple[str, str], ...] = (
            ("last_executed_at", "TEXT"),
            ("payload_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("requires_manual_review", "INTEGER NOT NULL DEFAULT 0"),
            ("pause_reason", "TEXT NOT NULL DEFAULT ''"),
        )
        for col_name, col_def in camp_migrations:
            if col_name not in camp_cols:
                conn.execute(f"ALTER TABLE campaigns ADD COLUMN {col_name} {col_def};")
                logger.info("Migrated campaigns: added column %s", col_name)

        hist_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(sending_history)").fetchall()
        }
        hist_migrations: tuple[tuple[str, str], ...] = (
            ("group_name", "TEXT NOT NULL DEFAULT ''"),
            ("tg_message_id", "INTEGER"),
        )
        for col_name, col_def in hist_migrations:
            if col_name not in hist_cols:
                conn.execute(f"ALTER TABLE sending_history ADD COLUMN {col_name} {col_def};")
                logger.info("Migrated sending_history: added column %s", col_name)

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS campaign_groups (
                campaign_id INTEGER NOT NULL,
                group_id INTEGER NOT NULL,
                is_excluded INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (campaign_id, group_id),
                FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE,
                FOREIGN KEY (group_id) REFERENCES telegram_groups(id) ON DELETE CASCADE
            );
            """
        )

    def _migrate_scheduler_tables(self, conn: sqlite3.Connection) -> None:
        """Safely add Phase 5 columns to campaign_schedules."""
        sched_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(campaign_schedules)").fetchall()
        }
        migrations: tuple[tuple[str, str], ...] = (
            ("start_date", "TEXT NOT NULL DEFAULT ''"),
            ("end_date", "TEXT NOT NULL DEFAULT ''"),
            ("daily_start_time", "TEXT NOT NULL DEFAULT '09:00'"),
            ("daily_end_time", "TEXT NOT NULL DEFAULT '18:00'"),
            ("weekdays", "TEXT NOT NULL DEFAULT '0,1,2,3,4'"),
            ("interval_minutes", "INTEGER NOT NULL DEFAULT 30"),
            ("timezone", "TEXT NOT NULL DEFAULT 'Asia/Tashkent'"),
            ("status", "TEXT NOT NULL DEFAULT 'ACTIVE'"),
            ("is_running", "INTEGER NOT NULL DEFAULT 0"),
        )
        for col_name, col_def in migrations:
            if col_name not in sched_cols:
                conn.execute(f"ALTER TABLE campaign_schedules ADD COLUMN {col_name} {col_def};")
                logger.info("Migrated campaign_schedules: added column %s", col_name)

        # Recover any stale running flags from an unexpected shutdown
        conn.execute("UPDATE campaign_schedules SET is_running = 0 WHERE is_running = 1;")

    def _migrate_board_tables(self, conn: sqlite3.Connection) -> None:
        """Create board_synced_cargos table for MMSH Board integration."""
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS board_synced_cargos (
                board_cargo_id TEXT PRIMARY KEY,
                code TEXT NOT NULL,
                origin TEXT NOT NULL,
                destination TEXT NOT NULL,
                cargo_type TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                truck_type TEXT NOT NULL,
                weight TEXT NOT NULL DEFAULT '',
                volume TEXT NOT NULL DEFAULT '',
                price TEXT NOT NULL DEFAULT '',
                loading_date TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'NEW',
                is_selected INTEGER NOT NULL DEFAULT 0,
                campaign_id INTEGER,
                fetched_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE SET NULL
            );
            """
        )
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(board_synced_cargos);").fetchall()
        }
        if "is_selected" not in cols:
            conn.execute(
                "ALTER TABLE board_synced_cargos ADD COLUMN is_selected INTEGER NOT NULL DEFAULT 0;"
            )
            logger.info("Migrated board_synced_cargos: added column is_selected")

    def initialize(self) -> None:
        """Create tables and indexes if they do not exist, apply migrations, and record startup."""
        try:
            with self.connection() as conn:
                conn.executescript(SCHEMA_SQL)
                self._migrate_freight_rates(conn)
                self._migrate_telegram_tables(conn)
                self._migrate_campaign_tables(conn)
                self._migrate_scheduler_tables(conn)
                self._migrate_board_tables(conn)
                conn.execute(
                    """
                    INSERT INTO activity_logs (module, level, message)
                    VALUES (?, ?, ?)
                    """,
                    ("System", "INFO", "Database schema verified and initialized."),
                )
            logger.info("SQLite database initialized at %s", self.db_path)
        except DatabaseError:
            raise
        except Exception as exc:
            raise DatabaseError(f"Failed to initialize database: {exc}") from exc

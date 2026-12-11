"""SQLite repository for MMSH Board synchronized cargos."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

from app.database.connection import DatabaseManager
from app.integrations.mmsh_board_client import BoardCargo


@dataclass(slots=True)
class SyncedBoardCargo:
    board_cargo_id: str
    code: str
    origin: str
    destination: str
    cargo_type: str
    description: str
    truck_type: str
    weight: str
    volume: str
    price: str
    loading_date: str
    phone: str
    notes: str
    status: str
    campaign_id: Optional[int]
    fetched_at: Optional[str]
    is_selected: bool = False


def _row_to_synced(row: sqlite3.Row) -> SyncedBoardCargo:
    return SyncedBoardCargo(
        board_cargo_id=str(row["board_cargo_id"]),
        code=str(row["code"]),
        origin=str(row["origin"]),
        destination=str(row["destination"]),
        cargo_type=str(row["cargo_type"]),
        description=str(row["description"]),
        truck_type=str(row["truck_type"]),
        weight=str(row["weight"]),
        volume=str(row["volume"]),
        price=str(row["price"]),
        loading_date=str(row["loading_date"]),
        phone=str(row["phone"]),
        notes=str(row["notes"]),
        status=str(row["status"]),
        campaign_id=int(row["campaign_id"]) if row["campaign_id"] is not None else None,
        fetched_at=str(row["fetched_at"]) if row["fetched_at"] else None,
        is_selected=bool(row["is_selected"]) if "is_selected" in row.keys() else False,
    )


class BoardRepository:
    """Data access for board_synced_cargos."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def upsert_cargos(self, cargos: list[BoardCargo]) -> int:
        new_count = 0
        with self._db.connection() as conn:
            for c in cargos:
                if not c.board_cargo_id:
                    continue
                exists = conn.execute(
                    "SELECT 1 FROM board_synced_cargos WHERE board_cargo_id = ?",
                    (c.board_cargo_id,),
                ).fetchone()
                if exists is None:
                    new_count += 1
                conn.execute(
                    """
                    INSERT INTO board_synced_cargos (
                        board_cargo_id, code, origin, destination, cargo_type,
                        description, truck_type, weight, volume, price,
                        loading_date, phone, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(board_cargo_id) DO UPDATE SET
                        code = excluded.code,
                        origin = excluded.origin,
                        destination = excluded.destination,
                        cargo_type = excluded.cargo_type,
                        description = excluded.description,
                        truck_type = excluded.truck_type,
                        weight = excluded.weight,
                        volume = excluded.volume,
                        price = excluded.price,
                        loading_date = excluded.loading_date,
                        phone = excluded.phone,
                        notes = excluded.notes
                    """,
                    (
                        c.board_cargo_id,
                        c.code,
                        c.origin,
                        c.destination,
                        c.cargo_type,
                        c.description,
                        c.truck_type,
                        c.weight,
                        c.volume,
                        c.price,
                        c.loading_date,
                        c.phone,
                        c.notes,
                    ),
                )
        return new_count

    def list_cargos(self, status: str = "ALL") -> list[SyncedBoardCargo]:
        with self._db.connection() as conn:
            if status.strip().upper() != "ALL":
                rows = conn.execute(
                    "SELECT * FROM board_synced_cargos WHERE status = ? ORDER BY fetched_at DESC, code DESC",
                    (status.strip().upper(),),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM board_synced_cargos ORDER BY fetched_at DESC, code DESC"
                ).fetchall()
        return [_row_to_synced(r) for r in rows]

    def get_cargo(self, board_cargo_id: str) -> Optional[SyncedBoardCargo]:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM board_synced_cargos WHERE board_cargo_id = ?",
                (board_cargo_id,),
            ).fetchone()
        return _row_to_synced(row) if row is not None else None

    def link_campaign(self, board_cargo_id: str, campaign_id: int, status: str = "CAMPAIGN_CREATED") -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE board_synced_cargos SET campaign_id = ?, status = ? WHERE board_cargo_id = ?",
                (campaign_id, status, board_cargo_id),
            )

    def set_selected(self, board_cargo_id: str, selected: bool) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE board_synced_cargos SET is_selected = ? WHERE board_cargo_id = ?",
                (1 if selected else 0, board_cargo_id),
            )

    def set_many_selected(self, board_cargo_ids: list[str], selected: bool) -> None:
        if not board_cargo_ids:
            return
        val = 1 if selected else 0
        with self._db.connection() as conn:
            conn.executemany(
                "UPDATE board_synced_cargos SET is_selected = ? WHERE board_cargo_id = ?",
                [(val, cid) for cid in board_cargo_ids],
            )

    def list_selected_cargos(self) -> list[SyncedBoardCargo]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM board_synced_cargos WHERE is_selected = 1 ORDER BY fetched_at DESC, code DESC"
            ).fetchall()
        return [_row_to_synced(r) for r in rows]

    def set_status(self, board_cargo_id: str, status: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE board_synced_cargos SET status = ? WHERE board_cargo_id = ?",
                (status, board_cargo_id),
            )

"""SQLite repository for Freight Rate CRUD and filtering."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

from app.database.connection import DatabaseManager
from app.database.models import FreightRate


@dataclass(slots=True)
class FreightRateFilter:
    """Filter criteria for querying freight rates."""

    search_text: str = ""
    origin: str = ""
    destination: str = ""
    vehicle_type: str = ""
    cargo_type: str = ""
    currency: str = ""
    date_from: str = ""
    date_to: str = ""
    min_weight: Optional[float] = None
    max_weight: Optional[float] = None


def _row_to_freight_rate(row: sqlite3.Row) -> FreightRate:
    return FreightRate(
        id=int(row["id"]),
        origin=str(row["origin"]),
        destination=str(row["destination"]),
        vehicle_type=str(row["vehicle_type"]),
        cargo_type=str(row["cargo_type"]),
        weight_tons=float(row["weight_tons"]),
        volume_m3=float(row["volume_m3"]),
        price=float(row["price"]),
        currency=str(row["currency"]),
        rate_date=str(row["rate_date"]),
        source=str(row["source"]),
        notes=str(row["notes"]),
        created_at=str(row["created_at"]) if row["created_at"] is not None else None,
        origin_country=str(row["origin_country"]),
        origin_region=str(row["origin_region"]),
        origin_city=str(row["origin_city"]),
        destination_country=str(row["destination_country"]),
        destination_region=str(row["destination_region"]),
        destination_city=str(row["destination_city"]),
        price_per_ton=float(row["price_per_ton"]),
    )


_SELECT_COLS = """
    id, origin, destination, vehicle_type, cargo_type,
    weight_tons, volume_m3, price, currency, rate_date,
    source, notes, created_at,
    origin_country, origin_region, origin_city,
    destination_country, destination_region, destination_city,
    price_per_ton
"""


class FreightRateRepository:
    """Data access layer for freight_rates table."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def create(self, rate: FreightRate) -> FreightRate:
        with self._db.connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO freight_rates (
                    origin, destination, vehicle_type, cargo_type,
                    weight_tons, volume_m3, price, currency, rate_date,
                    source, notes,
                    origin_country, origin_region, origin_city,
                    destination_country, destination_region, destination_city,
                    price_per_ton
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rate.origin,
                    rate.destination,
                    rate.vehicle_type,
                    rate.cargo_type,
                    rate.weight_tons,
                    rate.volume_m3,
                    rate.price,
                    rate.currency,
                    rate.rate_date,
                    rate.source,
                    rate.notes,
                    rate.origin_country,
                    rate.origin_region,
                    rate.origin_city,
                    rate.destination_country,
                    rate.destination_region,
                    rate.destination_city,
                    rate.price_per_ton,
                ),
            )
            new_id = int(cursor.lastrowid)
            row = conn.execute(
                f"SELECT {_SELECT_COLS} FROM freight_rates WHERE id = ?",
                (new_id,),
            ).fetchone()
        return _row_to_freight_rate(row)

    def update(self, rate: FreightRate) -> FreightRate:
        if rate.id is None:
            raise ValueError("Cannot update FreightRate without an id.")
        with self._db.connection() as conn:
            conn.execute(
                """
                UPDATE freight_rates
                SET origin = ?, destination = ?, vehicle_type = ?, cargo_type = ?,
                    weight_tons = ?, volume_m3 = ?, price = ?, currency = ?, rate_date = ?,
                    source = ?, notes = ?,
                    origin_country = ?, origin_region = ?, origin_city = ?,
                    destination_country = ?, destination_region = ?, destination_city = ?,
                    price_per_ton = ?
                WHERE id = ?
                """,
                (
                    rate.origin,
                    rate.destination,
                    rate.vehicle_type,
                    rate.cargo_type,
                    rate.weight_tons,
                    rate.volume_m3,
                    rate.price,
                    rate.currency,
                    rate.rate_date,
                    rate.source,
                    rate.notes,
                    rate.origin_country,
                    rate.origin_region,
                    rate.origin_city,
                    rate.destination_country,
                    rate.destination_region,
                    rate.destination_city,
                    rate.price_per_ton,
                    rate.id,
                ),
            )
            row = conn.execute(
                f"SELECT {_SELECT_COLS} FROM freight_rates WHERE id = ?",
                (rate.id,),
            ).fetchone()
        if row is None:
            raise ValueError(f"FreightRate id={rate.id} not found.")
        return _row_to_freight_rate(row)

    def delete(self, rate_id: int) -> bool:
        with self._db.connection() as conn:
            cursor = conn.execute("DELETE FROM freight_rates WHERE id = ?", (rate_id,))
            return cursor.rowcount > 0

    def get_by_id(self, rate_id: int) -> Optional[FreightRate]:
        with self._db.connection() as conn:
            row = conn.execute(
                f"SELECT {_SELECT_COLS} FROM freight_rates WHERE id = ?",
                (rate_id,),
            ).fetchone()
        return _row_to_freight_rate(row) if row is not None else None

    def list_filtered(self, filters: FreightRateFilter | None = None) -> list[FreightRate]:
        f = filters or FreightRateFilter()
        clauses: list[str] = []
        params: list[object] = []

        if f.search_text.strip():
            like = f"%{f.search_text.strip()}%"
            clauses.append(
                "(origin LIKE ? OR destination LIKE ? OR cargo_type LIKE ? "
                "OR source LIKE ? OR notes LIKE ?)"
            )
            params.extend([like, like, like, like, like])

        if f.origin.strip():
            clauses.append("origin LIKE ?")
            params.append(f"%{f.origin.strip()}%")

        if f.destination.strip():
            clauses.append("destination LIKE ?")
            params.append(f"%{f.destination.strip()}%")

        if f.vehicle_type.strip() and f.vehicle_type.strip().upper() != "ALL":
            clauses.append("vehicle_type = ?")
            params.append(f.vehicle_type.strip().upper())

        if f.cargo_type.strip():
            clauses.append("cargo_type LIKE ?")
            params.append(f"%{f.cargo_type.strip()}%")

        if f.currency.strip() and f.currency.strip().upper() != "ALL":
            clauses.append("currency = ?")
            params.append(f.currency.strip().upper())

        if f.date_from.strip():
            clauses.append("rate_date >= ?")
            params.append(f.date_from.strip())

        if f.date_to.strip():
            clauses.append("rate_date <= ?")
            params.append(f.date_to.strip())

        if f.min_weight is not None:
            clauses.append("weight_tons >= ?")
            params.append(float(f.min_weight))

        if f.max_weight is not None:
            clauses.append("weight_tons <= ?")
            params.append(float(f.max_weight))

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT {_SELECT_COLS}
            FROM freight_rates
            {where_sql}
            ORDER BY rate_date DESC, id DESC
        """
        with self._db.connection() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_freight_rate(row) for row in rows]

    def get_distinct_values(self) -> dict[str, list[str]]:
        with self._db.connection() as conn:
            origins = [
                str(r[0])
                for r in conn.execute(
                    "SELECT DISTINCT origin FROM freight_rates WHERE origin != '' ORDER BY origin"
                ).fetchall()
            ]
            destinations = [
                str(r[0])
                for r in conn.execute(
                    "SELECT DISTINCT destination FROM freight_rates WHERE destination != '' ORDER BY destination"
                ).fetchall()
            ]
            cargos = [
                str(r[0])
                for r in conn.execute(
                    "SELECT DISTINCT cargo_type FROM freight_rates WHERE cargo_type != '' ORDER BY cargo_type"
                ).fetchall()
            ]
        return {
            "origins": origins,
            "destinations": destinations,
            "cargo_types": cargos,
        }

    def log_activity(self, module: str, level: str, message: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "INSERT INTO activity_logs (module, level, message) VALUES (?, ?, ?)",
                (module, level, message),
            )

"""Business logic, validation, and analytics for the Freight Price Analyzer."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from statistics import median
from typing import Optional

from app.core.exceptions import AppError
from app.database.connection import DatabaseManager
from app.database.freight_repository import FreightRateFilter, FreightRateRepository
from app.database.models import FreightRate

VEHICLE_TYPES: tuple[str, ...] = (
    "TENT",
    "REFRIGERATOR",
    "MEGA",
    "CONTAINER",
    "ISOTHERM",
)

CURRENCIES: tuple[str, ...] = (
    "USD",
    "EUR",
    "RUB",
    "UZS",
    "KZT",
    "CNY",
    "TRY",
)


class FreightValidationError(AppError):
    """Raised when freight rate input fails validation."""


@dataclass(slots=True)
class FreightAnalyticsSummary:
    count: int
    avg_price: float
    median_price: float
    min_price: float
    max_price: float
    avg_price_per_ton: float
    price_change_pct: Optional[float]
    currency_label: str


@dataclass(slots=True)
class VehicleComparisonItem:
    vehicle_type: str
    count: int
    avg_price: float
    median_price: float
    min_price: float
    max_price: float
    avg_price_per_ton: float


@dataclass(slots=True)
class RouteComparisonItem:
    route: str
    origin: str
    destination: str
    count: int
    avg_price: float
    min_price: float
    max_price: float
    avg_price_per_ton: float


def format_location(city: str, region: str, country: str) -> str:
    parts = [p.strip() for p in (city, region, country) if p and p.strip()]
    return ", ".join(parts)


def validate_and_build_rate(
    *,
    origin_country: str,
    origin_region: str,
    origin_city: str,
    destination_country: str,
    destination_region: str,
    destination_city: str,
    vehicle_type: str,
    cargo_type: str,
    weight_tons: float,
    volume_m3: float,
    price: float,
    currency: str,
    rate_date: str,
    source: str = "manual",
    notes: str = "",
    rate_id: Optional[int] = None,
) -> FreightRate:
    """Validate freight rate inputs and return a normalized FreightRate."""
    o_country = origin_country.strip()
    o_region = origin_region.strip()
    o_city = origin_city.strip()
    d_country = destination_country.strip()
    d_region = destination_region.strip()
    d_city = destination_city.strip()

    if not o_country or not o_city:
        raise FreightValidationError("Origin country and origin city are required.")
    if not d_country or not d_city:
        raise FreightValidationError("Destination country and destination city are required.")

    v_type = vehicle_type.strip().upper()
    if v_type not in VEHICLE_TYPES:
        raise FreightValidationError(
            f"Invalid vehicle type '{vehicle_type}'. Allowed: {', '.join(VEHICLE_TYPES)}."
        )

    c_type = cargo_type.strip()
    if not c_type:
        raise FreightValidationError("Cargo type is required.")

    curr = currency.strip().upper()
    if curr not in CURRENCIES:
        raise FreightValidationError(
            f"Invalid currency '{currency}'. Allowed: {', '.join(CURRENCIES)}."
        )

    if price is None or price <= 0:
        raise FreightValidationError("Price must be greater than zero.")
    if weight_tons is None or weight_tons < 0:
        raise FreightValidationError("Weight cannot be negative.")
    if volume_m3 is None or volume_m3 < 0:
        raise FreightValidationError("Volume cannot be negative.")

    clean_date = rate_date.strip()
    try:
        date.fromisoformat(clean_date)
    except ValueError as exc:
        raise FreightValidationError(
            "Loading date must be a valid ISO date (YYYY-MM-DD)."
        ) from exc

    clean_source = source.strip() or "manual"
    price_per_ton = round(float(price) / float(weight_tons), 2) if weight_tons > 0 else 0.0

    return FreightRate(
        id=rate_id,
        origin=format_location(o_city, o_region, o_country),
        destination=format_location(d_city, d_region, d_country),
        vehicle_type=v_type,
        cargo_type=c_type,
        weight_tons=round(float(weight_tons), 3),
        volume_m3=round(float(volume_m3), 3),
        price=round(float(price), 2),
        currency=curr,
        rate_date=clean_date,
        source=clean_source,
        notes=notes.strip(),
        origin_country=o_country,
        origin_region=o_region,
        origin_city=o_city,
        destination_country=d_country,
        destination_region=d_region,
        destination_city=d_city,
        price_per_ton=price_per_ton,
    )


class FreightPriceService:
    """Service layer for Freight Price Analyzer CRUD, analytics, and route comparisons."""

    def __init__(self, db: DatabaseManager) -> None:
        self._repo = FreightRateRepository(db)

    def create_rate(self, **kwargs) -> FreightRate:
        rate = validate_and_build_rate(**kwargs)
        created = self._repo.create(rate)
        self._repo.log_activity(
            "Freight Price Analyzer",
            "INFO",
            f"Added rate #{created.id}: {created.origin} -> {created.destination} ({created.price:,.2f} {created.currency})",
        )
        return created

    def update_rate(self, rate_id: int, **kwargs) -> FreightRate:
        rate = validate_and_build_rate(rate_id=rate_id, **kwargs)
        updated = self._repo.update(rate)
        self._repo.log_activity(
            "Freight Price Analyzer",
            "INFO",
            f"Updated rate #{updated.id}: {updated.origin} -> {updated.destination}",
        )
        return updated

    def delete_rate(self, rate_id: int) -> bool:
        deleted = self._repo.delete(rate_id)
        if deleted:
            self._repo.log_activity(
                "Freight Price Analyzer",
                "INFO",
                f"Deleted freight rate #{rate_id}",
            )
        return deleted

    def get_rate(self, rate_id: int) -> Optional[FreightRate]:
        return self._repo.get_by_id(rate_id)

    def list_rates(self, filters: FreightRateFilter | None = None) -> list[FreightRate]:
        return self._repo.list_filtered(filters)

    def get_filter_options(self) -> dict[str, list[str]]:
        return self._repo.get_distinct_values()

    @staticmethod
    def compute_summary(rates: list[FreightRate]) -> FreightAnalyticsSummary:
        if not rates:
            return FreightAnalyticsSummary(
                count=0,
                avg_price=0.0,
                median_price=0.0,
                min_price=0.0,
                max_price=0.0,
                avg_price_per_ton=0.0,
                price_change_pct=None,
                currency_label="N/A",
            )

        prices = [r.price for r in rates]
        per_ton_vals = [
            (r.price_per_ton if r.price_per_ton > 0 else (r.price / r.weight_tons))
            for r in rates
            if r.weight_tons > 0
        ]
        currencies = sorted({r.currency for r in rates})
        currency_label = currencies[0] if len(currencies) == 1 else f"Mixed ({len(currencies)})"

        # Price change over time: compare earliest date average vs latest date average
        by_date: dict[str, list[float]] = defaultdict(list)
        for r in rates:
            by_date[r.rate_date].append(r.price)
        sorted_dates = sorted(by_date.keys())
        change_pct: Optional[float] = None
        if len(sorted_dates) >= 2:
            first_avg = sum(by_date[sorted_dates[0]]) / len(by_date[sorted_dates[0]])
            last_avg = sum(by_date[sorted_dates[-1]]) / len(by_date[sorted_dates[-1]])
            if first_avg > 0:
                change_pct = round(((last_avg - first_avg) / first_avg) * 100.0, 2)

        return FreightAnalyticsSummary(
            count=len(rates),
            avg_price=round(sum(prices) / len(prices), 2),
            median_price=round(float(median(prices)), 2),
            min_price=round(min(prices), 2),
            max_price=round(max(prices), 2),
            avg_price_per_ton=(
                round(sum(per_ton_vals) / len(per_ton_vals), 2) if per_ton_vals else 0.0
            ),
            price_change_pct=change_pct,
            currency_label=currency_label,
        )

    @staticmethod
    def compute_historical_series(rates: list[FreightRate]) -> list[tuple[str, float]]:
        if not rates:
            return []
        grouped: dict[str, list[float]] = defaultdict(list)
        for r in rates:
            grouped[r.rate_date].append(r.price)
        return [
            (d, round(sum(vals) / len(vals), 2))
            for d, vals in sorted(grouped.items(), key=lambda kv: kv[0])
        ]

    @staticmethod
    def compute_monthly_trend(rates: list[FreightRate]) -> list[tuple[str, float]]:
        if not rates:
            return []
        grouped: dict[str, list[float]] = defaultdict(list)
        for r in rates:
            month_key = r.rate_date[:7] if len(r.rate_date) >= 7 else r.rate_date
            grouped[month_key].append(r.price)
        return [
            (m, round(sum(vals) / len(vals), 2))
            for m, vals in sorted(grouped.items(), key=lambda kv: kv[0])
        ]

    @staticmethod
    def compute_vehicle_comparison(rates: list[FreightRate]) -> list[VehicleComparisonItem]:
        grouped: dict[str, list[FreightRate]] = defaultdict(list)
        for r in rates:
            grouped[r.vehicle_type].append(r)

        items: list[VehicleComparisonItem] = []
        for v_type in VEHICLE_TYPES:
            bucket = grouped.get(v_type, [])
            if not bucket:
                items.append(
                    VehicleComparisonItem(
                        vehicle_type=v_type,
                        count=0,
                        avg_price=0.0,
                        median_price=0.0,
                        min_price=0.0,
                        max_price=0.0,
                        avg_price_per_ton=0.0,
                    )
                )
                continue
            prices = [r.price for r in bucket]
            per_tons = [
                (r.price_per_ton if r.price_per_ton > 0 else (r.price / r.weight_tons))
                for r in bucket
                if r.weight_tons > 0
            ]
            items.append(
                VehicleComparisonItem(
                    vehicle_type=v_type,
                    count=len(bucket),
                    avg_price=round(sum(prices) / len(prices), 2),
                    median_price=round(float(median(prices)), 2),
                    min_price=round(min(prices), 2),
                    max_price=round(max(prices), 2),
                    avg_price_per_ton=(
                        round(sum(per_tons) / len(per_tons), 2) if per_tons else 0.0
                    ),
                )
            )
        return items

    @staticmethod
    def compute_route_comparison(
        rates: list[FreightRate], limit: int = 10
    ) -> list[RouteComparisonItem]:
        if not rates:
            return []
        grouped: dict[tuple[str, str], list[FreightRate]] = defaultdict(list)
        for r in rates:
            grouped[(r.origin, r.destination)].append(r)

        items: list[RouteComparisonItem] = []
        for (origin, dest), bucket in grouped.items():
            prices = [r.price for r in bucket]
            per_tons = [
                (r.price_per_ton if r.price_per_ton > 0 else (r.price / r.weight_tons))
                for r in bucket
                if r.weight_tons > 0
            ]
            items.append(
                RouteComparisonItem(
                    route=f"{origin} → {dest}",
                    origin=origin,
                    destination=dest,
                    count=len(bucket),
                    avg_price=round(sum(prices) / len(prices), 2),
                    min_price=round(min(prices), 2),
                    max_price=round(max(prices), 2),
                    avg_price_per_ton=(
                        round(sum(per_tons) / len(per_tons), 2) if per_tons else 0.0
                    ),
                )
            )
        items.sort(key=lambda x: (-x.count, -x.avg_price))
        return items[:limit]

    def analyze_route(
        self,
        rates: list[FreightRate],
        origin_query: str,
        destination_query: str,
    ) -> tuple[FreightAnalyticsSummary, list[VehicleComparisonItem], list[tuple[str, float]]]:
        o_q = origin_query.strip().lower()
        d_q = destination_query.strip().lower()
        matched = [
            r
            for r in rates
            if (not o_q or o_q in r.origin.lower())
            and (not d_q or d_q in r.destination.lower())
        ]
        return (
            self.compute_summary(matched),
            self.compute_vehicle_comparison(matched),
            self.compute_historical_series(matched),
        )

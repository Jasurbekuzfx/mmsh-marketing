"""Automated tests for Freight Price Analyzer (Phase 2)."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from app.database.connection import DatabaseManager
from app.database.freight_repository import FreightRateFilter
from app.services.excel_export_service import export_freight_report_xlsx
from app.services.freight_service import (
    CURRENCIES,
    VEHICLE_TYPES,
    FreightPriceService,
    FreightValidationError,
)


@pytest.fixture()
def db_and_service(tmp_path: Path) -> tuple[DatabaseManager, FreightPriceService]:
    db_path = tmp_path / "test_freight.db"
    db = DatabaseManager(db_path)
    db.initialize()
    return db, FreightPriceService(db)


def _sample_kwargs(**overrides):
    base = dict(
        origin_country="Uzbekistan",
        origin_region="Tashkent Region",
        origin_city="Tashkent",
        destination_country="Kazakhstan",
        destination_region="Almaty Region",
        destination_city="Almaty",
        vehicle_type="TENT",
        cargo_type="Textiles",
        weight_tons=20.0,
        volume_m3=82.0,
        price=2000.0,
        currency="USD",
        rate_date="2026-10-01",
        source="manual",
        notes="Standard corridor",
    )
    base.update(overrides)
    return base


def test_empty_database_handled_gracefully(db_and_service) -> None:
    _db, service = db_and_service
    rates = service.list_rates()
    assert rates == []

    summary = service.compute_summary(rates)
    assert summary.count == 0
    assert summary.avg_price == 0.0
    assert summary.median_price == 0.0
    assert summary.min_price == 0.0
    assert summary.max_price == 0.0
    assert summary.avg_price_per_ton == 0.0
    assert summary.price_change_pct is None
    assert summary.currency_label == "N/A"

    assert service.compute_historical_series(rates) == []
    assert service.compute_monthly_trend(rates) == []
    v_stats = service.compute_vehicle_comparison(rates)
    assert len(v_stats) == len(VEHICLE_TYPES)
    assert all(v.count == 0 for v in v_stats)
    assert service.compute_route_comparison(rates) == []


def test_add_edit_and_delete_freight_rate(db_and_service) -> None:
    _db, service = db_and_service
    created = service.create_rate(**_sample_kwargs())
    assert created.id is not None
    assert created.origin == "Tashkent, Tashkent Region, Uzbekistan"
    assert created.destination == "Almaty, Almaty Region, Kazakhstan"
    assert created.price_per_ton == 100.0
    assert created.created_at is not None

    updated = service.update_rate(
        created.id,
        **_sample_kwargs(price=2400.0, weight_tons=24.0, vehicle_type="REFRIGERATOR"),
    )
    assert updated.id == created.id
    assert updated.price == 2400.0
    assert updated.price_per_ton == 100.0
    assert updated.vehicle_type == "REFRIGERATOR"

    assert service.delete_rate(created.id) is True
    assert service.get_rate(created.id) is None


def test_filtering_all_criteria(db_and_service) -> None:
    _db, service = db_and_service
    service.create_rate(**_sample_kwargs(price=1800.0, weight_tons=18.0, rate_date="2026-09-10", vehicle_type="TENT", cargo_type="Textiles", currency="USD"))
    service.create_rate(**_sample_kwargs(origin_city="Samarkand", origin_region="Samarkand", price=2500.0, weight_tons=22.0, rate_date="2026-10-15", vehicle_type="REFRIGERATOR", cargo_type="Fruit", currency="EUR"))
    service.create_rate(**_sample_kwargs(destination_city="Astana", destination_region="Akmola", price=3100.0, weight_tons=25.0, rate_date="2026-11-05", vehicle_type="MEGA", cargo_type="Machinery", currency="USD"))

    assert len(service.list_rates(FreightRateFilter(origin="Samarkand"))) == 1
    assert len(service.list_rates(FreightRateFilter(destination="Astana"))) == 1
    assert len(service.list_rates(FreightRateFilter(vehicle_type="REFRIGERATOR"))) == 1
    assert len(service.list_rates(FreightRateFilter(cargo_type="Machinery"))) == 1
    assert len(service.list_rates(FreightRateFilter(currency="EUR"))) == 1
    assert len(service.list_rates(FreightRateFilter(date_from="2026-10-01", date_to="2026-10-31"))) == 1
    assert len(service.list_rates(FreightRateFilter(min_weight=20.0, max_weight=23.0))) == 1
    assert len(service.list_rates(FreightRateFilter(search_text="Fruit"))) == 1


def test_statistical_calculations_and_route_analysis(db_and_service) -> None:
    _db, service = db_and_service
    service.create_rate(**_sample_kwargs(price=1000.0, weight_tons=10.0, rate_date="2026-09-01", vehicle_type="TENT"))
    service.create_rate(**_sample_kwargs(price=1500.0, weight_tons=15.0, rate_date="2026-09-15", vehicle_type="MEGA"))
    service.create_rate(**_sample_kwargs(price=2000.0, weight_tons=20.0, rate_date="2026-10-01", vehicle_type="TENT"))

    rates = service.list_rates()
    summary = service.compute_summary(rates)
    assert summary.count == 3
    assert summary.avg_price == 1500.0
    assert summary.median_price == 1500.0
    assert summary.min_price == 1000.0
    assert summary.max_price == 2000.0
    assert summary.avg_price_per_ton == 100.0
    # 1000 -> 2000 = +100.0%
    assert summary.price_change_pct == 100.0

    monthly = service.compute_monthly_trend(rates)
    assert monthly == [("2026-09", 1250.0), ("2026-10", 2000.0)]

    r_summary, r_vehicles, r_hist = service.analyze_route(rates, "Tashkent", "Almaty")
    assert r_summary.count == 3
    assert len(r_hist) == 3
    tent_stats = next(v for v in r_vehicles if v.vehicle_type == "TENT")
    assert tent_stats.count == 2
    assert tent_stats.avg_price == 1500.0


def test_currency_handling_and_invalid_inputs(db_and_service) -> None:
    _db, service = db_and_service

    # All supported currencies should succeed
    for curr in CURRENCIES:
        r = service.create_rate(**_sample_kwargs(currency=curr))
        assert r.currency == curr

    rates = service.list_rates()
    summary = service.compute_summary(rates)
    assert summary.currency_label == f"Mixed ({len(CURRENCIES)})"

    # Invalid inputs
    with pytest.raises(FreightValidationError):
        service.create_rate(**_sample_kwargs(price=-100.0))
    with pytest.raises(FreightValidationError):
        service.create_rate(**_sample_kwargs(price=0.0))
    with pytest.raises(FreightValidationError):
        service.create_rate(**_sample_kwargs(weight_tons=-5.0))
    with pytest.raises(FreightValidationError):
        service.create_rate(**_sample_kwargs(volume_m3=-1.0))
    with pytest.raises(FreightValidationError):
        service.create_rate(**_sample_kwargs(currency="BTC"))
    with pytest.raises(FreightValidationError):
        service.create_rate(**_sample_kwargs(vehicle_type="TRUCK"))
    with pytest.raises(FreightValidationError):
        service.create_rate(**_sample_kwargs(origin_city=""))
    with pytest.raises(FreightValidationError):
        service.create_rate(**_sample_kwargs(cargo_type=""))
    with pytest.raises(FreightValidationError):
        service.create_rate(**_sample_kwargs(rate_date="2026-99-99"))


def test_excel_export_populated_and_empty(db_and_service, tmp_path: Path) -> None:
    _db, service = db_and_service

    # Empty export should not crash
    empty_xlsx = tmp_path / "empty.xlsx"
    export_freight_report_xlsx(
        output_path=empty_xlsx,
        rates=[],
        summary=service.compute_summary([]),
        vehicle_stats=service.compute_vehicle_comparison([]),
        route_stats=[],
    )
    assert empty_xlsx.exists()

    # Populated export
    service.create_rate(**_sample_kwargs(price=2200.0, weight_tons=20.0))
    rates = service.list_rates()
    pop_xlsx = tmp_path / "report.xlsx"
    export_freight_report_xlsx(
        output_path=pop_xlsx,
        rates=rates,
        summary=service.compute_summary(rates),
        vehicle_stats=service.compute_vehicle_comparison(rates),
        route_stats=service.compute_route_comparison(rates),
    )
    wb = openpyxl.load_workbook(pop_xlsx)
    assert "Summary & Analytics" in wb.sheetnames
    assert "Freight Rates" in wb.sheetnames
    ws_data = wb["Freight Rates"]
    assert ws_data.max_row == 2
    assert ws_data.cell(row=2, column=12).value == 2200.0
    assert ws_data.cell(row=2, column=13).value == "USD"

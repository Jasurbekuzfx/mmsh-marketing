"""Excel export service using openpyxl for Freight Price Analyzer."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.database.models import FreightRate
from app.services.freight_service import (
    FreightAnalyticsSummary,
    RouteComparisonItem,
    VehicleComparisonItem,
)


def export_freight_report_xlsx(
    output_path: Path,
    rates: list[FreightRate],
    summary: FreightAnalyticsSummary,
    vehicle_stats: list[VehicleComparisonItem],
    route_stats: list[RouteComparisonItem],
) -> Path:
    """Export filtered freight rate records and analytics to an Excel workbook."""
    wb = Workbook()

    header_fill = PatternFill(start_color="4C1D95", end_color="4C1D95", fill_type="solid")
    sub_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=14, bold=True, color="4C1D95")
    section_font = Font(name="Calibri", size=12, bold=True, color="0F172A")
    bold_font = Font(name="Calibri", size=11, bold=True, color="0F172A")
    thin_side = Side(border_style="thin", color="CBD5E1")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # Sheet 1: Summary & Analytics
    ws_sum = wb.active
    ws_sum.title = "Summary & Analytics"

    ws_sum["A1"] = "FREIGHT INTELLIGENCE PRO — FREIGHT PRICE ANALYSIS REPORT"
    ws_sum["A1"].font = title_font

    ws_sum["A3"] = "Key Metrics"
    ws_sum["A3"].font = section_font

    kpi_rows = [
        ("Recorded Shipments", summary.count),
        ("Currency Scope", summary.currency_label),
        ("Average Price", summary.avg_price),
        ("Median Price", summary.median_price),
        ("Minimum Price", summary.min_price),
        ("Maximum Price", summary.max_price),
        ("Average Price / Ton", summary.avg_price_per_ton),
        (
            "Price Change Over Time (%)",
            f"{summary.price_change_pct:+.2f}%" if summary.price_change_pct is not None else "N/A",
        ),
    ]
    for idx, (label, val) in enumerate(kpi_rows, start=4):
        c_lbl = ws_sum.cell(row=idx, column=1, value=label)
        c_val = ws_sum.cell(row=idx, column=2, value=val)
        c_lbl.font = bold_font
        c_lbl.border = cell_border
        c_val.border = cell_border
        if isinstance(val, float):
            c_val.number_format = "#,##0.00"

    # Vehicle Comparison table
    v_start = 14
    ws_sum.cell(row=v_start - 1, column=1, value="Vehicle Type Comparison").font = section_font
    v_headers = ["Vehicle Type", "Records", "Avg Price", "Median Price", "Min Price", "Max Price", "Avg Price / Ton"]
    for col_idx, h in enumerate(v_headers, start=1):
        cell = ws_sum.cell(row=v_start, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = sub_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = cell_border

    for offset, item in enumerate(vehicle_stats, start=1):
        r_num = v_start + offset
        vals = [
            item.vehicle_type,
            item.count,
            item.avg_price,
            item.median_price,
            item.min_price,
            item.max_price,
            item.avg_price_per_ton,
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_sum.cell(row=r_num, column=col_idx, value=val)
            c.border = cell_border
            if col_idx >= 3:
                c.number_format = "#,##0.00"

    # Route Comparison table
    r_start = v_start + len(vehicle_stats) + 3
    ws_sum.cell(row=r_start - 1, column=1, value="Top Routes Comparison").font = section_font
    r_headers = ["Route", "Records", "Avg Price", "Min Price", "Max Price", "Avg Price / Ton"]
    for col_idx, h in enumerate(r_headers, start=1):
        cell = ws_sum.cell(row=r_start, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = sub_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = cell_border

    for offset, item in enumerate(route_stats, start=1):
        r_num = r_start + offset
        vals = [
            item.route,
            item.count,
            item.avg_price,
            item.min_price,
            item.max_price,
            item.avg_price_per_ton,
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_sum.cell(row=r_num, column=col_idx, value=val)
            c.border = cell_border
            if col_idx >= 3:
                c.number_format = "#,##0.00"

    _autosize_columns(ws_sum)

    # Sheet 2: Freight Rates
    ws_data = wb.create_sheet(title="Freight Rates")
    data_headers = [
        "ID",
        "Origin Country",
        "Origin Region",
        "Origin City",
        "Destination Country",
        "Destination Region",
        "Destination City",
        "Vehicle Type",
        "Cargo Type",
        "Weight (t)",
        "Volume (m3)",
        "Price",
        "Currency",
        "Price / Ton",
        "Loading Date",
        "Source",
        "Notes",
        "Created At",
    ]
    for col_idx, h in enumerate(data_headers, start=1):
        cell = ws_data.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = cell_border

    for row_idx, r in enumerate(rates, start=2):
        row_vals = [
            r.id,
            r.origin_country or r.origin,
            r.origin_region,
            r.origin_city,
            r.destination_country or r.destination,
            r.destination_region,
            r.destination_city,
            r.vehicle_type,
            r.cargo_type,
            r.weight_tons,
            r.volume_m3,
            r.price,
            r.currency,
            r.price_per_ton,
            r.rate_date,
            r.source,
            r.notes,
            r.created_at or "",
        ]
        for col_idx, val in enumerate(row_vals, start=1):
            c = ws_data.cell(row=row_idx, column=col_idx, value=val)
            c.border = cell_border
            if row_idx % 2 == 1:
                c.fill = zebra_fill
            if col_idx in (10, 11, 12, 14):
                c.number_format = "#,##0.00"

    ws_data.freeze_panes = "A2"
    if rates:
        ws_data.auto_filter.ref = f"A1:{get_column_letter(len(data_headers))}{len(rates) + 1}"
    _autosize_columns(ws_data)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    return output_path


def _autosize_columns(ws) -> None:
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val_str = str(cell.value or "")
            if len(val_str) > max_len:
                max_len = len(val_str)
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 46)


def export_analytics_report_xlsx(output_path: Path, report) -> Path:
    """Export multi-worksheet Analytics & Reports workbook (Summary, Campaign Stats, Group Stats, History)."""
    wb = Workbook()
    header_fill = PatternFill(start_color="4C1D95", end_color="4C1D95", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=14, bold=True, color="4C1D95")
    bold_font = Font(name="Calibri", size=11, bold=True, color="0F172A")
    thin_side = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # Sheet 1: Summary
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum["A1"] = "FREIGHT INTELLIGENCE PRO — ANALYTICS & REPORTS"
    ws_sum["A1"].font = title_font

    kpis = [
        ("Total Campaigns", report.total_campaigns),
        ("Active Campaigns", report.active_campaigns),
        ("Completed Campaigns", report.completed_campaigns),
        ("Total Sent Messages", report.total_sent),
        ("Failed Messages", report.total_failed),
        ("Skipped Messages", report.total_skipped),
        ("Success Rate (%)", report.success_rate),
    ]
    for idx, (label, val) in enumerate(kpis, start=3):
        c1 = ws_sum.cell(row=idx, column=1, value=label)
        c2 = ws_sum.cell(row=idx, column=2, value=val)
        c1.font = bold_font
        c1.border = border
        c2.border = border
    _autosize_columns(ws_sum)

    # Sheet 2: Campaign Statistics
    ws_camp = wb.create_sheet("Campaign Statistics")
    c_headers = ["Campaign ID", "Campaign Name", "Status", "Sent", "Failed", "Skipped"]
    for col_idx, h in enumerate(c_headers, start=1):
        cell = ws_camp.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = border
    for r_idx, row in enumerate(report.campaign_performance, start=2):
        for c_idx, val in enumerate(
            [row.campaign_id, row.campaign_name, row.status, row.sent, row.failed, row.skipped],
            start=1,
        ):
            c = ws_camp.cell(row=r_idx, column=c_idx, value=val)
            c.border = border
    ws_camp.freeze_panes = "A2"
    _autosize_columns(ws_camp)

    # Sheet 3: Group Statistics
    ws_grp = wb.create_sheet("Group Statistics")
    g_headers = ["Group ID", "Group Name", "Sent", "Failed", "Skipped"]
    for col_idx, h in enumerate(g_headers, start=1):
        cell = ws_grp.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = border
    for r_idx, row in enumerate(report.group_performance, start=2):
        for c_idx, val in enumerate(
            [row.group_id, row.group_name, row.sent, row.failed, row.skipped],
            start=1,
        ):
            c = ws_grp.cell(row=r_idx, column=c_idx, value=val)
            c.border = border
    ws_grp.freeze_panes = "A2"
    _autosize_columns(ws_grp)

    # Sheet 4: Sending History
    ws_hist = wb.create_sheet("Sending History")
    h_headers = ["ID", "Campaign ID", "Group ID", "Group Name", "Account ID", "Message ID", "Timestamp", "Status", "Error / Detail"]
    for col_idx, h in enumerate(h_headers, start=1):
        cell = ws_hist.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = border
    for r_idx, rec in enumerate(report.filtered_history, start=2):
        err_text = f"[{rec.error_code}] {rec.detail}" if rec.error_code else rec.detail
        for c_idx, val in enumerate(
            [
                rec.id,
                rec.campaign_id,
                rec.group_id,
                rec.group_name,
                rec.account_id,
                rec.tg_message_id,
                rec.sent_at,
                rec.status,
                err_text,
            ],
            start=1,
        ):
            c = ws_hist.cell(row=r_idx, column=c_idx, value=val)
            c.border = border
    ws_hist.freeze_panes = "A2"
    _autosize_columns(ws_hist)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    return output_path

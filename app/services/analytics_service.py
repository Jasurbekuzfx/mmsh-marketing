"""Analytics & Reports service aggregating campaign, group, sending, and freight metrics."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

from app.database.connection import DatabaseManager
from app.database.models import SendingRecord


@dataclass(slots=True)
class AnalyticsFilter:
    date_from: str = ""
    date_to: str = ""
    account_id: Optional[int] = None
    campaign_id: Optional[int] = None
    group_id: Optional[int] = None
    status: str = "ALL"


@dataclass(slots=True)
class CampaignPerformanceRow:
    campaign_id: int
    campaign_name: str
    status: str
    sent: int
    failed: int
    skipped: int


@dataclass(slots=True)
class GroupPerformanceRow:
    group_id: int
    group_name: str
    sent: int
    failed: int
    skipped: int


@dataclass(slots=True)
class AnalyticsReport:
    total_campaigns: int
    active_campaigns: int
    completed_campaigns: int
    total_sent: int
    total_failed: int
    total_skipped: int
    success_rate: float
    daily_activity: list[tuple[str, int]]
    monthly_performance: list[tuple[str, int]]
    campaign_performance: list[CampaignPerformanceRow]
    group_performance: list[GroupPerformanceRow]
    freight_price_trends: list[tuple[str, float]]
    filtered_history: list[SendingRecord]


class AnalyticsService:
    """Computes operational analytics and report datasets from SQLite."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def generate_report(self, filters: AnalyticsFilter | None = None) -> AnalyticsReport:
        f = filters or AnalyticsFilter()

        with self._db.connection() as conn:
            # Campaign counts
            camp_rows = conn.execute("SELECT id, name, status FROM campaigns").fetchall()
            total_campaigns = len(camp_rows)
            active_campaigns = sum(1 for r in camp_rows if str(r["status"]).upper() in ("RUNNING", "ACTIVE"))
            completed_campaigns = sum(1 for r in camp_rows if str(r["status"]).upper() == "COMPLETED")
            camp_map = {int(r["id"]): (str(r["name"]), str(r["status"])) for r in camp_rows}

            # Filtered sending_history
            clauses: list[str] = []
            params: list[object] = []
            if f.date_from.strip():
                clauses.append("substr(sent_at, 1, 10) >= ?")
                params.append(f.date_from.strip())
            if f.date_to.strip():
                clauses.append("substr(sent_at, 1, 10) <= ?")
                params.append(f.date_to.strip())
            if f.account_id is not None:
                clauses.append("account_id = ?")
                params.append(int(f.account_id))
            if f.campaign_id is not None:
                clauses.append("campaign_id = ?")
                params.append(int(f.campaign_id))
            if f.group_id is not None:
                clauses.append("group_id = ?")
                params.append(int(f.group_id))
            if f.status.strip() and f.status.strip().upper() != "ALL":
                clauses.append("status = ?")
                params.append(f.status.strip().upper())

            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            hist_rows = conn.execute(
                f"""
                SELECT id, campaign_id, account_id, group_id, group_name,
                       tg_message_id, status, error_code, detail, sent_at
                FROM sending_history
                {where_sql}
                ORDER BY sent_at DESC, id DESC
                """,
                params,
            ).fetchall()

            # Freight price trends
            fr_clauses: list[str] = []
            fr_params: list[object] = []
            if f.date_from.strip():
                fr_clauses.append("rate_date >= ?")
                fr_params.append(f.date_from.strip())
            if f.date_to.strip():
                fr_clauses.append("rate_date <= ?")
                fr_params.append(f.date_to.strip())
            fr_where = f"WHERE {' AND '.join(fr_clauses)}" if fr_clauses else ""
            fr_rows = conn.execute(
                f"""
                SELECT rate_date, AVG(price) AS avg_price
                FROM freight_rates
                {fr_where}
                GROUP BY rate_date
                ORDER BY rate_date ASC
                """,
                fr_params,
            ).fetchall()

        history: list[SendingRecord] = []
        total_sent = 0
        total_failed = 0
        total_skipped = 0

        daily_sent: dict[str, int] = defaultdict(int)
        monthly_sent: dict[str, int] = defaultdict(int)
        camp_counts: dict[int, dict[str, int]] = defaultdict(lambda: {"SENT": 0, "FAILED": 0, "SKIPPED": 0})
        grp_counts: dict[tuple[int, str], dict[str, int]] = defaultdict(
            lambda: {"SENT": 0, "FAILED": 0, "SKIPPED": 0}
        )

        for r in hist_rows:
            st = str(r["status"]).upper()
            sent_at = str(r["sent_at"] or "")
            day_key = sent_at[:10] if len(sent_at) >= 10 else "unknown"
            month_key = sent_at[:7] if len(sent_at) >= 7 else "unknown"

            rec = SendingRecord(
                id=int(r["id"]),
                campaign_id=int(r["campaign_id"]) if r["campaign_id"] is not None else None,
                account_id=int(r["account_id"]) if r["account_id"] is not None else None,
                group_id=int(r["group_id"]) if r["group_id"] is not None else None,
                status=st,
                error_code=str(r["error_code"]) if r["error_code"] else None,
                detail=str(r["detail"] or ""),
                sent_at=sent_at,
                group_name=str(r["group_name"] or ""),
                tg_message_id=int(r["tg_message_id"]) if r["tg_message_id"] is not None else None,
            )
            history.append(rec)

            if st == "SENT":
                total_sent += 1
                daily_sent[day_key] += 1
                monthly_sent[month_key] += 1
            elif st == "FAILED":
                total_failed += 1
            elif st == "SKIPPED":
                total_skipped += 1

            if rec.campaign_id is not None and st in ("SENT", "FAILED", "SKIPPED"):
                camp_counts[rec.campaign_id][st] += 1
            if rec.group_id is not None and st in ("SENT", "FAILED", "SKIPPED"):
                grp_counts[(rec.group_id, rec.group_name or f"Group #{rec.group_id}")][st] += 1

        denom = total_sent + total_failed
        success_rate = round((total_sent / denom) * 100.0, 2) if denom > 0 else 0.0

        camp_perf = [
            CampaignPerformanceRow(
                campaign_id=cid,
                campaign_name=camp_map.get(cid, (f"Campaign #{cid}", "UNKNOWN"))[0],
                status=camp_map.get(cid, ("", "UNKNOWN"))[1],
                sent=cnts["SENT"],
                failed=cnts["FAILED"],
                skipped=cnts["SKIPPED"],
            )
            for cid, cnts in sorted(camp_counts.items(), key=lambda kv: -kv[1]["SENT"])
        ]

        grp_perf = [
            GroupPerformanceRow(
                group_id=gid,
                group_name=gname,
                sent=cnts["SENT"],
                failed=cnts["FAILED"],
                skipped=cnts["SKIPPED"],
            )
            for (gid, gname), cnts in sorted(grp_counts.items(), key=lambda kv: -kv[1]["SENT"])
        ]

        return AnalyticsReport(
            total_campaigns=total_campaigns,
            active_campaigns=active_campaigns,
            completed_campaigns=completed_campaigns,
            total_sent=total_sent,
            total_failed=total_failed,
            total_skipped=total_skipped,
            success_rate=success_rate,
            daily_activity=sorted(daily_sent.items(), key=lambda kv: kv[0]),
            monthly_performance=sorted(monthly_sent.items(), key=lambda kv: kv[0]),
            campaign_performance=camp_perf,
            group_performance=grp_perf,
            freight_price_trends=[(str(r["rate_date"]), round(float(r["avg_price"]), 2)) for r in fr_rows],
            filtered_history=history,
        )

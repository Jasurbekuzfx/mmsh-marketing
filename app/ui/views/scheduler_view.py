"""Campaign Scheduler view with Asia/Tashkent timezone and background worker."""

from __future__ import annotations

import os
import threading
from typing import Optional

from PySide6.QtCore import QDate, Qt, QThread, QTime, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from app.core.config import AppConfig
from app.database.models import CampaignSchedule
from app.services.campaign_service import CampaignService
from app.services.scheduler_service import (
    DEFAULT_TIMEZONE,
    SUPPORTED_INTERVALS,
    ScheduleValidationError,
    SchedulerService,
    parse_weekdays,
)

_WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class _SchedulerWorker(QThread):
    completed = Signal(object)
    failed = Signal(object)

    def __init__(
        self,
        service: SchedulerService,
        stop_event: threading.Event,
        api_id: Optional[int],
        api_hash: Optional[str],
    ) -> None:
        super().__init__()
        self._service = service
        self._stop_event = stop_event
        self._api_id = api_id
        self._api_hash = api_hash

    def run(self) -> None:
        try:
            executed = self._service.run_due_schedules(
                stop_event=self._stop_event,
                api_id=self._api_id,
                api_hash=self._api_hash,
            )
            self.completed.emit(executed)
        except Exception as exc:
            self.failed.emit(exc)


class ScheduleDialog(QDialog):
    """Create or edit a campaign schedule."""

    def __init__(
        self,
        scheduler_service: SchedulerService,
        campaign_service: CampaignService,
        default_tz: str = DEFAULT_TIMEZONE,
        existing: Optional[CampaignSchedule] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._scheduler = scheduler_service
        self._campaigns = campaign_service
        self._existing = existing
        self._saved: Optional[CampaignSchedule] = None

        self.setWindowTitle("Edit Schedule" if existing else "New Campaign Schedule")
        self.setMinimumWidth(540)
        self._build_ui(default_tz)
        if existing is not None:
            self._populate(existing)

    @property
    def saved_schedule(self) -> Optional[CampaignSchedule]:
        return self._saved

    def _build_ui(self, default_tz: str) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self._camp_combo = QComboBox()
        for c in self._campaigns.list_campaigns():
            self._camp_combo.addItem(f"#{c.id} — {c.name} [{c.status}]", c.id)

        self._start_date = QDateEdit(QDate.currentDate())
        self._start_date.setCalendarPopup(True)
        self._start_date.setDisplayFormat("yyyy-MM-dd")

        self._end_date = QDateEdit(QDate.currentDate().addMonths(1))
        self._end_date.setCalendarPopup(True)
        self._end_date.setDisplayFormat("yyyy-MM-dd")

        self._start_time = QTimeEdit(QTime(9, 0))
        self._start_time.setDisplayFormat("HH:mm")

        self._end_time = QTimeEdit(QTime(18, 0))
        self._end_time.setDisplayFormat("HH:mm")

        wd_row = QHBoxLayout()
        self._wd_checks: list[QCheckBox] = []
        for idx, name in enumerate(_WEEKDAY_LABELS):
            chk = QCheckBox(name)
            chk.setChecked(idx < 5)
            self._wd_checks.append(chk)
            wd_row.addWidget(chk)

        self._interval_combo = QComboBox()
        self._interval_combo.setEditable(True)
        for iv in SUPPORTED_INTERVALS:
            self._interval_combo.addItem(f"{iv}", iv)
        self._interval_combo.setCurrentText("30")

        self._tz_combo = QComboBox()
        self._tz_combo.setEditable(True)
        self._tz_combo.addItems(["Asia/Tashkent", "UTC", "Europe/Moscow", "Asia/Almaty"])
        self._tz_combo.setCurrentText(default_tz or DEFAULT_TIMEZONE)

        self._enabled_chk = QCheckBox("Schedule Enabled")
        self._enabled_chk.setChecked(True)

        form.addRow("Campaign *", self._camp_combo)
        form.addRow("Start Date *", self._start_date)
        form.addRow("End Date *", self._end_date)
        form.addRow("Daily Start Time *", self._start_time)
        form.addRow("Daily End Time *", self._end_time)
        form.addRow("Weekdays *", wd_row)
        form.addRow("Interval (minutes) *", self._interval_combo)
        form.addRow("Timezone *", self._tz_combo)
        form.addRow("", self._enabled_chk)
        root.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("SecondaryButton")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save Schedule")
        save.setObjectName("PrimaryButton")
        save.clicked.connect(self._on_save)
        btns.addWidget(cancel)
        btns.addWidget(save)
        root.addLayout(btns)

    def _populate(self, s: CampaignSchedule) -> None:
        idx = self._camp_combo.findData(s.campaign_id)
        if idx >= 0:
            self._camp_combo.setCurrentIndex(idx)
        if s.start_date:
            d = QDate.fromString(s.start_date, "yyyy-MM-dd")
            if d.isValid():
                self._start_date.setDate(d)
        if s.end_date:
            d = QDate.fromString(s.end_date, "yyyy-MM-dd")
            if d.isValid():
                self._end_date.setDate(d)
        st = QTime.fromString(s.daily_start_time, "HH:mm")
        if st.isValid():
            self._start_time.setTime(st)
        et = QTime.fromString(s.daily_end_time, "HH:mm")
        if et.isValid():
            self._end_time.setTime(et)

        active_wds = parse_weekdays(s.weekdays)
        for idx_w, chk in enumerate(self._wd_checks):
            chk.setChecked(idx_w in active_wds)

        self._interval_combo.setCurrentText(str(s.interval_minutes))
        self._tz_combo.setCurrentText(s.timezone)
        self._enabled_chk.setChecked(s.is_enabled)

    def _on_save(self) -> None:
        cid = self._camp_combo.currentData()
        if cid is None:
            QMessageBox.warning(self, "Validation", "Create a campaign first.")
            return
        wds = ",".join(str(i) for i, chk in enumerate(self._wd_checks) if chk.isChecked())
        try:
            iv = int(self._interval_combo.currentText().strip())
        except ValueError:
            QMessageBox.warning(self, "Validation", "Interval must be a positive integer (minutes).")
            return

        try:
            if self._existing is None:
                self._saved = self._scheduler.create_schedule(
                    campaign_id=int(cid),
                    start_date=self._start_date.date().toString("yyyy-MM-dd"),
                    end_date=self._end_date.date().toString("yyyy-MM-dd"),
                    daily_start_time=self._start_time.time().toString("HH:mm"),
                    daily_end_time=self._end_time.time().toString("HH:mm"),
                    weekdays=wds,
                    interval_minutes=iv,
                    timezone_name=self._tz_combo.currentText().strip(),
                    is_enabled=self._enabled_chk.isChecked(),
                )
            else:
                self._saved = self._scheduler.update_schedule(
                    self._existing.id,
                    campaign_id=int(cid),
                    start_date=self._start_date.date().toString("yyyy-MM-dd"),
                    end_date=self._end_date.date().toString("yyyy-MM-dd"),
                    daily_start_time=self._start_time.time().toString("HH:mm"),
                    daily_end_time=self._end_time.time().toString("HH:mm"),
                    weekdays=wds,
                    interval_minutes=iv,
                    timezone_name=self._tz_combo.currentText().strip(),
                    is_enabled=self._enabled_chk.isChecked(),
                )
        except ScheduleValidationError as exc:
            QMessageBox.warning(self, "Schedule Validation", str(exc))
            return
        self.accept()


class SchedulerView(QWidget):
    """Manage campaign schedules and run background polling safely."""

    def __init__(
        self,
        config: AppConfig,
        scheduler_service: SchedulerService,
        campaign_service: CampaignService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._service = scheduler_service
        self._campaigns = campaign_service
        self._stop_event = threading.Event()
        self._worker: Optional[_SchedulerWorker] = None

        self._service.recover_on_startup()
        self._build_ui()
        self.refresh()

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(15000)
        self._poll_timer.timeout.connect(self._on_poll_due)
        self._poll_timer.start()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Campaign Scheduler")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            f"Automated background dispatch windows (Default Timezone: {self._config.timezone})"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self._runner_badge = QLabel("Scheduler Active (15s poll)")
        self._runner_badge.setObjectName("BadgeAccent")
        header.addWidget(self._runner_badge)

        new_btn = QPushButton("+ New Schedule")
        new_btn.setObjectName("PrimaryButton")
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.clicked.connect(self._on_new)
        header.addWidget(new_btn)
        root.addLayout(header)

        card = QFrame()
        card.setObjectName("PanelCard")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(18, 16, 18, 16)
        c_layout.setSpacing(10)

        actions = QHBoxLayout()
        for label, slot, primary in (
            ("Edit", self._on_edit, False),
            ("Pause", self._on_pause, False),
            ("Resume", self._on_resume, False),
            ("Enable / Disable", self._on_toggle_enable, False),
            ("Delete", self._on_delete, False),
            ("Check Due Now", self._on_poll_due, True),
        ):
            btn = QPushButton(label)
            btn.setObjectName("PrimaryButton" if primary else "SecondaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(slot)
            actions.addWidget(btn)
        actions.addStretch(1)
        c_layout.addLayout(actions)

        self._table = QTableWidget(0, 9)
        self._table.setHorizontalHeaderLabels(
            [
                "ID",
                "Campaign ID",
                "Date Range",
                "Daily Window",
                "Weekdays",
                "Interval",
                "Status",
                "Next Execution",
                "Previous Execution",
            ]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setMinimumHeight(340)
        c_layout.addWidget(self._table)

        root.addWidget(card, 1)
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _selected_id(self) -> Optional[int]:
        row = self._table.currentRow()
        if row < 0:
            return None
        item = self._table.item(row, 0)
        return int(item.text()) if item and item.text().isdigit() else None

    def _on_new(self) -> None:
        dlg = ScheduleDialog(self._service, self._campaigns, self._config.timezone, parent=self)
        if dlg.exec():
            self.refresh()

    def _on_edit(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        sched = next((s for s in self._service.list_schedules() if s.id == sid), None)
        if sched is None:
            return
        dlg = ScheduleDialog(
            self._service, self._campaigns, self._config.timezone, existing=sched, parent=self
        )
        if dlg.exec():
            self.refresh()

    def _on_pause(self) -> None:
        sid = self._selected_id()
        if sid is not None:
            self._service.pause_schedule(sid)
            self.refresh()

    def _on_resume(self) -> None:
        sid = self._selected_id()
        if sid is not None:
            self._service.resume_schedule(sid)
            self.refresh()

    def _on_toggle_enable(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        sched = next((s for s in self._service.list_schedules() if s.id == sid), None)
        if sched is not None:
            self._service.set_enabled(sid, not sched.is_enabled)
            self.refresh()

    def _on_delete(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        if QMessageBox.question(self, "Delete Schedule", f"Delete schedule #{sid}?") == QMessageBox.StandardButton.Yes:
            self._service.delete_schedule(sid)
            self.refresh()

    def _on_poll_due(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        env_id = os.environ.get("TELEGRAM_API_ID", "").strip()
        api_id = int(env_id) if env_id.isdigit() else None
        api_hash = os.environ.get("TELEGRAM_API_HASH", "").strip() or None

        self._worker = _SchedulerWorker(self._service, self._stop_event, api_id, api_hash)
        self._worker.completed.connect(lambda _ids: self.refresh())
        self._worker.start()

    def refresh(self) -> None:
        schedules = self._service.list_schedules()
        self._table.setRowCount(len(schedules))
        for r_idx, s in enumerate(schedules):
            wd_names = ",".join(_WEEKDAY_LABELS[i] for i in sorted(parse_weekdays(s.weekdays)))
            vals = [
                str(s.id or ""),
                str(s.campaign_id),
                f"{s.start_date or '—'} → {s.end_date or '—'}",
                f"{s.daily_start_time}–{s.daily_end_time} ({s.timezone})",
                wd_names or "None",
                f"{s.interval_minutes} min",
                f"{s.status}{'' if s.is_enabled else ' (Disabled)'}",
                s.next_run_at or "—",
                s.last_run_at or "Never",
            ]
            for c_idx, val in enumerate(vals):
                self._table.setItem(r_idx, c_idx, QTableWidgetItem(val))

"""Main desktop application window."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import __app_name__, __version__
from app.core.config import AppConfig
from app.database.connection import DatabaseManager
from app.services.analytics_service import AnalyticsService
from app.services.board_sync_service import BoardSyncService
from app.services.campaign_service import CampaignService
from app.services.dashboard_service import DashboardService
from app.services.freight_service import FreightPriceService
from app.services.scheduler_service import SchedulerService
from app.services.settings_service import SettingsService
from app.services.telegram_service import TelegramService
from app.services.template_service import TemplateService
from app.ui.router import ModuleDescriptor, ModuleRouter
from app.ui.theme import ThemeManager, ThemePalette
from app.ui.views.about_dialog import AboutDialog
from app.ui.views.analytics_view import AnalyticsView
from app.ui.views.campaigns_view import CampaignsView
from app.ui.views.dashboard_view import DashboardView
from app.ui.views.freight_price_analyzer_view import FreightPriceAnalyzerView
from app.ui.views.group_info_view import GroupInfoView
from app.ui.views.groups_manager_view import GroupsManagerView
from app.ui.views.mmsh_board_view import MMSHBoardView
from app.ui.views.scheduler_view import SchedulerView
from app.ui.views.sending_history_view import SendingHistoryView
from app.ui.views.settings_view import SettingsView
from app.ui.views.telegram_accounts_view import TelegramAccountsView
from app.ui.views.templates_view import MessageTemplatesView
from app.ui.widgets.sidebar import NavItem, SidebarWidget


class MainWindow(QMainWindow):
    """Primary application shell for Freight Intelligence Pro."""

    def __init__(
        self,
        config: AppConfig,
        db: DatabaseManager,
        theme_manager: ThemeManager,
        settings_service: SettingsService,
    ) -> None:
        super().__init__()
        self._config = config
        self._db = db
        self._theme_manager = theme_manager
        self._settings_service = settings_service
        self._dashboard_service = DashboardService(db)
        self._freight_service = FreightPriceService(db)
        self._telegram_service = TelegramService(db, config.sessions_dir)
        self._template_service = TemplateService(db)
        self._campaign_service = CampaignService(db, config.sessions_dir)
        self._scheduler_service = SchedulerService(db, self._campaign_service)
        self._analytics_service = AnalyticsService(db)
        self._board_service = BoardSyncService(db, self._campaign_service)
        self._dashboard_view: DashboardView | None = None
        self._price_analyzer_view: FreightPriceAnalyzerView | None = None
        self._telegram_accounts_view: TelegramAccountsView | None = None
        self._groups_manager_view: GroupsManagerView | None = None
        self._group_info_view: GroupInfoView | None = None
        self._templates_view: MessageTemplatesView | None = None
        self._campaigns_view: CampaignsView | None = None
        self._history_view: SendingHistoryView | None = None
        self._scheduler_view: SchedulerView | None = None
        self._analytics_view: AnalyticsView | None = None
        self._settings_view: SettingsView | None = None
        self._board_view: MMSHBoardView | None = None

        self.setWindowTitle(__app_name__)
        self.resize(config.window_width, config.window_height)
        self.setMinimumSize(1024, 680)

        self._build_ui()
        self._register_modules()
        self._theme_manager.theme_changed.connect(self._on_theme_changed)

        # Navigate to Dashboard on launch
        self._router.navigate("dashboard")

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("CentralRoot")
        self.setCentralWidget(central)

        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        nav_items = [
            NavItem("dashboard", "Dashboard", "◈"),
            NavItem("mmsh_board", "MMSH Board (Yuklar)", "⇄"),
            NavItem("price_analyzer", "Narxlar Tahlili", "⇅"),
            NavItem("telegram_accounts", "Telegram Ulash", "⌘"),
            NavItem("groups_manager", "Guruhlar", "☰"),
            NavItem("settings", "Sozlamalar", "⚙"),
            NavItem("group_info", "Group Information", "ⓘ", advanced=True),
            NavItem("campaigns", "Advertising Campaigns", "▸", advanced=True),
            NavItem("templates", "Message Templates", "▤", advanced=True),
            NavItem("scheduler", "Scheduler", "◷", advanced=True),
            NavItem("history", "Sending History", "↺", advanced=True),
            NavItem("analytics", "Analytics && Reports", "▥", advanced=True),
        ]

        self._sidebar = SidebarWidget(
            items=nav_items,
            collapsed=self._settings_service.sidebar_collapsed,
        )
        self._sidebar.route_selected.connect(self._on_route_selected)
        self._sidebar.collapse_toggled.connect(self._settings_service.set_sidebar_collapsed)
        root_layout.addWidget(self._sidebar)

        # Right workspace area
        workspace = QWidget()
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(0)

        # Top header bar
        header = QWidget()
        header.setObjectName("TopHeader")
        header.setFixedHeight(60)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 8, 24, 8)
        header_layout.setSpacing(12)

        header_text = QVBoxLayout()
        header_text.setSpacing(1)
        self._header_title = QLabel("Dashboard")
        self._header_title.setObjectName("SectionTitle")
        self._header_subtitle = QLabel("Overview")
        self._header_subtitle.setObjectName("MutedLabel")
        header_text.addWidget(self._header_title)
        header_text.addWidget(self._header_subtitle)
        header_layout.addLayout(header_text, 1)

        db_badge = QLabel("SQLite Connected")
        db_badge.setObjectName("BadgeAccent")
        header_layout.addWidget(db_badge)

        self._theme_btn = QPushButton()
        self._theme_btn.setObjectName("SecondaryButton")
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.clicked.connect(self._toggle_theme)
        self._sync_theme_button()
        header_layout.addWidget(self._theme_btn)

        about_btn = QPushButton("About")
        about_btn.setObjectName("SecondaryButton")
        about_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        about_btn.clicked.connect(self._show_about)
        header_layout.addWidget(about_btn)

        workspace_layout.addWidget(header)

        # Stacked content router
        self._stack = QStackedWidget()
        workspace_layout.addWidget(self._stack, 1)
        root_layout.addWidget(workspace, 1)

        self._router = ModuleRouter(self._stack, self)
        self._router.route_changed.connect(self._on_route_changed)

        # Status bar
        status_bar = self.statusBar()
        status_bar.showMessage(f"Ready  •  Database: {self._config.db_path}")

    def _register_modules(self) -> None:
        self._router.register(
            ModuleDescriptor(
                key="dashboard",
                title="Dashboard",
                icon_text="◈",
                subtitle="Operational KPIs, rate trends, and local SQLite diagnostics",
                factory=self._create_dashboard_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="telegram_accounts",
                title="Telegram Accounts",
                icon_text="⌘",
                subtitle="Official Telethon authorization & session status",
                factory=self._create_telegram_accounts_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="groups_manager",
                title="Groups Manager",
                icon_text="☰",
                subtitle="Organize authorized Telegram logistics groups and permissions",
                factory=self._create_groups_manager_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="group_info",
                title="Group Information",
                icon_text="ⓘ",
                subtitle="Detailed group metadata, permissions, and slow-mode constraints",
                factory=self._create_group_info_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="price_analyzer",
                title="Freight Price Analyzer",
                icon_text="⇅",
                subtitle="Analyze routes, vehicle types, cargo rates, and Excel exports",
                factory=self._create_price_analyzer_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="mmsh_board",
                title="MMSH Board Sync",
                icon_text="⇄",
                subtitle="Pull active loads from MMSH Board and distribute via Telegram",
                factory=self._create_board_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="campaigns",
                title="Advertising Campaigns",
                icon_text="▸",
                subtitle="Rate-limited logistics announcements for authorized groups",
                factory=self._create_campaigns_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="templates",
                title="Message Templates",
                icon_text="▤",
                subtitle="Reusable structured freight & capacity announcement templates",
                factory=self._create_templates_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="scheduler",
                title="Scheduler",
                icon_text="◷",
                subtitle="Controlled campaign timing and cooldown enforcement",
                factory=self._create_scheduler_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="history",
                title="Sending History",
                icon_text="↺",
                subtitle="Audit trail of sent messages, statuses, and API responses",
                factory=self._create_history_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="analytics",
                title="Analytics & Reports",
                icon_text="▥",
                subtitle="Cross-module operational reporting and Excel exports",
                factory=self._create_analytics_view,
            )
        )
        self._router.register(
            ModuleDescriptor(
                key="settings",
                title="Security & Settings",
                icon_text="⚙",
                subtitle="Theme preferences, local storage paths, and API safety limits",
                factory=self._create_settings_view,
            )
        )

    def _create_dashboard_view(self) -> QWidget:
        view = DashboardView(
            self._dashboard_service,
            config=self._config,
            board_service=self._board_service,
            telegram_service=self._telegram_service,
            template_service=self._template_service,
            campaign_service=self._campaign_service,
        )
        view.apply_theme(self._theme_manager.palette)
        view.open_board_requested.connect(lambda: self._router.navigate("mmsh_board"))
        self._dashboard_view = view
        return view

    def _create_price_analyzer_view(self) -> QWidget:
        view = FreightPriceAnalyzerView(
            self._freight_service,
            config=self._config,
            board_service=self._board_service,
        )
        view.apply_theme(self._theme_manager.palette)
        self._price_analyzer_view = view
        return view

    def _create_telegram_accounts_view(self) -> QWidget:
        view = TelegramAccountsView(self._telegram_service)
        view.groups_synced.connect(self._on_groups_synced)
        self._telegram_accounts_view = view
        return view

    def _create_groups_manager_view(self) -> QWidget:
        view = GroupsManagerView(self._telegram_service)
        view.view_group_requested.connect(self._open_group_info)
        self._groups_manager_view = view
        return view

    def _create_group_info_view(self) -> QWidget:
        view = GroupInfoView(self._telegram_service)
        self._group_info_view = view
        return view

    def _create_templates_view(self) -> QWidget:
        view = MessageTemplatesView(self._template_service)
        self._templates_view = view
        return view

    def _create_campaigns_view(self) -> QWidget:
        view = CampaignsView(
            self._campaign_service,
            self._telegram_service,
            self._template_service,
        )
        view.view_history_requested.connect(self._open_campaign_history)
        self._campaigns_view = view
        return view

    def _create_history_view(self) -> QWidget:
        view = SendingHistoryView(self._campaign_service)
        self._history_view = view
        return view

    def _create_scheduler_view(self) -> QWidget:
        view = SchedulerView(self._config, self._scheduler_service, self._campaign_service)
        self._scheduler_view = view
        return view

    def _create_analytics_view(self) -> QWidget:
        view = AnalyticsView(
            self._analytics_service,
            self._telegram_service,
            self._campaign_service,
        )
        view.apply_theme(self._theme_manager.palette)
        self._analytics_view = view
        return view

    def _create_settings_view(self) -> QWidget:
        view = SettingsView(self._config, self._theme_manager, self._settings_service)
        view.database_restored.connect(self._on_database_restored)
        self._settings_view = view
        return view

    def _create_board_view(self) -> QWidget:
        view = MMSHBoardView(
            self._config,
            self._board_service,
            self._telegram_service,
            self._template_service,
            self._campaign_service,
        )
        view.campaign_created.connect(lambda _cid: self._campaigns_view.refresh() if self._campaigns_view else None)
        self._board_view = view
        return view

    def _on_database_restored(self) -> None:
        self._db.initialize()
        if self._dashboard_view is not None:
            self._dashboard_view.refresh()

    def _open_campaign_history(self, campaign_id: int) -> None:
        self._router.navigate("history")
        if self._history_view is not None:
            self._history_view.filter_by_campaign(campaign_id)

    def _on_groups_synced(self) -> None:
        if self._groups_manager_view is not None:
            self._groups_manager_view.refresh()
        if self._dashboard_view is not None:
            self._dashboard_view.refresh()
        if self._board_view is not None:
            self._board_view.refresh()

    def _open_group_info(self, group_id: int) -> None:
        self._router.navigate("group_info")
        if self._group_info_view is not None:
            self._group_info_view.select_group(group_id)

    def _on_route_selected(self, key: str) -> None:
        self._router.navigate(key)

    def _on_route_changed(self, descriptor: ModuleDescriptor) -> None:
        self._sidebar.set_active_route(descriptor.key)
        self._header_title.setText(descriptor.title)
        self._header_subtitle.setText(descriptor.subtitle)
        if descriptor.key == "dashboard" and self._dashboard_view is not None:
            self._dashboard_view.refresh()
        elif descriptor.key == "price_analyzer" and self._price_analyzer_view is not None:
            self._price_analyzer_view.refresh()
        elif descriptor.key == "telegram_accounts" and self._telegram_accounts_view is not None:
            self._telegram_accounts_view.refresh()
        elif descriptor.key == "groups_manager" and self._groups_manager_view is not None:
            self._groups_manager_view.refresh()
        elif descriptor.key == "group_info" and self._group_info_view is not None:
            self._group_info_view.refresh()
        elif descriptor.key == "templates" and self._templates_view is not None:
            self._templates_view.refresh()
        elif descriptor.key == "campaigns" and self._campaigns_view is not None:
            self._campaigns_view.refresh()
        elif descriptor.key == "history" and self._history_view is not None:
            self._history_view.refresh()
        elif descriptor.key == "scheduler" and self._scheduler_view is not None:
            self._scheduler_view.refresh()
        elif descriptor.key == "analytics" and self._analytics_view is not None:
            self._analytics_view.refresh()
        elif descriptor.key == "settings" and self._settings_view is not None:
            self._settings_view.refresh()
        elif descriptor.key == "mmsh_board" and self._board_view is not None:
            self._board_view.refresh()

    def _toggle_theme(self) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            new_theme = self._theme_manager.toggle(app)
            self._settings_service.set_theme(new_theme)
            self._sync_theme_button()

    def _on_theme_changed(self, palette: ThemePalette) -> None:
        if self._dashboard_view is not None:
            self._dashboard_view.apply_theme(palette)
        if self._price_analyzer_view is not None:
            self._price_analyzer_view.apply_theme(palette)
        if self._analytics_view is not None:
            self._analytics_view.apply_theme(palette)

    def _sync_theme_button(self) -> None:
        self._theme_btn.setText(
            "☀  Light Theme" if self._theme_manager.is_dark else "☾  Dark Navy"
        )

    def _show_about(self) -> None:
        AboutDialog(self).exec()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._settings_service.save_window_size(self.width(), self.height())
        for view in (
            self._dashboard_view,
            self._board_view,
            self._campaigns_view,
            self._scheduler_view,
        ):
            if view is None:
                continue
            stop_ev = getattr(view, "_stop_event", None)
            if stop_ev is not None:
                stop_ev.set()
            timer = getattr(view, "_poll_timer", None)
            if timer is not None:
                timer.stop()
            worker = getattr(view, "_worker", None)
            if worker is not None and worker.isRunning():
                worker.wait(1500)
        super().closeEvent(event)

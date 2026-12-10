# Release Notes — FREIGHT INTELLIGENCE PRO

## v0.1.0 (Phase 1 – Phase 6 Release)

### Included Modules (All 11 Modules)
1. **Dashboard** — Live SQLite KPIs, freight price trend chart, storage diagnostics, and activity log.
2. **Telegram Accounts** — Official Telethon MTProto phone + OTP + optional 2FA authorization with Fernet-encrypted sessions at rest.
3. **Groups Manager** — Sync, search, filter, categorize, annotate, and select authorized Telegram groups.
4. **Group Information** — Read-only metadata, posting permissions, and slow-mode inspection.
5. **Freight Price Analyzer** — Full CRUD, multi-criteria filtering, route & vehicle comparison (`TENT`, `REFRIGERATOR`, `MEGA`, `CONTAINER`, `ISOTHERM`), multi-currency support (`USD`, `EUR`, `RUB`, `UZS`, `KZT`, `CNY`, `TRY`), PyQtGraph charts, and `openpyxl` Excel export.
6. **Advertising Campaigns** — Controlled, permission-checked campaign creation, preview, execution monitor, duplicate prevention, manual-review `FloodWait` pause, and Global Emergency Stop.
7. **Message Templates** — CRUD, duplication, 8 dynamic placeholders, character counter, and live preview.
8. **Scheduler** — `Asia/Tashkent` default timezone, date/time windows, weekday selection, interval runs (`10/15/30/60` min), crash/restart recovery, and non-overlapping background execution.
9. **Sending History** — Full audit log (`PENDING`, `SENT`, `FAILED`, `SKIPPED`, `PAUSED`) with filtering.
10. **Analytics & Reports** — Operational KPIs, 5 PyQtGraph charts, campaign/group performance tables, and 4-sheet Excel export.
11. **Security & Settings** — Dark Navy + Purple / Light theme switcher, timezone/currency settings, encryption & session status, log viewer, and SHA-256 + SQLite integrity-verified `.zip` backup & restore.

### Packaging & Installer
- One-folder PyInstaller spec (`FreightIntelligencePro.spec`) and optional one-file spec (`FreightIntelligencePro_OneFile.spec`).
- Multi-resolution Windows `.ico` icon (`assets/icons/freight_intelligence.ico`).
- Upgrade-safe Inno Setup 6 installer (`installer/FreightIntelligencePro.iss`) that preserves `%LOCALAPPDATA%\FreightIntelligencePro` on upgrades and prompts before deleting user data on uninstall.

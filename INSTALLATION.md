# Installation & Upgrade Guide — FREIGHT INTELLIGENCE PRO

## System Requirements

- **OS:** Windows 10 (64-bit) or Windows 11 (64-bit)
- **RAM:** 4 GB minimum (8 GB recommended)
- **Disk Space:** ~350 MB for application files + space for local SQLite data and backups
- **Prerequisites:** None — Python does **not** need to be installed when using the Windows installer or packaged distribution.

## Installing

1. Download and run `FreightIntelligencePro_Setup.exe`.
2. Choose your installation directory (default: `Program Files\FreightIntelligencePro` or per-user `LocalAppData\Programs\FreightIntelligencePro`).
3. Choose Start Menu folder and optionally check **Create a desktop shortcut**.
4. Click **Install**, then launch **FREIGHT INTELLIGENCE PRO**.

## Persistent User Data Location

All user data is stored outside the installation directory at:

```text
%LOCALAPPDATA%\FreightIntelligencePro\
├── freight_intelligence.db   # SQLite database (freight rates, accounts, groups, templates, campaigns, schedules, history)
├── config.json               # Theme, timezone (Asia/Tashkent), currency, window preferences
├── sessions\                 # Encrypted Telethon session files (*.enc) and .session.key
└── logs\                     # Rotating application logs (freight_intelligence.log)
```

## Upgrading Safely

- Run the new `FreightIntelligencePro_Setup.exe` over an existing installation.
- The installer updates application binaries only; `%LOCALAPPDATA%\FreightIntelligencePro\` is **never overwritten**.
- On first launch after an upgrade, SQLite schema migrations run automatically without deleting existing records.
- **Recommendation:** Create a `.zip` backup in **Security & Settings → Create Backup (.zip)** before upgrading.

## Uninstalling

- Run **Uninstall FREIGHT INTELLIGENCE PRO** from Start Menu or Windows Settings → Apps.
- By default, your user data in `%LOCALAPPDATA%\FreightIntelligencePro\` is **preserved**.
- During uninstallation, you will be prompted with an explicit confirmation dialog (defaulting to **No**) if you also want to delete local user data.

## Troubleshooting

- **Application won't start:** Check `%LOCALAPPDATA%\FreightIntelligencePro\logs\freight_intelligence.log` for error details.
- **Telegram connection issues:** Ensure your `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` are entered correctly and check your network/firewall.
- **Corrupted database:** Use **Security & Settings → Restore Backup (.zip)** with your most recent validated backup.

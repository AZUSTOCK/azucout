# V0.0.1

## [MAJOR] project online

### add
1. **Core Console Output (`azucout.Cout`)**: Zero-dependency structured CLI output supporting `emoji`, `text`, `terminal`, and `none` icon modes, `AZUCOUT_MODE` / `NO_COLOR` support, and immediate stdout flushing.
2. **Timers, Tables & Helpers**: Added context-manager and manual timers (`timer`, `start_timer`, `end_timer`), CJK-aligned ANSI-safe tables, size delta formatters, reminder collectors, and interactive menus.
3. **CI/CD & Version Sync**: Added `scripts/sync_version.py` and unified `AZUSTOCK/azu-workflows` release automation (`logs/` → GitHub Release → PyPI Trusted Publishing → Discord).

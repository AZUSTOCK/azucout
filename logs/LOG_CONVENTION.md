# Version Log Convention (`logs/`)

This repository follows the shared AZUSTOCK version log convention compatible with `AZUSTOCK/azu-workflows` (`reusable-log-release.yml` & `reusable-discord-release.yml`).

## 1. Directory Structure

```text
logs/
├── v0.0/
│   └── v0.0.1/
│       ├── detail.json   # Structured metadata (version, date, status, description)
│       └── update.md     # Release notes rendered on GitHub Releases & Discord
├── _template/            # Local blank template (ignored via .gitignore)
└── LOG_CONVENTION.md     # This specification
```

## 2. `detail.json` Schema

| Field | Required | Description |
| --- | --- | --- |
| `version` | Yes | Semantic version string (e.g. `0.0.1` — omit prefix for PEP 440 / PyPI compatibility). |
| `date` | Yes | Release date in `YYYY-MM-DD` format. |
| `status` | Yes | Uppercase status tag matching the Discord embed palette (e.g. `MAJOR`, `FEATURE`, `PATCH`, `HOTFIX`, `REFACTOR`). |
| `description` | Yes | Short single-line summary of the release. |
| `no_track` | Optional | Set `true` to exclude drafts/templates from version detection. |
| `hidden` | Optional | Set `true` to hide internal entries from public changelogs. |

## 3. `update.md` Format & Discord Embed Parsing

- Place the primary heading `## [STATUS] Summary` near the top. `discord_release.py` reads the first tagged heading to set the Discord embed summary and accent color.
- Supported status tags: `NEW`, `LATEST`, `MAJOR`, `HOTFIX`, `BUG`, `WIP`, `FEATURE`, `STABLE`, `UPDATED`, `PATCH`, `DEV`, `REFACTOR`, `OC`, `FANART`, `ARCHIVED`.
- Group details under `### add`, `### change / update`, `### fix`, `### refactor`, and `### remove`.

## 4. Creating a New Release

1. Copy `logs/_template/` to `logs/vX.Y/vX.Y.Z/` and remove `no_track` / `hidden` from `detail.json`.
2. Fill in `version`, `date`, `status`, `description`, and `update.md`.
3. If this is a Python package, run `python scripts/sync_version.py` so `__version__` matches `detail.json`.
4. Commit and push to `main` (or publish a GitHub Release).

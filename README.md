# azucout

A zero-dependency structured console output library for Python CLI scripts, build pipelines, and CI/CD workflows. Supports **Emoji**, **Text**, **Terminal**, and **None** output styles, CJK-aligned tables, nested tree indentation, spinners, progress bars, reminder collectors, CI-safe interactive prompts, log file mirroring, and built-in timers.

## Features

* **Zero external dependencies**: Pure Python standard library (`Python >= 3.9`), typed (`py.typed`), with automatic Windows ANSI support, `NO_COLOR` / `FORCE_COLOR` awareness, and per-instance `color` overrides.
* **Four built-in output modes**:
  * `emoji` — Visual icons for local development (default)
  * `text` — Plain bracketed labels (`[OK]`, `[WARN]`, `[ERR]`)
  * `terminal` — Minimalist ASCII terminal style (`>_`, `[+]`, `[!]`, `[x]`, `::`, `|-`) with zero emoji width drift
  * `none` — Clean output with no icon prefixes
* **Streams, log files & thread safety**: Route errors to `err_stream` (`sys.stderr`), mirror ANSI-stripped output to `log_file` (with optional timestamps), filter with `set_level()` / `set_quiet()`, and emit safely across threads (`RLock`).
* **Spinners & progress bars (`spinner` / `prange`)**: Animated spinners and nested progress bars that coordinate with `Cout` so `cout.info()` / `cout.warn()` never corrupt active progress lines.
* **Built-in timers & timing summary**: Manual (`start_timer` / `elapsed` / `end_timer`), context-manager (`with cout.timer(...)`), and one-call performance breakdown (`timer_summary()`).
* **CJK-aligned tables, panels, trees & reminders**: Automatically strips ANSI escape codes, computes East Asian full-width alignment (`table`, `panel`, `rule`, `kv`, `tree`), and supports deferred reminder flushing.
* **Standard `logging` bridge & concise tracebacks**: Route stdlib `logging` records through `CoutHandler` and render compact, highlighted stack frames via `exception()`.
* **CI-safe interactive prompts**: `menu()`, `confirm()`, and `ask()` (with validation) automatically fall back to defaults in non-TTY / CI environments.

## Installation

### From PyPI
```bash
pip install azucout
```

### Directly from GitHub
```bash
pip install "azucout @ git+https://github.com/AZUSTOCK/azucout.git@V0.0.1"
```

Or pin it in `requirements.txt`:
```text
azucout @ git+https://github.com/AZUSTOCK/azucout.git@V0.0.1
```

### Editable local install (multi-repo development)
```bash
pip install -e ../azucout
```

## Usage Examples

### 1. Basic Logging, Output Modes & Level Controls
Switch between `emoji`, `text`, `terminal`, and `none` via `Cout(mode=...)`, `cout.set_icon_mode(...)`, or the `AZUCOUT_MODE` environment variable (`AZU_ICON_MODE` is also supported as a fallback):

```python
from azucout import Cout, cout, styled

# Global singleton (defaults to "emoji", or AZUCOUT_MODE env var)
cout.info("Loading configuration...")
cout.success("All checks passed")
cout.warn("Cache miss, rebuilding...")
cout.error("Failed to read file")
cout.skip("Unchanged asset skipped")

# Pure ASCII terminal mode with explicit color & level control
term = Cout(mode="terminal", color=True)
term.set_level("INFO")      # DEBUG | INFO | WARN | ERROR
term.set_quiet(False)       # quiet=True emits ERROR only
term.stage("BUILD", "Compile frontend assets")
term.success(styled(styled("OK", "green"), "bold"))  # Nested styling supported
```

### 2. Indentation, Tree Actions & Size Deltas
```python
with term.indent():
    term.action("Bundle", "Merged 9 JS modules", context="Frontend", icon_key="stage", tree=True)
    term.size_action("Minify", "main.min.js", 470.2, 312.8, context="Assets")
    # Or compare two files directly on disk:
    # term.file_size_action("WebP", "raw.png", "out.webp", context="Media")
```

### 3. Timers & Timing Summary
```python
# Context manager (recommended)
with term.timer("Build Pipeline", "Full site generation"):
    # ... run build steps ...
    pass

# Manual multi-stage timer
term.start_timer("total")
# ... run multiple stages ...
elapsed_sec = term.end_timer("total", title="Total Elapsed", message="All stages done")

# Print a breakdown table of all recorded timers and clear history
term.timer_summary("Build Timing Summary", clear=True)
```

### 4. Aligned Tables & Reminders
```python
# CJK-aware, ANSI-safe aligned table
term.table(
    title="Build Summary",
    headers=["Module", "Status", "Time"],
    rows=[
        ["Frontend", styled("OK", "green"), "0.02s"],
        ["Media WebP", styled("SKIP", "gray"), "0.00s"],
    ],
    aligns=["left", "center", "right"],
)

# Collect reminders during a run and flush once at the end
term.collect_reminder("EXPIRED", "Tag 'NEW:2026-08-01' expired", filepath="projects/demo/detail.json")
term.flush_reminders("Maintenance Reminders")
```

### 5. Spinners & Progress Bars (Coexisting with Logs)
```python
from azucout import prange

# Animated spinner (degrades cleanly on non-TTY / CI)
with term.spinner("Syncing remote assets...", done_message="Assets synced") as sp:
    sp.update("Checking 12 files...")
    term.info("Logs emitted inside spinner will not break the animation")

# Progress bar over ranges, iterables, or generators (supports nested bars & burn=True)
for item in term.prange(["a.png", "b.png", "c.png"], title="Convert"):
    term.info(f"Processed {item}")

# Manual progress updates via context manager
with prange(3, title="Manual Steps") as bar:
    bar.update(1)
    bar.update(2)
```

### 6. Custom Streams, Log File Mirroring & CI-Safe Prompts
```python
import sys
from azucout import Cout

# Split stdout/stderr and mirror plain (ANSI-stripped) logs to a file
cli = Cout(mode="terminal", err_stream=sys.stderr, log_file="build.log", log_timestamps=True)
cli.info("Saved to both terminal and build.log")
cli.close()

# Interactive prompts (auto-return default when stdin is non-TTY / CI or interactive=False)
choice = cli.menu("Select build mode:", [("1", "Fast skip"), ("2", "Force rebuild")], default="1")
if cli.confirm("Deploy release now?", default=False):
    tag = cli.ask("Release tag", default="v0.1.0", validator=lambda s: s.startswith("v"))
```


### 7. Panels, Rules, Key-Value Lists, Trees, Exceptions & `logging` Bridge
```python
import logging
from azucout import CoutHandler, cout

# Horizontal rule, bordered panel, aligned key-value list, and nested tree
cout.rule("Release Check")
cout.panel("All 16 tests passed.\nReady for PyPI upload.", title="Status")
cout.kv({"Package": "azucout", "Python": ">=3.9", "Mode": cout.mode}, title="Metadata")
cout.tree({"azucout": {"cout.py": "core", "progress.py": "bars", "tests": ["test_azucout.py"]}}, title="Files")

# Concise highlighted exception summary
try:
    1 / 0
except ZeroDivisionError:
    cout.exception(title="Math Error")

# Bridge Python's standard logging module into azucout
logger = logging.getLogger("myapp")
logger.setLevel(logging.INFO)
logger.addHandler(CoutHandler(cout, show_logger_name=True))
logger.info("Routed through azucout!")
```

### Drop-in Re-export for Existing Projects
If an existing project imports from a local helper (e.g. `from tools.common.cout import cout`), replace that file with a one-line re-export so existing imports require zero changes:

```python
from azucout import Cout, cout, styled
```

## Development & Testing

```bash
python -m unittest discover -s tests -v
python -m azucout.cout
python scripts/sync_version.py --check
```

## Releases & PyPI Publishing

This repository uses the shared [AZUSTOCK/azu-workflows](https://github.com/AZUSTOCK/azu-workflows) pipeline in [.github/workflows/release.yml](https://github.com/AZUSTOCK/azucout/blob/main/.github/workflows/release.yml):

1. Add a new version entry under `logs/` (e.g., `logs/V0.0/V0.0.1/detail.json` + `update.md`), then run `python scripts/sync_version.py` so `azucout/__init__.py` matches.
2. Push to `main`: `release.yml` detects the new version in `logs/`, creates the `V*` GitHub Release, tests and builds the wheel/sdist (excluding `logs/`), publishes to PyPI via OIDC Trusted Publishing, and sends a Discord release notification.
3. **Secrets & Environment**:
   - Configure the repository Actions secret `DISCORD_WEBHOOK` for release announcements.
   - Register `AZUSTOCK/azucout`, workflow `release.yml`, and environment `pypi` as a PyPI Trusted Publisher (or Pending Publisher before the first upload).

## License

This project is licensed under the [MIT License](https://github.com/AZUSTOCK/azucout/blob/main/LICENSE.md).

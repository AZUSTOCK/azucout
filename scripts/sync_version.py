"""Sync azucout.__version__ from the latest tracked entry in logs/**/detail.json."""
import argparse
import json
import os
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from azucout import cout  # noqa: E402

VERSION_ASSIGN_RE = re.compile(r'^(__version__\s*=\s*")([^"]+)(")', re.MULTILINE)


def parse_version_tuple(version_str: str) -> list[int]:
    return [int(x) for x in re.findall(r'\d+', str(version_str))]


def find_latest_log_version(logs_dir: Path = ROOT / "logs") -> tuple[str, Path]:
    if not logs_dir.is_dir():
        raise FileNotFoundError(f"Logs directory not found: {logs_dir}")
    entries = []
    for folder, dirs, files in os.walk(logs_dir):
        dirs.sort()
        if "detail.json" not in files:
            continue
        detail_path = Path(folder) / "detail.json"
        detail = json.loads(detail_path.read_text(encoding="utf-8"))
        if detail.get("no_track") is True or detail.get("hidden") is True:
            continue
        version = str(detail.get("version") or Path(folder).name).strip().lstrip("vVuU")
        if not version or any(ch.isspace() for ch in version):
            raise ValueError(f"Invalid version in {detail_path}: {version!r}")
        entries.append((parse_version_tuple(version), version, detail_path))
    if not entries:
        raise ValueError(f"No tracked detail.json entries found in {logs_dir}")
    entries.sort(key=lambda item: item[0], reverse=True)
    _, latest_version, latest_path = entries[0]
    return latest_version, latest_path


def sync_init_version(root: Path = ROOT, *, check: bool = False) -> tuple[str, bool]:
    latest_version, detail_path = find_latest_log_version(root / "logs")
    init_path = root / "azucout" / "__init__.py"
    raw = init_path.read_text(encoding="utf-8")
    match = VERSION_ASSIGN_RE.search(raw)
    if not match:
        raise ValueError(f"Could not find __version__ assignment in {init_path}")
    current = match.group(2)
    if current == latest_version:
        return latest_version, False
    if check:
        raise ValueError(
            f"Version mismatch: azucout/__init__.py has {current!r}, "
            f"but latest log ({detail_path.relative_to(root)}) has {latest_version!r}"
        )
    updated = VERSION_ASSIGN_RE.sub(rf'\g<1>{latest_version}\g<3>', raw, count=1)
    init_path.write_text(updated, encoding="utf-8")
    return latest_version, True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify version sync without modifying files")
    args = parser.parse_args(argv)
    try:
        version, changed = sync_init_version(ROOT, check=args.check)
    except (OSError, ValueError) as exc:
        cout.error(str(exc))
        return 1
    if args.check:
        cout.success(f"Version is in sync with logs/: {version}")
    elif changed:
        cout.success(f"Updated azucout/__init__.py __version__ to {version}")
    else:
        cout.skip(f"azucout/__init__.py is already at {version}", indent=0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

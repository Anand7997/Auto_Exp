from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _bootstrap_repo() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    backend_root = repo_root / "new_backend"
    for path in (repo_root, backend_root):
        path_str = str(path)
        if path_str not in sys.path:
            sys.path.insert(0, path_str)


def main() -> int:
    _bootstrap_repo()

    from common.db import migrate_dynamic_tables_to_teststeps

    parser = argparse.ArgumentParser(
        description="Copy legacy per-testcase step tables into dbo.TestSteps without altering the legacy tables."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist copied rows. Without this flag the script runs in dry-run mode.",
    )
    parser.add_argument(
        "--replace-existing",
        action="store_true",
        help="Replace existing dbo.TestSteps rows for a testcase before copying from the legacy table.",
    )
    args = parser.parse_args()

    summary = migrate_dynamic_tables_to_teststeps(
        dry_run=not args.apply,
        replace_existing=args.replace_existing,
    )
    print(json.dumps(summary, indent=2))
    return 0 if not summary.get("errors") else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""ZIP export that leaves secrets, databases, and logs out of the archive."""

from __future__ import annotations

import zipfile
from pathlib import Path

BLOCKED_NAMES = {".env", "alert_token.txt", "buy_log.txt"}
BLOCKED_DIRS = {".git", "__pycache__", ".pytest_cache", "backups", "logs"}


def blocked_export_path(relative: Path) -> bool:
    if relative.name in BLOCKED_NAMES or relative.name.startswith(".env"):
        return True
    if relative.suffix == ".db" or ".db-" in relative.name:
        return True
    if any(part in BLOCKED_DIRS for part in relative.parts):
        return True
    return False


def export_safe_zip(root: Path, destination: Path) -> None:
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            if blocked_export_path(relative):
                continue
            archive.write(path, relative.as_posix())

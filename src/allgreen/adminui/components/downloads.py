"""Short-lived download links for files already validated by the explorer."""

import threading
import time
from pathlib import Path

from src.allgreen.adminui.frontend.paths import PATH_FILE_DOWNLOAD

_TTL_SEC = 300
_lock = threading.Lock()
_tickets: dict[str, tuple[Path, str, float]] = {}


def issue_download(path: Path) -> str:
    """Issue a token for a validated file. Valid for a few minutes."""
    import secrets

    token = secrets.token_urlsafe(24)
    expires = time.monotonic() + _TTL_SEC
    with _lock:
        _purge(time.monotonic())
        _tickets[token] = (path, path.name, expires)
    return token


def resolve_download(token: str) -> tuple[Path, str] | None:
    """Resolve file by token while the link is valid."""
    now = time.monotonic()
    with _lock:
        _purge(now)
        item = _tickets.get(token)
    if item is None:
        return None
    path, name, _expires = item
    if not path.is_file():
        return None
    return path, name


def download_url(token: str) -> str:
    return f"{PATH_FILE_DOWNLOAD}/{token}"


def _purge(now: float) -> None:
    expired = [key for key, (_path, _name, expires) in _tickets.items() if expires <= now]
    for key in expired:
        _tickets.pop(key, None)

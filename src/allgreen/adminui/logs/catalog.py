"""Catalog of log files under work/.../logs."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

_ZIP_DATE_RE = re.compile(r"\.txt\.(\d{4}-\d{2}-\d{2})\.zip$", re.IGNORECASE)


@dataclass(frozen=True)
class LogFileRef:
    """One log file (current .txt or archived .zip)."""

    path: Path
    kind: str
    archive_date: Optional[date] = None  # rotation date from zip filename, if any

    @property
    def is_zip(self) -> bool:
        return self.path.suffix.lower() == ".zip"


@bean
class LogCatalog:
    """Scan dir('logs'), list kinds and files by app_name."""

    config_service: ConfigService

    def logs_dir(self) -> Path:
        return Path(self.config_service.dir("logs"))

    def app_name(self) -> str:
        return self.config_service.app_name()

    def list_kinds(self) -> list[str]:
        kinds = {ref.kind for ref in self.list_files()}
        return sorted(kinds)

    def list_files(self, kind: str | None = None) -> list[LogFileRef]:
        root = self.logs_dir()
        if not root.is_dir():
            return []
        app = self.app_name()
        result: list[LogFileRef] = []
        for path in root.iterdir():
            if not path.is_file():
                continue
            parsed = self._parse_filename(path.name, app)
            if not parsed:
                continue
            file_kind, archive_date = parsed
            if kind and file_kind != kind:
                continue
            result.append(LogFileRef(path=path, kind=file_kind, archive_date=archive_date))
        # Current .txt first, then zips newest to oldest
        live = [r for r in result if r.archive_date is None]
        zips = sorted(
            [r for r in result if r.archive_date is not None],
            key=lambda r: r.archive_date or date.min,
            reverse=True,
        )
        return live + zips

    def _parse_filename(self, name: str, app_name: str) -> Optional[tuple[str, Optional[date]]]:
        """
        sql-{app}.txt
        sql-{app}.txt.2023-06-17.zip
        outgoing-dropbox-{app}.txt
        """
        archive_date: Optional[date] = None
        stem = name
        m = _ZIP_DATE_RE.search(name)
        if m:
            try:
                archive_date = datetime.strptime(m.group(1), "%Y-%m-%d").date()
            except ValueError:
                return None
            stem = name[: m.start()] + ".txt"
        if not stem.endswith(".txt"):
            return None
        suffix = f"-{app_name}.txt"
        if not stem.endswith(suffix):
            return None
        kind = stem[: -len(suffix)]
        if not kind:
            return None
        return kind, archive_date

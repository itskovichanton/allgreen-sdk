"""Log query: time and column filters, row limit."""

from datetime import datetime, timedelta, timezone
from typing import Optional

from src.allgreen.adminui.logs.catalog import LogCatalog
from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry
from src.allgreen.adminui.logs.mappers.generic import GenericLogMapper
from src.allgreen.adminui.logs.mappers.http import HttpLogMapper
from src.allgreen.adminui.logs.mappers.outgoing import OutgoingLogMapper
from src.allgreen.adminui.logs.mappers.outgoing_http import OutgoingHttpLogMapper
from src.allgreen.adminui.logs.mappers.shell import ShellLogMapper
from src.allgreen.adminui.logs.mappers.sql import SqlLogMapper
from src.allgreen.adminui.logs.models import LogQuery, LogQueryResult
from src.allgreen.adminui.logs.reader import LogReader
from src.mybootstrap_ioc_itskovichanton.ioc import bean

_DEFAULT_LIMIT = 100
_MAX_LIMIT = 2000


def _ensure_aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@bean
class LogQueryService:
    """Collect a bounded row set for the UI without loading full files."""

    catalog: LogCatalog
    reader: LogReader
    registry: LogMapperRegistry
    # inject mappers so their init() registers rules
    sql_mapper: SqlLogMapper
    http_mapper: HttpLogMapper
    shell_mapper: ShellLogMapper
    outgoing_mapper: OutgoingLogMapper
    outgoing_http_mapper: OutgoingHttpLogMapper
    generic_mapper: GenericLogMapper

    def list_kinds(self) -> list[str]:
        return self.catalog.list_kinds()

    def columns_for(self, kind: str):
        return self.registry.get(kind).columns()

    def query(self, q: LogQuery) -> LogQueryResult:
        kind = (q.kind or "").strip()
        if not kind:
            return LogQueryResult(columns=[], rows=[])

        mapper = self.registry.get(kind)
        columns = mapper.columns()
        limit = min(max(int(q.limit or _DEFAULT_LIMIT), 1), _MAX_LIMIT)
        t_from = _ensure_aware(q.t_from)
        t_to = _ensure_aware(q.t_to)
        filters = {
            k: (v or "").strip().lower()
            for k, v in (q.column_filters or {}).items()
            if (v or "").strip()
        }

        rows: list[dict[str, str]] = []
        scanned = 0
        truncated = False

        for entry in self.reader.iter_entries(kind, t_from=t_from, t_to=t_to):
            scanned += 1
            mapped = mapper.map_row(entry)
            include = getattr(mapper, "include_row", None)
            if callable(include) and not include(mapped):
                continue
            if filters and not self._match_filters(mapped, filters):
                continue
            rows.append(mapped)
            if len(rows) >= limit:
                truncated = True
                break

        return LogQueryResult(columns=columns, rows=rows, scanned_lines=scanned, truncated=truncated)

    @staticmethod
    def _match_filters(mapped: dict[str, str], filters: dict[str, str]) -> bool:
        for col_id, needle in filters.items():
            hay = (mapped.get(col_id) or "").lower()
            if needle not in hay:
                return False
        return True

    @staticmethod
    def default_time_range() -> tuple[datetime, datetime]:
        """Default: last 24 hours (less scanning)."""
        now = datetime.now(timezone.utc)
        return now - timedelta(hours=24), now

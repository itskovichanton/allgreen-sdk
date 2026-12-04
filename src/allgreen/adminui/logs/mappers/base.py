"""Map JSON log entries to table columns."""

from typing import Any, Optional, Protocol

from src.allgreen.adminui.logs.models import ColumnDef
from src.mybootstrap_ioc_itskovichanton.ioc import bean

_CELL_MAX = 8_000


def cell(value: Any, limit: int | None = _CELL_MAX) -> str:
    """Cell string value. Truncate only for huge values (UI trims separately)."""
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        import json

        try:
            s = json.dumps(value, ensure_ascii=False, default=str)
        except TypeError:
            s = str(value)
    else:
        s = str(value)
    s = s.replace("\n", " ").replace("\r", " ")
    if limit is not None and len(s) > limit:
        return s[: limit - 1] + "…"
    return s


def dig(obj: dict, *path, default=None):
    cur = obj
    for key in path:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(key, default)
        if cur is default:
            return default
    return cur


def contains_any(hay: str, needles: list[str]) -> bool:
    h = (hay or "").lower()
    return any(n.lower() in h for n in needles if n)


class LogTableMapper(Protocol):
    """Rule: kind → columns, row mapping, visibility rules."""

    kind: str

    def columns(self) -> list[ColumnDef]:
        ...

    def map_row(self, entry: dict) -> dict[str, str]:
        """column_id → display string; always includes t when present."""
        ...

    def include_row(self, mapped: dict[str, str]) -> bool:
        """Visibility: False hides the row from the table."""
        ...


@bean
class LogMapperRegistry:
    """Mapper registry. Infrastructure registers in allgreen-adminui; products add their own @bean mappers."""

    def init(self, **kwargs):
        self._by_kind: dict[str, LogTableMapper] = {}
        self._generic: Optional[LogTableMapper] = None

    def register(self, mapper: LogTableMapper, *, kinds: list[str] | None = None) -> None:
        targets = kinds or [mapper.kind]
        for k in targets:
            self._by_kind[k] = mapper
        if getattr(mapper, "kind", None) == "generic" or kinds == ["*"]:
            self._generic = mapper

    def set_generic(self, mapper: LogTableMapper) -> None:
        self._generic = mapper

    def get(self, kind: str) -> LogTableMapper:
        if kind in self._by_kind:
            return self._by_kind[kind]
        if kind.startswith("outgoing_http") and "outgoing_http" in self._by_kind:
            return self._by_kind["outgoing_http"]
        if kind.startswith("outgoing") and "outgoing" in self._by_kind:
            return self._by_kind["outgoing"]
        if self._generic is not None:
            return self._generic
        raise KeyError(f"No log mapper for kind={kind}")

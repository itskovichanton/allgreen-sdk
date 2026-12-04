"""Fallback mapper for unknown kinds (infrastructure)."""

from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry, cell
from src.allgreen.adminui.logs.models import ColumnDef
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class GenericLogMapper:
    """Columns: time plus a compact summary of entry fields."""

    kind = "generic"
    registry: LogMapperRegistry

    def init(self, **kwargs):
        self.registry.register(self)
        self.registry.set_generic(self)

    def columns(self) -> list[ColumnDef]:
        return [
            ColumnDef("t", "Time"),
            ColumnDef("summary", "Data"),
        ]

    def map_row(self, entry: dict) -> dict[str, str]:
        skip = {"t", "taskName"}
        parts = []
        for key, value in entry.items():
            if key in skip or value is None:
                continue
            parts.append(f"{key}={cell(value, 120)}")
            if len(parts) >= 12:
                break
        return {
            "t": cell(entry.get("t"), 32),
            "summary": cell(" | ".join(parts), 600),
        }

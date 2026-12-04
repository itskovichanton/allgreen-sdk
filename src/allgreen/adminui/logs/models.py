"""Log viewer models."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional


@dataclass(frozen=True)
class ColumnDef:
    """Log table column."""

    id: str
    title: str
    width: float = 200.0


@dataclass
class LogQuery:
    """Log search parameters."""

    kind: str
    t_from: Optional[datetime] = None
    t_to: Optional[datetime] = None
    column_filters: dict[str, str] = field(default_factory=dict)
    limit: int = 100


@dataclass
class LogQueryResult:
    """Query result: only limit rows, not the whole file in memory."""

    columns: list[ColumnDef]
    rows: list[dict[str, str]]
    scanned_lines: int = 0
    truncated: bool = False  # True if more rows may exist beyond limit

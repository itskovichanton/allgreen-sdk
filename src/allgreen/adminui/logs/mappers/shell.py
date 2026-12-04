"""Shell command log mapper (infrastructure)."""

from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry, cell
from src.allgreen.adminui.logs.models import ColumnDef
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class ShellLogMapper:
    """args, cwd, result/error, elapsed."""

    kind = "shell"
    registry: LogMapperRegistry

    def init(self, **kwargs):
        self.registry.register(self)

    def columns(self) -> list[ColumnDef]:
        return [
            ColumnDef("t", "Time"),
            ColumnDef("args", "Command"),
            ColumnDef("cwd", "cwd"),
            ColumnDef("result", "Result"),
            ColumnDef("elapsed", "Elapsed"),
        ]

    def map_row(self, entry: dict) -> dict[str, str]:
        kwargs = entry.get("kwargs") or {}
        result = entry.get("result")
        if result is None and entry.get("error"):
            result = entry.get("error")
        return {
            "t": cell(entry.get("t"), 32),
            "args": cell(entry.get("args")),
            "cwd": cell(kwargs.get("cwd")),
            "result": cell(result),
            "elapsed": cell(entry.get("elapsed")),
        }

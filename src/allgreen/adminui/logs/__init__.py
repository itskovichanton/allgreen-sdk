"""Log viewer package: catalog, reader, query, mappers."""

from src.allgreen.adminui.logs.catalog import LogCatalog
from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry, LogTableMapper
from src.allgreen.adminui.logs.mappers.generic import GenericLogMapper
from src.allgreen.adminui.logs.mappers.http import HttpLogMapper
from src.allgreen.adminui.logs.mappers.outgoing import OutgoingLogMapper
from src.allgreen.adminui.logs.mappers.outgoing_http import OutgoingHttpLogMapper
from src.allgreen.adminui.logs.mappers.shell import ShellLogMapper
from src.allgreen.adminui.logs.mappers.sql import SqlLogMapper
from src.allgreen.adminui.logs.models import ColumnDef, LogQuery, LogQueryResult
from src.allgreen.adminui.logs.query import LogQueryService
from src.allgreen.adminui.logs.reader import LogReader

__all__ = [
    "ColumnDef",
    "GenericLogMapper",
    "HttpLogMapper",
    "LogCatalog",
    "LogMapperRegistry",
    "LogQuery",
    "LogQueryResult",
    "LogQueryService",
    "LogReader",
    "LogTableMapper",
    "OutgoingHttpLogMapper",
    "OutgoingLogMapper",
    "ShellLogMapper",
    "SqlLogMapper",
]

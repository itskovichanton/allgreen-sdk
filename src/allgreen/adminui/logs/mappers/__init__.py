"""Mappers from log kind to table columns."""

from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry, LogTableMapper, cell
from src.allgreen.adminui.logs.mappers.generic import GenericLogMapper
from src.allgreen.adminui.logs.mappers.http import HttpLogMapper
from src.allgreen.adminui.logs.mappers.outgoing import OutgoingLogMapper
from src.allgreen.adminui.logs.mappers.outgoing_http import OutgoingHttpLogMapper
from src.allgreen.adminui.logs.mappers.shell import ShellLogMapper
from src.allgreen.adminui.logs.mappers.sql import SqlLogMapper

__all__ = [
    "GenericLogMapper",
    "HttpLogMapper",
    "LogMapperRegistry",
    "LogTableMapper",
    "OutgoingHttpLogMapper",
    "OutgoingLogMapper",
    "ShellLogMapper",
    "SqlLogMapper",
    "cell",
]

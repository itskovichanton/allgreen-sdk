"""Legacy outgoing-* log mapper (not outgoing_http_*)."""

from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry, cell
from src.allgreen.adminui.logs.models import ColumnDef
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class OutgoingLogMapper:
    """
    Legacy outgoing: outgoing / outgoing-* (e.g. outgoing-dropbox).
    For get_logged_session → outgoing_http_<slug> see OutgoingHttpLogMapper.
    """

    kind = "outgoing"
    registry: LogMapperRegistry

    def init(self, **kwargs):
        self.registry.register(self)

    def columns(self) -> list[ColumnDef]:
        return [
            ColumnDef("t", "Time"),
            ColumnDef("method", "Method"),
            ColumnDef("url", "URL"),
            ColumnDef("req_headers", "request.headers"),
            ColumnDef("req_body", "request.body"),
            ColumnDef("res_headers", "response.headers"),
            ColumnDef("res_body", "response.body"),
            ColumnDef("res_code", "response.code"),
            ColumnDef("elapsed", "Elapsed"),
        ]

    def map_row(self, entry: dict) -> dict[str, str]:
        req = entry.get("req") or entry.get("request") or {}
        res = entry.get("res") or entry.get("response") or {}
        return {
            "t": cell(entry.get("t"), 32),
            "method": cell(req.get("method") or entry.get("method")),
            "url": cell(req.get("url") or entry.get("url")),
            "req_headers": cell(req.get("headers") or req.get("request_headers")),
            "req_body": cell(req.get("body")),
            "res_headers": cell(res.get("headers") or res.get("response_headers")),
            "res_body": cell(res.get("body")),
            "res_code": cell(res.get("code") or res.get("response_code")),
            "elapsed": cell(entry.get("elapsed")),
        }

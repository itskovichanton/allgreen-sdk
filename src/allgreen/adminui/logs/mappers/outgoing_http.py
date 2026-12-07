"""Mapper for outgoing_http_<slug> logs (LoggerService.get_logged_session)."""

from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry, cell, contains_any
from src.allgreen.adminui.logs.models import ColumnDef


@bean
class OutgoingHttpLogMapper:
    """
    Outgoing HTTP (SessionWithStats):
    req.method, req.url, req.headers, req.body, res.body, res.headers, res.code + reason.
    kind: outgoing_http; outgoing_http_<slug> via registry.get.
    """

    kind = "outgoing_http"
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
            ColumnDef("res_body", "response.body"),
            ColumnDef("res_headers", "response.headers"),
            ColumnDef("res_status", "Status"),
            ColumnDef("elapsed", "Elapsed"),
        ]

    def map_row(self, entry: dict) -> dict[str, str]:
        req = entry.get("req") or {}
        res = entry.get("res") or {}
        code = res.get("code")
        reason = res.get("reason")
        if code is None and reason is None:
            status = entry.get("err") or ""
        elif reason is None:
            status = str(code)
        elif code is None:
            status = str(reason)
        else:
            status = f"{code} {reason}"
        return {
            "t": cell(entry.get("t"), 32),
            "method": cell(req.get("method")),
            "url": cell(req.get("url")),
            "req_headers": cell(req.get("headers")),
            "req_body": cell(req.get("body")),
            "res_body": cell(res.get("body")),
            "res_headers": cell(res.get("headers")),
            "res_status": cell(status),
            "elapsed": cell(entry.get("elapsed")),
        }

    def include_row(self, mapped: dict[str, str]) -> bool:
        """Hide internal URLs (healthcheck / webui / assets / paas)."""
        return not contains_any(
            mapped.get("url") or "", ["healthcheck", "webui", "assets", "/paas"]
        )

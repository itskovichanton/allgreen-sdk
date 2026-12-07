"""Incoming HTTP request log mapper (infrastructure)."""

from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry, cell, contains_any, dig
from src.allgreen.adminui.logs.models import ColumnDef
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class HttpLogMapper:
    """
    Method, URL, request.headers, request.body, response.headers, response.body,
    response.code, elapsed time.
    """

    kind = "http"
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
        req = entry.get("request") or {}
        res = entry.get("response") or {}
        req_body = req.get("params")
        if req_body in (None, {}, []):
            req_body = req.get("request-body") or req.get("body")
        elapsed = res.get("elapsed_ms")
        if elapsed is None:
            elapsed = entry.get("elapsed")
        return {
            "t": cell(entry.get("t"), 32),
            "method": cell(entry.get("method") or dig(entry, "request", "method")),
            "url": cell(entry.get("url") or dig(entry, "request", "url")),
            "req_headers": cell(req.get("request_headers") or req.get("headers")),
            "req_body": cell(req_body),
            "res_headers": cell(res.get("response_headers") or res.get("headers")),
            "res_body": cell(res.get("body")),
            "res_code": cell(res.get("response_code") or res.get("code")),
            "elapsed": cell(elapsed),
        }

    def include_row(self, mapped: dict[str, str]) -> bool:
        """Hide internal URLs (healthcheck / webui / assets / paas)."""
        return mapped.get("method") != "HEAD" and not contains_any(
            mapped.get("url") or "", ["healthcheck", "webui", "assets", "/paas"]
        )

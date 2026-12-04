"""Live log file viewer component (infrastructure)."""

from __future__ import annotations

import asyncio
from typing import Optional

import flet as ft

from src.allgreen.adminui.components.log_table import LogTable
from src.allgreen.adminui.logs.query import LogQueryService


class LogFileView(ft.Column):
    """Log table: read in a worker thread; UI shows one page of rows and skips when the file is unchanged."""

    def __init__(
        self,
        log_query: LogQueryService,
        *,
        kind: str,
        limit: int = 80,
        poll_sec: float = 2.0,
        height: float = 420,
        expand: bool = False,
    ):
        self._log_query = log_query
        self._kind = kind
        self._limit = limit
        self._poll_sec = poll_sec
        self._height = height
        self._task: Optional[asyncio.Task] = None
        self._attached = False
        self._source_stamp: Optional[tuple] = None
        self._rows_fp: Optional[tuple] = None
        self._table = LogTable(height=self._height, expand=False)
        super().__init__(
            expand=expand,
            spacing=8,
            controls=[
                ft.Text(kind, size=16, weight=ft.FontWeight.W_600),
                self._table,
            ],
        )

    def did_mount(self):
        self._attached = True
        self._table.show(self._log_query.columns(self._kind), [])
        self.update()
        self._task = asyncio.create_task(self._loop())

    def will_unmount(self):
        self._attached = False
        if self._task:
            self._task.cancel()
            self._task = None

    def _stamp(self) -> tuple:
        files = self._log_query.catalog.list_files(self._kind)
        out: list[tuple] = []
        for ref in files:
            try:
                st = ref.path.stat()
            except OSError:
                continue
            out.append((str(ref.path), st.st_mtime_ns, st.st_size))
        return tuple(out)

    def _fetch(self):
        stamp = self._stamp()
        if stamp == self._source_stamp and self._rows_fp is not None:
            return None
        result = self._log_query.query(kind=self._kind, limit=self._limit)
        rows = result.rows
        fp = (
            result.kind,
            len(rows),
            rows[0].get("t") if rows else "",
            rows[-1].get("t") if rows else "",
            result.truncated,
        )
        if fp == self._rows_fp:
            self._source_stamp = stamp
            return None
        self._source_stamp = stamp
        self._rows_fp = fp
        return result

    def _apply(self, result) -> None:
        self._table.show(result.columns, result.rows)

    async def _loop(self):
        while self._attached:
            try:
                result = await asyncio.to_thread(self._fetch)
                if result is not None and self._attached:
                    self._apply(result)
                    self.update()
            except asyncio.CancelledError:
                return
            except Exception:
                pass
            await asyncio.sleep(self._poll_sec)

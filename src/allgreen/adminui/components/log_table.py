"""Log table with horizontal scroll and column resize (infrastructure)."""

from __future__ import annotations

from typing import Callable, Optional

import flet as ft

from src.allgreen.adminui.logs.models import ColumnDef

_MIN_COL = 72
_HANDLE_W = 6
_ROW_H = 32
_HDR_H = 36
_UI_CELL_MAX = 160
_PAGE_SIZE = 40


class LogTable(ft.Column):
    """
    Rows are not virtualized in Flet ListView: every Container/Text goes to Flutter.
    Only the current page (_PAGE_SIZE) is in the tree; the rest stays in Python.
    """

    def __init__(
        self,
        *,
        height: float = 420,
        expand: bool = False,
        page_size: int = _PAGE_SIZE,
    ):
        self._height = height
        self._page_size = max(10, int(page_size))
        self._page = 0
        self._columns: list[ColumnDef] = []
        self._rows: list[dict[str, str]] = []
        self._widths: dict[str, float] = {}
        self._body_boxes: dict[str, list[ft.Container]] = {}
        self._header_boxes: dict[str, ft.Container] = {}
        self._drag: Optional[tuple[str, float, float]] = None
        self._header = ft.Row(spacing=0, tight=True)
        self._body = ft.ListView(expand=True, spacing=0, padding=0)
        self._pager = ft.Row(spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        super().__init__(
            spacing=0,
            expand=expand,
            height=None if expand else height,
            controls=[
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Column(
                                [
                                    ft.Container(
                                        content=self._header,
                                        bgcolor=ft.Colors.BLUE_GREY_50,
                                        border=ft.Border(
                                            bottom=ft.BorderSide(1, ft.Colors.BLUE_GREY_200)
                                        ),
                                    ),
                                    ft.Container(
                                        content=self._body,
                                        expand=True,
                                    ),
                                ],
                                spacing=0,
                                expand=True,
                            )
                        ],
                        scroll=ft.ScrollMode.AUTO,
                        expand=True,
                    ),
                    border=ft.border.all(1, ft.Colors.BLUE_GREY_200),
                    border_radius=6,
                    expand=expand,
                    height=None if expand else height,
                ),
                self._pager,
            ],
        )

    def show(self, columns: list[ColumnDef], rows: list[dict[str, str]]) -> None:
        self._columns = list(columns)
        self._rows = list(rows)
        self._page = 0
        ids = {c.id for c in self._columns}
        self._widths = {cid: w for cid, w in self._widths.items() if cid in ids}
        for col in self._columns:
            self._widths.setdefault(col.id, float(col.width))
        self._rebuild()

    def _rebuild(self) -> None:
        self._header.controls = self._header_cells()
        self._body.controls = self._body_rows()
        self._pager.controls = self._pager_controls()
        self._pager.visible = len(self._rows) > self._page_size

    def _page_slice(self) -> tuple[int, int]:
        total = len(self._rows)
        start = self._page * self._page_size
        if start >= total and total:
            self._page = max(0, (total - 1) // self._page_size)
            start = self._page * self._page_size
        return start, min(start + self._page_size, total)

    def _pager_controls(self) -> list:
        total = len(self._rows)
        start, end = self._page_slice()
        if total <= self._page_size:
            return []
        return [
            ft.TextButton(
                "<",
                on_click=self._on_prev,
                disabled=self._page <= 0,
            ),
            ft.Text(
                f"{start + 1}–{end} of {total}",
                size=12,
                color=ft.Colors.BLUE_GREY_700,
            ),
            ft.TextButton(
                ">",
                on_click=self._on_next,
                disabled=end >= total,
            ),
        ]

    def _on_prev(self, _e) -> None:
        if self._page <= 0:
            return
        self._page -= 1
        self._rebuild()
        self.update()

    def _on_next(self, _e) -> None:
        _, end = self._page_slice()
        if end >= len(self._rows):
            return
        self._page += 1
        self._rebuild()
        self.update()

    def _header_cells(self) -> list:
        self._header_boxes = {}
        out: list = []
        last = len(self._columns) - 1
        for i, col in enumerate(self._columns):
            box = ft.Container(
                content=ft.Text(col.title, weight=ft.FontWeight.W_600, size=12, no_wrap=True),
                width=self._widths[col.id],
                height=_HDR_H,
                padding=ft.Padding.only(left=8, right=4, top=8, bottom=8),
                alignment=ft.Alignment(-1, 0),
            )
            self._header_boxes[col.id] = box
            out.append(box)
            if i < last:
                out.append(self._handle(col.id))
        return out

    def _body_rows(self) -> list:
        self._body_boxes = {c.id: [] for c in self._columns}
        start, end = self._page_slice()
        out: list = []
        last = len(self._columns) - 1
        for row in self._rows[start:end]:
            cells: list = []
            for i, col in enumerate(self._columns):
                full = row.get(col.id) or ""
                preview = _ui_cell(full)
                box = ft.Container(
                    content=ft.Text(preview, size=12, no_wrap=True, tooltip=preview),
                    width=self._widths[col.id],
                    height=_ROW_H,
                    padding=ft.Padding.only(left=8, right=4, top=6, bottom=6),
                    alignment=ft.Alignment(-1, 0),
                    ink=True,
                    on_click=_cell_opener(full, col.title),
                )
                self._body_boxes[col.id].append(box)
                cells.append(box)
                if i < last:
                    cells.append(ft.Container(width=_HANDLE_W))
            out.append(
                ft.Container(
                    content=ft.Row(cells, spacing=0, tight=True),
                    border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.BLUE_GREY_100)),
                )
            )
        return out

    def _handle(self, col_id: str) -> ft.GestureDetector:
        return ft.GestureDetector(
            content=ft.Container(
                width=_HANDLE_W,
                height=_HDR_H,
                bgcolor=ft.Colors.BLUE_GREY_100,
            ),
            mouse_cursor=ft.MouseCursor.RESIZE_LEFT_RIGHT,
            on_pan_start=lambda e, cid=col_id: self._on_col_drag_start(e, cid),
            on_pan_update=self._on_col_drag_update,
            on_pan_end=lambda _e: self._on_col_drag_end(),
            drag_interval=16,
        )

    def _on_col_drag_start(self, e: ft.DragStartEvent, col_id: str) -> None:
        self._drag = (col_id, float(e.global_position.x), self._widths[col_id])

    def _on_col_drag_update(self, e: ft.DragUpdateEvent) -> None:
        if not self._drag:
            return
        col_id, origin, start_w = self._drag
        width = max(_MIN_COL, start_w + (float(e.global_position.x) - origin))
        self._widths[col_id] = width
        box = self._header_boxes.get(col_id)
        if box is not None:
            box.width = width
        for box in self._body_boxes.get(col_id, []):
            box.width = width
        self.update()

    def _on_col_drag_end(self) -> None:
        self._drag = None


def _ui_cell(value: str) -> str:
    text = value.replace("\n", " ").strip()
    if len(text) <= _UI_CELL_MAX:
        return text
    return text[: _UI_CELL_MAX - 1] + "…"


def _cell_opener(full: str, title: str) -> Callable:
    def _open(e) -> None:
        page = e.control.page
        if page is None:
            return
        dlg = ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Container(
                content=ft.Text(full or "—", selectable=True, size=12),
                width=640,
                height=420,
                padding=12,
            ),
            actions=[ft.TextButton("Close", on_click=lambda _e: page.pop_dialog())],
        )
        page.show_dialog(dlg)

    return _open

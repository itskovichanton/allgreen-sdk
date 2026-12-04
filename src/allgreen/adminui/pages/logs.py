"""Logs page: per-column filters plus resizable table."""

import asyncio
from datetime import datetime, timezone

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.components.log_table import LogTable
from src.allgreen.adminui.logs.models import ColumnDef, LogQuery
from src.allgreen.adminui.logs.query import LogQueryService
from src.allgreen.adminui.pages.nav import AppNav
from src.allgreen.adminui.pages.shell import AppShell
from src.allgreen.adminui.theme import AppColors, accent_button_style


def _parse_dt(value: str | None) -> datetime | None:
    raw = (value or "").strip()
    if not raw:
        return None
    raw = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        dt = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


@bean
class LogsPage:
    """Shared shell: browse JSON logs under work/.../logs."""

    app_shell: AppShell
    app_nav: AppNav
    log_query: LogQueryService

    def init(self, **kwargs):
        self.app_nav.register(
            "Logs",
            "/logs",
            icon=ft.Icons.ARTICLE_OUTLINED,
            order=20,
            mount=self.mount,
        )

    def mount(self, page: ft.Page) -> None:
        kinds = self.log_query.list_kinds() or ["sql"]
        default_kind = "sql" if "sql" in kinds else kinds[0]
        t_from_default, t_to_default = self.log_query.default_time_range()
        app_title = self.app_shell.app_name

        kind_dd = ft.Dropdown(
            label="Log kind",
            width=220,
            value=default_kind,
            options=[ft.DropdownOption(key=k, text=k) for k in kinds],
        )
        from_field = ft.TextField(
            label="From (t)",
            value=t_from_default.strftime("%Y-%m-%d %H:%M"),
            width=180,
        )
        to_field = ft.TextField(
            label="To (t)",
            value=t_to_default.strftime("%Y-%m-%d %H:%M"),
            width=180,
        )
        limit_field = ft.TextField(label="Limit", value="100", width=90)
        status = ft.Text("", size=12, color=AppColors.text_secondary)

        filters_host = ft.Container(content=ft.Row(spacing=8, wrap=True, controls=[]))
        filter_fields: dict[str, ft.TextField] = {}

        log_table = LogTable(height=420)

        search_btn = ft.FilledButton(
            "Search",
            icon=ft.Icons.SEARCH,
            style=accent_button_style(),
            height=44,
        )

        def _sync_filters_to_columns(columns: list[ColumnDef], *, reset_values: bool = False) -> None:
            prev = {} if reset_values else {cid: (tf.value or "") for cid, tf in filter_fields.items()}
            filter_fields.clear()
            controls: list[ft.Control] = []
            for col in columns:
                tf = ft.TextField(
                    label=col.title,
                    hint_text="substring…",
                    value=prev.get(col.id, ""),
                    width=180,
                    dense=True,
                    text_size=13,
                )
                filter_fields[col.id] = tf
                controls.append(tf)
            filters_host.content = ft.Row(spacing=8, wrap=True, controls=controls)

        def _rebuild_column_filters(kind: str, *, reset_values: bool = True) -> None:
            _sync_filters_to_columns(self.log_query.columns_for(kind), reset_values=reset_values)

        def _current_kind(e=None) -> str:
            if e is not None and getattr(e, "control", None) is not None:
                v = getattr(e.control, "value", None)
                if v:
                    kind_dd.value = v
                    return v
            return kind_dd.value or default_kind

        def _on_kind_select(e=None):
            kind = _current_kind(e)
            _rebuild_column_filters(kind, reset_values=True)
            log_table._widths.clear()
            page.update()
            asyncio.create_task(_on_search())

        kind_dd.on_select = _on_kind_select
        _rebuild_column_filters(default_kind, reset_values=True)

        def _run_query() -> tuple[list[ColumnDef], list[dict[str, str]], int, bool]:
            kind = kind_dd.value or default_kind
            try:
                limit = int((limit_field.value or "100").strip())
            except ValueError:
                limit = 100
            column_filters = {
                cid: (tf.value or "").strip()
                for cid, tf in filter_fields.items()
                if (tf.value or "").strip()
            }
            q = LogQuery(
                kind=kind,
                t_from=_parse_dt(from_field.value),
                t_to=_parse_dt(to_field.value),
                column_filters=column_filters,
                limit=limit,
            )
            result = self.log_query.query(q)
            return result.columns, result.rows, result.scanned_lines, result.truncated

        def _apply_result(
            columns: list[ColumnDef],
            rows: list[dict[str, str]],
            scanned: int,
            truncated: bool,
        ) -> None:
            _sync_filters_to_columns(columns, reset_values=False)
            log_table.show(columns, rows)
            extra = " (more rows exist — raise the limit or narrow filters)" if truncated else ""
            status.value = f"Rows: {len(rows)}, entries scanned: {scanned}{extra}"

        async def _on_search(_e=None):
            search_btn.disabled = True
            status.value = "Searching…"
            page.update()
            try:
                kind = kind_dd.value or default_kind
                expected = [c.id for c in self.log_query.columns_for(kind)]
                if list(filter_fields.keys()) != expected:
                    _rebuild_column_filters(kind, reset_values=False)
                    page.update()
                columns, rows, scanned, truncated = await asyncio.to_thread(_run_query)
                _apply_result(columns, rows, scanned, truncated)
            except Exception as ex:
                status.value = f"Error: {ex}"
                log_table.show([], [])
            finally:
                search_btn.disabled = False
                page.update()

        search_btn.on_click = lambda e: asyncio.create_task(_on_search(e))

        body = ft.Column(
            expand=True,
            spacing=12,
            controls=[
                ft.Text("Logs", size=22, weight=ft.FontWeight.W_700, color=AppColors.text_primary),
                ft.Row(
                    spacing=10,
                    wrap=True,
                    vertical_alignment=ft.CrossAxisAlignment.END,
                    controls=[kind_dd, from_field, to_field, limit_field, search_btn],
                ),
                ft.Text(
                    "Per-column filters (substring, case-insensitive)",
                    size=13,
                    color=AppColors.text_secondary,
                ),
                filters_host,
                status,
                log_table,
            ],
        )
        self.app_shell.mount(page, body, title=f"{app_title} — Logs")
        asyncio.create_task(_on_search())

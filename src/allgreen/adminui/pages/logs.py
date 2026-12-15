"""Logs page: per-column filters plus resizable table."""

import asyncio
from datetime import datetime, timezone

import flet as ft
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminui.components.log_table import LogTable
from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase
from src.allgreen.apis.common.hc.backend.logger_idle import LoggerIdleLimits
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
    logger_service: LoggerService
    logger_idle_limits: LoggerIdleLimits
    healthcheck_uc: HealthCheckUsecase

    def init(self, **kwargs):
        self.app_nav.register(
            "Logs",
            "/logs",
            icon=ft.Icons.ARTICLE_OUTLINED,
            order=20,
            mount=self.mount,
            summary="Logs of this process: HTTP, SQL, shell, and the rest. Filter by kind and time.",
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

        idle_status = ft.Text("", size=13, color=AppColors.text_secondary)
        idle_host = ft.Column(spacing=8)

        def _drop_idle_cache() -> None:
            health = self.healthcheck_uc.get_health()
            cache = getattr(health, "cache", None)
            if not isinstance(cache, dict):
                return
            for checker in list(cache):
                if str(getattr(checker, "__name__", "")).startswith("_logger_idle"):
                    cache.pop(checker, None)

        def _paint_idle() -> None:
            idle_host.controls.clear()
            idle = self.logger_service.get_logger_idle()
            if not idle:
                idle_host.controls.append(
                    ft.Text("Логгеров ещё нет.", size=13, color=AppColors.text_secondary)
                )
                return
            for name in idle:
                field = ft.TextField(
                    label="Секунды",
                    value=str(self.logger_idle_limits.limit_sec(name)),
                    width=120,
                    keyboard_type=ft.KeyboardType.NUMBER,
                    input_filter=ft.NumbersOnlyInputFilter(),
                    filled=True,
                    bgcolor=AppColors.field_fill,
                    border_color=ft.Colors.TRANSPARENT,
                    focused_border_color=AppColors.accent,
                    border_radius=12,
                    color=AppColors.text_primary,
                )

                def save(_event, logger_name=name, seconds_field=field):
                    try:
                        raw = (seconds_field.value or "").strip()
                        saved = self.logger_idle_limits.set_limit(logger_name, int(raw) if raw else 0)
                        _drop_idle_cache()
                        idle_status.value = f"Сохранено для {logger_name}: {saved} с."
                        idle_status.color = AppColors.text_secondary
                        _paint_idle()
                    except (CoreException, ValueError) as ex:
                        idle_status.value = getattr(ex, "message", None) or str(ex)
                        idle_status.color = "#B91C1C"
                    page.update()

                idle_host.controls.append(
                    ft.Row(
                        spacing=10,
                        wrap=True,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                        controls=[
                            ft.Text(name, size=14, color=AppColors.text_primary, width=280),
                            field,
                            ft.FilledButton("Save", height=48, style=accent_button_style(), on_click=save),
                        ],
                    )
                )

        _paint_idle()

        body = ft.Column(
            expand=True,
            spacing=12,
            scroll=ft.ScrollMode.AUTO,
            controls=[
                ft.Text("Logs", size=22, weight=ft.FontWeight.W_700, color=AppColors.text_primary),
                ft.Text(
                    "Максимально допустимый простой (сек)",
                    size=16,
                    weight=ft.FontWeight.W_600,
                    color=AppColors.text_primary,
                ),
                ft.Text(
                    "Дольше этого логгер в healthcheck помечается как слишком долгий простой. По умолчанию 300.",
                    size=13,
                    color=AppColors.text_secondary,
                ),
                idle_host,
                idle_status,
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

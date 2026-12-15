"""One SQLite table: browse, and insert, update, or delete when those flags are on."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import flet as ft

from src.allgreen.adminui.theme import AppColors, accent_button_style

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PAGE_SIZE = 100
_ROW_BORDER = "#E2E8F0"
_HEADER_BG = "#F8FAFC"


def quote_ident(name: str) -> str:
    """Double-quote a table or column name. Rejects anything that is not a plain identifier."""
    if not name or not _IDENT.match(name):
        raise ValueError(f"Invalid name: {name!r}")
    return f'"{name}"'


@dataclass
class SqlColumn:
    name: str
    type_name: str
    notnull: bool
    pk: int


class SqliteTableStore:
    """Reads and writes one table. Each call opens the file, then closes it."""

    def __init__(self, db_file: str | Path, table: str):
        self.path = Path(db_file).expanduser()
        if not self.path.is_absolute():
            self.path = Path.cwd().joinpath(self.path)
        self.table = table
        self.table_sql = quote_ident(table)

    def columns(self) -> list[SqlColumn]:
        with self._connect() as conn:
            self._require_table(conn)
            rows = conn.execute(f"PRAGMA table_info({self.table_sql})").fetchall()
        return [
            SqlColumn(
                name=row["name"],
                type_name=(row["type"] or "").strip(),
                notnull=bool(row["notnull"]),
                pk=int(row["pk"] or 0),
            )
            for row in rows
            if _IDENT.match(row["name"] or "")
        ]

    def page(
        self,
        offset: int,
        limit: int,
        *,
        columns: list[SqlColumn] | None = None,
        order_by: str | None = None,
        descending: bool = False,
        filters: dict[str, str] | None = None,
    ) -> tuple[int, list[dict]]:
        cols = columns if columns is not None else self.columns()
        select = ", ".join(quote_ident(col.name) for col in cols)
        where, score, params = self._match(cols, filters or {})
        direction = "DESC" if descending else "ASC"
        if order_by:
            sort = f"{quote_ident(order_by)} {direction}"
        else:
            sort = "rowid"
        if score:
            sort = f"({score}) DESC, {sort}"
        count_params = list(params)
        list_params = [*params, *params, limit, offset] if score else [*params, limit, offset]
        with self._connect() as conn:
            total = conn.execute(
                f"SELECT COUNT(*) AS n FROM {self.table_sql}{where}",
                count_params,
            ).fetchone()["n"]
            fetched = conn.execute(
                f"SELECT rowid AS _ag_rowid, {select} FROM {self.table_sql}{where} ORDER BY {sort} LIMIT ? OFFSET ?",
                list_params,
            ).fetchall()
        return int(total), [dict(row) for row in fetched]

    def clear(self) -> int:
        with self._connect() as conn:
            self._require_table(conn)
            cur = conn.execute(f"DELETE FROM {self.table_sql}")
            conn.commit()
            return int(cur.rowcount or 0)

    def execute(self, sql: str) -> str:
        statement = (sql or "").strip()
        if not statement:
            raise ValueError("Enter SQL")
        with self._connect() as conn:
            try:
                cur = conn.execute(statement)
            except sqlite3.ProgrammingError as ex:
                if "one statement" not in str(ex).lower():
                    raise
                conn.executescript(statement)
                conn.commit()
                return "Done"
            if cur.description is None:
                conn.commit()
                changed = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
                return f"{changed} rows changed"
            names = [item[0] for item in cur.description]
            fetched = cur.fetchmany(101)
            more = len(fetched) > 100
            lines = ["\t".join(names)]
            for row in fetched[:100]:
                lines.append("\t".join(_cell(value) for value in row))
            if more:
                lines.append("…")
            return "\n".join(lines)

    def insert(self, columns: list[SqlColumn], values: dict[str, str]) -> None:
        names, params = self._write_pairs(columns, values, skip_empty_rowid=True)
        if not names:
            raise ValueError("Enter at least one value")
        col_sql = ", ".join(quote_ident(name) for name in names)
        marks = ", ".join("?" for _ in names)
        with self._connect() as conn:
            conn.execute(f"INSERT INTO {self.table_sql} ({col_sql}) VALUES ({marks})", params)
            conn.commit()

    def update(self, columns: list[SqlColumn], row: dict, values: dict[str, str]) -> None:
        keys = self._key(columns, row)
        editable = [col for col in columns if col.pk == 0]
        names, params = self._write_pairs(editable, values, skip_empty_rowid=False)
        if not names:
            return
        assignments = ", ".join(f"{quote_ident(name)} = ?" for name in names)
        where, where_params = self._where(keys)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE {self.table_sql} SET {assignments} WHERE {where}",
                [*params, *where_params],
            )
            conn.commit()

    def delete(self, columns: list[SqlColumn], row: dict) -> None:
        where, params = self._where(self._key(columns, row))
        with self._connect() as conn:
            conn.execute(f"DELETE FROM {self.table_sql} WHERE {where}", params)
            conn.commit()

    def _match(self, columns: list[SqlColumn], filters: dict[str, str]) -> tuple[str, str, list]:
        """Substring filters. Rows that match more columns come first."""
        bits: list[str] = []
        params: list[str] = []
        for col in columns:
            text = (filters.get(col.name) or "").strip()
            if not text:
                continue
            expr = f"CAST({quote_ident(col.name)} AS TEXT) LIKE ? ESCAPE '\\'"
            bits.append(f"(CASE WHEN {expr} THEN 1 ELSE 0 END)")
            params.append(_like_param(text))
        if not bits:
            return "", "", []
        score = " + ".join(bits)
        return f" WHERE ({score}) > 0", score, params

    def _connect(self) -> sqlite3.Connection:
        if not self.path.is_file():
            raise FileNotFoundError(f"Database file not found: {self.path}")
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        return conn

    def _require_table(self, conn: sqlite3.Connection) -> None:
        found = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (self.table,),
        ).fetchone()
        if found is None:
            raise ValueError(f"Table not found: {self.table}")

    def _key(self, columns: list[SqlColumn], row: dict) -> list[tuple[str, object]]:
        pk = [(col.name, row.get(col.name)) for col in columns if col.pk > 0]
        if pk:
            return pk
        return [("_ag_rowid", row.get("_ag_rowid"))]

    def _where(self, keys: list[tuple[str, object]]) -> tuple[str, list]:
        if len(keys) == 1 and keys[0][0] == "_ag_rowid":
            return "rowid = ?", [keys[0][1]]
        clause = " AND ".join(f"{quote_ident(name)} = ?" for name, _value in keys)
        return clause, [value for _name, value in keys]

    def _write_pairs(
        self,
        columns: list[SqlColumn],
        values: dict[str, str],
        *,
        skip_empty_rowid: bool,
    ) -> tuple[list[str], list]:
        names: list[str] = []
        params: list = []
        for col in columns:
            raw = values.get(col.name, "")
            text = "" if raw is None else str(raw)
            if skip_empty_rowid and not text.strip() and _rowid_alias(col):
                continue
            if not text.strip():
                if col.notnull and not _rowid_alias(col):
                    raise ValueError(f"Enter {col.name}")
                stored = None
            else:
                stored = text
            names.append(col.name)
            params.append(stored)
        return names, params


def _rowid_alias(col: SqlColumn) -> bool:
    return col.pk > 0 and col.type_name.upper() == "INTEGER"


def _like_param(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.hex()
    return str(value)


class SqliteTable(ft.Column):
    """Rows of one SQLite table.

    db_file is the database path. A relative path is resolved from the process working directory.
    table is the table name.
    can_insert, can_update, and can_delete show Add, Edit, and Delete. All three default to on.
    can_sql shows a field that runs one SQL statement against this file. It defaults to off.
    can_clear shows Clear, which deletes every row after a warning. It defaults to on.
    max_rows_per_page is how many rows one page draws. It defaults to 100.
    """

    def __init__(
        self,
        db_file: str | Path,
        table: str,
        *,
        can_update: bool = True,
        can_insert: bool = True,
        can_delete: bool = True,
        can_sql: bool = False,
        can_clear: bool = True,
        max_rows_per_page: int = _PAGE_SIZE,
        **kwargs,
    ):
        self._store = SqliteTableStore(db_file, table)
        self._can_update = bool(can_update)
        self._can_insert = bool(can_insert)
        self._can_delete = bool(can_delete)
        self._can_sql = bool(can_sql)
        self._can_clear = bool(can_clear)
        self._page_size = max_rows_per_page if max_rows_per_page and max_rows_per_page > 0 else _PAGE_SIZE
        self._page = 0
        self._total = 0
        self._columns: list[SqlColumn] = []
        self._rows: list[dict] = []
        self._error = ""
        self._sort_column: str | None = None
        self._sort_desc = True
        self._filters: dict[str, str] = {}
        kwargs.setdefault("spacing", 8)
        super().__init__(**kwargs)

    def init(self):
        super().init()
        self._status = ft.Text("", size=13, color=AppColors.text_secondary)
        self._header = ft.Row(spacing=0, tight=True)
        self._body = ft.ListView(expand=True, spacing=0, padding=0)
        self._grid = ft.Column(
            spacing=0,
            expand=True,
            horizontal_alignment=ft.CrossAxisAlignment.START,
            controls=[
                ft.Container(content=self._header, bgcolor=_HEADER_BG),
                ft.Container(content=self._body, expand=True),
            ],
        )
        self._prev = ft.IconButton(icon=ft.Icons.CHEVRON_LEFT, tooltip="Previous", on_click=self._prev_page)
        self._next = ft.IconButton(icon=ft.Icons.CHEVRON_RIGHT, tooltip="Next", on_click=self._next_page)
        self._page_label = ft.Text("", size=13, color=AppColors.text_secondary)
        add = ft.FilledButton(
            "Add",
            icon=ft.Icons.ADD,
            height=40,
            style=accent_button_style(),
            visible=self._can_insert,
            on_click=lambda _e: self._open_form(None),
        )
        clear = ft.OutlinedButton(
            content="Clear",
            icon=ft.Icons.DELETE_SWEEP,
            height=40,
            visible=self._can_clear,
            tooltip="Delete every row",
            on_click=self._ask_clear,
        )
        self._search_btn = ft.IconButton(
            icon=ft.Icons.SEARCH,
            tooltip="Search",
            on_click=self._open_search,
        )
        toolbar = ft.Row(
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                add,
                clear,
                self._search_btn,
                ft.IconButton(icon=ft.Icons.REFRESH, tooltip="Refresh", on_click=self._on_refresh),
                self._prev,
                self._page_label,
                self._next,
            ],
        )
        self._sql = ft.TextField(
            hint_text="SQL",
            expand=True,
            dense=True,
            visible=self._can_sql,
            filled=True,
            bgcolor=AppColors.field_fill,
            border_radius=12,
            on_submit=self._run_sql,
        )
        sql_row = ft.Row(
            visible=self._can_sql,
            spacing=8,
            controls=[
                self._sql,
                ft.FilledButton("Run", height=40, style=accent_button_style(), on_click=self._run_sql),
            ],
        )
        self.controls = [
            toolbar,
            sql_row,
            self._status,
            ft.Container(
                expand=True,
                border=ft.border.all(1, _ROW_BORDER),
                border_radius=12,
                clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                content=ft.Row(
                    expand=True,
                    scroll=ft.ScrollMode.AUTO,
                    alignment=ft.MainAxisAlignment.START,
                    vertical_alignment=ft.CrossAxisAlignment.START,
                    controls=[self._grid],
                ),
            ),
        ]
        self.reload()

    def reload(self) -> None:
        try:
            self._columns = self._store.columns()
            if self._sort_column and self._sort_column not in {col.name for col in self._columns}:
                self._sort_column = None
            offset = self._page * self._page_size
            self._total, self._rows = self._store.page(
                offset,
                self._page_size,
                columns=self._columns,
                order_by=self._sort_column,
                descending=self._sort_desc,
                filters=self._filters,
            )
            if self._rows == [] and self._page > 0:
                self._page -= 1
                self._total, self._rows = self._store.page(
                    self._page * self._page_size,
                    self._page_size,
                    columns=self._columns,
                    order_by=self._sort_column,
                    descending=self._sort_desc,
                    filters=self._filters,
                )
            self._error = ""
        except Exception as ex:
            self._columns = []
            self._rows = []
            self._total = 0
            self._error = str(ex) or "Failed to read the table"
        self._paint()

    def _push(self) -> None:
        """Send a later change. The first paint happens inside init, before the control is on the page."""
        if getattr(self, "page", None) is None:
            return
        self.update()

    def _paint(self) -> None:
        pages = max(1, (self._total + self._page_size - 1) // self._page_size)
        self._page_label.value = f"{self._page + 1} / {pages}"
        self._prev.disabled = self._page <= 0
        self._next.disabled = (self._page + 1) * self._page_size >= self._total
        self._search_btn.icon_color = AppColors.accent if self._active_filters() else None
        if self._error:
            self._status.value = self._error
        elif self._active_filters():
            self._status.value = f"{self._total} matching rows"
        else:
            self._status.value = f"{self._total} rows"
        self._status.color = "#DC2626" if self._error else AppColors.text_secondary
        actions = 96 if (self._can_update or self._can_delete) else 0
        self._grid.width = 220 * len(self._columns) + actions
        self._header.controls = self._header_cells()
        self._body.controls = self._body_rows()

    def _header_cells(self) -> list[ft.Control]:
        cells = []
        if self._can_update or self._can_delete:
            cells.append(self._cell("", header=True, width=96))
        for col in self._columns:
            label = col.name
            if self._sort_column == col.name:
                label = f"{col.name} {'↓' if self._sort_desc else '↑'}"
            cells.append(
                self._cell(
                    label,
                    header=True,
                    tooltip=col.name,
                    on_click=lambda _e, name=col.name: self._sort_by(name),
                )
            )
        return cells

    def _body_rows(self) -> list[ft.Control]:
        if not self._rows and not self._error:
            return [
                ft.Container(
                    padding=16,
                    content=ft.Text("No rows", size=13, color=AppColors.text_secondary),
                )
            ]
        painted = []
        for row in self._rows:
            cells = []
            if self._can_update or self._can_delete:
                cells.append(self._actions(row))
            cells.extend(self._cell(_cell(row.get(col.name))) for col in self._columns)
            painted.append(
                ft.Container(
                    border=ft.Border(bottom=ft.BorderSide(1, _ROW_BORDER)),
                    content=ft.Row(spacing=0, tight=True, controls=cells),
                )
            )
        return painted

    def _actions(self, row: dict) -> ft.Control:
        buttons = []
        if self._can_update:
            buttons.append(
                ft.IconButton(
                    icon=ft.Icons.EDIT_OUTLINED,
                    tooltip="Edit",
                    icon_size=18,
                    on_click=lambda _e, current=row: self._open_form(current),
                )
            )
        if self._can_delete:
            buttons.append(
                ft.IconButton(
                    icon=ft.Icons.DELETE_OUTLINE,
                    tooltip="Delete",
                    icon_size=18,
                    on_click=lambda _e, current=row: self._ask_delete(current),
                )
            )
        return ft.Container(width=96, content=ft.Row(spacing=0, tight=True, controls=buttons))

    def _cell(
        self,
        text: str,
        *,
        header: bool = False,
        width: float = 220,
        tooltip: str | None = None,
        on_click=None,
    ) -> ft.Control:
        return ft.Container(
            width=width,
            padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            tooltip=tooltip if tooltip is not None else (text or None),
            ink=on_click is not None,
            on_click=on_click,
            content=ft.Text(
                text,
                size=12 if header else 13,
                weight=ft.FontWeight.W_600 if header else ft.FontWeight.W_400,
                color=AppColors.text_secondary if header else AppColors.text_primary,
                no_wrap=True,
                overflow=ft.TextOverflow.ELLIPSIS,
            ),
        )

    def _active_filters(self) -> dict[str, str]:
        return {name: text for name, text in self._filters.items() if (text or "").strip()}

    def _sort_by(self, name: str) -> None:
        if self._sort_column == name:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_column = name
            self._sort_desc = True
        self._page = 0
        self.reload()
        self._push()

    def _run_sql(self, _e=None) -> None:
        try:
            message = self._store.execute(self._sql.value or "")
        except Exception as ex:
            self._error = str(ex) or "SQL failed"
            self._paint()
            self._push()
            return
        self._page = 0
        self.reload()
        self._status.value = message.split("\n", 1)[0] if "\n" in message else message
        self._push()
        page = self.page
        if page is None or "\n" not in message:
            return
        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("SQL result"),
                content=ft.Text(message, selectable=True, size=12, font_family="monospace"),
                actions=[ft.TextButton("Close", on_click=lambda _e: page.pop_dialog())],
            )
        )

    def _open_search(self, _e=None) -> None:
        page = self.page
        if page is None or not self._columns:
            return
        fields = {
            col.name: ft.TextField(
                label=col.name,
                value=self._filters.get(col.name, ""),
                filled=True,
                bgcolor=AppColors.field_fill,
                border_radius=12,
            )
            for col in self._columns
        }
        err = ft.Text("", size=12, color="#DC2626")

        def close(_e=None):
            page.pop_dialog()

        def apply_search(_e=None):
            self._filters = {name: field.value or "" for name, field in fields.items()}
            self._page = 0
            close()
            self.reload()
            self._push()

        def clear_search(_e=None):
            self._filters = {}
            self._page = 0
            close()
            self.reload()
            self._push()

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("Search"),
                content=ft.Column(
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    width=420,
                    height=min(360, 56 * max(1, len(fields)) + 48),
                    spacing=12,
                    controls=[
                        ft.Text(
                            "Fill any columns. A row ranks higher when more of those values occur in it.",
                            size=13,
                            color=AppColors.text_secondary,
                        ),
                        *fields.values(),
                        err,
                    ],
                ),
                actions=[
                    ft.TextButton("Clear", on_click=clear_search),
                    ft.TextButton("Cancel", on_click=close),
                    ft.FilledButton("Search", style=accent_button_style(), on_click=apply_search),
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )
        )

    def _ask_clear(self, _e=None) -> None:
        page = self.page
        if page is None:
            return

        def close(_e=None):
            page.pop_dialog()

        def confirm(_e=None):
            try:
                removed = self._store.clear()
            except Exception as ex:
                close()
                self._error = str(ex) or "Clear failed"
                self._paint()
                self._push()
                return
            close()
            self._page = 0
            self._filters = {}
            self.reload()
            self._status.value = f"Cleared {removed} rows"
            self._push()

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("Clear table?"),
                content=ft.Text(
                    f"Every row in {self._store.table} will be deleted. This cannot be undone.",
                    color="#DC2626",
                ),
                actions=[
                    ft.TextButton("Cancel", on_click=close),
                    ft.FilledButton("Clear", on_click=confirm),
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )
        )

    def _on_refresh(self, _e=None) -> None:
        self.reload()
        self._push()

    def _prev_page(self, _e=None) -> None:
        if self._page <= 0:
            return
        self._page -= 1
        self.reload()
        self._push()

    def _next_page(self, _e=None) -> None:
        if (self._page + 1) * self._page_size >= self._total:
            return
        self._page += 1
        self.reload()
        self._push()

    def _open_form(self, row: dict | None) -> None:
        page = self.page
        if page is None or not self._columns:
            return
        creating = row is None
        fields: dict[str, ft.TextField] = {}
        for col in self._columns:
            locked = (not creating) and col.pk > 0
            fields[col.name] = ft.TextField(
                label=col.name,
                value="" if creating else _cell(row.get(col.name)),
                read_only=locked,
                filled=True,
                bgcolor=AppColors.field_fill,
                border_radius=12,
            )
        err = ft.Text("", size=12, color="#DC2626")

        def close(_e=None):
            page.pop_dialog()

        def save(_e=None):
            payload = {name: field.value or "" for name, field in fields.items()}
            try:
                if creating:
                    self._store.insert(self._columns, payload)
                else:
                    self._store.update(self._columns, row, payload)
            except Exception as ex:
                err.value = str(ex) or "Save failed"
                page.update()
                return
            close()
            self.reload()
            self._push()

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("New row" if creating else "Edit row"),
                content=ft.Column(
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    width=420,
                    height=min(360, 56 * max(1, len(fields)) + 24),
                    spacing=12,
                    controls=[*fields.values(), err],
                ),
                actions=[
                    ft.TextButton("Cancel", on_click=close),
                    ft.FilledButton("Save", style=accent_button_style(), on_click=save),
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )
        )

    def _ask_delete(self, row: dict) -> None:
        page = self.page
        if page is None:
            return
        label = ", ".join(
            f"{col.name}={_cell(row.get(col.name))}" for col in self._columns if col.pk > 0
        ) or f"row {row.get('_ag_rowid')}"

        def close(_e=None):
            page.pop_dialog()

        def confirm(_e=None):
            try:
                self._store.delete(self._columns, row)
            except Exception as ex:
                close()
                self._error = str(ex) or "Delete failed"
                self._paint()
                self._push()
                return
            close()
            self.reload()
            self._push()

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("Delete row"),
                content=ft.Text(f"Delete {label}?"),
                actions=[
                    ft.TextButton("Cancel", on_click=close),
                    ft.FilledButton("Delete", on_click=confirm),
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )
        )

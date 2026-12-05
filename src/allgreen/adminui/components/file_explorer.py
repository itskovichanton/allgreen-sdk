"""File explorer: folders, sizes, dates, download. root_dir blocks navigating above it."""

import asyncio
import stat as statmod
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re

import flet as ft

from src.allgreen.adminui.theme import AppColors, accent_button_style

_ROW_BORDER = "#E2E8F0"
_HEADER_BG = "#F8FAFC"
_SELECTED_BG = AppColors.accent_soft
_SORT_NAME = "name"
_SORT_MTIME = "mtime"


def _compile(pattern: str | re.Pattern | None) -> re.Pattern | None:
    if pattern is None or pattern == "":
        return None
    if isinstance(pattern, re.Pattern):
        return pattern
    try:
        return re.compile(pattern)
    except re.error as ex:
        raise ValueError(f"Invalid regular expression: {pattern}") from ex


def _as_dir(value: str | Path | None) -> Path | None:
    if value is None or value == "":
        return None
    return Path(value).expanduser().resolve()


def format_size(num: int) -> str:
    size = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{int(num)} B"


def _format_mtime(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError):
        return ""


@dataclass
class _Entry:
    name: str
    path: Path
    is_dir: bool
    size: int
    mtime: float


class FileExplorer(ft.Column):
    """File and folder list.

    file_filter and folder_filter are regular expressions on the name (not the full path).
    Empty shows all files or all folders.
    searching_enabled adds a search field: substring narrows the list; regex filters still apply.
    Only the current page (page_size) is sent to the browser; filters apply to the whole directory.
    If root_dir is set, navigation above that folder is blocked.
    can_upload_multiple_file / can_upload_mutiple_file and can_upload_single_file show Upload.
    can_delete_file and can_rename_file apply to the selected file; delete requires confirmation.
    """

    def __init__(
        self,
        root_dir: str | Path | None = None,
        file_filter: str | re.Pattern | None = None,
        folder_filter: str | re.Pattern | None = None,
        searching_enabled: bool = False,
        page_size: int = 100,
        can_upload_multiple_file: bool = False,
        can_upload_mutiple_file: bool = False,
        can_upload_single_file: bool = False,
        can_delete_file: bool = False,
        can_rename_file: bool = False,
        **kwargs,
    ):
        self._root = _as_dir(root_dir)
        self._file_re = _compile(file_filter)
        self._folder_re = _compile(folder_filter)
        self._searching_enabled = bool(searching_enabled)
        self._page_size = page_size if page_size and page_size > 0 else 100
        self._upload_multiple = bool(can_upload_multiple_file or can_upload_mutiple_file)
        self._upload_single = bool(can_upload_single_file)
        self._can_upload = self._upload_multiple or self._upload_single
        self._can_delete = bool(can_delete_file)
        self._can_rename = bool(can_rename_file)
        self._query = ""
        self._sort = _SORT_NAME
        self._page = 0
        self._dirs: list[_Entry] = []
        self._files: list[_Entry] = []
        self._error: str | None = None
        self._notice: str | None = None
        self._load_gen = 0
        self._selected_path: str | None = None
        self._cwd = self._root if self._root is not None else Path.cwd().resolve()
        kwargs.setdefault("expand", True)
        kwargs.setdefault("spacing", 8)
        super().__init__(**kwargs)

    def init(self):
        super().init()
        self._path_text = ft.Text(
            "",
            size=13,
            color=AppColors.text_primary,
            expand=True,
            no_wrap=True,
        )
        self._up_btn = ft.IconButton(
            icon=ft.Icons.ARROW_UPWARD,
            tooltip="Up",
            on_click=self._go_up,
        )
        self._sort_dd = ft.Dropdown(
            label="Sort",
            width=190,
            dense=True,
            value=_SORT_NAME,
            enable_search=False,
            options=[
                ft.DropdownOption(key=_SORT_NAME, text="By name"),
                ft.DropdownOption(key=_SORT_MTIME, text="By date"),
            ],
            on_select=self._on_sort,
        )
        self._busy = ft.ProgressRing(
            width=18,
            height=18,
            stroke_width=2,
            color=AppColors.accent,
            visible=False,
        )
        self._refresh_btn = ft.IconButton(
            icon=ft.Icons.REFRESH,
            tooltip="Refresh",
            on_click=lambda _e: self._kick_load(),
        )
        self._rows = ft.ListView(expand=True, spacing=0, padding=0)
        self._prev_btn = ft.IconButton(
            icon=ft.Icons.CHEVRON_LEFT,
            tooltip="Previous",
            on_click=self._prev_page,
        )
        self._next_btn = ft.IconButton(
            icon=ft.Icons.CHEVRON_RIGHT,
            tooltip="Next",
            on_click=self._next_page,
        )
        self._page_label = ft.Text("", size=13, color=AppColors.text_secondary)
        self._pager = ft.Row(
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[self._prev_btn, self._page_label, self._next_btn],
        )
        self._upload_btn = ft.FilledButton(
            "Upload",
            icon=ft.Icons.UPLOAD_FILE,
            height=40,
            style=accent_button_style(),
            visible=self._can_upload,
            on_click=lambda e: asyncio.create_task(self._upload(e)),
        )
        self._delete_btn = ft.OutlinedButton(
            "Delete",
            icon=ft.Icons.DELETE_OUTLINE,
            height=40,
            visible=self._can_delete,
            disabled=True,
            on_click=self._ask_delete,
        )
        self._rename_btn = ft.OutlinedButton(
            "Rename",
            icon=ft.Icons.DRIVE_FILE_RENAME_OUTLINE,
            height=40,
            visible=self._can_rename,
            disabled=True,
            on_click=self._ask_rename,
        )
        self._actions = ft.Row(
            spacing=8,
            visible=self._can_upload or self._can_delete or self._can_rename,
            controls=[self._upload_btn, self._delete_btn, self._rename_btn],
        )
        self._status = ft.Text("Loading…", size=12, color=AppColors.text_secondary)
        self._search_field = ft.TextField(
            hint_text="Search by name",
            expand=True,
            dense=True,
            bgcolor=AppColors.field_fill,
            border_color=ft.Colors.TRANSPARENT,
            focused_border_color=AppColors.accent,
            border_radius=12,
            on_submit=self._apply_search,
        )
        self._search_bar = ft.Row(
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                self._search_field,
                ft.FilledButton(
                    "Search",
                    icon=ft.Icons.SEARCH,
                    height=40,
                    style=accent_button_style(),
                    on_click=self._apply_search,
                ),
            ],
        )
        self.controls = [
            ft.Row(
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    self._up_btn,
                    ft.Icon(ft.Icons.FOLDER_OPEN, color=AppColors.accent, size=22),
                    self._path_text,
                    self._sort_dd,
                    self._refresh_btn,
                    self._busy,
                ],
            ),
            self._actions,
            ft.Container(
                bgcolor=_HEADER_BG,
                border_radius=8,
                padding=ft.padding.symmetric(horizontal=12, vertical=8),
                content=ft.Row(
                    spacing=8,
                    controls=[
                        ft.Container(width=28),
                        ft.Text("Name", expand=True, size=12, weight=ft.FontWeight.W_600, color=AppColors.text_secondary),
                        ft.Container(
                            width=100,
                            content=ft.Text("Size", size=12, weight=ft.FontWeight.W_600, color=AppColors.text_secondary),
                        ),
                        ft.Container(
                            width=150,
                            content=ft.Text("Modified", size=12, weight=ft.FontWeight.W_600, color=AppColors.text_secondary),
                        ),
                        ft.Container(width=48),
                    ],
                ),
            ),
            self._rows,
            self._pager,
            *([self._search_bar] if self._searching_enabled else []),
            self._status,
        ]
        self._kick_load()

    def _attached(self) -> bool:
        return getattr(self, "_parent", None) is not None

    def _kick_load(self):
        try:
            asyncio.get_running_loop().create_task(self._reload_async())
        except RuntimeError:
            self._reload()

    async def _reload_async(self):
        self._load_gen += 1
        gen = self._load_gen
        self._busy.visible = True
        self._refresh_btn.disabled = True
        self._sync_chrome()
        if self._attached():
            self.update()
        try:
            dirs, files, error = await asyncio.to_thread(self._scan_parts)
        except Exception as ex:
            dirs, files, error = [], [], str(ex)
        if gen != self._load_gen:
            return
        self._dirs, self._files, self._error = dirs, files, error
        self._page = 0
        self._busy.visible = False
        self._refresh_btn.disabled = False
        self._render(update=True)

    def _reload(self, update: bool = False):
        try:
            self._dirs, self._files, self._error = self._scan_parts()
        except Exception as ex:
            self._dirs, self._files, self._error = [], [], str(ex)
        self._page = 0
        self._busy.visible = False
        self._refresh_btn.disabled = False
        self._render(update=update)

    def _apply_search(self, _e=None):
        self._query = (self._search_field.value or "").strip()
        self._page = 0
        if not self._busy.visible:
            self._render(update=True)

    def _on_sort(self, e):
        self._sort = e.control.value or _SORT_NAME
        self._page = 0
        if not self._busy.visible:
            self._render(update=True)

    def _prev_page(self, _e=None):
        if self._page <= 0:
            return
        self._page -= 1
        self._render(update=True)

    def _next_page(self, _e=None):
        shown = self._ordered()
        if (self._page + 1) * self._page_size >= len(shown):
            return
        self._page += 1
        self._render(update=True)

    def _matches_query(self, name: str) -> bool:
        if not self._query:
            return True
        return self._query.casefold() in name.casefold()

    def _resolve_inside(self, path: Path) -> Path | None:
        try:
            resolved = path.resolve()
        except OSError:
            return None
        root = self._root
        if root is None:
            return resolved
        if resolved == root or root in resolved.parents:
            return resolved
        return None

    def _can_go_up(self) -> bool:
        parent = self._cwd.parent
        if parent == self._cwd:
            return False
        return self._resolve_inside(parent) is not None

    def _path_label(self) -> str:
        cwd = self._cwd
        if self._root is None:
            return str(cwd)
        try:
            rel = cwd.relative_to(self._root)
        except ValueError:
            return str(cwd)
        if str(rel) == ".":
            return str(self._root)
        return str(self._root / rel)

    def _sync_chrome(self):
        self._path_text.value = self._path_label()
        self._up_btn.disabled = self._busy.visible or not self._can_go_up()
        if not self._can_go_up() and self._root is not None:
            self._up_btn.tooltip = "Cannot go above this folder"
        else:
            self._up_btn.tooltip = "Up"

    def _go_up(self, _e=None):
        if not self._can_go_up() or self._busy.visible:
            return
        parent = self._resolve_inside(self._cwd.parent)
        if parent is None:
            return
        self._cwd = parent
        self._selected_path = None
        self._kick_load()

    def _enter(self, path: Path):
        if self._busy.visible:
            return
        resolved = self._resolve_inside(path)
        if resolved is None or not resolved.is_dir():
            return
        self._cwd = resolved
        self._selected_path = None
        self._kick_load()

    def _on_row_click(self, path: Path, is_dir: bool):
        if is_dir and not (self._can_upload or self._can_delete or self._can_rename):
            self._enter(path)
            return
        if is_dir and self._selected_path == str(path):
            self._enter(path)
            return
        self._selected_path = str(path)
        self._render(update=True)

    def _selected_entry(self) -> _Entry | None:
        if not self._selected_path:
            return None
        for entry in (*self._dirs, *self._files):
            if str(entry.path) == self._selected_path:
                return entry
        return None

    def _sync_actions(self):
        entry = self._selected_entry()
        if self._selected_path and entry is None:
            self._selected_path = None
            entry = None
        file_selected = entry is not None and not entry.is_dir and not self._busy.visible
        self._delete_btn.disabled = not file_selected
        self._rename_btn.disabled = not file_selected
        self._upload_btn.disabled = self._busy.visible

    def _safe_name(self, name: str) -> str | None:
        base = Path(name or "").name.strip()
        if not base or base in (".", "..") or "/" in base or "\\" in base or "\x00" in base:
            return None
        return base

    def _dest_for(self, name: str) -> Path | None:
        base = self._safe_name(name)
        if base is None:
            return None
        if self._file_re is not None and self._file_re.search(base) is None:
            return None
        dest = self._resolve_inside(self._cwd / base)
        if dest is None or dest.parent != self._cwd.resolve():
            return None
        return dest

    def _store_one(self, name: str, data: bytes) -> str:
        dest = self._dest_for(name)
        if dest is None:
            raise ValueError(f"Cannot upload {name}")
        if dest.exists() and not dest.is_file():
            raise ValueError(f"{name} is already a folder")
        dest.write_bytes(data)
        return dest.name

    def _store_picked(self, files) -> tuple[list[str], list[str]]:
        saved: list[str] = []
        errors: list[str] = []
        for item in files:
            name = getattr(item, "name", "") or ""
            data = getattr(item, "bytes", None)
            path = getattr(item, "path", None)
            try:
                if data is None and path:
                    data = Path(path).read_bytes()
                if data is None:
                    raise ValueError(f"Empty file {name}")
                saved.append(self._store_one(name, data))
            except Exception as ex:
                errors.append(str(ex))
        return saved, errors

    async def _upload(self, _e=None):
        if not self._can_upload or self._busy.visible:
            return
        multiple = self._upload_multiple
        try:
            files = await ft.FilePicker().pick_files(
                dialog_title="Upload files" if multiple else "Upload file",
                allow_multiple=multiple,
                with_data=True,
            )
        except Exception as ex:
            self._status.value = f"Could not open file picker: {ex}"
            self.update()
            return
        if not files:
            return
        if not multiple:
            files = files[:1]
        try:
            saved, errors = await asyncio.to_thread(self._store_picked, files)
        except Exception as ex:
            saved, errors = [], [str(ex)]
        parts = []
        if saved:
            parts.append("Uploaded: " + ", ".join(saved))
        if errors:
            parts.append("Errors: " + "; ".join(errors))
        self._notice = ". ".join(parts) or "Nothing uploaded"
        self._kick_load()

    def _ask_delete(self, _e=None):
        entry = self._selected_entry()
        page = getattr(self, "page", None)
        if entry is None or entry.is_dir or page is None:
            self._status.value = "Select a file"
            if self._attached():
                self.update()
            return
        done = {"v": False}

        async def _ok(_e=None):
            if done["v"]:
                return
            done["v"] = True
            page.pop_dialog()
            await self._confirm_delete()

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Delete file"),
            content=ft.Text(f"Delete «{entry.name}»?"),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _e: page.pop_dialog()),
                ft.FilledButton("Delete", on_click=lambda e: asyncio.create_task(_ok(e))),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.show_dialog(dlg)

    async def _confirm_delete(self):
        try:
            name = await asyncio.to_thread(self._delete_selected_file)
        except Exception as ex:
            self._status.value = str(ex)
            if self._attached():
                self.update()
            return
        self._notice = f"Deleted {name}"
        self._kick_load()

    def _delete_selected_file(self) -> str:
        entry = self._selected_entry()
        if entry is None or entry.is_dir:
            raise ValueError("Select a file")
        resolved = self._resolve_inside(entry.path)
        if (
            resolved is None
            or not resolved.is_file()
            or (self._file_re is not None and self._file_re.search(resolved.name) is None)
        ):
            raise ValueError("File not available")
        resolved.unlink()
        self._selected_path = None
        return resolved.name

    def _ask_rename(self, _e=None):
        entry = self._selected_entry()
        page = getattr(self, "page", None)
        if entry is None or entry.is_dir or page is None:
            self._status.value = "Select a file"
            if self._attached():
                self.update()
            return
        field = ft.TextField(label="New name", value=entry.name, autofocus=True, dense=True)

        def _close(_e=None):
            page.pop_dialog()

        done = {"v": False}

        async def _ok(_e=None):
            if done["v"]:
                return
            done["v"] = True
            new_name = (field.value or "").strip()
            page.pop_dialog()
            try:
                name = await asyncio.to_thread(self._rename_selected, new_name)
            except Exception as ex:
                self._status.value = str(ex)
                if self._attached():
                    self.update()
                return
            self._notice = f"Renamed to {name}"
            self._kick_load()

        field.on_submit = lambda e: asyncio.create_task(_ok(e))
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Rename file"),
            content=field,
            actions=[
                ft.TextButton("Cancel", on_click=_close),
                ft.FilledButton("Save", on_click=lambda e: asyncio.create_task(_ok(e))),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.show_dialog(dlg)

    def _rename_selected(self, new_name: str) -> str:
        entry = self._selected_entry()
        if entry is None or entry.is_dir:
            raise ValueError("Select a file")
        src = self._resolve_inside(entry.path)
        dest = self._dest_for(new_name)
        if src is None or not src.is_file() or dest is None:
            raise ValueError("Invalid name")
        if dest.exists():
            raise ValueError("Name already exists")
        src.rename(dest)
        self._selected_path = str(dest)
        return dest.name

    async def _download(self, path: Path):
        resolved = self._resolve_inside(path)
        if (
            resolved is None
            or not resolved.is_file()
            or (self._file_re is not None and self._file_re.search(resolved.name) is None)
        ):
            self._status.value = "File not available"
            self.update()
            return
        try:
            data = await asyncio.to_thread(resolved.read_bytes)
        except OSError as ex:
            self._status.value = f"Could not read file: {ex}"
            self.update()
            return
        self._status.value = f"Downloading {resolved.name}"
        self.update()
        try:
            await ft.FilePicker().save_file(
                dialog_title="Download file",
                file_name=resolved.name,
                src_bytes=data or b"\x00",
            )
        except Exception as ex:
            self._status.value = f"Download failed: {ex}"
            self.update()
            return
        self._status.value = f"File {resolved.name} sent to browser downloads"
        self.update()

    def _ordered(self) -> list[_Entry]:
        dirs = [e for e in self._dirs if self._matches_query(e.name)]
        files = [e for e in self._files if self._matches_query(e.name)]
        if self._sort == _SORT_MTIME:
            key = lambda e: (-e.mtime, e.name.casefold())
        else:
            key = lambda e: e.name.casefold()
        return sorted(dirs, key=key) + sorted(files, key=key)

    def _render(self, update: bool = False):
        self._sync_chrome()
        shown = self._ordered()
        total = len(shown)
        pages = max(1, (total + self._page_size - 1) // self._page_size)
        if self._page >= pages:
            self._page = pages - 1
        if self._page < 0:
            self._page = 0
        start = self._page * self._page_size
        chunk = shown[start:start + self._page_size]
        if self._error and not chunk:
            self._rows.controls = [self._empty(self._error)]
        elif not chunk:
            self._rows.controls = [self._empty("No files or folders match the filter")]
        else:
            self._rows.controls = [
                self._entry_row(
                    e.name,
                    "—" if e.is_dir else format_size(e.size),
                    _format_mtime(e.mtime),
                    e.path,
                    is_dir=e.is_dir,
                )
                for e in chunk
            ]
        n_dirs = sum(1 for e in shown if e.is_dir)
        n_files = total - n_dirs
        self._status.value = self._error or self._notice or f"Folders: {n_dirs}, files: {n_files}"
        self._notice = None
        self._sync_actions()
        if total == 0:
            self._page_label.value = "0"
        else:
            self._page_label.value = f"{start + 1}–{start + len(chunk)} of {total}"
        self._pager.visible = total > self._page_size
        self._prev_btn.disabled = self._page <= 0
        self._next_btn.disabled = start + self._page_size >= total
        if update and self._attached():
            self.update()

    def _scan_parts(self) -> tuple[list[_Entry], list[_Entry], str | None]:
        cwd = self._cwd
        if not cwd.is_dir():
            return [], [], "Folder not found"
        try:
            raw = list(cwd.iterdir())
        except OSError as ex:
            return [], [], f"Could not read folder: {ex}"

        dirs: list[_Entry] = []
        files: list[_Entry] = []
        for entry in raw:
            item = self._read_entry(entry)
            if item is None:
                continue
            if item.is_dir:
                if self._folder_re is not None and self._folder_re.search(item.name) is None:
                    continue
                dirs.append(item)
            else:
                if self._file_re is not None and self._file_re.search(item.name) is None:
                    continue
                files.append(item)
        return dirs, files, None

    def _read_entry(self, entry: Path) -> _Entry | None:
        try:
            st = entry.lstat()
        except OSError:
            return None
        if statmod.S_ISLNK(st.st_mode):
            resolved = self._resolve_inside(entry)
            if resolved is None:
                return None
            try:
                st = resolved.stat()
            except OSError:
                return None
            path = resolved
        else:
            path = entry
        is_dir = statmod.S_ISDIR(st.st_mode)
        if not is_dir and not statmod.S_ISREG(st.st_mode):
            return None
        return _Entry(name=entry.name, path=path, is_dir=is_dir, size=st.st_size, mtime=st.st_mtime)

    def _empty(self, text: str) -> ft.Control:
        return ft.Container(
            padding=ft.padding.symmetric(horizontal=12, vertical=16),
            content=ft.Text(text, size=14, color=AppColors.text_secondary),
        )

    def _entry_row(self, name: str, size: str, modified: str, path: Path, *, is_dir: bool) -> ft.Control:
        icon = ft.Icons.FOLDER_OUTLINED if is_dir else ft.Icons.INSERT_DRIVE_FILE_OUTLINED
        icon_color = AppColors.accent if is_dir else AppColors.text_secondary
        action: ft.Control
        if is_dir:
            action = ft.Container(width=48)
        else:
            action = ft.IconButton(
                icon=ft.Icons.DOWNLOAD,
                tooltip="Download",
                icon_color=AppColors.accent,
                on_click=lambda _e, p=path: asyncio.create_task(self._download(p)),
            )
        selected = self._selected_path == str(path)
        return ft.Container(
            ink=True,
            bgcolor=_SELECTED_BG if selected else None,
            on_click=lambda _e, p=path, d=is_dir: self._on_row_click(p, d),
            border=ft.Border(bottom=ft.BorderSide(1, _ROW_BORDER)),
            padding=ft.padding.symmetric(horizontal=8, vertical=0),
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(icon, size=20, color=icon_color),
                    ft.Text(name, expand=True, size=14, color=AppColors.text_primary),
                    ft.Container(
                        width=100,
                        content=ft.Text(size, size=13, color=AppColors.text_secondary),
                    ),
                    ft.Container(
                        width=150,
                        content=ft.Text(modified, size=13, color=AppColors.text_secondary),
                    ),
                    action,
                ],
            ),
        )

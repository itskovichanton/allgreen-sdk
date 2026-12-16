"""Checklist: every registered moment, with an editable allowed gap."""

import datetime

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminui.pages.nav import AppNav
from src.allgreen.adminui.pages.shell import AppShell
from src.allgreen.adminui.theme import AppColors, accent_button_style
from src.allgreen.moments import DEFAULT_LATE_TOLERANCE_MIN, Moments


def _split(hours: float) -> tuple[int, int, int, int]:
    """Days, hours, minutes, and leftover seconds (a gap can be shorter than a minute)."""
    total = max(0, int(round(float(hours) * 3600)))
    days, rest = divmod(total, 24 * 3600)
    hrs, rest = divmod(rest, 3600)
    minutes, seconds = divmod(rest, 60)
    return days, hrs, minutes, seconds


def _join(days: str, hours: str, minutes: str, seconds: str) -> float:
    def n(raw: str) -> int:
        text = (raw or "").strip()
        if not text:
            return 0
        return int(text)

    return n(days) * 24 + n(hours) + n(minutes) / 60 + n(seconds) / 3600


def _gap_label(hours: float) -> str:
    total = max(0, int(round(float(hours) * 3600)))
    return str(datetime.timedelta(seconds=total))


# Flet sends every control to the client. A full editor per moment does not scale,
# so the page shows this many summary rows and builds an editor only when opened.
_PAGE_SIZE = 40


@bean
class ChecklistPage:
    """Shared shell: change how long each moment may wait before it is overdue."""

    app_shell: AppShell
    app_nav: AppNav
    moments: Moments

    def init(self, **kwargs):
        self.app_nav.register(
            "Checklist",
            "/checklist",
            icon=ft.Icons.CHECKLIST,
            order=15,
            mount=self.mount,
            summary="Moments this service publishes, and how long each one may wait before it is overdue.",
        )

    def mount(self, page: ft.Page) -> None:
        status = ft.Text("", size=13, color=AppColors.text_secondary)
        host = ft.Column(spacing=8)
        stored = {"rows": []}
        page_no = {"n": 0}
        search = ft.TextField(
            label="Find",
            hint_text="Name, text, or checklist",
            width=360,
            filled=True,
            bgcolor=AppColors.field_fill,
            border_color=ft.Colors.TRANSPARENT,
            focused_border_color=AppColors.accent,
            border_radius=12,
            color=AppColors.text_primary,
            on_change=lambda _e: _search(),
        )
        page_label = ft.Text("", size=13, color=AppColors.text_secondary)
        prev_btn = ft.OutlinedButton(content="Previous", on_click=lambda _e: _turn(-1))
        next_btn = ft.OutlinedButton(content="Next", on_click=lambda _e: _turn(1))

        def _load() -> None:
            stored["rows"] = self.moments.list_moments()

        def _matched() -> list:
            query = (search.value or "").strip().lower()
            rows = stored["rows"]
            if not query:
                return rows
            return [
                view for view in rows
                if query in view.name.lower()
                or query in (view.text or "").lower()
                or query in (view.checklist or "").lower()
                or query in (view.checklist_title or "").lower()
            ]

        def _remember(view) -> None:
            for index, old in enumerate(stored["rows"]):
                if old.name == view.name:
                    stored["rows"][index] = view
                    return

        def paint() -> None:
            rows = _matched()
            pages = max(1, (len(rows) + _PAGE_SIZE - 1) // _PAGE_SIZE)
            page_no["n"] = min(page_no["n"], pages - 1)
            start = page_no["n"] * _PAGE_SIZE
            chunk = rows[start:start + _PAGE_SIZE]
            host.controls.clear()
            if not stored["rows"]:
                host.controls.append(
                    ft.Text(
                        "No moments yet. They show up here after the service registers them.",
                        size=14,
                        color=AppColors.text_secondary,
                    )
                )
            elif not chunk:
                host.controls.append(
                    ft.Text(
                        "No moments match this search.",
                        size=14,
                        color=AppColors.text_secondary,
                    )
                )
            else:
                for view in chunk:
                    host.controls.append(_row(view))
            if not rows:
                page_label.value = ""
            else:
                last = min(start + _PAGE_SIZE, len(rows))
                page_label.value = f"{start + 1}–{last} of {len(rows)}"
            prev_btn.disabled = page_no["n"] <= 0
            next_btn.disabled = page_no["n"] >= pages - 1
            pager.visible = len(rows) > _PAGE_SIZE

        def _search() -> None:
            page_no["n"] = 0
            paint()
            page.update()

        def _turn(step: int) -> None:
            page_no["n"] += step
            paint()
            page.update()

        def _row(view) -> ft.Control:
            title = ft.Text(
                view.text or view.name,
                size=15,
                weight=ft.FontWeight.W_600,
                color=AppColors.text_primary,
            )
            meta = ft.Text(_meta(view), size=12, color=AppColors.text_secondary)
            detail = ft.Text(_detail(view), size=13, color=_tone(view))
            editor = ft.Column(spacing=10, visible=False)
            built = {"done": False}
            chevron = ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18, color=AppColors.text_secondary)

            def apply(fresh) -> None:
                _remember(fresh)
                title.value = fresh.text or fresh.name
                meta.value = _meta(fresh)
                detail.value = _detail(fresh)
                detail.color = _tone(fresh)

            def toggle(_e):
                editor.visible = not editor.visible
                chevron.icon = ft.Icons.EXPAND_MORE if editor.visible else ft.Icons.CHEVRON_RIGHT
                if editor.visible and not built["done"]:
                    editor.controls.append(_editor(view, apply))
                    built["done"] = True
                page.update()

            header = ft.Container(
                on_click=toggle,
                border_radius=12,
                padding=ft.padding.symmetric(horizontal=12, vertical=10),
                bgcolor=AppColors.field_fill,
                content=ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.START,
                    controls=[
                        chevron,
                        ft.Column(spacing=2, expand=True, controls=[title, meta, detail]),
                    ],
                ),
            )
            return ft.Container(
                bgcolor=AppColors.card,
                border_radius=16,
                padding=8,
                content=ft.Column(spacing=8, controls=[header, editor]),
            )

        def _editor(view, apply) -> ft.Control:
            if view.schedule:
                return _schedule_card(view, apply)
            return _interval_card(view, apply)

        def _interval_card(view, apply) -> ft.Control:
            days, hours, minutes, seconds = _split(view.gap_hours)
            day_field = _num(str(days), "Days")
            hour_field = _num(str(hours), "Hours")
            minute_field = _num(str(minutes), "Minutes")
            second_field = _num(str(seconds), "Seconds")
            late_field = _late_field(view)

            def save(_event, name=view.name):
                try:
                    hours_value = _join(
                        day_field.value, hour_field.value, minute_field.value, second_field.value
                    )
                    self.moments.set_next_within(name, hours_value)
                    self.moments.set_late_tolerance(name, _int_field(late_field.value))
                    fresh = self.moments.get(name)
                    if fresh is None:
                        _load()
                        paint()
                    else:
                        apply(fresh)
                    status.value = f"Saved {name}. The next /healthcheck uses {_gap_label(hours_value)}."
                    status.color = AppColors.text_secondary
                except (CoreException, ValueError) as ex:
                    status.value = getattr(ex, "message", None) or str(ex)
                    status.color = "#B91C1C"
                page.update()

            return ft.Column(
                spacing=10,
                controls=[
                    ft.Row(
                        spacing=10,
                        wrap=True,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                        controls=[
                            day_field,
                            hour_field,
                            minute_field,
                            second_field,
                            late_field,
                            _save_button(save),
                        ],
                    )
                ],
            )

        def _schedule_card(view, apply) -> ft.Control:
            hour, minute, second = _clock(view.due_at)
            text_field = ft.TextField(
                label="What must happen",
                value=view.text,
                width=720,
                multiline=True,
                min_lines=2,
                max_lines=3,
                filled=True,
                bgcolor=AppColors.field_fill,
                border_color=ft.Colors.TRANSPARENT,
                focused_border_color=AppColors.accent,
                border_radius=12,
                color=AppColors.text_primary,
            )
            every_dd = _dropdown(
                "Every",
                view.schedule if view.schedule in ("day", "week", "month", "year", "cron") else "day",
                [("day", "Day"), ("week", "Week"), ("month", "Month"), ("year", "Year"), ("cron", "Cron")],
                width=140,
            )
            cron_field = ft.TextField(
                label="Cron",
                value=view.cron or "",
                width=280,
                hint_text="*/30 * * * *",
                filled=True,
                bgcolor=AppColors.field_fill,
                border_color=ft.Colors.TRANSPARENT,
                focused_border_color=AppColors.accent,
                border_radius=12,
                color=AppColors.text_primary,
            )
            week_dd = _dropdown("Weekday", str(view.due_weekday), _WEEKDAYS, width=160)
            month_dd = _dropdown("Month", str(view.due_month), _MONTHS, width=160)
            day_field = _num(str(view.due_day), "Day")
            hour_field = _num(str(hour), "Hour")
            minute_field = _num(str(minute), "Minute")
            second_field = _num(str(second), "Second")
            late_field = _late_field(view)

            def sync_every(_event=None):
                kind = every_dd.value or "day"
                cron = kind == "cron"
                cron_field.visible = cron
                week_dd.visible = kind == "week"
                day_field.visible = kind in ("month", "year")
                month_dd.visible = kind == "year"
                hour_field.visible = not cron
                minute_field.visible = not cron
                second_field.visible = not cron

            every_dd.on_select = lambda _e: (sync_every(), page.update())
            sync_every()

            def save(_event, name=view.name):
                try:
                    if (every_dd.value or "day") == "cron":
                        self.moments.set_cron(name, cron_field.value or "", text=text_field.value or "")
                    else:
                        self.moments.set_schedule(
                            name,
                            every=every_dd.value or "day",
                            at=f"{_int_field(hour_field.value):02d}:{_int_field(minute_field.value):02d}:{_int_field(second_field.value):02d}",
                            weekday=int(week_dd.value or 0),
                            day=_int_field(day_field.value) or 1,
                            month=int(month_dd.value or 1),
                            text=text_field.value or "",
                        )
                    self.moments.set_late_tolerance(name, _int_field(late_field.value))
                    fresh = self.moments.get(name)
                    if fresh is None:
                        _load()
                        paint()
                    else:
                        apply(fresh)
                    status.value = f"Saved {name}. A send counts only for its own {every_dd.value}."
                    status.color = AppColors.text_secondary
                except (CoreException, ValueError) as ex:
                    status.value = getattr(ex, "message", None) or str(ex)
                    status.color = "#B91C1C"
                page.update()

            return ft.Column(
                spacing=10,
                controls=[
                    text_field,
                    ft.Row(
                        spacing=10,
                        wrap=True,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                        controls=[
                            every_dd,
                            cron_field,
                            week_dd,
                            month_dd,
                            day_field,
                            hour_field,
                            minute_field,
                            second_field,
                            late_field,
                            _save_button(save),
                        ],
                    ),
                ],
            )

        def _close(_e=None):
            page.pop_dialog()

        def _ask_clear(_e=None):
            def go(_e):
                _close()
                try:
                    removed = self.moments.clear()
                except BaseException as ex:
                    status.value = str(ex) or "Failed to clear moments"
                    status.color = "#B91C1C"
                else:
                    status.value = (
                        f"Deleted {removed} moments. Restart the service so it registers them again."
                    )
                    status.color = AppColors.text_secondary
                    _load()
                    page_no["n"] = 0
                    paint()
                page.update()

            page.show_dialog(
                ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Warning: clear moments?"),
                    content=ft.Text(
                        "This deletes every stored moment of this service. "
                        "Schedules, gaps, results, and late-after values are removed. "
                        "Restart the service afterwards so it registers the moments again. "
                        "This cannot be undone."
                    ),
                    actions=[
                        ft.TextButton("Cancel", on_click=_close),
                        ft.FilledButton(
                            "Clear moments",
                            style=ft.ButtonStyle(bgcolor="#DC2626", color=AppColors.on_accent),
                            on_click=go,
                        ),
                    ],
                    actions_alignment=ft.MainAxisAlignment.END,
                )
            )

        pager = ft.Row(
            spacing=12,
            visible=False,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[prev_btn, page_label, next_btn],
        )
        _load()
        paint()
        body = ft.Column(
            expand=True,
            spacing=16,
            scroll=ft.ScrollMode.AUTO,
            controls=[
                ft.Text("Checklist", size=22, weight=ft.FontWeight.W_700, color=AppColors.text_primary),
                ft.Text(
                    "Each moment the service registers is listed here. "
                    "An interval is how long may pass before the next event. "
                    "A calendar moment needs a new send every day, week, month or year, by the clock time. "
                    "Cron is five fields (minute hour day month weekday), for example */30 * * * *. "
                    "Open a row to edit it. The list shows 40 moments at a time. "
                    "Saving keeps the last send and recalculates whether this period is already due.",
                    size=14,
                    color=AppColors.text_secondary,
                ),
                ft.Row(
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        search,
                        ft.OutlinedButton(
                            content="Clear moments",
                            icon=ft.Icons.DELETE_SWEEP,
                            tooltip="Delete stored moments so a restart can register them again",
                            on_click=_ask_clear,
                        ),
                    ],
                ),
                pager,
                status,
                host,
            ],
        )
        self.app_shell.mount(page, body, title=f"{self.app_shell.app_name} — Checklist")


_WEEKDAYS = [
    ("0", "Monday"),
    ("1", "Tuesday"),
    ("2", "Wednesday"),
    ("3", "Thursday"),
    ("4", "Friday"),
    ("5", "Saturday"),
    ("6", "Sunday"),
]

_MONTHS = [
    ("1", "January"),
    ("2", "February"),
    ("3", "March"),
    ("4", "April"),
    ("5", "May"),
    ("6", "June"),
    ("7", "July"),
    ("8", "August"),
    ("9", "September"),
    ("10", "October"),
    ("11", "November"),
    ("12", "December"),
]


def _tone(view) -> str:
    return "#B45309" if view.overdue or not view.ok else "#047857"


def _meta(view) -> str:
    bits = []
    if view.text:
        bits.append(view.name)
    if view.critical:
        bits.append("critical")
    group = (view.checklist_title or view.checklist or "").strip()
    if group:
        bits.append(group)
    return " · ".join(bits)


def _detail(view) -> str:
    if view.schedule == "cron":
        if not view.ok:
            state = "last attempt failed"
        elif view.done_this_period:
            state = "last fire was recorded"
        elif view.overdue:
            state = "overdue, the last fire was missed"
        else:
            state = "waiting for the next fire"
        expression = view.cron or "cron"
        return f"{expression} · last send {view.happened_at} · due {view.deadline} · {state}"
    if view.schedule:
        if not view.ok:
            state = "last attempt failed"
        elif view.done_this_period:
            state = f"sent this {view.schedule}"
        elif view.overdue:
            state = "overdue, needs a new send"
        else:
            state = f"waiting for a new send this {view.schedule}"
        return f"Last send {view.happened_at} · due {view.deadline} · {state}"
    state = "last attempt failed" if not view.ok else ("overdue" if view.overdue else "on time")
    return f"Last event {view.happened_at} · waited {view.waited} · {state} · gap {_gap_label(view.gap_hours)}"


def _save_button(save) -> ft.FilledButton:
    return ft.FilledButton("Save", height=48, style=accent_button_style(), on_click=save)


def _clock(due_at: str) -> tuple[int, int, int]:
    parts = (due_at or "13:00:00").split(":")
    try:
        nums = [int(p) for p in parts if p != ""]
    except ValueError:
        return 0, 0, 0
    while len(nums) < 3:
        nums.append(0)
    return nums[0], nums[1], nums[2]


def _int_field(raw: str) -> int:
    text = (raw or "").strip()
    return int(text) if text else 0


def _dropdown(label: str, value: str, options: list[tuple[str, str]], *, width: int) -> ft.Dropdown:
    return ft.Dropdown(
        label=label,
        value=value,
        width=width,
        options=[ft.DropdownOption(key=key, text=text) for key, text in options],
        filled=True,
        bgcolor=AppColors.field_fill,
        border_radius=12,
    )


def _late_field(view) -> ft.TextField:
    minutes = view.late_tolerance_min
    if minutes is None:
        minutes = DEFAULT_LATE_TOLERANCE_MIN
    return _num(str(int(minutes)), "Late after (minutes)", width=180)


def _num(value: str, label: str, width: int = 110) -> ft.TextField:
    return ft.TextField(
        label=label,
        value=value,
        width=width,
        keyboard_type=ft.KeyboardType.NUMBER,
        input_filter=ft.NumbersOnlyInputFilter(),
        filled=True,
        bgcolor=AppColors.field_fill,
        border_color=ft.Colors.TRANSPARENT,
        focused_border_color=AppColors.accent,
        border_radius=12,
        color=AppColors.text_primary,
    )

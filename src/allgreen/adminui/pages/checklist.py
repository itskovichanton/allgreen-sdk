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
        )

    def mount(self, page: ft.Page) -> None:
        status = ft.Text("", size=13, color=AppColors.text_secondary)
        host = ft.Column(spacing=12)

        def paint() -> None:
            host.controls.clear()
            rows = self.moments.list_moments()
            if not rows:
                host.controls.append(
                    ft.Text(
                        "No moments yet. They show up here after the service registers them.",
                        size=14,
                        color=AppColors.text_secondary,
                    )
                )
                return
            for view in rows:
                host.controls.append(_card(view))

        def _card(view) -> ft.Control:
            if view.schedule:
                return _schedule_card(view)
            return _interval_card(view)

        def _interval_card(view) -> ft.Control:
            days, hours, minutes, seconds = _split(view.gap_hours)
            day_field = _num(str(days), "Days")
            hour_field = _num(str(hours), "Hours")
            minute_field = _num(str(minutes), "Minutes")
            second_field = _num(str(seconds), "Seconds")
            late_field = _late_field(view)
            state = "overdue" if view.overdue else "on time"
            tone = "#B45309" if view.overdue else "#047857"
            detail = ft.Text(
                f"Last event {view.happened_at} · waited {view.waited} · {state} · gap {_gap_label(view.gap_hours)}",
                size=13,
                color=tone,
            )

            def save(_event, name=view.name):
                try:
                    hours_value = _join(
                        day_field.value, hour_field.value, minute_field.value, second_field.value
                    )
                    self.moments.set_next_within(name, hours_value)
                    self.moments.set_late_tolerance(name, _int_field(late_field.value))
                    status.value = f"Saved {name}. The next /healthcheck uses {_gap_label(hours_value)}."
                    status.color = AppColors.text_secondary
                    paint()
                except (CoreException, ValueError) as ex:
                    status.value = getattr(ex, "message", None) or str(ex)
                    status.color = "#B91C1C"
                page.update()

            return _shell(
                view,
                detail,
                [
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

        def _schedule_card(view) -> ft.Control:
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
                view.schedule,
                [("day", "Day"), ("week", "Week"), ("month", "Month"), ("year", "Year")],
                width=140,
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
                week_dd.visible = kind == "week"
                day_field.visible = kind in ("month", "year")
                month_dd.visible = kind == "year"

            every_dd.on_select = lambda _e: (sync_every(), page.update())
            sync_every()

            if view.done_this_period:
                state = f"sent this {view.schedule}"
            elif view.overdue:
                state = "overdue, needs a new send"
            else:
                state = f"waiting for a new send this {view.schedule}"
            tone = "#B45309" if view.overdue else "#047857"
            detail = ft.Text(
                f"Last send {view.happened_at} · due {view.deadline} · {state}",
                size=13,
                color=tone,
            )

            def save(_event, name=view.name):
                try:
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
                    status.value = f"Saved {name}. A send counts only for its own {every_dd.value}."
                    status.color = AppColors.text_secondary
                    paint()
                except (CoreException, ValueError) as ex:
                    status.value = getattr(ex, "message", None) or str(ex)
                    status.color = "#B91C1C"
                page.update()

            return _shell(
                view,
                detail,
                [
                    text_field,
                    ft.Row(
                        spacing=10,
                        wrap=True,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                        controls=[
                            every_dd,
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
                    "Saving keeps the last send and recalculates whether this period is already due.",
                    size=14,
                    color=AppColors.text_secondary,
                ),
                ft.Row(
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.OutlinedButton(
                            content="Clear moments",
                            icon=ft.Icons.DELETE_SWEEP,
                            tooltip="Delete stored moments so a restart can register them again",
                            on_click=_ask_clear,
                        ),
                    ],
                ),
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


def _shell(view, detail: ft.Text, body: list) -> ft.Container:
    title = view.text or view.name
    bits = [view.name] if view.text else []
    if view.critical:
        bits.append("critical")
    controls = [ft.Text(title, size=16, weight=ft.FontWeight.W_600, color=AppColors.text_primary)]
    if bits:
        controls.append(ft.Text(" · ".join(bits), size=12, color=AppColors.text_secondary))
    controls.extend([detail, *body])
    return ft.Container(
        padding=16,
        bgcolor=AppColors.card,
        border_radius=16,
        content=ft.Column(spacing=10, controls=controls),
    )


def _save_button(save) -> ft.FilledButton:
    return ft.FilledButton("Save", height=48, style=accent_button_style(), on_click=save)


def _clock(due_at: str) -> tuple[int, int, int]:
    parts = (due_at or "13:00:00").split(":")
    nums = [int(p) for p in parts if p != ""]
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

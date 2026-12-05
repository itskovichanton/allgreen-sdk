"""Checklist: every registered moment, with an editable allowed gap."""

import datetime

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminui.pages.nav import AppNav
from src.allgreen.adminui.pages.shell import AppShell
from src.allgreen.adminui.theme import AppColors, accent_button_style
from src.allgreen.moments import Moments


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
            days, hours, minutes, seconds = _split(view.gap_hours)
            day_field = _num(str(days), "Days")
            hour_field = _num(str(hours), "Hours")
            minute_field = _num(str(minutes), "Minutes")
            second_field = _num(str(seconds), "Seconds")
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
                    status.value = f"Saved {name}. The next /healthcheck uses {_gap_label(hours_value)}."
                    status.color = AppColors.text_secondary
                    paint()
                except (CoreException, ValueError) as ex:
                    status.value = getattr(ex, "message", None) or str(ex)
                    status.color = "#B91C1C"
                page.update()

            title = view.name + (" · critical" if view.critical else "")
            return ft.Container(
                padding=16,
                bgcolor=AppColors.card,
                border_radius=16,
                content=ft.Column(
                    spacing=10,
                    controls=[
                        ft.Text(title, size=16, weight=ft.FontWeight.W_600, color=AppColors.text_primary),
                        detail,
                        ft.Row(
                            spacing=10,
                            wrap=True,
                            vertical_alignment=ft.CrossAxisAlignment.END,
                            controls=[
                                day_field,
                                hour_field,
                                minute_field,
                                second_field,
                                ft.FilledButton(
                                    "Save",
                                    height=48,
                                    style=accent_button_style(),
                                    on_click=save,
                                ),
                            ],
                        ),
                    ],
                ),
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
                    "Days, hours, minutes and seconds are how long may pass before the next event. "
                    "Saving keeps the last event time and recalculates the due time.",
                    size=14,
                    color=AppColors.text_secondary,
                ),
                status,
                host,
            ],
        )
        self.app_shell.mount(page, body, title=f"{self.app_shell.app_name} — Checklist")


def _num(value: str, label: str) -> ft.TextField:
    return ft.TextField(
        label=label,
        value=value,
        width=110,
        keyboard_type=ft.KeyboardType.NUMBER,
        input_filter=ft.NumbersOnlyInputFilter(),
        filled=True,
        bgcolor=AppColors.field_fill,
        border_color=ft.Colors.TRANSPARENT,
        focused_border_color=AppColors.accent,
        border_radius=12,
        color=AppColors.text_primary,
    )

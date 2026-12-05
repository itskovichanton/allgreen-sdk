"""Shared UI theme and colors — used in any Flet app."""

import flet as ft


class AppColors:
    """Design tokens. Change here to update login and all other screens."""

    gradient_top = "transparent"
    gradient_bottom = "transparent"
    card = "#FFFFFF"
    text_primary = "#0F172A"
    text_secondary = "#64748B"
    field_fill = "#F1F5F9"
    # Leaf green from the Allgreen logo. Soft wash is the unselected tab and selection.
    accent = "#2E9E12"
    accent_hover = "#247E0E"
    accent_soft = "#E7F6E3"
    on_accent = "#FFFFFF"
    footer = "black"


def apply_theme(page: ft.Page, *, fill: bool = False) -> None:
    """Base page settings: alignment, padding, accent."""
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(color_scheme_seed=AppColors.accent)
    page.padding = 0
    page.spacing = 0
    page.bgcolor = AppColors.gradient_top
    if fill:
        page.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        page.vertical_alignment = ft.MainAxisAlignment.START
    else:
        page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        page.vertical_alignment = ft.MainAxisAlignment.CENTER


def accent_button_style() -> ft.ButtonStyle:
    return ft.ButtonStyle(
        bgcolor={
            ft.ControlState.DEFAULT: AppColors.accent,
            ft.ControlState.DISABLED: "#C8E6C0",
            ft.ControlState.HOVERED: AppColors.accent_hover,
        },
        color=AppColors.on_accent,
        shape=ft.RoundedRectangleBorder(radius=14),
        text_style=ft.TextStyle(size=16, weight=ft.FontWeight.W_600),
    )

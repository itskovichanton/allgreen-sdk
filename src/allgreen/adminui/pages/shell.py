"""Authenticated shell: header (user, tabs, logout, logo), content, footer."""

import flet as ft
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import User as Account

from src.allgreen.adminui.brand import logos_header, logo_url, product_logo_url
from src.allgreen.adminui.pages.nav import AppNav
from src.allgreen.adminui.theme import AppColors, apply_theme
from src.allgreen.adminui.ui_title import resolve_ui_title


def current_user(page: ft.Page) -> Account | None:
    return page.session.store.get("user")


@bean(
    port=("server.port", int, 8550),
    host=("server.host", str, "127.0.0.1"),
    ui_title=("ui.title", str, ""),
    developer=("ui.developer", str, "Anton Itskovich"),
    product_logo=("ui.product_logo", str, ""),
)
class AppShell:
    """Shared shell layout for Main, Logs, and product pages."""

    app_nav: AppNav
    config_service: ConfigService

    @property
    def app_name(self) -> str:
        return resolve_ui_title(self.config_service, self.ui_title)

    def mount(self, page: ft.Page, body: ft.Control, *, title: str | None = None) -> None:
        """Renders the page: tab menu in a row; active tab highlighted."""
        apply_theme(page, fill=True)
        page.title = title or self.app_name
        user = current_user(page)
        display_name = (user.name or user.username) if user else ""
        username = (user.username or "") if user else ""
        has_product = bool((self.product_logo or "").strip())
        active_route = page.route or "/main"

        def on_logout(_e):
            page.session.store.set("user", None)
            page.go("/")

        user_block = ft.Row(
            spacing=12,
            tight=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.ACCOUNT_CIRCLE, color=AppColors.footer, size=36),
                ft.Column(
                    tight=True,
                    spacing=2,
                    controls=[
                        ft.Text(
                            display_name or "User",
                            size=15,
                            weight=ft.FontWeight.W_600,
                            color=AppColors.footer,
                        ),
                        ft.Text(username, size=12, color=ft.Colors.with_opacity(0.7, AppColors.footer)),
                    ],
                ),
            ],
        )

        nav_tabs = self.app_nav.build_tabs(page, active_route)

        logout_btn = ft.OutlinedButton(
            content="Sign out",
            icon=ft.Icons.LOGOUT,
            on_click=on_logout,
            style=ft.ButtonStyle(
                color=AppColors.footer,
                side=ft.BorderSide(1, AppColors.footer),
                shape=ft.RoundedRectangleBorder(radius=12),
            ),
        )

        header = ft.Container(
            padding=ft.Padding.symmetric(horizontal=20, vertical=12),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Row(
                        spacing=20,
                        tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[user_block, nav_tabs],
                    ),
                    ft.Row(
                        spacing=16,
                        tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            logout_btn,
                            logos_header(
                                company_src=logo_url(self.host, self.port),
                                product_src=product_logo_url(self.host, self.port) if has_product else None,
                                size=48,
                                plus_color=AppColors.footer,
                            ),
                        ],
                    ),
                ],
            ),
        )

        inner = ft.Container(
            expand=True,
            margin=ft.Margin.symmetric(horizontal=20, vertical=8),
            padding=24,
            bgcolor=AppColors.card,
            border_radius=20,
            alignment=ft.Alignment.TOP_LEFT,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            content=body,
        )

        footer = ft.Container(
            alignment=ft.Alignment.CENTER,
            padding=ft.Padding.only(left=20, right=20, bottom=16, top=8),
            content=ft.Text(
                f"Allgreen\nDeveloper: {self.developer}",
                size=13,
                color=AppColors.footer,
                text_align=ft.TextAlign.CENTER,
            ),
        )

        page.add(
            ft.Container(
                expand=True,
                gradient=ft.LinearGradient(
                    begin=ft.Alignment.TOP_CENTER,
                    end=ft.Alignment.BOTTOM_CENTER,
                    colors=[AppColors.gradient_top, AppColors.gradient_bottom],
                ),
                content=ft.Column(
                    expand=True,
                    spacing=0,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    controls=[header, inner, footer],
                ),
            )
        )

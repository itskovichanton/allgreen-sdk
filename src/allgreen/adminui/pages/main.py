"""Home: shared shell in the library; product body in MainContent.body."""

from typing import Protocol

import flet as ft
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.components.cert_manager import CertManagerControl
from src.allgreen.adminui.pages.nav import AppNav, NavItem
from src.allgreen.adminui.pages.shell import AppShell, current_user
from src.allgreen.adminui.theme import AppColors, accent_button_style, apply_theme
from src.allgreen.certs import CertManager

__all__ = [
    "MainContent",
    "MainPage",
    "DefaultMainContent",
    "accent_button",
    "current_user",
    "mount_app_shell",
]


class MainContent(Protocol):
    """Product-specific body: product fills only the inner container."""

    def body(self, page: ft.Page) -> ft.Control:
        ...


def mount_app_shell(page: ft.Page, content: ft.Control, *, title: str | None = None) -> None:
    """Full-screen background. For shared shell only; do not put product body here."""
    apply_theme(page, fill=True)
    if title:
        page.title = title
    page.add(content)


def accent_button(text: str, **kwargs) -> ft.FilledButton:
    kwargs.setdefault("height", 48)
    kwargs.setdefault("width", 280)
    kwargs.setdefault("style", accent_button_style())
    return ft.FilledButton(text, **kwargs)


@bean
class DefaultMainContent(MainContent):
    """Home when the service does not supply its own. A service bean of MainContent replaces this."""

    app_shell: AppShell
    app_nav: AppNav
    config_service: ConfigService
    certs: CertManager

    def body(self, page: ft.Page) -> ft.Control:
        user = current_user(page)
        pages = [
            item
            for item in self.app_nav.items()
            if item.route != "/main" and self.app_nav.visible_to(item, user)
        ]
        controls: list[ft.Control] = [
            ft.Text(self.app_shell.app_name, size=28, weight=ft.FontWeight.W_700, color=AppColors.text_primary),
            ft.Text(
                "This service has no home page of its own. The facts below are this process. "
                "Each card is a page in the menu.",
                size=14,
                color=AppColors.text_secondary,
            ),
            self._facts(),
            ft.Text("Pages", size=18, weight=ft.FontWeight.W_700, color=AppColors.text_primary),
            ft.Column(spacing=10, controls=[self._page_card(page, item) for item in pages]),
        ]
        if self.certs.slots():
            controls.extend([
                ft.Text("Certificates", size=18, weight=ft.FontWeight.W_700, color=AppColors.text_primary),
                ft.Text(
                    "Upload a certificate and mark it current. "
                    "The process keeps the certificate it loaded at startup until it is restarted.",
                    size=13,
                    color=AppColors.text_secondary,
                ),
                CertManagerControl(self.certs).build(page),
            ])
        return ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=28,
            controls=controls,
        )

    def _facts(self) -> ft.Control:
        cfg = self.config_service.get_config()
        app = cfg.app
        host = (self.app_shell.host or "").strip() or "127.0.0.1"
        rows = [
            ("Name", (app.name or "").strip() or self.app_shell.app_name),
            ("Version", (app.version or "").strip() or "—"),
            ("Profile", (cfg.profile or "").strip() or "—"),
            ("Address", f"{host}:{self.app_shell.port}"),
            ("Work directory", self.config_service.dir()),
        ]
        return ft.Column(
            spacing=8,
            controls=[
                ft.Row(
                    spacing=16,
                    controls=[
                        ft.Container(
                            width=140,
                            content=ft.Text(label, size=13, color=AppColors.text_secondary),
                        ),
                        ft.Text(value, size=13, color=AppColors.text_primary, selectable=True, expand=True),
                    ],
                )
                for label, value in rows
            ],
        )

    def _page_card(self, page: ft.Page, item: NavItem) -> ft.Control:
        route = item.route

        def open_page(_e, target=route):
            if page.route != target:
                page.go(target)

        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=14),
            bgcolor=AppColors.field_fill,
            border_radius=14,
            ink=True,
            on_click=open_page,
            content=ft.Row(
                spacing=14,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(item.icon or ft.Icons.ARTICLE_OUTLINED, size=22, color=AppColors.accent),
                    ft.Column(
                        expand=True,
                        spacing=2,
                        tight=True,
                        controls=[
                            ft.Text(item.title, size=15, weight=ft.FontWeight.W_600, color=AppColors.text_primary),
                            ft.Text(
                                item.summary or route,
                                size=13,
                                color=AppColors.text_secondary,
                            ),
                        ],
                    ),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, size=20, color=AppColors.text_secondary),
                ],
            ),
        )


@bean
class MainPage:
    """Shared admin shell: tabbed header, footer, slot for product body."""

    content: MainContent
    app_shell: AppShell
    app_nav: AppNav

    def init(self, **kwargs):
        self.app_nav.register(
            "Home",
            "/main",
            icon=ft.Icons.HOME_OUTLINED,
            order=10,
            mount=self.mount,
        )

    def mount(self, page: ft.Page) -> None:
        self.app_shell.mount(page, self.content.body(page), title=self.app_shell.app_name)

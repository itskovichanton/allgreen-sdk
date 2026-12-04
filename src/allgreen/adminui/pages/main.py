"""Home: shared shell in the library; product body in MainContent.body."""

from typing import Protocol

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.components.gallery import component_gallery
from src.allgreen.adminui.pages.nav import AppNav
from src.allgreen.adminui.pages.shell import AppShell, current_user
from src.allgreen.adminui.theme import accent_button_style, apply_theme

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
    """Default product body stub. Product overrides MainPageImpl after bootstrap."""

    def body(self, page: ft.Page) -> ft.Control:
        return component_gallery()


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

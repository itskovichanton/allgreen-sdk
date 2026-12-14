"""Shared shell navigation.

Tabs (Home, Logs, …) in a row; active tab highlighted.
Products add items via AppNav.register(...).
"""

from dataclasses import dataclass
from typing import Callable, Optional, Sequence

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.theme import AppColors

PageMount = Callable[[ft.Page], None]


@dataclass
class NavItem:
    """Menu item: label, route, icon, order, page mount handler."""

    title: str
    route: str
    icon: Optional[str] = None
    order: int = 100
    mount: Optional[PageMount] = None
    """When set, item is visible only to users with one of these roles."""
    roles: Optional[tuple[str, ...]] = None
    """One sentence for the default Home page. Empty when the page has nothing to say."""
    summary: str = ""


@bean
class AppNav:
    """Tab registry. Built-in and product pages register here."""

    def init(self, **kwargs):
        self._items: list[NavItem] = []

    def register(
        self,
        title: str,
        route: str,
        *,
        icon: Optional[str] = None,
        order: int = 100,
        mount: Optional[PageMount] = None,
        roles: Optional[Sequence[str]] = None,
        summary: str = "",
    ) -> None:
        """Add or update a menu item (by route)."""
        route = route if route.startswith("/") else f"/{route}"
        self._items = [i for i in self._items if i.route != route]
        role_tuple = tuple(roles) if roles else None
        self._items.append(
            NavItem(
                title=title,
                route=route,
                icon=icon,
                order=order,
                mount=mount,
                roles=role_tuple,
                summary=(summary or "").strip(),
            )
        )
        self._items.sort(key=lambda i: (i.order, i.title))

    def items(self) -> list[NavItem]:
        return list(self._items)

    def item_for(self, route: str) -> Optional[NavItem]:
        """NavItem for a route (longest prefix match)."""
        route = route or "/"
        matches = [i for i in self._items if i.mount and route.startswith(i.route)]
        if not matches:
            return None
        matches.sort(key=lambda i: len(i.route), reverse=True)
        return matches[0]

    def handler_for(self, route: str) -> Optional[PageMount]:
        item = self.item_for(route)
        return item.mount if item else None

    def visible_to(self, item: NavItem, user) -> bool:
        if not item.roles:
            return True
        role = (getattr(user, "role", None) or "") if user else ""
        return role in item.roles

    def can_access(self, route: str, user) -> bool:
        item = self.item_for(route)
        if item is None:
            return False
        return self.visible_to(item, user)

    def build_tabs(self, page: ft.Page, active_route: str | None = None) -> ft.Control:
        """Tab row; active_route is the current path (defaults to page.route)."""
        active = active_route if active_route is not None else (page.route or "/")
        user = page.session.store.get("user")
        visible = [i for i in self._items if self.visible_to(i, user)]
        selected_route = self._selected_route(active, visible)
        tabs = [self._tab_button(page, item, item.route == selected_route) for item in visible]
        return ft.Row(
            spacing=6,
            run_spacing=6,
            wrap=True,
            tight=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=tabs,
        )

    def _selected_route(self, active: str, items: list[NavItem]) -> str | None:
        """Active tab is the one with the longest matching route prefix."""
        matches = [i.route for i in items if active == i.route or active.startswith(i.route + "/")]
        if not matches:
            return None
        return max(matches, key=len)

    def _tab_button(self, page: ft.Page, item: NavItem, selected: bool) -> ft.Control:
        route = item.route

        def on_click(_e, r=route):
            if page.route != r:
                page.go(r)

        bg = AppColors.accent if selected else AppColors.accent_soft
        fg = AppColors.on_accent if selected else AppColors.accent
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            bgcolor=bg,
            border_radius=12,
            ink=True,
            on_click=on_click,
            tooltip=item.title,
            content=ft.Row(
                spacing=6,
                tight=True,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    *([ft.Icon(item.icon, size=16, color=fg)] if item.icon else []),
                    ft.Text(
                        item.title,
                        size=13,
                        weight=ft.FontWeight.W_600,
                        color=fg,
                    ),
                ],
            ),
        )

"""Flet page routing.

Built-in and product pages register in AppNav (title, route, mount).
"""

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.pages.checklist import ChecklistPage  # noqa: F401 — tab registration in init
from src.allgreen.adminui.pages.files import FilesPage  # noqa: F401 — tab registration in init
from src.allgreen.adminui.pages.login import LoginPage
from src.allgreen.adminui.pages.logs import LogsPage  # noqa: F401 — tab registration in init
from src.allgreen.adminui.pages.main import DefaultMainContent, MainPage  # noqa: F401
from src.allgreen.adminui.pages.misc import MiscPage  # noqa: F401 — tab registration in init
from src.allgreen.adminui.pages.nav import AppNav
from src.allgreen.adminui.pages.users import UsersPage  # noqa: F401


@bean
class UiRouter:
    login_page: LoginPage
    main_page: MainPage
    checklist_page: ChecklistPage  # init registers the Checklist tab in AppNav
    logs_page: LogsPage  # init registers the Logs tab in AppNav
    files_page: FilesPage  # init registers the Files tab in AppNav
    users_page: UsersPage  # init registers Users (admin)
    misc_page: MiscPage  # init registers Misc (admin)
    app_nav: AppNav

    def attach(self, page: ft.Page) -> None:
        def route_change(_e=None):
            page.clean()
            route = page.route or "/"
            handler = self.app_nav.handler_for(route)
            if handler:
                user = page.session.store.get("user")
                if not user:
                    page.go("/")
                    return
                if not self.app_nav.can_access(route, user):
                    page.go("/main")
                    return
                handler(page)
            else:
                self.login_page.mount(page)
            page.update()

        page.on_route_change = route_change
        route_change()

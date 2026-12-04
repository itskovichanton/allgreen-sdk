"""Product home page for the admin UI.

Importing the admin bootstrap first registers the shared shell.
This bean is registered after that, so it replaces the default home body.
"""

import src.allgreen.adminui.bootstrap  # noqa: F401

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.pages.main import MainContent, accent_button
from src.allgreen.adminui.theme import AppColors
from src.allgreen.example.backend.counter import Counter


@bean
class ExampleHome(MainContent):
    """Home page of the service admin: start and stop the counter."""

    counter: Counter

    def body(self, page: ft.Page) -> ft.Control:
        status = ft.Text(self._label(), size=16, color=AppColors.text_primary)

        def refresh():
            status.value = self._label()
            page.update()

        def start(_event):
            self.counter.start()
            refresh()

        def stop(_event):
            self.counter.stop()
            refresh()

        return ft.Container(
            padding=28,
            content=ft.Column(
                spacing=16,
                controls=[
                    ft.Text("Counter", size=28, weight=ft.FontWeight.W_600, color=AppColors.text_primary),
                    ft.Text(
                        "The product part of the admin home page. Start and stop the background counter.",
                        size=14,
                        color=AppColors.text_secondary,
                    ),
                    status,
                    ft.Row(
                        spacing=12,
                        controls=[
                            accent_button("Start", icon=ft.Icons.PLAY_ARROW, width=160, on_click=start),
                            ft.OutlinedButton(
                                content="Stop",
                                icon=ft.Icons.STOP,
                                height=48,
                                width=160,
                                on_click=stop,
                            ),
                        ],
                    ),
                ],
            ),
        )

    def _label(self) -> str:
        state = self.counter.status()
        mode = "running" if state["running"] else "stopped"
        return f"Value {state['value']} · {mode}"

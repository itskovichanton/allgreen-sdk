"""Flet server: always browser, host/port from config.yml."""

from typing import Callable, Protocol

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean

PageHandler = Callable[[ft.Page], None]


class FletServer(Protocol):
    """UI entry point. Other projects inject this protocol and call start()."""

    def start(self, main: PageHandler) -> None:
        """Starts Flet in the browser and blocks while the process runs."""
        ...


@bean(port=("server.port", int, 8550), host=("server.host", str, "127.0.0.1"))
class FletServerImpl(FletServer):
    """Flet always uses WEB_BROWSER at server.host:server.port."""

    def start(self, main: PageHandler) -> None:
        ft.run(
            main,
            view=ft.AppView.WEB_BROWSER,
            host=self.host,
            port=self.port,
            assets_dir=None,
        )

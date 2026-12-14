"""Files page: list and download materials/paas for the current service."""

from pathlib import Path

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.components.file_explorer import FileExplorer
from src.allgreen.adminui.pages.nav import AppNav
from src.allgreen.adminui.pages.shell import AppShell
from src.allgreen.adminui.theme import AppColors


def paas_materials_dir() -> Path:
    """materials/paas directory relative to the service process cwd."""
    return Path.cwd().joinpath("materials", "paas")


@bean
class FilesPage:
    """Shared shell: materials/paas files in all admin UIs."""

    app_shell: AppShell
    app_nav: AppNav

    def init(self, **kwargs):
        self.app_nav.register(
            "Files",
            "/files",
            icon=ft.Icons.FOLDER_OUTLINED,
            order=25,
            mount=self.mount,
            summary="Files published for this service under materials/paas. Open a folder or download a file.",
        )

    def mount(self, page: ft.Page) -> None:
        explorer = FileExplorer(root_dir=paas_materials_dir(), searching_enabled=True)
        body = ft.Column(
            expand=True,
            spacing=12,
            controls=[
                ft.Text("Files", size=22, weight=ft.FontWeight.W_700, color=AppColors.text_primary),
                ft.Text("materials/paas directory", size=13, color=AppColors.text_secondary),
                explorer,
            ],
        )
        self.app_shell.mount(page, body, title=f"{self.app_shell.app_name} — Files")

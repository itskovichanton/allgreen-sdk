"""Shared Flet UI library.

Other projects: import src.allgreen.adminui.bootstrap and your MainPage, then AdminUiApiSupport.mount / mount_ui.
"""

from src.allgreen.adminui.components.file_explorer import FileExplorer
from src.allgreen.adminui.frontend.paths import PATH_LOGIN
from src.allgreen.adminui.frontend.support import AdminUiApiSupport
from src.allgreen.adminui.pages.login import LoginPage
from src.allgreen.adminui.pages.logs import LogsPage
from src.allgreen.adminui.pages.main import MainContent, MainPage, accent_button, current_user
from src.allgreen.adminui.pages.misc import MiscPage
from src.allgreen.adminui.pages.nav import AppNav, NavItem
from src.allgreen.adminui.theme import apply_theme

__all__ = [
    "AppNav",
    "FileExplorer",
    "LoginPage",
    "LogsPage",
    "MainContent",
    "MainPage",
    "AdminUiApiSupport",
    "MiscPage",
    "NavItem",
    "PATH_LOGIN",
    "accent_button",
    "apply_theme",
    "current_user",
]


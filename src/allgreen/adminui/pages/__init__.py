"""Shared pages — LoginPage, LogsPage, shared MainPage in the library; product body in the product."""

from src.allgreen.adminui.pages.files import FilesPage
from src.allgreen.adminui.pages.login import LoginPage
from src.allgreen.adminui.pages.logs import LogsPage
from src.allgreen.adminui.pages.main import MainContent, MainPage, accent_button, current_user
from src.allgreen.adminui.pages.misc import MiscPage
from src.allgreen.adminui.pages.nav import AppNav, NavItem
from src.allgreen.adminui.pages.router import UiRouter
from src.allgreen.adminui.pages.shell import AppShell

__all__ = [
    "AppNav",
    "AppShell",
    "FilesPage",
    "LoginPage",
    "LogsPage",
    "MainContent",
    "MainPage",
    "MiscPage",
    "NavItem",
    "UiRouter",
    "accent_button",
    "current_user",
]


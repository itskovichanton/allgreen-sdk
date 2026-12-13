"""Shared Flet UI library.

Other projects: import src.allgreen.adminui.bootstrap and your MainPage, then AdminUiApiSupport.mount / mount_ui.

Importing this package does not load Flet. ``infra_middleware`` imports
``adminui.frontend.paths`` at process start, including when webui is off.
Names below are loaded on first use.
"""

import importlib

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

_EXPORTS = {
    "FileExplorer": ("src.allgreen.adminui.components.file_explorer", "FileExplorer"),
    "PATH_LOGIN": ("src.allgreen.adminui.frontend.paths", "PATH_LOGIN"),
    "AdminUiApiSupport": ("src.allgreen.adminui.frontend.support", "AdminUiApiSupport"),
    "LoginPage": ("src.allgreen.adminui.pages.login", "LoginPage"),
    "LogsPage": ("src.allgreen.adminui.pages.logs", "LogsPage"),
    "MainContent": ("src.allgreen.adminui.pages.main", "MainContent"),
    "MainPage": ("src.allgreen.adminui.pages.main", "MainPage"),
    "accent_button": ("src.allgreen.adminui.pages.main", "accent_button"),
    "current_user": ("src.allgreen.adminui.pages.main", "current_user"),
    "MiscPage": ("src.allgreen.adminui.pages.misc", "MiscPage"),
    "AppNav": ("src.allgreen.adminui.pages.nav", "AppNav"),
    "NavItem": ("src.allgreen.adminui.pages.nav", "NavItem"),
    "apply_theme": ("src.allgreen.adminui.theme", "apply_theme"),
}


def __getattr__(name):
    spec = _EXPORTS.get(name)
    if spec is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr = spec
    value = getattr(importlib.import_module(module_name), attr)
    globals()[name] = value
    return value

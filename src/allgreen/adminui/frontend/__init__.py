"""FastAPI frontend support for admin UIs.

Importing this package does not load Flet. ``AdminUiApiSupport`` is loaded on first use.
"""

import importlib

__all__ = ["AdminUiApiSupport", "PATH_LOGIN"]

_EXPORTS = {
    "PATH_LOGIN": ("src.allgreen.adminui.frontend.paths", "PATH_LOGIN"),
    "AdminUiApiSupport": ("src.allgreen.adminui.frontend.support", "AdminUiApiSupport"),
}


def __getattr__(name):
    spec = _EXPORTS.get(name)
    if spec is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr = spec
    value = getattr(importlib.import_module(module_name), attr)
    globals()[name] = value
    return value

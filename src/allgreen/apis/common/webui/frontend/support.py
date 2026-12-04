"""Mount the Allgreen admin UI on a product FastAPI app."""

from fastapi import FastAPI
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class WebUIFastAPISupport:
    """Lazy wrapper. The admin UI package is imported only when the UI is enabled."""

    def mount(self, fast_api: FastAPI) -> None:
        self._ui().mount(fast_api)

    def mount_ui(self, fast_api: FastAPI) -> None:
        self._ui().mount_ui(fast_api)

    def _ui(self):
        import src.allgreen.adminui.bootstrap  # noqa: F401 — register admin UI beans
        from src.mybootstrap_core_itskovichanton.di import injector

        from src.allgreen.adminui.frontend.support import AdminUiApiSupport
        return injector().inject(AdminUiApiSupport)

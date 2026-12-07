from fastapi import FastAPI
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import md5, trim_string
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_ioc_itskovichanton.utils import default_dataclass_field
from src.mybootstrap_mvc_fastapi_itskovichanton.error_handler import ErrorHandlerFastAPISupport
from src.mybootstrap_mvc_fastapi_itskovichanton.middleware_logging import HTTPLoggingMiddleware
from src.mybootstrap_mvc_fastapi_itskovichanton.presenters import JSONResultPresenterImpl
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_mvc_itskovichanton.pipeline import ActionRunner
from src.mybootstrap_mvc_itskovichanton.result_presenter import ResultPresenter
from starlette.middleware.cors import CORSMiddleware

from src.allgreen.adminui.frontend.paths import (
    PATH_FILE_DOWNLOAD,
    PATH_LOGIN,
    PATH_PRODUCT_JS,
    PATH_PRODUCT_LOGO,
)
from src.allgreen.apis.common.hc.frontend.support import HealthcheckFastAPISupport
from src.allgreen.apis.common.paas.frontend.support import PaasFastAPISupport
from src.allgreen.err_sink import ErrSink
from src.allgreen.greeny import GreenyAccount
from src.allgreen.lifecycle import Lifecycle


class _HttpLogExclusions(set):
    """Paths omitted from the http log. Each entry covers that path and everything under it."""

    def __contains__(self, item) -> bool:
        path = item if isinstance(item, str) else str(item)
        if len(path) > 1:
            path = path.rstrip("/")
        for excluded in set.__iter__(self):
            if path == excluded or path.startswith(excluded + "/"):
                return True
        return False


# Admin UI, healthcheck, and /paas (materials hosting). Not product traffic.
# / is exact only — startswith("/") would hide every request.
# HTTP_LOG_EXCLUSIONS is the name other services import.
HTTP_LOG_EXCLUSIONS = _HttpLogExclusions({
    "/healthcheck",
    "/paas",
    "/webui",
    PATH_LOGIN,
    PATH_PRODUCT_LOGO,
    PATH_PRODUCT_JS,
    PATH_FILE_DOWNLOAD,
    "/",
    "/ws",
    "/upload",
    "/oauth_callback",
    "/main",
    "/logs",
    "/checklist",
    "/files",
    "/users",
    "/misc",
    "/assets",
    "/icons",
    "/canvaskit",
    "/pyodide",
    "/flutter.js",
    "/flutter_bootstrap.js",
    "/flutter_service_worker.js",
    "/main.dart.js",
    "/favicon.png",
    "/manifest.json",
    "/version.json",
    "/python.js",
    "/python-worker.js",
    "/index.html",
})


def _calc_key(r):
    """Error dedup key: url + params + code + truncated response body."""
    return md5(trim_string(":".join([r["url"],
                                     str(r["request"]["params"]),
                                     str(r['response']['response_code']),
                                     str(r['response']['body'])]), limit=1000))


@bean(webui_on=("infra.webui_on", bool, False))
class InfraFastAPISupport:
    """
    Shared infra FastAPI: healthcheck, errors, CORS, HTTP logging, webui admin.

    mount() — API plus deferred Flet (on startup, after all product routes).
    mount_ui() — may be called explicitly; idempotent.
    """

    hc_support: HealthcheckFastAPISupport
    paas_support: PaasFastAPISupport
    logger_service: LoggerService
    config_service: ConfigService
    error_handler_fast_api_support: ErrorHandlerFastAPISupport
    presenter: ResultPresenter = default_dataclass_field(JSONResultPresenterImpl())
    err_sink: ErrSink
    action_runner: ActionRunner
    lc: Lifecycle
    greeny: GreenyAccount

    def init(self, **kwargs):
        self._ui_mounted_apps: set[int] = set()

    def mount(self, fast_api: FastAPI):
        self.hc_support.mount(fast_api)
        self.paas_support.mount(fast_api)
        if self.webui_on:
            self._webui().mount(fast_api)

            @fast_api.on_event("startup")
            async def _auto_mount_webui():
                self.mount_ui(fast_api)

        self.error_handler_fast_api_support.mount(fast_api)

        @fast_api.get("/error/raise/{err_type}")
        async def err(err_type: str = "internal"):
            def _oops(arg):
                if err_type == "internal":
                    raise KeyError("oops")
                raise CoreException(message="oops")

            return self.presenter.present(await self.action_runner.run(_oops))

        fast_api.add_middleware(CORSMiddleware, allow_origins=['*'], allow_credentials=True, allow_methods=["*"],
                                allow_headers=["*"])
        fast_api.add_middleware(HTTPLoggingMiddleware,
                                encoding="utf-8",
                                on_request=self._on_request_processed,
                                excluded_paths=HTTP_LOG_EXCLUSIONS,
                                logger=self.logger_service.get_file_logger("http"))

    def mount_ui(self, fast_api: FastAPI) -> None:
        """Flet web UI admin. Idempotent; after product routes or on startup."""
        key = id(fast_api)
        if key in self._ui_mounted_apps:
            return
        self._webui().mount_ui(fast_api)
        self._ui_mounted_apps.add(key)

    def _webui(self):
        from src.mybootstrap_core_itskovichanton.di import injector

        from src.allgreen.apis.common.webui.frontend.support import WebUIFastAPISupport
        return injector().inject(WebUIFastAPISupport)

    async def _on_request_processed(self, r: dict):
        response_code = r['response']['response_code']
        if 500 <= response_code < 600:
            await self.err_sink.push(r, key=_calc_key(r))

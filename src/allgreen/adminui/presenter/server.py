"""HTTP frontend: FastAPI + Flet in one process."""

import threading
import webbrowser

import uvicorn
from fastapi import FastAPI
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.error_handler import ErrorHandlerFastAPISupport

from src.allgreen.adminui.frontend.support import AdminUiApiSupport


@bean(port=("server.port", int, 8550), host=("server.host", str, "127.0.0.1"))
class Server:
    """Test server: mounts AdminUiApiSupport and the Flet UI."""

    config_service: ConfigService
    error_handler_fast_api_support: ErrorHandlerFastAPISupport
    allgreen_ui_api: AdminUiApiSupport

    def init(self, **kwargs):
        self.port = kwargs.get("port", getattr(self, "port", 8550))
        self.host = kwargs.get("host", getattr(self, "host", "127.0.0.1"))
        self.fast_api = self.init_fast_api()
        self.allgreen_ui_api.mount_ui(self.fast_api)

    def start(self):
        display_host = "127.0.0.1" if self.host in ("0.0.0.0", "*", "") else self.host
        url = f"http://{display_host}:{self.port}"
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
        uvicorn.run(self.fast_api, host=self.host, port=self.port)

    def init_fast_api(self) -> FastAPI:
        app = FastAPI(
            title="allgreen-adminui",
            description="Shared Flet library + HTTP API",
            version="1.0.0",
            docs_url="/docs",
            redoc_url="/redoc",
            openapi_url="/openapi.json",
        )
        self.error_handler_fast_api_support.mount(app)
        self.allgreen_ui_api.mount(app)
        return app

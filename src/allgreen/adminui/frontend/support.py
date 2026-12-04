"""Admin HTTP API. Other projects: support.mount(app), then support.mount_ui(app)."""

import flet_web.fastapi
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_ioc_itskovichanton.utils import default_dataclass_field
from src.mybootstrap_mvc_fastapi_itskovichanton.presenters import JSONResultPresenterImpl
from src.mybootstrap_mvc_itskovichanton.pipeline import ActionRunner
from src.mybootstrap_mvc_itskovichanton.result_presenter import ResultPresenter

from src.allgreen.adminui.brand import ASSETS_DIR, resolve_product_logo_file
from src.allgreen.adminui.components.downloads import resolve_download
from src.allgreen.adminui.frontend.paths import PATH_FILE_DOWNLOAD, PATH_LOGIN, PATH_PRODUCT_LOGO
from src.allgreen.adminui.pages.router import UiRouter
from src.allgreen.adminui.usecase.login import LoginRequest, LoginUseCase


class LoginBody(BaseModel):
    username: str
    password: str


@bean(product_logo=("ui.product_logo", str, ""))
class AdminUiApiSupport:
    """Endpoints and Flet shell. Mounted on the product admin FastAPI app."""

    action_runner: ActionRunner
    login_uc: LoginUseCase
    ui_router: UiRouter
    presenter: ResultPresenter = default_dataclass_field(JSONResultPresenterImpl(exclude_none=True))

    def mount(self, fast_api: FastAPI):
        @fast_api.post(PATH_LOGIN, tags=["webui"], summary="Sign in with username and password")
        async def login(request: Request, body: LoginBody):
            return self.presenter.present(
                await self.action_runner.run(
                    self.login_uc.execute,
                    call=LoginRequest(username=body.username, password=body.password),
                ),
            )

        @fast_api.get(
            f"{PATH_FILE_DOWNLOAD}/{{token}}",
            tags=["webui"],
            summary="Download a file from the explorer",
        )
        async def download_explored_file(token: str):
            found = resolve_download(token)
            if found is None:
                raise HTTPException(status_code=404, detail="File unavailable or link expired")
            path, name = found
            return FileResponse(
                path,
                filename=name,
                content_disposition_type="attachment",
                headers={"Cache-Control": "no-store"},
            )

        logo_file = resolve_product_logo_file(self.product_logo)
        if logo_file is not None:
            @fast_api.get(PATH_PRODUCT_LOGO, tags=["webui"], summary="Product logo")
            async def product_logo():
                return FileResponse(logo_file)

    def mount_ui(self, fast_api: FastAPI):
        """Flet (login + home). Call after the product's other routes."""
        fast_api.mount("/", flet_web.fastapi.app(self.ui_router.attach, assets_dir=ASSETS_DIR))

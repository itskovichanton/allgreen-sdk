"""FastAPI mounting: healthcheck, set_failed, moments/clear, and StatisticsMiddleware."""

from fastapi import FastAPI
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_ioc_itskovichanton.utils import default_dataclass_field
from src.mybootstrap_mvc_fastapi_itskovichanton.middleware_stats import StatisticsMiddleware, StatsHolder
from src.mybootstrap_mvc_fastapi_itskovichanton.presenters import AsIsResultPresenterImpl, JSONResultPresenterImpl
from src.mybootstrap_mvc_itskovichanton.result_presenter import ResultPresenter
from src.mybootstrap_pyauth_itskovichanton.frontend.utils import get_caller_from_request
from starlette.requests import Request

from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase
from src.allgreen.apis.common.hc.frontend.controller import HealthCheckController
from src.allgreen.moments import Moments


@bean
class HealthcheckFastAPISupport:
    """Wires diagnostic routes and incoming HTTP statistics."""

    controller: HealthCheckController
    hc: HealthCheckUsecase
    moments: Moments
    http_middleware_stats: StatsHolder
    result_presenter_as_is: ResultPresenter = default_dataclass_field(AsIsResultPresenterImpl("application/json"))
    result_presenter_json: ResultPresenter = default_dataclass_field(JSONResultPresenterImpl())

    def mount(self, fast_api: FastAPI):
        """Registers middleware and GET /healthcheck, /healthcheck/set_failed, /moments/clear."""
        fast_api.add_middleware(StatisticsMiddleware, stats_holder=self.http_middleware_stats)

        @fast_api.get("/moments/clear")
        async def moments_clear(request: Request):
            return self.moments.clear()

        @fast_api.get("/healthcheck")
        async def healthcheck(request: Request):
            return await self.controller.check_health(caller=get_caller_from_request(request))

        @fast_api.get("/healthcheck/set_failed")
        async def healthcheck_set_failed(request: Request):
            return await self.controller.set_failed(caller=get_caller_from_request(request))

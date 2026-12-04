from src.mybootstrap_core_itskovichanton.app import Application
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

import src.allgreen.adminui.bootstrap  # noqa: F401
from src.allgreen.adminui.presenter.server import Server


@bean
class UITestApp(Application):
    """Test application: Flet UI + AdminUiApiSupport."""
    logger_service: LoggerService
    server: Server

    def run(self):
        self.logger_service.get_file_logger("test").info({"a":3})
        self.server.start()

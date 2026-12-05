"""Import registers all library @beans, including the DefaultMainContent stub.

Product imports this module, then its MainPageImpl — the last product-body bind wins.
"""

from src.allgreen.adminui.frontend.support import AdminUiApiSupport  # noqa: F401
from src.allgreen.adminui.infra.db import Database  # noqa: F401
from src.allgreen.adminui.infra.password import Md5PasswordValidator  # noqa: F401
from src.allgreen.adminui.logs.catalog import LogCatalog  # noqa: F401
from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry  # noqa: F401
from src.allgreen.adminui.logs.mappers.generic import GenericLogMapper  # noqa: F401
from src.allgreen.adminui.logs.mappers.http import HttpLogMapper  # noqa: F401
from src.allgreen.adminui.logs.mappers.outgoing import OutgoingLogMapper  # noqa: F401
from src.allgreen.adminui.logs.mappers.outgoing_http import OutgoingHttpLogMapper  # noqa: F401
from src.allgreen.adminui.logs.mappers.shell import ShellLogMapper  # noqa: F401
from src.allgreen.adminui.logs.mappers.sql import SqlLogMapper  # noqa: F401
from src.allgreen.adminui.logs.query import LogQueryService  # noqa: F401
from src.allgreen.adminui.logs.reader import LogReader  # noqa: F401
from src.allgreen.adminui.pages.checklist import ChecklistPage  # noqa: F401
from src.allgreen.adminui.pages.files import FilesPage  # noqa: F401
from src.allgreen.adminui.pages.login import LoginPage  # noqa: F401
from src.allgreen.adminui.pages.logs import LogsPage  # noqa: F401
from src.allgreen.adminui.pages.main import DefaultMainContent, MainPage  # noqa: F401
from src.allgreen.adminui.pages.misc import MiscPage  # noqa: F401
from src.allgreen.adminui.pages.nav import AppNav  # noqa: F401
from src.allgreen.adminui.pages.router import UiRouter  # noqa: F401
from src.allgreen.adminui.pages.shell import AppShell  # noqa: F401
from src.allgreen.adminui.pages.users import UsersPage  # noqa: F401
from src.allgreen.adminui.repo.user import PeeweeUserRepoImpl  # noqa: F401
from src.allgreen.adminui.usecase.login import LoginUseCaseImpl  # noqa: F401
from src.allgreen.adminui.usecase.users import UsersUseCaseImpl  # noqa: F401

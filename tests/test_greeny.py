from src.allgreen.greeny import GREENY_ROLE, GREENY_USERNAME, GreenyAccount
from src.allgreen.apis.common.hc.frontend.controller import HealthCheckController
from src.mybootstrap_pyauth_itskovichanton.entities import AuthArgs, Caller, Session, User


class _Repo:
    def __init__(self):
        self.saved = None

    def put(self, account):
        self.saved = account


class _Validator:
    def generate_hash(self, password):
        return "hash:" + password


class _Auther:
    def __init__(self):
        self.user_repo = _Repo()
        self.password_validator = _Validator()
        self.logged = None

    def login(self, args):
        self.logged = args
        return Session(token="t", account=User(username=args.username, role="doctor"))


def test_seed_stores_hashed_password_and_doctor_role():
    account = GreenyAccount.__new__(GreenyAccount)
    account.auther = _Auther()
    account.username = GREENY_USERNAME
    account.name = "Greeny"
    account.password = "greeny"
    account.role = GREENY_ROLE
    account.init()
    saved = account.auther.user_repo.saved
    assert saved.username == "greeny"
    assert saved.name == "Greeny"
    assert saved.role == "doctor"
    assert saved.password == "hash:greeny"
    assert saved.slug == "service"


def test_healthcheck_logs_in_with_basic_auth_instead_of_a_session():
    controller = HealthCheckController.__new__(HealthCheckController)
    controller.check_caller_role = True
    controller.auther = _Auther()
    caller = Caller(auth_args=AuthArgs(username="greeny", password="greeny"))
    controller._validate(caller)
    assert controller.auther.logged.username == "greeny"
    assert controller.auther.logged.password == "greeny"

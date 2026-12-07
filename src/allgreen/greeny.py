"""Сервисный аккаунт Greeny. Сеется в UserRepo процесса при старте.

Пароль не протухает. Сессия по-прежнему живёт свой TTL, поэтому healthcheck
входит по паролю заново, а не ищет старую сессию.
"""
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.backend.auth import Authentificator
from src.mybootstrap_pyauth_itskovichanton.entities import User

GREENY_USERNAME = "greeny"
GREENY_NAME = "Greeny"
GREENY_ROLE = "doctor"
# Один пароль на все сервисы. Перекрывается ключом greeny.password.
DEFAULT_GREENY_PASSWORD = "greeny"


@bean(
    username=("greeny.username", str, GREENY_USERNAME),
    name=("greeny.name", str, GREENY_NAME),
    password=("greeny.password", str, DEFAULT_GREENY_PASSWORD),
    role=("greeny.role", str, GREENY_ROLE),
)
class GreenyAccount:
    """Кладёт Greeny в тот UserRepo, которым пользуется Authentificator этого процесса."""

    auther: Authentificator

    def init(self, **kwargs):
        secret = self.password or DEFAULT_GREENY_PASSWORD
        account = User(
            username=(self.username or GREENY_USERNAME).strip() or GREENY_USERNAME,
            name=(self.name or GREENY_NAME).strip() or GREENY_NAME,
            role=(self.role or GREENY_ROLE).strip() or GREENY_ROLE,
            password=self.auther.password_validator.generate_hash(secret),
            slug="service",
        )
        self.auther.user_repo.put(account)

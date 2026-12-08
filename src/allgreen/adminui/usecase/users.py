"""User CRUD (admin only in the UI)."""

from dataclasses import dataclass
from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_VALIDATION
from src.mybootstrap_pyauth_itskovichanton.backend.auth import PasswordValidator
from src.mybootstrap_pyauth_itskovichanton.entities import User as Account

from src.allgreen.adminui.repo.user import PeeweeUserRepoImpl
from src.allgreen.adminui.roles import ALL_ROLES, ROLE_MANAGER
from src.allgreen.greeny import GREENY_USERNAME


@dataclass
class UserUpsertRequest:
    username: str
    name: str = ""
    password: str = ""
    role: str = ROLE_MANAGER
    """If True, create; otherwise update an existing user."""
    create: bool = False


class UsersUseCase(Protocol):
    def list_users(self) -> list[Account]:
        ...

    def upsert(self, req: UserUpsertRequest) -> Account:
        ...

    def delete(self, username: str, *, actor_username: str | None = None) -> None:
        ...


@bean
class UsersUseCaseImpl(UsersUseCase):
    user_repo: PeeweeUserRepoImpl
    password_validator: PasswordValidator

    def list_users(self) -> list[Account]:
        rows = self.user_repo.list_all()
        for a in rows:
            a.password = None
        return rows

    def upsert(self, req: UserUpsertRequest) -> Account:
        username = (req.username or "").strip()
        name = (req.name or "").strip()
        password = req.password or ""
        role = (req.role or "").strip() or ROLE_MANAGER

        if not username:
            raise CoreException(message="Enter a username", reason=ERR_REASON_VALIDATION)
        if role not in ALL_ROLES:
            raise CoreException(message=f"Unknown role: {role}", reason=ERR_REASON_VALIDATION)

        existing = self.user_repo.find(Account(username=username))

        if req.create:
            if existing is not None:
                raise CoreException(message=f"User {username} already exists", reason=ERR_REASON_VALIDATION)
            if not password:
                raise CoreException(message="Enter a password", reason=ERR_REASON_VALIDATION)
            account = Account(
                username=username,
                name=name or username,
                password=self.password_validator.generate_hash(password),
                role=role,
            )
            self.user_repo.put(account)
            account.password = None
            return account

        if existing is None:
            raise CoreException(message=f"User {username} not found", reason=ERR_REASON_VALIDATION)

        account = Account(
            username=username,
            name=name or existing.name or username,
            password=self.password_validator.generate_hash(password) if password else None,
            role=role,
        )
        self.user_repo.put(account)
        account.password = None
        return account

    def delete(self, username: str, *, actor_username: str | None = None) -> None:
        username = (username or "").strip()
        if not username:
            raise CoreException(message="Enter a username", reason=ERR_REASON_VALIDATION)
        if username == GREENY_USERNAME:
            raise CoreException(message="Greeny is the healthcheck account and cannot be deleted", reason=ERR_REASON_VALIDATION)
        if actor_username and username == actor_username:
            raise CoreException(message="You cannot delete your own account", reason=ERR_REASON_VALIDATION)
        if not self.user_repo.delete(username):
            raise CoreException(message=f"User {username} not found", reason=ERR_REASON_VALIDATION)

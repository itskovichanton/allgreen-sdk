"""Account repository: peewee → User from pyauth."""

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.backend.user_repo import UserRepo
from src.mybootstrap_pyauth_itskovichanton.entities import User as Account

from src.allgreen.adminui.infra.db import AccountRow, Database
from src.allgreen.adminui.roles import ROLE_ADMIN


def _to_account(row: AccountRow) -> Account:
    return Account(
        id=row.id,
        username=row.username,
        name=row.name,
        password=row.password,
        role=row.role,
    )


@bean
class PeeweeUserRepoImpl(UserRepo):
    database: Database

    def put(self, a: Account):
        row = AccountRow.get_or_none(AccountRow.username == a.username)
        if row:
            if a.name is not None:
                row.name = a.name
            if a.password:
                row.password = a.password
            if a.role is not None:
                row.role = a.role
            row.save()
            a.id = row.id
            return
        if not a.password:
            raise ValueError("password required for new user")
        row = AccountRow.create(
            username=a.username,
            name=a.name,
            password=a.password,
            role=a.role,
        )
        a.id = row.id

    def admit(self, username: str, name: str | None) -> Account:
        """Local admin created from a successful Allgreen sign-in. No local password."""
        row = AccountRow.get_or_none(AccountRow.username == username)
        display = (name or "").strip() or username
        if row is None:
            row = AccountRow.create(username=username, name=display, password="", role=ROLE_ADMIN)
        else:
            row.name = display
            row.role = ROLE_ADMIN
            row.save()
        account = _to_account(row)
        account.password = None
        return account

    def find(self, criteria: Account) -> Account | None:
        row = AccountRow.get_or_none(AccountRow.username == criteria.username)
        if row is None:
            return None
        return _to_account(row)

    def list_all(self) -> list[Account]:
        return [_to_account(row) for row in AccountRow.select().order_by(AccountRow.username)]

    def delete(self, username: str) -> bool:
        row = AccountRow.get_or_none(AccountRow.username == username)
        if row is None:
            return False
        row.delete_instance()
        return True

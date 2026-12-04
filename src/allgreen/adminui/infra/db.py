"""SQLite at work/<profile>/db.sqlite."""

import os

from peewee import AutoField, CharField, DatabaseProxy, Model, SqliteDatabase
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.roles import ROLE_MANAGER

db_proxy = DatabaseProxy()


class AccountRow(Model):
    """users table row. Domain model is User from pyauth (Session.account)."""

    id = AutoField()
    username = CharField(unique=True)
    name = CharField(null=True)
    password = CharField()
    role = CharField(null=True)

    class Meta:
        database = db_proxy
        table_name = "users"


@bean
class Database:
    config_service: ConfigService

    def init(self):
        path = os.path.join(self.config_service.dir(), "db.sqlite")
        self.db = SqliteDatabase(path)
        db_proxy.initialize(self.db)
        self.db.connect(reuse_if_open=True)
        self.db.create_tables([AccountRow])
        self._drop_planted_accounts()
        self._migrate_roles()

    def _drop_planted_accounts(self):
        """Remove the old built-in accounts when they still have the planted password."""
        planted = (
            ("aitskovich", "ca015c6e58c9570be2accb699f622e09"),
            ("abelokonov", "206fde387f6a7b29ed433d76dba74842"),
        )
        for username, digest in planted:
            row = AccountRow.get_or_none(AccountRow.username == username)
            if row and row.password == digest:
                row.delete_instance()

    def _migrate_roles(self):
        (
            AccountRow.update(role=ROLE_MANAGER)
            .where(
                AccountRow.role.is_null()
                | (AccountRow.role == "")
                | (AccountRow.role == "regular-user")
            )
            .execute()
        )

from src.allgreen.db.peewee_log import _recover, _transaction_aborted, install_peewee_sql_log


class _Logger:
    def __init__(self):
        self.errors = []
        self.infos = []

    def error(self, entry):
        self.errors.append(entry)

    def info(self, entry):
        self.infos.append(entry)


class _LoggerService:
    def __init__(self):
        self.logger = _Logger()

    def get_file_logger(self, _name):
        return self.logger


class _Database:
    def __init__(self):
        self.database = "test"
        self.autorollback = False
        self.rolled_back = 0
        self.closed = False
        self._in_transaction = False
        self.calls = 0

    def get_file_logger(self, _name):
        raise AssertionError("logger comes from the service")

    def in_transaction(self):
        return self._in_transaction

    def is_closed(self):
        return self.closed

    def rollback(self):
        self.rolled_back += 1

    def close(self):
        self.closed = True

    def execute_sql(self, sql, params=None, commit=True):
        self.calls += 1
        if self.calls == 1:
            raise Exception("current transaction is aborted, commands ignored until end of transaction block")
        return "cursor"


def test_aborted_message_is_recognized():
    assert _transaction_aborted(Exception("current transaction is aborted, commands ignored"))
    assert not _transaction_aborted(Exception("column role does not exist"))


def test_recover_rolls_back_outside_a_transaction():
    db = _Database()
    assert _recover(db) is True
    assert db.rolled_back == 1


def test_recover_leaves_an_open_transaction_alone():
    db = _Database()
    db._in_transaction = True
    assert _recover(db) is False
    assert db.rolled_back == 0


def test_sql_log_retries_once_after_an_aborted_transaction():
    db = _Database()
    logs = _LoggerService()
    install_peewee_sql_log(db, logs)
    assert db.autorollback is True
    assert db.execute_sql("SELECT 1") == "cursor"
    assert db.calls == 2
    assert db.rolled_back == 1
    assert logs.logger.infos[-1]["recovered"] is True

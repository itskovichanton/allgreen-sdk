"""Peewee hook: every execute_sql call is written to the service file logger."""
import time

from peewee import SENTINEL


def install_peewee_sql_log(database, logger_service, logger_name: str = "peewee"):
    """Log each Peewee SQL statement as JSON through the service logger.

    Postgres leaves the connection unusable after a failed statement until the
    transaction is rolled back. Peewee does not do that unless autorollback is
    on, so one bad query makes the next request, including sign-in, fail with
    "current transaction is aborted".
    """
    if getattr(database, "_sql_log_installed", False):
        return
    database.autorollback = True
    logger = logger_service.get_file_logger(logger_name)
    original = database.execute_sql

    def execute_sql(sql, params=None, commit=SENTINEL):
        started = time.perf_counter()
        entry = {
            "database": getattr(database, "database", None),
            "query": str(sql),
            "params": _jsonable(params),
        }
        try:
            cursor = original(sql, params, commit)
        except BaseException as ex:
            if _transaction_aborted(ex) and _recover(database):
                try:
                    cursor = original(sql, params, commit)
                except BaseException as retry_ex:
                    _log_error(logger, entry, started, retry_ex)
                    raise
                entry["elapsed"] = _elapsed_ms(started)
                entry["recovered"] = True
                logger.info(entry)
                return cursor
            _log_error(logger, entry, started, ex)
            raise
        entry["elapsed"] = _elapsed_ms(started)
        logger.info(entry)
        return cursor

    database.execute_sql = execute_sql
    database._sql_log_installed = True


def _transaction_aborted(ex: BaseException) -> bool:
    return "current transaction is aborted" in str(ex).lower()


def _recover(database) -> bool:
    """Roll back a failed transaction so this connection can run the next statement.

    Skip recovery inside an explicit transaction: rolling back there would drop
    the earlier statements of that transaction and then retry only the last one.
    """
    if database.in_transaction() or database.is_closed():
        return False
    try:
        database.rollback()
        return True
    except Exception:
        try:
            database.close()
        except Exception:
            pass
        return False


def _log_error(logger, entry, started, ex):
    entry["elapsed"] = _elapsed_ms(started)
    entry["error"] = f"{type(ex).__name__}: {ex}"
    logger.error(entry)


def _elapsed_ms(started: float) -> int:
    return int(round((time.perf_counter() - started) * 1000))


def _jsonable(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (bytes, bytearray)):
        return f"<{len(value)} bytes>"
    return str(value)

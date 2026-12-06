"""Per-logger cap on how long a logger may stay silent, edited from the Logs page."""

from dataclasses import dataclass

from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_VALIDATION

# Five minutes. A logger with no saved cap uses this.
DEFAULT_IDLE_LIMIT_SEC = 300


@dataclass
class _IdleLimit:
    seconds: int = DEFAULT_IDLE_LIMIT_SEC


@bean
class LoggerIdleLimits:
    """Redis hash ``{app}:logger-idle-limits``. Missing name means the default cap."""

    rds: RedisService

    def init(self, **kwargs):
        self._limits = self.rds.make_map(hname="logger-idle-limits", value_class=_IdleLimit)

    def limit_sec(self, name: str) -> int:
        row = self._limits.get(name)
        if row is None or int(row.seconds or 0) <= 0:
            return DEFAULT_IDLE_LIMIT_SEC
        return int(row.seconds)

    def set_limit(self, name: str, seconds: int) -> int:
        name = (name or "").strip()
        if not name:
            raise CoreException(message="Logger name is required", reason=ERR_REASON_VALIDATION)
        try:
            seconds = int(seconds)
        except (TypeError, ValueError):
            raise CoreException(message="The idle limit must be a whole number of seconds", reason=ERR_REASON_VALIDATION) from None
        if seconds <= 0:
            raise CoreException(message="The idle limit must be greater than zero", reason=ERR_REASON_VALIDATION)
        self._limits.set(name, _IdleLimit(seconds=seconds))
        return seconds

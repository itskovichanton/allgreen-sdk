"""
Service control "moments" in Redis: an event must recur at least once every N hours.

Overdue moments appear in healthcheck (warning or fail when critical=True).
"""
import datetime
import json
from dataclasses import dataclass

from ago import human
from src.mybootstrap_core_itskovichanton.logger import log
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase, warn


@dataclass
class _Moment:
    """One registered event: when it last happened, severity, and allowed gap."""

    critical: bool = False
    happened_at: datetime = datetime.datetime.now()
    extra: any = None
    next_moment_within_dur_hours: int = 24


@bean
class Moments:
    """Hash ``{app}:moments``. ``register`` creates an old event so health fails until ``happened`` is called."""

    rds: RedisService
    healthcheck_uc: HealthCheckUsecase

    def init(self, **kwargs):
        self._moments = self.rds.make_map(hname="moments", value_class=_Moment)
        self.healthcheck_uc.get_health().add_check(self._important_moments)

    def reset(self, name):
        """Remove a moment from Redis (check no longer participates in health)."""
        self._moments.delete(name)

    @log("register", _action="notify-happened")
    def register(self, name, next_moment_within_dur_hours=24):
        """Create a slot if missing: happened_at far in the past so health requires the first real event."""
        if not self._moments.get(name):
            return self.happened(
                name,
                next_moment_within_dur_hours=next_moment_within_dur_hours,
                when=datetime.datetime.now() - datetime.timedelta(days=1000),
            )

    @log("moments", _action="notify-happened")
    def happened(self, name, extra=None, next_moment_within_dur_hours=24, when=None, critical=False):
        """Record that the event occurred now (or at ``when``)."""
        if not when:
            when = datetime.datetime.now()
        self._moments.set(
            name,
            _Moment(
                extra=extra,
                critical=critical,
                next_moment_within_dur_hours=next_moment_within_dur_hours,
                happened_at=when,
            ),
        )
        return self._moments.get(name)

    def _important_moments(self):
        """Healthcheck callback: fresh vs overdue; critical overdue fails health."""
        now = datetime.datetime.now()
        problems = []
        oks = []
        warning_mode = True
        for name, m in self._moments.get_all().items():
            max_dur = datetime.timedelta(hours=m.next_moment_within_dur_hours)
            last = now - m.happened_at
            if m.critical:
                warning_mode = False
            if last > max_dur:
                problems.append(
                    {f"Event '{name}' last occurred at {m.happened_at}, {human(last)} ago > {max_dur}": m.extra}
                )
            else:
                oks.append({f"Event '{name}' occurred {human(last)} ago < {max_dur}": m.extra})
        if oks or problems:
            r = json.dumps({"Fresh": oks or 0, "Overdue": problems or 0}, default=str)
            if warning_mode and problems:
                r = warn(r)
        else:
            r = None
        return (not problems) or warning_mode, r
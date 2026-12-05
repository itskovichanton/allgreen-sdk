"""
Service control "moments" in Redis: an event must recur at least once every N hours.

Overdue moments appear in healthcheck (warning or fail when critical=True).

``next_moment_within_dur_hours`` is stored on the first ``register`` / ``happened``.
Later calls keep that gap, so the admin Checklist can change it without the
service code writing the original value back.
"""
import datetime
import json
from dataclasses import dataclass

from ago import human
from src.mybootstrap_core_itskovichanton.logger import log
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_VALIDATION

from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase, warn


@dataclass
class _Moment:
    """One registered event: when it last happened, severity, and allowed gap."""

    critical: bool = False
    happened_at: datetime = datetime.datetime.now()
    extra: any = None
    next_moment_within_dur_hours: float = 24


@dataclass
class MomentView:
    """One moment as shown in the admin Checklist."""

    name: str
    happened_at: datetime.datetime
    gap_hours: float
    critical: bool
    overdue: bool
    waited: datetime.timedelta
    extra: any = None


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
        """Create a slot if missing: happened_at far in the past so health requires the first real event.

        The gap is written only this first time. A later ``register`` leaves the stored gap alone.
        """
        if not self._moments.get(name):
            return self.happened(
                name,
                next_moment_within_dur_hours=next_moment_within_dur_hours,
                when=datetime.datetime.now() - datetime.timedelta(days=1000),
            )

    @log("moments", _action="notify-happened")
    def happened(self, name, extra=None, next_moment_within_dur_hours=24, when=None, critical=False):
        """Record that the event occurred now (or at ``when``).

        ``next_moment_within_dur_hours`` is applied only when the moment does not exist yet.
        """
        if not when:
            when = datetime.datetime.now()
        existing = self._moments.get(name)
        gap = existing.next_moment_within_dur_hours if existing is not None else next_moment_within_dur_hours
        self._moments.set(
            name,
            _Moment(
                extra=extra,
                critical=critical,
                next_moment_within_dur_hours=gap,
                happened_at=when,
            ),
        )
        return self._moments.get(name)

    def list_moments(self) -> list[MomentView]:
        """Every stored moment, with whether it is already past its allowed gap."""
        now = datetime.datetime.now()
        rows = []
        for name, moment in sorted(self._moments.get_all().items(), key=lambda item: item[0]):
            gap = float(moment.next_moment_within_dur_hours or 0)
            waited = now - moment.happened_at
            rows.append(
                MomentView(
                    name=name,
                    happened_at=moment.happened_at,
                    gap_hours=gap,
                    critical=bool(moment.critical),
                    overdue=waited > datetime.timedelta(hours=gap),
                    waited=waited,
                    extra=moment.extra,
                )
            )
        return rows

    def set_next_within(self, name: str, hours: float):
        """Replace the allowed gap. The last event time stays, so the due time is recalculated."""
        hours = float(hours)
        if hours <= 0:
            raise CoreException(message="The allowed gap must be greater than zero", reason=ERR_REASON_VALIDATION)
        moment = self._moments.get(name)
        if moment is None:
            raise CoreException(message=f"Moment '{name}' is not registered", reason=ERR_REASON_VALIDATION)
        moment.next_moment_within_dur_hours = hours
        self._moments.set(name, moment)
        self._drop_health_cache()
        return moment

    def _drop_health_cache(self):
        """Drop the cached moments check so the next /healthcheck uses the new gap."""
        health = self.healthcheck_uc.get_health()
        cache = getattr(health, "cache", None)
        if not isinstance(cache, dict):
            return
        for checker in list(cache):
            if getattr(checker, "__name__", "") == "_important_moments":
                cache.pop(checker, None)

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
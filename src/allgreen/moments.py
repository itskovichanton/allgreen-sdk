"""
Service control "moments" in Redis.

Two kinds:

* interval — the event must happen again within N hours (``register``);
* calendar — a new send is required every day, week, month or year, by a
  clock time (``register_by``). A send closes only the period it falls in.
  Yesterday's send does not count today.

Overdue moments appear in healthcheck (warning or fail when critical=True).

The schedule is stored on the first ``register`` / ``register_by`` / ``happened``.
Later calls keep it, so the admin Checklist can change it without the service
code writing the original value back.

``/healthcheck`` also carries a ``checklists`` section: one card per group of
moments, with the step status the platform stores and shows.
"""
import calendar
import datetime
import json
import os
from dataclasses import dataclass

from ago import human
from src.mybootstrap_core_itskovichanton.logger import log
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_VALIDATION

from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase, warn


# Calendar period closed by one send. Empty schedule means an interval moment.
SCHEDULES = ("day", "week", "month", "year")

# Extra minutes after a deadline before the moment is late. A stored None means
# the platform setting "A step is late after (minutes)" decides.
DEFAULT_LATE_TOLERANCE_MIN = 10.0


@dataclass
class _Moment:
    """One registered event: when it last happened, and either a gap or a calendar deadline."""

    critical: bool = False
    happened_at: datetime = datetime.datetime.now()
    extra: any = None
    next_moment_within_dur_hours: float = 24
    schedule: str = ""
    due_at: str = ""
    due_weekday: int = 0
    due_day: int = 1
    due_month: int = 1
    text: str = ""
    checklist: str = ""
    checklist_title: str = ""
    result: str = ""
    ok: bool = True
    late_tolerance_min: float | None = None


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
    schedule: str = ""
    due_at: str = ""
    due_weekday: int = 0
    due_day: int = 1
    due_month: int = 1
    text: str = ""
    deadline: datetime.datetime | None = None
    done_this_period: bool = False
    checklist: str = ""
    checklist_title: str = ""
    result: str = ""
    ok: bool = True
    late_tolerance_min: float | None = None


def late_tolerance_minutes(raw) -> float | None:
    """Minutes of lateness allowed, or None when the moment does not say.

    None lets the platform use "A step is late after (minutes)".
    """
    if raw is None or raw == "":
        return None
    try:
        minutes = float(raw)
    except (TypeError, ValueError):
        raise CoreException(message="Lateness tolerance must be a number of minutes", reason=ERR_REASON_VALIDATION) from None
    if minutes < 0 or minutes > 1440:
        raise CoreException(message="Lateness tolerance must be from 0 to 1440 minutes", reason=ERR_REASON_VALIDATION)
    return minutes


def grace_for(moment) -> datetime.timedelta:
    """How long past the deadline this moment may run before it is late."""
    minutes = getattr(moment, "late_tolerance_min", None)
    if minutes is None:
        minutes = DEFAULT_LATE_TOLERANCE_MIN
    return datetime.timedelta(minutes=max(0.0, float(minutes)))


def parse_due_at(at: str) -> datetime.time:
    """``HH:MM`` or ``HH:MM:SS`` as a clock time."""
    parts = (at or "").strip().split(":")
    if len(parts) not in (2, 3):
        raise CoreException(message="Time must be HH:MM or HH:MM:SS", reason=ERR_REASON_VALIDATION)
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        raise CoreException(message="Time must be HH:MM or HH:MM:SS", reason=ERR_REASON_VALIDATION) from None
    hour, minute = nums[0], nums[1]
    second = nums[2] if len(nums) == 3 else 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        raise CoreException(message="Time must be a real clock time", reason=ERR_REASON_VALIDATION)
    return datetime.time(hour, minute, second)


def validate_schedule(every: str, at: str, weekday: int, day: int, month: int):
    """Normalize a calendar deadline. Weekday is Monday=0 .. Sunday=6."""
    every = (every or "").strip().lower()
    if every not in SCHEDULES:
        raise CoreException(
            message="Schedule must be day, week, month or year",
            reason=ERR_REASON_VALIDATION,
        )
    clock = parse_due_at(at)
    try:
        weekday, day, month = int(weekday), int(day), int(month)
    except (TypeError, ValueError):
        raise CoreException(message="Weekday, day and month must be numbers", reason=ERR_REASON_VALIDATION) from None
    if not 0 <= weekday <= 6:
        raise CoreException(message="Weekday must be 0 (Monday) through 6 (Sunday)", reason=ERR_REASON_VALIDATION)
    if not 1 <= day <= 31:
        raise CoreException(message="Day of month must be 1 through 31", reason=ERR_REASON_VALIDATION)
    if not 1 <= month <= 12:
        raise CoreException(message="Month must be 1 through 12", reason=ERR_REASON_VALIDATION)
    return every, clock.strftime("%H:%M:%S"), weekday, day, month


def period_deadline(
    now: datetime.datetime,
    every: str,
    due_at: str,
    weekday: int,
    day: int,
    month: int,
) -> datetime.datetime:
    """Clock deadline that belongs to the calendar period containing ``now``."""
    clock = parse_due_at(due_at)
    if every == "day":
        return now.replace(hour=clock.hour, minute=clock.minute, second=clock.second, microsecond=0)
    if every == "week":
        monday = now.date() - datetime.timedelta(days=now.weekday())
        target = monday + datetime.timedelta(days=int(weekday))
        return datetime.datetime.combine(target, clock)
    if every == "month":
        dom = min(int(day), calendar.monthrange(now.year, now.month)[1])
        return datetime.datetime(now.year, now.month, dom, clock.hour, clock.minute, clock.second)
    dom = min(int(day), calendar.monthrange(now.year, int(month))[1])
    return datetime.datetime(now.year, int(month), dom, clock.hour, clock.minute, clock.second)


def same_period(left: datetime.datetime, right: datetime.datetime, every: str) -> bool:
    """True when both timestamps fall in the one day, week, month or year."""
    if every == "day":
        return left.date() == right.date()
    if every == "week":
        return left.isocalendar()[:2] == right.isocalendar()[:2]
    if every == "month":
        return (left.year, left.month) == (right.year, right.month)
    return left.year == right.year


def calendar_status(now: datetime.datetime, moment: _Moment):
    """Whether this period still needs its own send.

    Before the deadline the moment is on time even with no send yet.
    After the deadline it is overdue until a send lands in this same period.
    A send from the previous period does not count.
    """
    deadline = period_deadline(
        now, moment.schedule, moment.due_at, moment.due_weekday, moment.due_day, moment.due_month
    )
    done = same_period(moment.happened_at, now, moment.schedule)
    overdue = now > deadline + grace_for(moment) and not done
    return overdue, deadline, done


def _iso(value: datetime.datetime | None) -> str | None:
    """Wire format: UTC with a trailing Z. Naive values are treated as local wall time."""
    if value is None:
        return None
    if value.tzinfo is None:
        local_tz = datetime.datetime.now().astimezone().tzinfo
        value = value.replace(tzinfo=local_tz)
    utc = value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return utc.replace(microsecond=0).isoformat() + "Z"


def step_status(view: MomentView) -> str:
    """``success``, ``waiting``, ``overdue``, or ``error`` for one moment.

    ``error`` is the last recorded outcome: a feed that was not obtained stays
    failed even when the attempt itself was recent.
    """
    if not view.ok:
        return "error"
    if view.schedule:
        if view.done_this_period:
            return "success"
        if view.overdue:
            return "overdue"
        return "waiting"
    return "overdue" if view.overdue else "success"


def step_result(view: MomentView, status: str) -> str:
    """Outcome text. A string ``extra`` counts only after a send in this period."""
    if view.result:
        return view.result
    if status == "success" and isinstance(view.extra, str):
        return view.extra
    return ""


def process_status(statuses: list[str]) -> str:
    """Card status: error wins, then overdue, then done, then running, otherwise waiting."""
    if any(item == "error" for item in statuses):
        return "error"
    if any(item == "overdue" for item in statuses):
        return "overdue"
    if statuses and all(item == "success" for item in statuses):
        return "done"
    if any(item == "success" for item in statuses):
        return "running"
    return "waiting"


def stand_timezone() -> str:
    """IANA zone of this process, or a fixed offset ``+HH:MM``.

    Checklist clocks are wall time in this zone. The platform stores the
    value and judges deadlines in it, so a viewer in another zone does not
    treat a Moscow 05:10 as 05:10 on their own clock.
    """
    from zoneinfo import ZoneInfo

    def usable(name: str) -> str:
        name = (name or "").strip()
        if name.startswith(":"):
            name = name[1:]
        if not name:
            return ""
        try:
            ZoneInfo(name)
        except Exception:
            return ""
        return name

    found = usable(os.environ.get("TZ") or "")
    if found:
        return found
    try:
        path = os.path.realpath("/etc/localtime")
    except OSError:
        path = ""
    marker = f"{os.sep}zoneinfo{os.sep}"
    if marker in path:
        found = usable(path.split(marker, 1)[1])
        if found:
            return found
    offset = datetime.datetime.now().astimezone().utcoffset() or datetime.timedelta(0)
    minutes = int(offset.total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    minutes = abs(minutes)
    return f"{sign}{minutes // 60:02d}:{minutes % 60:02d}"


def build_checklists(views: list[MomentView]) -> list[dict]:
    """Groups moments into the ``checklists`` section of ``/healthcheck``.

    A moment with no checklist name joins the service default group.
    Values are JSON-safe: no datetime objects.
    """
    groups: dict[str, list[MomentView]] = {}
    titles: dict[str, str] = {}
    for view in views:
        key = (view.checklist or "").strip() or "default"
        groups.setdefault(key, []).append(view)
        title = (view.checklist_title or "").strip()
        if title and key not in titles:
            titles[key] = title
    cards = []
    for key, members in groups.items():
        steps = []
        for index, view in enumerate(members):
            status = step_status(view)
            # A calendar send from another period does not fill today's actual time.
            # An interval moment always shows its last event.
            if view.schedule and status != "success":
                actual = None
            else:
                actual = _iso(view.happened_at)
            step = {
                "name": view.name,
                "action": view.text or view.name,
                "kind": "calendar" if view.schedule else "interval",
                "expected_at": view.due_at or "",
                "gap_hours": round(float(view.gap_hours or 0), 6),
                "schedule": view.schedule or "",
                "due_weekday": int(view.due_weekday or 0),
                "due_day": int(view.due_day or 1),
                "due_month": int(view.due_month or 1),
                "actual_at": actual,
                "result": step_result(view, status),
                "status": status,
                "sort": index,
            }
            # Omitted when the moment never set one, so the platform uses its setting.
            if view.late_tolerance_min is not None:
                step["late_tolerance_min"] = round(float(view.late_tolerance_min), 4)
            steps.append(step)
        if not steps:
            continue
        actuals = [step["actual_at"] for step in steps if step["status"] == "success" and step["actual_at"]]
        if actuals:
            started = min(actuals)
        elif members[0].schedule and members[0].deadline is not None:
            started = _iso(members[0].deadline)
        else:
            started = None
        cards.append({
            "id": key,
            "title": titles.get(key) or "Checklist",
            "status": process_status([step["status"] for step in steps]),
            "started_at": started,
            "timezone": stand_timezone(),
            "steps": steps,
        })
    return cards


@bean
class Moments:
    """Hash ``{app}:moments``. ``register`` creates an old event so health fails until ``happened`` is called."""

    rds: RedisService
    healthcheck_uc: HealthCheckUsecase

    def init(self, **kwargs):
        self._moments = self.rds.make_map(hname="moments", value_class=_Moment)
        health = self.healthcheck_uc.get_health()
        health.add_check(self._important_moments)
        health.add_section("checklists", self._checklists_section)

    def reset(self, name):
        """Remove a moment from Redis (check no longer participates in health)."""
        self._moments.delete(name)

    @log("register", _action="notify-happened")
    def register(self, name, next_moment_within_dur_hours=24, late_tolerance_min: float | None = DEFAULT_LATE_TOLERANCE_MIN):
        """Create a slot if missing: happened_at far in the past so health requires the first real event.

        The gap and the lateness tolerance are written only this first time.
        A later ``register`` leaves both alone. Tolerance defaults to 10 minutes.
        """
        if not self._moments.get(name):
            return self.happened(
                name,
                next_moment_within_dur_hours=next_moment_within_dur_hours,
                when=datetime.datetime.now() - datetime.timedelta(days=1000),
                late_tolerance_min=late_tolerance_min,
            )

    @log("register-by", _action="notify-happened")
    def register_by(
        self,
        name,
        *,
        every: str = "day",
        at: str = "13:00",
        weekday: int = 0,
        day: int = 1,
        month: int = 1,
        text: str = "",
        critical: bool = False,
        checklist: str = "",
        checklist_title: str = "",
        late_tolerance_min: float | None = DEFAULT_LATE_TOLERANCE_MIN,
    ):
        """Create a calendar moment if missing: a new send is due every day, week, month or year.

        ``weekday`` is Monday=0 .. Sunday=6. ``day`` is the day of the month (1–31).
        ``month`` is 1–12 and is used when ``every`` is ``year``. The first call stores
        the schedule; a later ``register_by`` leaves it alone.
        ``checklist`` groups steps into one card.
        ``late_tolerance_min`` is how many minutes past the deadline still count as on time.
        It defaults to 10 and is kept on later calls, like the schedule.
        """
        if self._moments.get(name):
            return self._moments.get(name)
        every, due_at, weekday, day, month = validate_schedule(every, at, weekday, day, month)
        return self.happened(
            name,
            extra=text or None,
            when=datetime.datetime.now() - datetime.timedelta(days=1000),
            critical=critical,
            schedule=every,
            due_at=due_at,
            due_weekday=weekday,
            due_day=day,
            due_month=month,
            text=text or "",
            checklist=checklist,
            checklist_title=checklist_title,
            late_tolerance_min=late_tolerance_min,
        )

    @log("moments", _action="notify-happened")
    def happened(
        self,
        name,
        extra=None,
        next_moment_within_dur_hours=24,
        when=None,
        critical=False,
        schedule: str = "",
        due_at: str = "",
        due_weekday: int = 0,
        due_day: int = 1,
        due_month: int = 1,
        text: str = "",
        checklist: str = "",
        checklist_title: str = "",
        result: str | None = None,
        ok: bool = True,
        late_tolerance_min: float | None = DEFAULT_LATE_TOLERANCE_MIN,
    ):
        """Record that the event occurred now (or at ``when``).

        The gap, the calendar schedule, the lateness tolerance, and the checklist group
        are applied only when the moment does not exist yet. A later call keeps them,
        moves ``happened_at``, and replaces ``result`` when one is passed.
        ``late_tolerance_min`` defaults to 10 minutes.

        ``ok=False`` marks this attempt as a failure. The checklist step stays
        ``error`` until a later call records success.
        """
        if not when:
            when = datetime.datetime.now()
        existing = self._moments.get(name)
        if existing is not None:
            gap = existing.next_moment_within_dur_hours
            schedule = existing.schedule or ""
            due_at = existing.due_at or ""
            due_weekday = int(existing.due_weekday or 0)
            due_day = int(existing.due_day or 1)
            due_month = int(existing.due_month or 1)
            text = existing.text or ""
            checklist = existing.checklist or ""
            checklist_title = existing.checklist_title or ""
            late_tolerance_min = existing.late_tolerance_min
            if result is None:
                result = existing.result or ""
        else:
            gap = next_moment_within_dur_hours
            late_tolerance_min = late_tolerance_minutes(late_tolerance_min)
            if late_tolerance_min is None:
                late_tolerance_min = DEFAULT_LATE_TOLERANCE_MIN
            if result is None:
                result = ""
        self._moments.set(
            name,
            _Moment(
                extra=extra,
                critical=critical,
                next_moment_within_dur_hours=gap,
                happened_at=when,
                schedule=schedule or "",
                due_at=due_at or "",
                due_weekday=due_weekday,
                due_day=due_day,
                due_month=due_month,
                text=text or "",
                checklist=(checklist or "").strip(),
                checklist_title=checklist_title or "",
                result=result or "",
                ok=bool(ok),
                late_tolerance_min=late_tolerance_min,
            ),
        )
        return self._moments.get(name)

    def list_moments(self) -> list[MomentView]:
        """Every stored moment, with whether it is already overdue."""
        now = datetime.datetime.now()
        rows = []
        for name, moment in sorted(self._moments.get_all().items(), key=lambda item: item[0]):
            rows.append(self._view(name, moment, now))
        return rows

    def _view(self, name: str, moment: _Moment, now: datetime.datetime) -> MomentView:
        gap = float(moment.next_moment_within_dur_hours or 0)
        waited = now - moment.happened_at
        schedule = moment.schedule or ""
        deadline = None
        done = False
        if schedule:
            overdue, deadline, done = calendar_status(now, moment)
        else:
            overdue = waited > datetime.timedelta(hours=gap) + grace_for(moment)
        return MomentView(
            name=name,
            happened_at=moment.happened_at,
            gap_hours=gap,
            critical=bool(moment.critical),
            overdue=overdue,
            waited=waited,
            extra=moment.extra,
            schedule=schedule,
            due_at=moment.due_at or "",
            due_weekday=int(moment.due_weekday or 0),
            due_day=int(moment.due_day or 1),
            due_month=int(moment.due_month or 1),
            text=moment.text or "",
            deadline=deadline,
            done_this_period=done,
            checklist=moment.checklist or "",
            checklist_title=moment.checklist_title or "",
            result=moment.result or "",
            ok=bool(moment.ok),
            late_tolerance_min=moment.late_tolerance_min,
        )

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

    def set_schedule(
        self,
        name: str,
        *,
        every: str,
        at: str,
        weekday: int = 0,
        day: int = 1,
        month: int = 1,
        text: str | None = None,
    ):
        """Replace the calendar deadline. The last send stays in its own period."""
        moment = self._moments.get(name)
        if moment is None:
            raise CoreException(message=f"Moment '{name}' is not registered", reason=ERR_REASON_VALIDATION)
        every, due_at, weekday, day, month = validate_schedule(every, at, weekday, day, month)
        moment.schedule = every
        moment.due_at = due_at
        moment.due_weekday = weekday
        moment.due_day = day
        moment.due_month = month
        if text is not None:
            moment.text = text
        self._moments.set(name, moment)
        self._drop_health_cache()
        return moment

    def set_late_tolerance(self, name: str, minutes: float | None):
        """How many minutes past the deadline this moment may run before it is late.

        The default for a new moment is 10. Passing None clears the moment's own
        value so the platform uses "A step is late after (minutes)".
        """
        moment = self._moments.get(name)
        if moment is None:
            raise CoreException(message=f"Moment '{name}' is not registered", reason=ERR_REASON_VALIDATION)
        moment.late_tolerance_min = late_tolerance_minutes(minutes)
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

    def _checklists_section(self):
        """Healthcheck section: structured cards, beside the pass/fail check."""
        return build_checklists(self.list_moments())

    def _important_moments(self):
        """Healthcheck callback: fresh vs overdue; critical overdue fails health."""
        now = datetime.datetime.now()
        problems = []
        oks = []
        warning_mode = True
        for name, m in self._moments.get_all().items():
            if m.critical:
                warning_mode = False
            if not m.ok:
                label = m.text or name
                problems.append({f"Event '{label}' failed at {m.happened_at}": m.extra or m.result})
                continue
            if m.schedule:
                view = self._view(name, m, now)
                label = m.text or name
                if view.overdue:
                    problems.append(
                        {f"{label}: no new send by {view.deadline} (last at {m.happened_at})": m.extra}
                    )
                elif view.done_this_period:
                    oks.append({f"{label}: sent this {m.schedule} at {m.happened_at}": m.extra})
                else:
                    oks.append(
                        {f"{label}: due {view.deadline}; the last send at {m.happened_at} does not cover this {m.schedule}": m.extra}
                    )
                continue
            max_dur = datetime.timedelta(hours=m.next_moment_within_dur_hours) + grace_for(m)
            last = now - m.happened_at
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
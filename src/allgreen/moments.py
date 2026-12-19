"""
Service control "moments" in Redis.

Two kinds:

* interval — the event must happen again within N hours (``register``);
* calendar — a new send is required every day, week, month or year, by a
  clock time (``register_by``). A send closes only the period it falls in.
  Yesterday's send does not count today.
* cron — a five-field cron expression (``register_cron``). Each fire is its
  own deadline. A send closes the fire whose window it falls in.

Overdue moments appear in healthcheck (warning or fail when critical=True).

The schedule is stored on the first ``register`` / ``register_by`` / ``happened``.
Later calls keep it, so the admin Checklist can change it without the service
code writing the original value back.

``moments.strategy`` in config.yml is the strategy generation, 0, 1, 2, ….
When that number increases, every stored card from an older generation is
deleted once. A later restart leaves the new cards in place.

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
from src.allgreen.cron import next_fire, normalize_cron, previous_fire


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
    # Five-field cron when ``schedule`` is ``cron``. Empty for the other kinds.
    cron: str = ""
    text: str = ""
    checklist: str = ""
    checklist_title: str = ""
    result: str = ""
    ok: bool = True
    # None means "Late after" has not been set on this moment. The form shows the default.
    late_tolerance_min: int | None = None
    # Strategy generation from ``moments.strategy``. Older generations are removed
    # when the configured number increases.
    strategy: int = 0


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
    cron: str = ""
    text: str = ""
    deadline: datetime.datetime | None = None
    done_this_period: bool = False
    checklist: str = ""
    checklist_title: str = ""
    result: str = ""
    ok: bool = True
    late_tolerance_min: int | None = None
    strategy: int = 0


def tolerance_minutes(moment) -> int:
    """Minutes after the deadline before the moment is late. Unset uses the default."""
    raw = getattr(moment, "late_tolerance_min", None)
    if raw is None or raw == "":
        raw = DEFAULT_LATE_TOLERANCE_MIN
    try:
        minutes = int(round(float(raw)))
    except (TypeError, ValueError):
        minutes = int(DEFAULT_LATE_TOLERANCE_MIN)
    return min(1440, max(0, minutes))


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


def open_slot_at(now: datetime.datetime, every: str = "", gap_hours: float = 24) -> datetime.datetime:
    """A time in the previous period. The slot exists, and it is not done yet."""
    if every == "week":
        return now - datetime.timedelta(weeks=1)
    if every == "month":
        return now - datetime.timedelta(days=31)
    if every == "year":
        return now - datetime.timedelta(days=366)
    if every == "day":
        return now - datetime.timedelta(days=1)
    return now - datetime.timedelta(hours=gap_hours or 24, seconds=1)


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
    late_at = deadline + datetime.timedelta(minutes=tolerance_minutes(moment))
    overdue = now > late_at and not done
    return overdue, deadline, done


def _fire_covered(happened: datetime.datetime, fire: datetime.datetime, previous: datetime.datetime | None, tolerance: datetime.timedelta) -> bool:
    """A send closes the fire it falls in, and stays on time until that fire plus tolerance."""
    start = previous if previous is not None else fire - datetime.timedelta(days=366)
    return start < happened <= fire + tolerance


def cron_moment_status(now: datetime.datetime, moment: _Moment):
    """The open cron fire, with late tolerance.

    A send closes the latest fire at or before that send. That fire stays open
    until its own late tolerance has passed. A newer fire does not forgive an
    earlier one that is still unpaid, and a closed fire makes everything before
    it history. The moment is overdue when the newest unpaid fire is past its
    tolerance. The deadline is that fire, or the next fire when the latest one
    is already closed.
    """
    expression = moment.cron or ""
    if not expression:
        return True, None, False
    last = previous_fire(expression, now)
    if last is None:
        return True, None, False
    tolerance = datetime.timedelta(minutes=tolerance_minutes(moment))
    happened = moment.happened_at
    nxt = next_fire(expression, now)
    fire = last
    open_deadline = None
    # One step per minute is the densest cron. Stop after a week of those.
    for _ in range(8 * 24 * 60):
        previous = previous_fire(expression, fire - datetime.timedelta(minutes=1))
        if _fire_covered(happened, fire, previous, tolerance):
            break
        if now > fire + tolerance:
            return True, fire, False
        open_deadline = fire
        if previous is None:
            break
        fire = previous
    if open_deadline is not None:
        return False, open_deadline, False
    return False, nxt or last, True


def _named_zone(name: str | None) -> str | None:
    """Return ``name`` when it is an IANA zone. A POSIX offset is not."""
    text = (name or "").strip()
    if text.startswith(":"):
        text = text[1:]
    if not text:
        return None
    # Europe/Moscow, or UTC. GMT-3 and EST5EDT are offsets, not names.
    if text.upper() not in ("UTC", "GMT") and "/" not in text:
        return None
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(text)
    except Exception:
        return None
    return text


def stand_timezone() -> str:
    """IANA zone of this machine, or a fixed ``+HH:MM`` when the name is unknown.

    ``how_are_you`` puts this next to UTC ``now``. Checklist deadlines are wall
    times in this zone. ``TZ`` wins. Otherwise the name is taken from the
    ``/etc/localtime`` zoneinfo path. macOS reports a fixed offset from
    ``datetime``, so the symlink is what still carries ``Asia/…`` or ``Europe/…``.
    """
    named = _named_zone(os.environ.get("TZ"))
    if named:
        return named
    try:
        target = os.path.realpath("/etc/localtime")
    except OSError:
        target = ""
    marker = "zoneinfo/"
    if marker in target:
        named = _named_zone(target.split(marker, 1)[1])
        if named:
            return named
    current = datetime.datetime.now().astimezone()
    key = getattr(current.tzinfo, "key", None)
    if key:
        return str(key)
    offset = current.strftime("%z")
    if len(offset) == 5 and offset[0] in "+-":
        return f"{offset[:3]}:{offset[3:]}"
    return "+00:00"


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
            # A calendar slot with no result yet has no actual time. Success and
            # error are recorded outcomes, so the page keeps that tone only when
            # it can see when the outcome happened.
            if view.schedule and status not in ("success", "error"):
                actual = None
            else:
                actual = _iso(view.happened_at)
            if view.schedule == "cron":
                kind = "cron"
                expected = _iso(view.deadline) or ""
            elif view.schedule:
                kind = "calendar"
                expected = view.due_at or ""
            else:
                kind = "interval"
                expected = view.due_at or ""
            step = {
                "name": view.name,
                "action": view.text or view.name,
                "kind": kind,
                "expected_at": expected,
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
            if view.schedule == "cron" and view.cron:
                step["cron"] = view.cron
            # A demo can report one outcome per fire. The checklist keeps those
            # tones when it expands the expression into rows.
            if isinstance(view.extra, list):
                step["outcomes"] = view.extra
            if view.late_tolerance_min is not None:
                step["late_tolerance_min"] = tolerance_minutes(view)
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
            "strategy": int(getattr(members[0], "strategy", 0) or 0),
            "steps": steps,
        })
    return cards


@bean(strategy=("moments.strategy", int, 0))
class Moments:
    """Hash ``{app}:moments``. ``register`` creates an old event so health fails until ``happened`` is called."""

    rds: RedisService
    healthcheck_uc: HealthCheckUsecase

    def init(self, **kwargs):
        self._moments = self.rds.make_map(hname="moments", value_class=_Moment)
        self._apply_strategy_version()
        health = self.healthcheck_uc.get_health()
        health.add_check(self._important_moments)
        health.add_section("checklists", self._checklists_section)

    def _configured_strategy(self) -> int:
        try:
            version = int(getattr(self, "strategy", 0) or 0)
        except (TypeError, ValueError):
            version = 0
        return max(0, version)

    def _strategy_key(self) -> str:
        return f"{self.rds.config_service.app_name()}:moments-strategy"

    def _stored_strategy(self) -> int:
        raw = self.rds.get().get(self._strategy_key())
        if raw is None:
            return 0
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            return 0

    def _apply_strategy_version(self) -> None:
        """Drop cards from older strategy generations when config moves forward."""
        version = self._configured_strategy()
        if version <= self._stored_strategy():
            return
        for name, moment in list(self._moments.get_all().items()):
            if int(getattr(moment, "strategy", 0) or 0) < version:
                self._moments.delete(name)
        self.rds.get().set(self._strategy_key(), str(version))
        self._drop_health_cache()

    def reset(self, name):
        """Remove a moment from Redis (check no longer participates in health)."""
        self._moments.delete(name)
        self._drop_health_cache()

    def clear(self) -> int:
        """Delete every stored moment and return how many were removed.

        The next ``register`` / ``register_by`` creates them again. Restart the
        service after this so its startup code registers the current logic.
        """
        removed = len(self._moments.get_keys())
        self._moments.clear()
        self._drop_health_cache()
        return removed

    @log("register", _action="notify-happened")
    def register(self, name, next_moment_within_dur_hours=24):
        """Create a slot if missing. The first time is the previous gap, so health waits for a real event.

        The gap is written only this first time. A later ``register`` leaves the stored gap alone.
        """
        existing = self._moments.get(name)
        if existing is not None:
            return self._repair_placeholder(name, existing)
        return self.happened(
            name,
            next_moment_within_dur_hours=next_moment_within_dur_hours,
            when=open_slot_at(datetime.datetime.now(), gap_hours=next_moment_within_dur_hours),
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
    ):
        """Create a calendar moment if missing: a new send is due every day, week, month or year.

        ``weekday`` is Monday=0 .. Sunday=6. ``day`` is the day of the month (1–31).
        ``month`` is 1–12 and is used when ``every`` is ``year``. The first call stores
        the schedule; a later ``register_by`` leaves it alone.
        ``checklist`` groups steps into one card.
        """
        existing = self._moments.get(name)
        if existing is not None:
            return self._repair_placeholder(name, existing)
        every, due_at, weekday, day, month = validate_schedule(every, at, weekday, day, month)
        return self.happened(
            name,
            extra=text or None,
            when=open_slot_at(datetime.datetime.now(), every),
            critical=critical,
            schedule=every,
            due_at=due_at,
            due_weekday=weekday,
            due_day=day,
            due_month=month,
            text=text or "",
            checklist=checklist,
            checklist_title=checklist_title,
        )

    @log("register-cron", _action="notify-happened")
    def register_cron(
            self,
            name,
            cron: str,
            *,
            text: str = "",
            critical: bool = False,
            checklist: str = "",
            checklist_title: str = "",
    ):
        """Create a cron moment if missing. A later call leaves the stored expression alone.

        ``cron`` is five fields: minute, hour, day of month, month, weekday.
        Sunday is 0 or 7. The first stamp is the previous fire, so the open
        deadline is the next one. ``set_cron`` changes the expression later.
        """
        existing = self._moments.get(name)
        if existing is not None:
            return self._repair_placeholder(name, existing)
        expression = normalize_cron(cron)
        now = datetime.datetime.now()
        opened = previous_fire(expression, now) or (now - datetime.timedelta(days=1))
        return self.happened(
            name,
            extra=text or None,
            when=opened,
            critical=critical,
            schedule="cron",
            text=text or "",
            checklist=checklist,
            checklist_title=checklist_title,
            cron=expression,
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
            cron: str = "",
    ):
        """Record that the event occurred now (or at ``when``).

        The gap, the calendar schedule, the cron expression, and the checklist group
        are applied only when the moment does not exist yet. A later call keeps them,
        moves ``happened_at``, and replaces ``result`` when one is passed.

        ``ok=False`` marks this attempt as a failure. The checklist step stays
        ``error`` until a later call records success.
        """
        if not when:
            when = datetime.datetime.now()
        existing = self._moments.get(name)
        tolerance = None
        if existing is not None:
            gap = existing.next_moment_within_dur_hours
            schedule = existing.schedule or ""
            due_at = existing.due_at or ""
            due_weekday = int(existing.due_weekday or 0)
            due_day = int(existing.due_day or 1)
            due_month = int(existing.due_month or 1)
            cron = existing.cron or ""
            text = existing.text or ""
            checklist = existing.checklist or ""
            checklist_title = existing.checklist_title or ""
            tolerance = existing.late_tolerance_min
            strategy = int(getattr(existing, "strategy", 0) or 0)
            if result is None:
                result = existing.result or ""
        else:
            gap = next_moment_within_dur_hours
            strategy = self._configured_strategy()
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
                cron=cron or "",
                text=text or "",
                checklist=(checklist or "").strip(),
                checklist_title=checklist_title or "",
                result=result or "",
                ok=bool(ok),
                late_tolerance_min=tolerance,
                strategy=strategy,
            ),
        )
        return self._moments.get(name)

    def _repair_placeholder(self, name: str, moment: _Moment) -> _Moment:
        """The old registration stamp was 1000 days back. Move that to the previous period."""
        now = datetime.datetime.now()
        if moment.happened_at >= now - datetime.timedelta(days=300):
            return moment
        moment.happened_at = open_slot_at(
            now, moment.schedule or "", float(moment.next_moment_within_dur_hours or 24),
                 )
        self._moments.set(name, moment)
        return moment

    def get(self, name: str) -> MomentView | None:
        """One moment, or None when it is not stored."""
        moment = self._moments.get(name)
        if moment is None:
            return None
        moment = self._repair_placeholder(name, moment)
        return self._view(name, moment, datetime.datetime.now())

    def list_moments(self) -> list[MomentView]:
        """Every stored moment, with whether it is already overdue."""
        now = datetime.datetime.now()
        rows = []
        for name, moment in sorted(self._moments.get_all().items(), key=lambda item: item[0]):
            moment = self._repair_placeholder(name, moment)
            rows.append(self._view(name, moment, now))
        return rows

    def _view(self, name: str, moment: _Moment, now: datetime.datetime) -> MomentView:
        gap = float(moment.next_moment_within_dur_hours or 0)
        waited = now - moment.happened_at
        schedule = moment.schedule or ""
        deadline = None
        done = False
        if schedule == "cron":
            overdue, deadline, done = cron_moment_status(now, moment)
        elif schedule:
            overdue, deadline, done = calendar_status(now, moment)
        else:
            limit = datetime.timedelta(hours=gap) + datetime.timedelta(minutes=tolerance_minutes(moment))
            overdue = waited > limit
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
            cron=moment.cron or "",
            text=moment.text or "",
            deadline=deadline,
            done_this_period=done,
            checklist=moment.checklist or "",
            checklist_title=moment.checklist_title or "",
            result=moment.result or "",
            ok=bool(moment.ok),
            late_tolerance_min=moment.late_tolerance_min,
            strategy=int(getattr(moment, "strategy", 0) or 0),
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
        moment.cron = ""
        if text is not None:
            moment.text = text
        self._moments.set(name, moment)
        self._drop_health_cache()
        return moment

    def set_cron(self, name: str, cron: str, *, text: str | None = None):
        """Replace the cron expression. The last send stays where it was."""
        expression = normalize_cron(cron)
        moment = self._moments.get(name)
        if moment is None:
            raise CoreException(message=f"Moment '{name}' is not registered", reason=ERR_REASON_VALIDATION)
        moment.schedule = "cron"
        moment.cron = expression
        if text is not None:
            moment.text = text
        self._moments.set(name, moment)
        self._drop_health_cache()
        return moment

    def set_late_tolerance(self, name: str, minutes: int):
        """How many minutes after the deadline this moment may run before it is late."""
        try:
            minutes = int(minutes)
        except (TypeError, ValueError):
            raise CoreException(message="Late after must be a number of minutes", reason=ERR_REASON_VALIDATION) from None
        if not 0 <= minutes <= 1440:
            raise CoreException(
                message="Late after must be 0 through 1440 minutes",
                reason=ERR_REASON_VALIDATION,
            )
        moment = self._moments.get(name)
        if moment is None:
            raise CoreException(message=f"Moment '{name}' is not registered", reason=ERR_REASON_VALIDATION)
        moment.late_tolerance_min = minutes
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
            max_dur = datetime.timedelta(hours=m.next_moment_within_dur_hours) + datetime.timedelta(
                minutes=tolerance_minutes(m)
            )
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
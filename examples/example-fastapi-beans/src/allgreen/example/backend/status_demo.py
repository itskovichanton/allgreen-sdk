"""Gray plan every 30 minutes, and a final status once the clock reaches it.

Slots still ahead are waiting. Each slot the timeline has already reached takes
the next final status — success, then error, then overdue — and the cycle repeats.
A waiting or overdue mark is pinned to that calendar date, so another day does
not draw it.
"""

import datetime

from fastcore.parallel import threaded
from src.mybootstrap_core_itskovichanton.events import exit_signal
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.example.backend.moment_flags import MomentFlags
from src.allgreen.moments import Moments

SLOT = datetime.timedelta(minutes=30)
FINALS = ("success", "error", "overdue")
WHY = {
    "success": "A completion was recorded in this period, and the outcome was ok.",
    "error": "A completion was recorded in this period, and the outcome was not ok.",
    "overdue": "The deadline for this period is already past, and no completion was recorded.",
    "waiting": "The deadline is still ahead, so nothing is due yet.",
}
TEXT = "demo-interval"
CHECKLIST = "status-demo"
TITLE = "Every 30 minutes"
RETIRED = (
    "demo-receive",
    "demo-check",
    "demo-store",
    "demo-schedule",
    "demo-1",
    "demo-2",
    "demo-3",
    "demo-4",
    "demo-interval",
)


def slot_starts(now: datetime.datetime) -> list[datetime.datetime]:
    """Every 30-minute mark from local midnight today through the end of tomorrow."""
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + datetime.timedelta(days=2)
    slots = []
    cursor = start
    while cursor < end:
        slots.append(cursor)
        cursor += SLOT
    return slots


def slot_name(when: datetime.datetime) -> str:
    return f"demo-interval-{when.strftime('%Y%m%dT%H%M')}"


def status_for(when: datetime.datetime, now: datetime.datetime, collected: int) -> str:
    """A slot still ahead stays waiting. A reached slot takes the next final status."""
    if when > now:
        return "waiting"
    return FINALS[collected % len(FINALS)]


@bean
class StatusDemo:
    """Keeps one demo-interval moment per 30-minute slot."""

    moments: Moments
    flags: MomentFlags

    def init(self):
        for name in RETIRED:
            if self.moments.get(name) is not None:
                self.moments.reset(name)
        if not self.flags.calendar:
            self._clear()
            return
        self._publish()
        self._loop()

    def _clear(self):
        for view in self.moments.list_moments():
            if view.name.startswith("demo-interval-"):
                self.moments.reset(view.name)

    def _publish(self):
        now = datetime.datetime.now()
        slots = slot_starts(now)
        keep = {slot_name(when) for when in slots}
        for view in self.moments.list_moments():
            if view.name.startswith("demo-interval-") and view.name not in keep:
                self.moments.reset(view.name)
        collected = 0
        for when in slots:
            status = status_for(when, now, collected)
            if status != "waiting":
                collected += 1
            self._write(when, status)

    def _write(self, when: datetime.datetime, status: str):
        name = slot_name(when)
        if self.moments.get(name) is not None:
            # A later call keeps the first schedule. Drop the moment so a waiting
            # slot can become a recorded success or error.
            self.moments.reset(name)
        result = WHY[status]
        if status in ("success", "error"):
            self.moments.happened(
                name,
                when=when,
                ok=status == "success",
                result=result,
                next_moment_within_dur_hours=24,
                text=TEXT,
                checklist=CHECKLIST,
                checklist_title=TITLE,
            )
            return
        self._calendar(name, when, result)

    def _calendar(self, name: str, when: datetime.datetime, result: str):
        """One date only. Last year's send is not this year's, so the slot is open."""
        clock = when.strftime("%H:%M:%S")
        previous = when.replace(year=when.year - 1)
        self.moments.register_by(
            name,
            every="year",
            at=clock,
            day=when.day,
            month=when.month,
            text=TEXT,
            checklist=CHECKLIST,
            checklist_title=TITLE,
        )
        self.moments.set_late_tolerance(name, 0)
        self.moments.happened(name, when=previous, ok=True, result=result)

    @threaded
    def _loop(self):
        while not exit_signal.is_set():
            now = datetime.datetime.now()
            nxt = now.replace(second=0, microsecond=0)
            minute = (nxt.minute // 30 + 1) * 30
            if minute >= 60:
                nxt = nxt.replace(minute=0) + datetime.timedelta(hours=1)
            else:
                nxt = nxt.replace(minute=minute)
            wait = (nxt - now).total_seconds()
            if wait < 1:
                wait += SLOT.total_seconds()
            if exit_signal.wait(wait):
                return
            try:
                self._publish()
            except Exception:
                # The next slot tries again. A Redis blip should not stop the cycle.
                continue

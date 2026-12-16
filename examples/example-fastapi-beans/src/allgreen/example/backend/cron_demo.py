"""One cron moment. Each fire is its own checklist row.

Fires still ahead stay waiting. A fire the clock has reached is recorded on
time, except the second fire from local midnight today: that one is missed.
"""

import datetime

from fastcore.parallel import threaded
from src.mybootstrap_core_itskovichanton.events import exit_signal
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.cron import cron_fires
from src.allgreen.example.backend.moment_flags import MomentFlags
from src.allgreen.moments import Moments, _iso

# 08:30, 14:30, and 21:30 every day. Two days ahead is six fires.
CRON = "30 8,14,21 * * *"
NAME = "demo-cron"
TEXT = "Demo cron: 08:30, 14:30, and 21:30 every day"
CHECKLIST = "cron-demo"
TITLE = "Cron demo"
# The second fire in today's window. Later days do not pick a new one.
MISSED_INDEX = 1
ON_TIME = "Recorded on time."
MISSED = "This fire was missed."


def window(now: datetime.datetime) -> tuple[datetime.datetime, datetime.datetime]:
    """Local midnight today through eight days, the same span the checklist draws."""
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + datetime.timedelta(days=8)


@bean
class CronDemo:
    """Keeps the demo cron moment and the outcome of each fire it has reached."""

    moments: Moments
    flags: MomentFlags

    def init(self):
        if not self.flags.cron:
            if self.moments.get(NAME) is not None:
                self.moments.reset(NAME)
            return
        self._publish()
        self._loop()

    def _publish(self):
        now = datetime.datetime.now().replace(second=0, microsecond=0)
        start, end = window(now)
        fires = cron_fires(CRON, start, end)
        if self.moments.get(NAME) is None:
            self.moments.register_cron(
                NAME,
                CRON,
                text=TEXT,
                checklist=CHECKLIST,
                checklist_title=TITLE,
            )
        self.moments.set_cron(NAME, CRON, text=TEXT)
        self.moments.set_late_tolerance(NAME, 0)
        outcomes = []
        last_success = None
        missed_at = None
        for index, fire in enumerate(fires):
            if fire > now:
                continue
            missed = index == MISSED_INDEX
            outcomes.append({
                "at": _iso(fire),
                "status": "error" if missed else "success",
                "result": MISSED if missed else ON_TIME,
            })
            if missed:
                missed_at = fire
            else:
                last_success = fire
        if last_success is not None:
            self.moments.happened(
                NAME,
                when=last_success,
                ok=True,
                result=ON_TIME,
                extra=outcomes,
            )
        elif missed_at is not None:
            self.moments.happened(
                NAME,
                when=missed_at,
                ok=False,
                result=MISSED,
                extra=outcomes,
            )

    @threaded
    def _loop(self):
        while not exit_signal.is_set():
            if exit_signal.wait(30):
                return
            try:
                self._publish()
            except Exception:
                continue

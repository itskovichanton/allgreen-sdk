"""A looping counter, and a moment that goes stale when the counter stops."""

import time

from fastcore.parallel import threaded
from src.mybootstrap_core_itskovichanton.events import exit_signal
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.example.backend.moment_flags import MomentFlags
from src.allgreen.moments import Moments

# Moments stores the allowed gap in hours. Ten seconds is 10/3600 of an hour.
GAP_HOURS = 10 / 3600
MOMENT = "Counter has not been updated for 10 seconds"
MESSAGE = MOMENT
# Daily credit-history steps. Drop them so the checklist no longer shows those cards.
RETIRED = ("kib-packet", "kib-dropbox", "kib-receipt", "kib-reply", "kib-files")


@bean
class Counter:
    moments: Moments
    flags: MomentFlags

    def init(self):
        self.value = 0
        self.running = False
        for name in RETIRED:
            if self.moments.get(name) is not None:
                self.moments.reset(name)
        if not self.flags.interval:
            if self.moments.get(MOMENT) is not None:
                self.moments.reset(MOMENT)
        else:
            self.moments.register(
                MOMENT,
                next_moment_within_dur_hours=GAP_HOURS,
            )
        self._tick()

    def start(self, _call=None) -> dict:
        self.running = True
        self._mark()
        return self.status()

    def stop(self, _call=None) -> dict:
        self.running = False
        return self.status()

    def status(self) -> dict:
        return {"running": self.running, "value": self.value, "message": MESSAGE}

    def _mark(self):
        if not self.flags.interval:
            return
        self.moments.happened(
            MOMENT,
            extra=MESSAGE,
            next_moment_within_dur_hours=GAP_HOURS,
            checklist="pulse",
            checklist_title="Counter pulse",
            result="Counter advanced",
        )

    @threaded
    def _tick(self):
        while not exit_signal.is_set():
            time.sleep(10)
            if exit_signal.is_set() or not self.running:
                continue
            self.value = 1 if self.value >= 100 else self.value + 1
            self._mark()

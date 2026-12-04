"""A custom health check that alternates warning and healthy, five minutes each.

POST /killme makes the same check fail, which is how a service asks to be restarted.
"""

import time

from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase, warn

# One phase. Even phases (0, 2, ...) are a warning; odd phases are healthy.
PHASE_SECONDS = 5 * 60
WARNING = "Example pulse is in its warning phase for 5 minutes"
HEALTHY = "Example pulse is healthy for 5 minutes"
DEFAULT_RESTART = "allgreen, please restart me.... i'm feeling bad... (caused by POST /killme)"


def pulse_phase(elapsed_seconds: float) -> bool:
    """True while the check should report a warning."""
    return int(elapsed_seconds // PHASE_SECONDS) % 2 == 0


@bean
class Pulse:
    """Registers ``example_pulse`` on the service health check."""

    healthcheck_uc: HealthCheckUsecase

    def init(self):
        self._restart_message = None
        started = time.monotonic()

        def example_pulse():
            if self._restart_message:
                return False, self._restart_message
            if pulse_phase(time.monotonic() - started):
                # True keeps the service up. The warning: prefix is what the UI shows as a warning.
                return True, warn(WARNING)
            return True, HEALTHY

        self.healthcheck_uc.get_health().add_check(example_pulse)

    def ask_restart(self, msg: str | None = None, _call=None) -> dict:
        """Fail example_pulse until the process is restarted."""
        text = (msg or "").strip() or DEFAULT_RESTART
        self._restart_message = text
        cache = getattr(self.healthcheck_uc.get_health(), "cache", None)
        if isinstance(cache, dict):
            cache.clear()
        return {"restart": True, "message": text}

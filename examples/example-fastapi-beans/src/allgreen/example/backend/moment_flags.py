"""Which example moment kinds are registered. All three default to on."""

from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean(
    interval=("moments.interval", bool, True),
    calendar=("moments.calendar", bool, True),
    cron=("moments.cron", bool, True),
)
class MomentFlags:
    """Switches from the ``moments`` section of config.yml."""

    interval: bool = True
    calendar: bool = True
    cron: bool = True

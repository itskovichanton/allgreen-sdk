"""Healthcheck use case: DB/Redis checks, retry wrappers, and certificate monitoring."""

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol, Dict

from healthcheck import HealthCheck
from requests import Session
from src.allgreen.apis.common.hc.backend.logger_idle import LoggerIdleLimits
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_core_itskovichanton.shell import ShellService
from src.mybootstrap_core_itskovichanton.utils import get_method_name, to_dict_deep, check_url_availability_by_url
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.middleware_stats import StatsHolder
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException


@dataclass
class _HCResult:
    result: any = None
    err: str = None


class HealthCheckUsecase(Protocol):
    """Contract for building and extending the service readiness check set."""

    def how_are_you(self) -> dict:
        """Runs all checks and returns the healthcheck JSON result."""
        ...

    def get_health(self) -> HealthCheck:
        """HealthCheck instance for registering new checks."""
        ...

    def set_failed(self):
        """Force-marks the service as failed for tests."""
        ...

    def get_check_url_available(self, url, session: Session = None, enable_socket_check=True, enable_telnet_check=True):
        """Factory for an external URL availability check function."""
        ...

    def with_retrying(self, _method, _name=None, _bad_after=10, _reset_bad_after_success=True):
        """Wraps a method: error counter and a dedicated health check."""
        ...

    def cert_expiration(self, certs: list[str], name=None, cmd_dir=None, instruction=None):
        """Check that warns about TLS certificate expiry via shell scripts."""
        ...

    def moment_is_coming(self, name: str, when: datetime, msg: str):
        """Check for an upcoming calendar event (warning 30 days ahead)."""
        ...

    def with_hc(self, _method, _name=None):
        """Stores the last call result/error in Redis and exposes it in health."""
        ...


@dataclass
class _ExCounter:
    ex: BaseException | None
    remains: int = 10


_CERT_EXPIRATION_FORMATS = (
    "%d/%m/%Y %H:%M:%S %Z",
    "%b %d %H:%M:%S %Y %Z",
)


def parse_cert_expiration_date(raw) -> datetime:
    """Parse a certificate expiry from the JSON printed by get_cert_info_*.sh.

    CryptoPro can put more than one ``Not valid after`` value in that field:
    the certificate, the private key, or a neighbouring store entry. The
    service stops working at the earliest of those instants.
    """
    text = str(raw or "").strip()
    parsed = []
    for line in text.splitlines():
        candidate = " ".join(line.split())
        if not candidate:
            continue
        moment = _parse_cert_expiration_line(candidate)
        if moment is not None:
            parsed.append(moment)
    if not parsed:
        raise CoreException(message="Failed to obtain certificate expiration date")
    return min(parsed)


def _parse_cert_expiration_line(candidate: str):
    for fmt in _CERT_EXPIRATION_FORMATS:
        try:
            return datetime.strptime(candidate, fmt)
        except ValueError:
            continue
    return None


def cert_expiration_raw(cert_info: dict):
    return (
        cert_info.pop("expiry_date", None)
        or cert_info.pop("exp_date", None)
        or cert_info.pop("expiration_date", None)
    )


def cert_expiration_msg(cert, cert_info):
    issuer = cert_info["issuer"]
    subject = cert_info["subject"]
    serial = cert_info["serial"]
    expiration_date = cert_info["expiration_date"]
    expiration_after = expiration_date - datetime.now()
    return (f"Warning! Certificate {cert}, serial number {serial} for user '{subject}' expires "
            f"in {expiration_after}, expiration date: {expiration_date}. Issued by '{issuer}'")


def failed_to_check_cert_msg(cert, ex):
    return f"Warning! Failed to check certificate {cert}: {str(ex)}"


def warn(msg):
    return f"warning:{str(msg)}".strip()


def logger_check_name(name: str) -> str:
    slug = re.sub(r"[^0-9A-Za-z_]+", "_", str(name or "").strip()).strip("_")
    return "_logger_idle_" + (slug or "logger")


def late_logger_rows(idle: dict, limit_for) -> list[tuple[str, dict]]:
    """One healthcheck row per logger that has been silent past its own limit.

    A logger that has never written, or whose start time is unknown, is not late.
    Loggers still inside the limit are omitted so they do not become cards.
    """
    rows = []
    used = set()
    for name, idle_ms in (idle or {}).items():
        if idle_ms is None:
            continue
        limit_sec = int(limit_for(name))
        if int(idle_ms) <= limit_sec * 1000:
            continue
        checker = logger_check_name(name)
        base = checker
        n = 2
        while checker in used:
            checker = f"{base}_{n}"
            n += 1
        used.add(checker)
        rows.append((checker, {
            str(name): {
                "idle_ms": int(idle_ms),
                "limit_sec": limit_sec,
                "idle_too_long": True,
            },
        }))
    return rows


@bean
class HealthCheckUsecaseImpl(HealthCheckUsecase):
    """Implementation: default checks, HTTP stats, and the doctor service user."""

    redis_service: RedisService
    shell_service: ShellService
    logger_service: LoggerService
    logger_idle_limits: LoggerIdleLimits
    http_middleware_stats: StatsHolder

    def init(self, **kwargs):
        """Register the baseline process checks."""
        health = HealthCheck()
        self._health = health
        self._failed = False
        self._start = datetime.now()
        self._hc_results = self.redis_service.make_map(value_class=_HCResult, hname="hc")
        self._tryings: Dict[str, _ExCounter] = {}
        self._health = health
        health.add_check(self._check_failed)
        health.add_check(self._lifetime)
        health.add_check(self._outcoming_requests_stats)
        health.add_check(self._check_redis)
        health.add_check(self._server_stats)

    def _server_stats(self):
        return True, json.dumps(self.http_middleware_stats.get(), ensure_ascii=True)

    def _lifetime(self):
        return True, str(datetime.now() - self._start)

    def _install_logger_checks(self):
        """Replace logger checks with one top-level check per logger that is late.

        Loggers appear after startup, so the list is rebuilt on every health snapshot.
        ``passed`` stays true: a silent logger is a warning, not a failed service.
        """
        health = self._health
        kept = []
        for checker in list(health.checkers):
            if str(getattr(checker, "__name__", "")).startswith("_logger_idle"):
                health.cache.pop(checker, None)
                continue
            kept.append(checker)
        health.checkers = kept
        # Older framework builds have no per-logger idle map. Skip the checks.
        getter = getattr(self.logger_service, "get_logger_idle", None)
        if getter is None:
            return
        idle = getter()
        for checker_name, row in late_logger_rows(idle, self.logger_idle_limits.limit_sec):
            def _hc(row=row):
                return True, warn(json.dumps(row, ensure_ascii=True))

            _hc.__name__ = checker_name
            health.add_check(_hc)

    def _outcoming_requests_stats(self):
        a = {session_name: {'stats_by_url': {url: v.summary() for url, v in stats.stats.items()},
                            'main-url-availability': stats.availability} for
             session_name, stats in self.logger_service.get_session_stats().items()}
        return True, json.dumps(to_dict_deep(a), ensure_ascii=True, default=str)

    def set_failed(self):
        """Sets the _failed flag for the _check_failed check."""
        self._failed = True
        return "done"

    def get_check_url_available(self, url, session: Session = None, enable_socket_check=True, enable_telnet_check=True):
        def checker():
            r = check_url_availability_by_url(url, session=session, enable_socket_check=enable_socket_check,
                                              enable_telnet_check=enable_telnet_check)
            available = False if r.error else True
            msg = ("Available" if available else r.error) + f". Check method: {r.method}"
            if not available:
                msg = warn(msg)
            return available, msg

        checker.__name__ = f"Availability {url}"
        return checker

    def _check_failed(self):
        if self._failed:
            return False, "scheduled failure"
        return True, "no scheduled failure"

    def _check_redis(self):
        try:
            available = True
            self.redis_service.check_availability(timeout=5)
        except:
            available = False
        return True, json.dumps({
            "address": "redis://" + self.redis_service.get_address(),
            "available": available,
        })

    def _db_stats(self):
        return True, json.dumps(self.db.get_stats(), ensure_ascii=True)

    def get_health(self) -> HealthCheck:
        """Returns the accumulated HealthCheck object."""
        return self._health

    def how_are_you(self) -> dict:
        """Parses run() output into a dict for the HTTP response.

        ``now`` is this machine's current instant in UTC, so clients can
        place every other timestamp in the payload on the same clock.
        ``timezone`` is the IANA zone of this machine (or ``+HH:MM`` when
        the name cannot be resolved). Checklist clocks are wall time in
        that zone, not in the viewer's zone.
        """
        from src.allgreen.moments import stand_timezone

        self._install_logger_checks()
        payload = json.loads(self._health.run()[0])
        if isinstance(payload, dict):
            payload["now"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
            payload["timezone"] = stand_timezone()
        return payload

    def with_retrying(self, _method, _name=None, _bad_after=10, _reset_bad_after_success=True):
        """Decorator that decrements remains and adds a \"service operating normally\" check."""

        if not _name:
            _name = get_method_name(_method)

        def get_tryings(ex=None):
            return self._tryings.get(_name, _ExCounter(remains=_bad_after, ex=ex))

        def f(*args, **kwargs):
            try:
                r = _method(*args, **kwargs)
                if _reset_bad_after_success:
                    self._tryings.pop(_name, None)
                return r
            except BaseException as ex:
                self._tryings[_name] = get_tryings(ex)
                self._tryings[_name].remains -= 1
                raise ex

        def _hc():
            remains = get_tryings().remains
            passed = remains > 0
            return (passed, f"Service operating normally. {remains} failure(s) until bad state"
            if passed else warn("Too many failures while running the service"))

        _hc.__name__ = _name
        self._health.add_check(_hc)

        return f

    def moment_is_coming(self, name: str, when: datetime, msg: str):
        """Registers a check named moment_is_coming_{name}."""
        _msg = msg

        def _hc():
            time_before_moment = when - datetime.now()
            good = time_before_moment.days > 30
            return good, warn("ok" if good else f"Time until event '{_msg}' = {time_before_moment}")

        _hc.__name__ = f"moment_is_coming_{name}"

        return _hc

    def cert_expiration(self, certs: list[str], name=None, cmd_dir=None, instruction=None):
        """Returns a callable check: shell get_cert_info_*.sh for each certificate."""

        def _cert_expiration():

            expiring_soon = []
            failed_to_check = []

            for cert in certs:
                try:
                    cert_info = self.shell_service.execute("bash",
                                                           os.path.abspath(
                                                               os.path.join(cmd_dir, f"get_cert_info_{cert}.sh"),
                                                           ),
                                                           cwd=cmd_dir)

                    cert_info = json.loads(cert_info)

                    expiration_date = parse_cert_expiration_date(cert_expiration_raw(cert_info))
                    cert_info['expiration_date'] = expiration_date

                    expiration_after = expiration_date - datetime.now()
                    if expiration_after.days <= 20:
                        expiring_soon.append((cert, cert_info))
                except BaseException as ex:
                    failed_to_check.append((cert, ex))

            expiring_msg = "\n\n".join([cert_expiration_msg(*x) for x in expiring_soon])
            failed_to_check_msg = "\n\n".join([failed_to_check_cert_msg(*x) for x in failed_to_check])
            msg = f"{expiring_msg}\n\n{failed_to_check_msg}"
            msg = msg.strip()
            is_failed = len(msg) == 0
            if msg and instruction:
                msg += f"\nRenewal instructions:\n{instruction}"
            return is_failed, f'warning:{msg.strip() or "ok"}'

        if name:
            _cert_expiration.__name__ = name

        return _cert_expiration

    def with_hc(self, _method, _name=None):
        """Decorator that stores the last success/error in the Redis hc map."""
        if not _name:
            _name = get_method_name(_method)

        def f(*args, **kwargs):
            try:
                r = _method(*args, **kwargs)
                self._hc_results.set(_name, _HCResult(result=r or "Success"))
                return r
            except Exception as e:
                self._hc_results.set(_name, _HCResult(err=str(e)))
                raise

        def _hc():
            r = self._hc_results.get(_name)
            if r and r.err:
                return False, warn(r.err)
            return True, r.result or "Not called yet"

        _hc.__name__ = _name
        self._health.add_check(_hc)

        return f

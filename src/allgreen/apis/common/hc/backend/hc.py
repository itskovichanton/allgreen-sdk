"""Healthcheck use case: DB/Redis checks, retry wrappers, and certificate monitoring."""

import json
import os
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

    def lissi_soft_expiration(self):
        """Check P12FromGostCSP (LISSI-Soft) license expiry."""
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


@dataclass
class _Warnings:
    lissisoft_expiration_date: str = '10.01.2026'


def warn(msg):
    return f"warning:{str(msg)}".strip()


@bean(warnings=("hc.warnings", _Warnings, _Warnings()))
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
        health.add_check(self._logger_idle)
        health.add_check(self._check_redis)
        health.add_check(self._server_stats)

    def _server_stats(self):
        return True, json.dumps(self.http_middleware_stats.get(), ensure_ascii=True)

    def _lifetime(self):
        return True, str(datetime.now() - self._start)

    def _logger_idle(self):
        """Idle time of every logger handed out by LoggerService.

        ``idle_too_long`` is true when the silence is past that logger's limit
        (5 minutes unless the Logs page saved another value, in seconds).
        A logger with no lines yet counts idle time from the moment it was created.
        """
        rows = {}
        too_long = False
        for name, idle_ms in self.logger_service.get_logger_idle().items():
            limit_sec = self.logger_idle_limits.limit_sec(name)
            # A logger that has never emitted, and whose start time is unknown, is not late.
            if idle_ms is None:
                rows[name] = {"idle_ms": None, "limit_sec": limit_sec, "idle_too_long": False}
                continue
            late = int(idle_ms) > limit_sec * 1000
            too_long = too_long or late
            rows[name] = {"idle_ms": int(idle_ms), "limit_sec": limit_sec, "idle_too_long": late}
        payload = json.dumps(rows, ensure_ascii=True)
        if too_long:
            payload = warn(payload)
        return True, payload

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

    def lissi_soft_expiration(self):
        """LISSI license check: warning if fewer than 30 days remain."""
        time_before_expiration = self.warnings.lissisoft_expiration_date - datetime.now()
        good = time_before_expiration.days > 30
        msg = "ok" if good else f"P12FromGostCSP license (LISSI-Soft) expires in {time_before_expiration}"
        return good, warn(msg)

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

                    expiration_date = cert_info.pop('expiry_date', None) or cert_info.pop('exp_date', None)
                    if expiration_date:
                        expiration_date = datetime.strptime(expiration_date, '%b %d %H:%M:%S %Y %Z')
                    else:
                        expiration_date = cert_info.pop('expiration_date', None)
                        if expiration_date:
                            expiration_date = datetime.strptime(expiration_date, '%d/%m/%Y %H:%M:%S %Z')
                    if expiration_date:
                        cert_info['expiration_date'] = expiration_date
                    else:
                        raise CoreException(message='Failed to obtain certificate expiration date')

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

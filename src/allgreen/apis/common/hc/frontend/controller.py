"""MVC Actions and healthcheck controller: report and forced failed (doctor role)."""

from typing import Any

from greenletio import await_
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.pipeline import Action, ActionRunner
from src.mybootstrap_pyauth_itskovichanton.backend.auth import Authentificator
from src.mybootstrap_pyauth_itskovichanton.entities import AuthArgs, Caller
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction, CheckCallerRoleAction

from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase
from src.allgreen.greeny import GreenyAccount


@bean
class HealthCheckAction(Action):
    """Action: JSON snapshot of all checks via how_are_you."""

    hc: HealthCheckUsecase

    def run(self, params: Any = None) -> Any:
        """Synchronous how_are_you call with no parameters."""
        return self.hc.how_are_you()


@bean
class HealthCheckSetFailedAction(Action):
    """Action: set_failed on the use case to test alerts."""

    hc: HealthCheckUsecase

    def run(self, params: Any = None) -> Any:
        """Returns the confirmation string from set_failed."""
        return self.hc.set_failed()


@bean(check_caller_role=("apis.healthcheck.check_caller_role", bool, False))
class HealthCheckController:
    """Optionally requires the doctor role before health Actions run."""

    healthcheck_action: HealthCheckAction
    healthcheck_set_failed_action: HealthCheckSetFailedAction
    action_runner: ActionRunner
    get_user_action: GetUserAction
    auther: Authentificator
    greeny: GreenyAccount

    def _validate(self, caller: Caller):
        """When check_caller_role is on, requires the doctor role.

        Basic auth logs in with the password. A stored session is not required:
        those expire, the Greeny password does not.
        """
        if not self.check_caller_role:
            return
        args = caller.auth_args if caller else None
        if args and args.username and args.password and not args.session_token:
            session = self.auther.login(AuthArgs(username=args.username, password=args.password))
        else:
            session = self.get_user_action.run(caller)
        CheckCallerRoleAction(required_role="doctor", fail_msg="Insufficient permissions").run(session)

    async def check_health(self, caller: Caller):
        """Returns the healthcheck dict for GET /healthcheck."""
        def _check_role_and_get_health(*args):
            self._validate(caller)
            return self.healthcheck_action.run()

        return await self.action_runner.run(_check_role_and_get_health, call=caller)

    def set_failed(self, caller: Caller):
        """Synchronous path (await_) for GET /healthcheck/set_failed."""
        def _check_role_and_get_health(*args):
            self._validate(caller)
            return self.healthcheck_set_failed_action.run()

        return await_(self.action_runner.run(_check_role_and_get_health, call=caller))
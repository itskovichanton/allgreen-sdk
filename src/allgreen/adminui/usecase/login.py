"""Sign-in with a local password, or with an Allgreen username and PIN."""

import base64
import json
from dataclasses import dataclass
from typing import Protocol

import httpx
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_ACCESS_DENIED, ERR_REASON_VALIDATION
from src.mybootstrap_pyauth_itskovichanton.backend.auth import PasswordValidator
from src.mybootstrap_pyauth_itskovichanton.entities import User as Account

from src.allgreen.adminui.repo.user import PeeweeUserRepoImpl

SERVICE_ADMINUI = "service_adminui"


@dataclass
class LoginRequest:
    username: str
    password: str


class LoginUseCase(Protocol):
    def execute(self, req: LoginRequest) -> Account:
        ...


def _jwt_payload(token: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid JWT format")
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(payload).decode("utf-8"))


@bean(adminapi_url=("adminapi.url", str, ""))
class LoginUseCaseImpl(LoginUseCase):
    user_repo: PeeweeUserRepoImpl
    password_validator: PasswordValidator

    def execute(self, req: LoginRequest) -> Account:
        username = (req.username or "").strip()
        secret = req.password or ""
        if not username or not secret:
            raise CoreException(message="Enter a username and PIN", reason=ERR_REASON_VALIDATION)

        local = self.user_repo.find(Account(username=username))
        if local is not None and local.password:
            if self.password_validator.password_are_matched(secret, local.password):
                local.password = None
                return local
            raise CoreException(message="Access denied", reason=ERR_REASON_ACCESS_DENIED)

        if not (self.adminapi_url or "").strip():
            raise CoreException(message="Access denied", reason=ERR_REASON_ACCESS_DENIED)

        account = self._allgreen(username, secret)
        if account is None:
            raise CoreException(message="Access denied", reason=ERR_REASON_ACCESS_DENIED)
        return account

    def _allgreen(self, username: str, pin: str) -> Account | None:
        base = (self.adminapi_url or "").strip().rstrip("/")
        if not base:
            raise CoreException(message="Admin API address is not configured", reason=ERR_REASON_VALIDATION)
        try:
            response = httpx.post(
                f"{base}/login/pin",
                json={"username": username, "pin": pin},
                timeout=10.0,
            )
            payload = response.json()
        except Exception:
            raise CoreException(message="Admin API is unavailable", reason=ERR_REASON_ACCESS_DENIED) from None
        if not isinstance(payload, dict) or payload.get("error") or not payload.get("result"):
            return None
        try:
            claims = _jwt_payload(payload["result"])
        except Exception:
            return None
        permissions = claims.get("permissions") or []
        if SERVICE_ADMINUI not in permissions:
            return None
        if (claims.get("username") or "").strip() != username:
            return None
        return self.user_repo.admit(username, claims.get("name"))

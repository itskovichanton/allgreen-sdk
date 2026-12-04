"""HS256 JWT helper. The secret comes from config key ``jwt-generator.secret``."""
import base64
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional, Protocol

from jose import jwt
from src.mybootstrap_ioc_itskovichanton.ioc import bean


class JWT(Protocol):
    def generate(self, expiration: datetime, claims: dict) -> str:
        ...

    def decode_jwt(self, token: str, verify_exp: bool = True) -> Dict[str, Any]:
        ...


@dataclass
class _Config:
    secret: str = "change-me"
    alg: str = "HS256"


@bean(cfg=("jwt-generator", _Config, _Config()))
class JWTImpl(JWT):

    def generate(self, expiration: datetime, claims: dict) -> str:
        claims["exp"] = expiration
        return jwt.encode(claims, self.cfg.secret, self.cfg.alg)

    def decode_jwt(self, token: str, verify_exp: bool = True) -> Dict[str, Any]:
        return jwt.decode(
            token,
            self.cfg.secret,
            algorithms=["HS256", "RS256", "ES256"],
            options={"verify_exp": verify_exp},
        )


def decode_without_verification(token: str) -> Dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid JWT format")
    payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
    payload_json = base64.urlsafe_b64decode(payload_b64).decode("utf-8")
    return json.loads(payload_json)


def get_token_expiration(token: str) -> Optional[datetime]:
    try:
        exp = decode_without_verification(token).get("exp")
        if exp:
            return datetime.fromtimestamp(exp)
    except Exception:
        return None
    return None


def is_token_expired(token: str) -> bool:
    exp = get_token_expiration(token)
    if exp is None:
        return False
    return datetime.now() > exp.replace(tzinfo=None)

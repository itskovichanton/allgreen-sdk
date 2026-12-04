"""UI user roles."""

from src.mybootstrap_pyauth_itskovichanton.entities import ROLE_ADMIN

ROLE_MANAGER = "manager"

ROLE_LABELS = {
    ROLE_ADMIN: "admin",
    ROLE_MANAGER: "manager",
}

ALL_ROLES = (ROLE_ADMIN, ROLE_MANAGER)


def is_admin(user) -> bool:
    return bool(user) and (getattr(user, "role", None) or "") == ROLE_ADMIN

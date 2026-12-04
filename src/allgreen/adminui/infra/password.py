"""MD5 password verification — sufficient for this product."""

from src.mybootstrap_core_itskovichanton.utils import md5
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class Md5PasswordValidator:
    def generate_hash(self, password: str) -> str:
        return md5(password or "")

    def password_are_matched(self, passed, correct) -> bool:
        if passed is None or not correct:
            return False
        return md5(passed) == str(correct).lower()

import json
import re

from dataclasses import dataclass
from typing import Protocol

import requests
from src.mybootstrap_core_itskovichanton.utils import to_dict
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.utils import parse_response


@dataclass
class Alert:
    message: str
    level: int = 1
    subject: str = None
    thread: str = None
    recipients: list[str] = None
    key: str = None
    ttl_sec: int = None


class Alerts(Protocol):

    def send(self, a: Alert):
        ...


@bean(url=("alerts.url", str, "http://127.0.0.1:8084"))
class AlertsImpl(Alerts):

    def init(self, **kwargs):
        self._session = requests.Session()
        self._escape_chars = '*<>!+#'

    def _escape_symbols(self, s: str) -> str:
        for ch in self._escape_chars:
            s = s.replace(ch, f"\\{ch}")
        return s

    def send(self, a: Alert):
        a.message = self._escape_symbols(a.message)
        a.subject = self._escape_symbols(a.subject)
        for trying in range(0, len(self._escape_chars) - 1):
            try:
                return parse_response(self._session.post(f"{self.url}/telegram/post", json={"alert": to_dict(a)}))
            except:
                a.message = a.message.replace(self._escape_chars[trying], "")

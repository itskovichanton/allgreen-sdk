"""Application error sink: alerts and 5xx HTTP batched into RabbitMQ queue ``app-errors``."""
import os
import socket
from dataclasses import dataclass

from src.mybootstrap_core_itskovichanton.alerts import Alert, AlertService
from src.mybootstrap_core_itskovichanton.batcher import AsyncUniqueKeyBuffer
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.queue.rabbitmq.batcher_transport import RabbitMQTransport, marshal_pickle
from src.mybootstrap_core_itskovichanton.utils import md5, threaded_async, to_sync
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean


class ErrSink:
    """Contract: enqueue an error (deduped by key)."""

    async def push(self, r: dict, key: str):
        ...


@dataclass
class _Config:
    """AMQP URL from ``infra.err_queue_url``."""

    err_queue_url: str = ""


@bean(cfg=("infra", _Config, _Config()))
class ErrSinkImpl(ErrSink):
    """
    Subscribes to AlertService and sends payloads with process metadata (app, host, pid, systemd).
    The batcher collapses identical keys so the queue is not flooded with repeats.
    """

    logger_service: LoggerService
    config_service: ConfigService
    alert_service: AlertService

    def init(self, **kwargs):
        self._from = {
            "app-name": self.config_service.app_name(),
            "host": socket.gethostname(),
            "pid": os.getpid(),
            "systemd-unit": os.getenv("SYSTEMD_UNIT"),
            "machine-ip": os.getenv("MACHINE_IP"),
        }
        self._from_key = md5(str(self._from))
        url = (self.cfg.err_queue_url or "").strip()
        self._request_batcher = None
        if not url:
            return
        self._request_batcher = AsyncUniqueKeyBuffer(
            flush_interval=10,
            workers=2,
            transport=RabbitMQTransport(
                url=url,
                marshaller=marshal_pickle,
                queue_name="app-errors",
            ),
        )
        self.alert_service.register_handler(self._on_alert)
        self._start_buffer()

    @to_sync(timeout=10)
    async def _on_alert(self, alert: Alert):
        """AlertService handler: alert → queue message."""
        await self.push(
            {"subject": alert.subject, "message": alert.message, "extra": {"type": "alert"}},
            key=md5(f"{alert.message}:{alert.subject}"),
        )

    @threaded_async
    async def _start_buffer(self):
        """Starts the batcher flush loop in the background."""
        await self._request_batcher.start()

    async def push(self, r: dict, key: str):
        """Queue one record. The key is unique for this process."""
        if self._request_batcher is None:
            return
        await self._request_batcher.push({
            "key": md5(f"{key}:{self._from_key}"),
            "data": r,
            "from": self._from,
        })
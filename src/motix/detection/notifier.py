"""通知介面與 log 實作。"""
import logging
from typing import Protocol

from motix.detection.logic import EventKind
from motix.detection.store import ReleaseEvent

log = logging.getLogger("motix.notify")


class DeliveryUnavailable(Exception):
    """目前無法交付任何通知（例如憑證無效、額度用完）；poller 會暫停交付一段時間再試。"""


class Notifier(Protocol):
    def notify(self, event: ReleaseEvent) -> None:
        """交付失敗時應丟出例外，以便稍後重送；重試無益時丟出 DeliveryUnavailable。"""


def format_event(event: ReleaseEvent) -> str:
    w = event.watch
    label = "釋票" if event.kind is EventKind.RELEASE else "開賣"
    return f"[{label}] {w.area_name or ''} {w.name or w.product_id} NT${w.price}"


class LogNotifier:
    def notify(self, event: ReleaseEvent) -> None:
        log.info(format_event(event))

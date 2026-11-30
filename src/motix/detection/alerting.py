"""Poller 使用的告警介面；預設不做任何事。"""
from typing import Protocol


class Alerter(Protocol):
    def event_disabled(self, event_hex_id: str, blocked_count: int, now: float) -> None: ...
    def event_failing(self, event_hex_id: str, failures: int, now: float) -> None: ...
    def event_recovered(self, event_hex_id: str) -> None: ...
    def delivery_failing(self, failures: int, now: float) -> None: ...
    def delivery_recovered(self) -> None: ...
    def heartbeat(self, summary: dict, now: float) -> None: ...


class NullAlerter:
    def event_disabled(self, event_hex_id, blocked_count, now): pass
    def event_failing(self, event_hex_id, failures, now): pass
    def event_recovered(self, event_hex_id): pass
    def delivery_failing(self, failures, now): pass
    def delivery_recovered(self): pass
    def heartbeat(self, summary, now): pass

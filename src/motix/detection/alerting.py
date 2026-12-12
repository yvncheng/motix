"""Poller 使用的告警介面；預設不做任何事。"""
from typing import Protocol


def disabled_alert_key(event_hex_id: str) -> str:
    return f"disabled:{event_hex_id}"


def anomaly_alert_key(event_hex_id: str) -> str:
    return f"anomaly:{event_hex_id}"


class Alerter(Protocol):
    def event_disabled(self, event_hex_id: str, blocked_count: int, now: float) -> None: ...
    def event_failing(self, event_hex_id: str, failures: int, now: float) -> None: ...
    def event_recovered(self, event_hex_id: str) -> None: ...
    def event_anomaly(self, event_hex_id: str, detail: str, polls: int, now: float) -> None: ...
    def anomaly_recovered(self, event_hex_id: str) -> None: ...
    def delivery_failing(self, failures: int, now: float) -> None: ...
    def delivery_recovered(self) -> None: ...
    def heartbeat(self, summary: dict, now: float) -> None: ...


class NullAlerter:
    def event_disabled(self, event_hex_id, blocked_count, now): pass
    def event_failing(self, event_hex_id, failures, now): pass
    def event_recovered(self, event_hex_id): pass
    def event_anomaly(self, event_hex_id, detail, polls, now): pass
    def anomaly_recovered(self, event_hex_id): pass
    def delivery_failing(self, failures, now): pass
    def delivery_recovered(self): pass
    def heartbeat(self, summary, now): pass

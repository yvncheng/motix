"""釋票／開賣判定的純函式。"""
from dataclasses import dataclass
from enum import StrEnum

from motix.providers.models import Status


class EventKind(StrEnum):
    RELEASE = "release"
    SALE_START = "sale_start"


@dataclass(frozen=True)
class Decision:
    update_state: bool = False
    record_change: bool = False
    event: EventKind | None = None


def event_kind(from_status: Status, to_status: Status) -> EventKind | None:
    if to_status is not Status.AVAILABLE:
        return None
    if from_status is Status.SOLD_OUT:
        return EventKind.RELEASE
    if from_status is Status.NOT_STARTED:
        return EventKind.SALE_START
    return None


def decide(last: Status | None, new: Status) -> Decision:
    """last 為 None 代表首次觀察，只建立基準；unknown 不更新狀態。"""
    if new is Status.UNKNOWN:
        return Decision()
    if last is None:
        return Decision(update_state=True)
    if last is new:
        return Decision()
    return Decision(update_state=True, record_change=True, event=event_kind(last, new))


def cooldown_elapsed(last_delivered_at: float | None, now: float, cooldown: float) -> bool:
    return last_delivered_at is None or now - last_delivered_at >= cooldown

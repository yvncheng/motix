"""訊息格式化與重送識別碼。"""
import uuid
from datetime import datetime, timedelta, timezone

from motix.detection.logic import EventKind
from motix.detection.store import ReleaseEvent

TAIPEI = timezone(timedelta(hours=8))
EVENT_PAGE = "https://ticketplus.com.tw/activity/{}"
_NS = uuid.UUID("6f1c2a4e-3b7d-4c55-9a0e-5d1f0c7b8a21")


def taipei_time(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, TAIPEI)


def format_notification(event: ReleaseEvent) -> str:
    w = event.watch
    label = "釋票" if event.kind is EventKind.RELEASE else "開賣"
    when = taipei_time(event.detected_at).strftime("%Y-%m-%d %H:%M")
    lines = [f"【{label}】{when}"]
    title = " ".join(p for p in (w.area_name, w.name) if p) or w.product_id
    lines.append(title)
    if w.price is not None:
        lines.append(f"NT${w.price:,}")
    lines.append(EVENT_PAGE.format(w.event_hex_id))
    return "\n".join(lines)


def retry_key(name: str) -> str:
    """同一名稱永遠得到同一個 UUID，供 X-Line-Retry-Key 使用。"""
    return str(uuid.uuid5(_NS, name))


def change_retry_key(change_id: int) -> str:
    return retry_key(f"change:{change_id}")

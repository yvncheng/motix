"""Ticket Plus 活動網址解析。"""
import re

_EVENT_URL = re.compile(
    r"^https?://(?:www\.)?ticketplus\.com\.tw/(?:activity|order)/(?P<id>[0-9a-f]{32})(?:[/?#].*)?$",
    re.IGNORECASE,
)


class InvalidEventUrl(ValueError):
    pass


def parse_event_url(url: str) -> str:
    m = _EVENT_URL.match(url.strip())
    if not m:
        raise InvalidEventUrl(f"不是有效的 Ticket Plus 活動網址: {url}")
    return m.group("id").lower()

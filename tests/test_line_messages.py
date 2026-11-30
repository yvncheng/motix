import pytest

from motix.detection.logic import EventKind
from motix.detection.store import ReleaseEvent, Watch
from motix.line.errors import (
    AuthError, QuotaError, RejectedError, TransientError, classify_status,
)
from motix.line.messages import change_retry_key, format_notification

HEX = "c" * 32
# 2026-11-30 07:29 UTC = 15:29 台北
TS = 1796023740.0


def ev(kind=EventKind.RELEASE, price=6880):
    w = Watch("p1", HEX, "a1", "s1", "全票", "搖滾區", price)
    return ReleaseEvent(1, kind, w, TS)


def test_release_message_fields():
    text = format_notification(ev())
    assert text.splitlines() == [
        "【釋票】2026-11-30 15:29", "搖滾區 全票", "NT$6,880",
        f"https://ticketplus.com.tw/activity/{HEX}",
    ]


def test_sale_start_label():
    assert format_notification(ev(EventKind.SALE_START)).startswith("【開賣】")


def test_no_count_info():
    text = format_notification(ev())
    assert "張" not in text and "剩" not in text


def test_retry_key_stable_and_distinct():
    assert change_retry_key(1) == change_retry_key(1)
    assert change_retry_key(1) != change_retry_key(2)


@pytest.mark.parametrize("status,cls", [
    (200, None), (401, AuthError), (403, AuthError), (429, QuotaError),
    (400, RejectedError), (404, RejectedError), (500, TransientError), (503, TransientError),
])
def test_classify(status, cls):
    assert classify_status(status) is cls

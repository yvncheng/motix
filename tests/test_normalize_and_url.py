import pytest

from motix.providers.models import Status, normalize_status
from motix.providers.urls import InvalidEventUrl, parse_event_url


@pytest.mark.parametrize(
    "platform,expected",
    [
        ("soldout", Status.SOLD_OUT),
        ("pending", Status.NOT_STARTED),
        ("over", Status.ENDED),
        ("end", Status.ENDED),
        ("something-new", Status.UNKNOWN),
        (None, Status.UNKNOWN),
    ],
)
def test_platform_status_mapping(platform, expected):
    assert normalize_status(platform) is expected


def test_onsale_with_count_is_available():
    assert normalize_status("onsale", 5) is Status.AVAILABLE


def test_onsale_with_zero_count_is_not_available():
    assert normalize_status("onsale", 0) is Status.SOLD_OUT


def test_onsale_without_count_is_available():
    assert normalize_status("onsale", None) is Status.AVAILABLE


def test_parse_event_url():
    h = "c28f10dad8b2acf1de5e6aff4051a269"
    assert parse_event_url(f"https://ticketplus.com.tw/activity/{h}") == h
    assert parse_event_url(f"https://ticketplus.com.tw/activity/{h.upper()}?x=1") == h


@pytest.mark.parametrize(
    "url",
    ["https://example.com/activity/c28f10dad8b2acf1de5e6aff4051a269",
     "https://ticketplus.com.tw/activity/short", ""],
)
def test_invalid_event_url(url):
    with pytest.raises(InvalidEventUrl):
        parse_event_url(url)

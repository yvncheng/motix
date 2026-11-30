"""手動觸發的線上 contract test。

執行：MOTIX_LIVE_EVENT_URL=<活動網址> pytest -m live -o addopts=""
僅發出少量唯讀請求，請勿在 CI 或排程中執行。
"""
import os
import time

import pytest

from motix.providers.contract import check_catalog, check_status_payload
from motix.providers.ticketplus import BASE_URL, TicketPlusProvider, make_client
from motix.providers.urls import parse_event_url

pytestmark = pytest.mark.live

URL = os.environ.get("MOTIX_LIVE_EVENT_URL")


@pytest.mark.skipif(not URL, reason="未設定 MOTIX_LIVE_EVENT_URL")
def test_live_contract():
    event = parse_event_url(URL)
    client = make_client()
    parts = {}
    for name in ("sessions", "ticketAreas", "products"):
        parts[name] = client.get(f"{BASE_URL}/getS3", params={"path": f"event/{event}/{name}.json"}).json()
        time.sleep(2)
    assert check_catalog(parts) == []

    products = parts["products"]["products"][:5]
    pids = [p["productId"] for p in products]
    aids = sorted({p["ticketAreaId"] for p in products})
    result = TicketPlusProvider(client).fetch_status(pids, aids)
    assert result.ok, result.error
    raw = client.get(f"{BASE_URL}/get?productId={','.join(pids)}&ticketAreaId={','.join(aids)}&").json()
    assert check_status_payload(raw) == []

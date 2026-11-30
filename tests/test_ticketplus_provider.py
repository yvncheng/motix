import json
from pathlib import Path

import httpx
import pytest

from motix.providers.models import Status
from motix.providers.ticketplus import (
    BASE_URL, USER_AGENT, ProviderError, TicketPlusProvider, make_client,
)

FIX = Path(__file__).parent / "fixtures"
HEX = "c28f10dad8b2acf1de5e6aff4051a269"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def provider(handler):
    calls = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    client = make_client(httpx.MockTransport(wrapped))
    return TicketPlusProvider(client), calls


def catalog_handler(request):
    path = request.url.params["path"]
    name = path.rsplit("/", 1)[1]
    return httpx.Response(200, json=load(name))


# --- 3.1 請求特徵 ---
def test_requests_are_get_with_user_agent():
    p, calls = provider(catalog_handler)
    p.fetch_catalog(HEX)
    assert calls and all(c.method == "GET" for c in calls)
    assert all(c.headers["user-agent"] == USER_AGENT for c in calls)


# --- 3.2 目錄 ---
def test_catalog_mapping():
    p, _ = provider(catalog_handler)
    cat = p.fetch_catalog(HEX)
    first = cat.products[0]
    assert cat.product(first["productId"]) is first
    assert cat.area_of(first["productId"])["ticketAreaId"] == first["ticketAreaId"]
    assert cat.session_of(first["productId"])["sessionId"] == first["sessionId"]
    assert cat.product("p-not-exist") is None


def test_catalog_failure_is_not_partial():
    def handler(request):
        if request.url.params["path"].endswith("products.json"):
            return httpx.Response(200, json={"errCode": "99", "errMsg": "boom"})
        return catalog_handler(request)

    p, _ = provider(handler)
    with pytest.raises(ProviderError):
        p.fetch_catalog(HEX)


def test_catalog_unexpected_shape():
    p, _ = provider(lambda r: httpx.Response(200, json={"foo": 1}))
    with pytest.raises(ProviderError):
        p.fetch_catalog(HEX)


# --- 3.3 票況 ---
def test_status_single_request_with_ordered_ids():
    p, calls = provider(lambda r: httpx.Response(200, json=load("status.json")))
    pids = ["p000019938", "p000019937"]
    res = p.fetch_status(pids, ["a000011445", "a000011444"])
    assert len(calls) == 1
    query = str(calls[0].url)
    assert query.startswith(f"{BASE_URL}/get?productId=p000019938,p000019937&ticketAreaId=a000011445,a000011444")
    assert set(calls[0].url.params.keys()) == {"productId", "ticketAreaId"}
    assert res.ok and len(res.items) == 252
    assert {i.status for i in res.items} == {Status.SOLD_OUT, Status.NOT_STARTED}
    assert all(i.count is None for i in res.items)


def test_status_available_with_count():
    payload = {"errCode": "00", "result": {"product": [
        {"id": "p1", "status": "onsale", "count": 3, "ticketAreaId": "a1"},
        {"id": "p2", "status": "onsale", "count": 0},
    ]}}
    p, _ = provider(lambda r: httpx.Response(200, json=payload))
    res = p.fetch_status(["p1", "p2"], ["a1"])
    assert [(i.status, i.count) for i in res.items] == [(Status.AVAILABLE, 3), (Status.SOLD_OUT, 0)]


# --- 3.4 抽選 ---
def test_regular_event_is_not_lottery():
    p, _ = provider(lambda r: httpx.Response(200, json=load("event_config.json")))
    assert p.is_lottery("e000001604") is False


def test_lottery_event():
    payload = {"errCode": "00", "result": {"event": [{"id": "e1", "campaign": {"isLottery": True}}]}}
    p, _ = provider(lambda r: httpx.Response(200, json=payload))
    assert p.is_lottery("e1") is True


def test_missing_event_raises():
    p, _ = provider(lambda r: httpx.Response(200, json={"errCode": "00", "result": {"event": []}}))
    with pytest.raises(ProviderError):
        p.is_lottery("e1")


# --- 3.5 限流 ---
@pytest.mark.parametrize(
    "response",
    [httpx.Response(429), httpx.Response(403),
     httpx.Response(200, json={"errCode": "110", "errMsg": "流量管制"})],
)
def test_blocked_not_retried(response):
    p, calls = provider(lambda r: response)
    res = p.fetch_status(["p1"], ["a1"])
    assert res.blocked and not res.ok
    assert len(calls) == 1


@pytest.mark.parametrize(
    "response", [httpx.Response(500), httpx.Response(200, text="not json")]
)
def test_general_failure_not_blocked(response):
    p, _ = provider(lambda r: response)
    res = p.fetch_status(["p1"], ["a1"])
    assert not res.ok and not res.blocked


def test_timeout_is_general_failure():
    def handler(request):
        raise httpx.ConnectTimeout("t")

    p, _ = provider(handler)
    res = p.fetch_status(["p1"], ["a1"])
    assert not res.ok and not res.blocked


# --- cloud-ip-spike: observer hook ---
def test_observer_receives_metadata_without_body():
    seen = []
    handler = lambda r: httpx.Response(200, json=load("status.json"), headers={"X-Cache": "HIT", "Age": "1"})
    client = make_client(httpx.MockTransport(handler))
    TicketPlusProvider(client, observer=seen.append).fetch_status(["p1"], ["a1"])
    assert len(seen) == 1
    o = seen[0]
    assert o.status_code == 200 and o.headers == {"x-cache": "HIT", "age": "1"}
    assert o.error_type is None and not o.blocked and o.elapsed_ms >= 0


def test_observer_marks_blocked_and_network_error():
    seen = []
    client = make_client(httpx.MockTransport(lambda r: httpx.Response(429)))
    TicketPlusProvider(client, observer=seen.append).fetch_status(["p1"], ["a1"])
    assert seen[0].blocked and seen[0].status_code == 429

    def boom(request):
        raise httpx.ConnectTimeout("t")
    seen.clear()
    TicketPlusProvider(make_client(httpx.MockTransport(boom)), observer=seen.append).fetch_status(["p1"], ["a1"])
    assert seen[0].status_code is None and seen[0].error_type == "ConnectTimeout" and not seen[0].blocked
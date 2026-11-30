import json
from pathlib import Path

import httpx
import pytest

from motix.detection.config import ConfigError, EventConfig, parse_config
from motix.detection.register import register_event
from motix.detection.store import Store
from motix.providers.ticketplus import TicketPlusProvider, make_client

FIX = Path(__file__).parent / "fixtures"
HEX = "c28f10dad8b2acf1de5e6aff4051a269"
URL = f"https://ticketplus.com.tw/activity/{HEX}"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def make_provider(lottery=False):
    def handler(req: httpx.Request):
        if "getS3" in req.url.path:
            return httpx.Response(200, json=load(req.url.params["path"].rsplit("/", 1)[1]))
        if "eventId" in req.url.query.decode():
            ev = {"id": "e000001604"}
            if lottery:
                ev["campaign"] = {"isLottery": True}
            return httpx.Response(200, json={"errCode": "00", "result": {"event": [ev]}})
        return httpx.Response(200, json=load("status.json"))

    return TicketPlusProvider(make_client(httpx.MockTransport(handler)))


# --- 3.1 ---
def test_valid_config():
    c = parse_config(f'[[events]]\nurl = "{URL}"\nproducts = ["p1", "p1", "p2"]\n')
    assert c.events[0].event_hex_id == HEX
    assert c.events[0].products == ["p1", "p2"]
    assert c.settings.interval_seconds == 60


@pytest.mark.parametrize("text", [
    '[[events]]\nurl = "https://example.com/x"\nproducts = ["p1"]\n',
    f'[[events]]\nurl = "{URL}"\nproducts = []\n',
    f'[[events]]\nurl = "{URL}"\n',
    "",
    "[[events\n",
])
def test_invalid_config(text):
    with pytest.raises(ConfigError):
        parse_config(text)


# --- 3.2 ---
def test_register_valid_and_unknown_products():
    store = Store()
    ev = EventConfig(URL, HEX, ["p000019937", "p_nope"])
    reg = register_event(store, make_provider(), ev)
    assert reg.event_error is None
    assert [w.product_id for w in reg.registered] == ["p000019937"]
    assert "p_nope" in reg.rejected
    w = store.get_watch("p000019937")
    assert w.price == 6880 and w.area_id == "a000011444" and w.area_name


def test_register_rejects_lottery_event():
    store = Store()
    reg = register_event(store, make_provider(lottery=True), EventConfig(URL, HEX, ["p000019937"]))
    assert reg.event_error and "抽選" in reg.event_error
    assert reg.registered == [] and store.get_watch("p000019937") is None

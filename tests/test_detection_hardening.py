"""漏報／誤報修正：設定同步、停用恢復、回應異常告警、交付暫停與過期。"""
import json
import random
from pathlib import Path

import httpx
import pytest

from motix.detection.cli import setup
from motix.detection.config import ConfigError, Settings, parse_config
from motix.detection.notifier import DeliveryUnavailable
from motix.detection.poller import Poller
from motix.detection.store import Store, Watch
from motix.line.alerts import LineAlerter
from motix.line.client import LineClient, make_line_client
from motix.line.errors import AuthError, QuotaError, RejectedError, TransientError
from motix.providers.models import ProductStatus, Status as S, StatusResult
from motix.providers.ticketplus import TicketPlusProvider, make_client

FIX = Path(__file__).parent / "fixtures"
HEX = "c28f10dad8b2acf1de5e6aff4051a269"
P1, P2 = "p000019937", "p000019938"
EV = "e" * 32
T0 = 1796023740.0


def cfg(*products):
    items = ", ".join(f'"{p}"' for p in products)
    return parse_config(f'[[events]]\nurl = "https://ticketplus.com.tw/activity/{HEX}"\nproducts = [{items}]\n')


def fixture_provider(status="soldout", raw=None):
    status_body = json.loads((FIX / "status.json").read_text(encoding="utf-8"))

    def handler(req: httpx.Request):
        if "getS3" in req.url.path:
            name = req.url.params["path"].rsplit("/", 1)[1]
            return httpx.Response(200, json=json.loads((FIX / name).read_text(encoding="utf-8")))
        if "eventId" in req.url.query.decode():
            return httpx.Response(200, json={"errCode": "00", "result": {"event": [{"id": "e000001604"}]}})
        wanted = req.url.params["productId"].split(",")
        items = [{**p, "status": raw or status} for p in status_body["result"]["product"] if p["id"] in wanted]
        return httpx.Response(200, json={"errCode": "00", "result": {"product": items}})

    return TicketPlusProvider(make_client(httpx.MockTransport(handler)))


class Recorder:
    def __init__(self, status=200):
        self.status = status
        self.requests = []

    def __call__(self, req):
        self.requests.append(json.loads(req.content)["messages"][0]["text"])
        return httpx.Response(self.status, json={"message": "x"})


def line_alerter(store, rec):
    return LineAlerter(LineClient("tok", make_line_client(httpx.MockTransport(rec))), "Uadmin", store)


class Script:
    """依序回傳 dict[pid->Status] 或 StatusResult。"""

    def __init__(self, *steps):
        self.steps = list(steps)

    def fetch_status(self, pids, areas):
        r = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        if isinstance(r, StatusResult):
            return r
        return StatusResult([ProductStatus(p, "a1", "s1", "e1", st) for p, st in r.items()])


class Notif:
    def __init__(self, exc=None):
        self.exc = exc
        self.calls = 0
        self.sent = []

    def notify(self, e):
        self.calls += 1
        if self.exc:
            raise self.exc
        self.sent.append(e)


def poller(script, notif=None, alerter=None, products=("p1",), **settings):
    store = Store()
    for p in products:
        store.upsert_watch(Watch(p, EV, "a1", "s1", "全票", "搖滾", 100))
    notif = notif or Notif()
    p = Poller(store, script, notif, Settings(jitter=0, **settings), rng=random.Random(1),
               alerter=alerter(store) if alerter else None)
    return store, notif, p


# --- 1. 設定檔移除的票種停止追蹤 ---
def test_removed_product_is_no_longer_polled_or_notified():
    store = Store()
    assert setup(cfg(P1, P2), store, fixture_provider()) == 2
    store.observe(P2, S.SOLD_OUT, 1)
    store.observe(P2, S.AVAILABLE, 2)  # 移除前已偵測但尚未送出的釋票

    assert setup(cfg(P1), store, fixture_provider()) == 1
    assert [w.product_id for w in store.active_watches(HEX)] == [P1]
    assert store.pending_events() == []


def test_product_added_back_is_tracked_again():
    store = Store()
    setup(cfg(P1, P2), store, fixture_provider())
    setup(cfg(P1), store, fixture_provider())
    setup(cfg(P1, P2), store, fixture_provider())
    assert [w.product_id for w in store.active_watches(HEX)] == [P1, P2]


def test_removed_event_stops_polling():
    store = Store()
    store.upsert_watch(Watch("p9", EV, "a1", "s1", "n", "a", 1))
    setup(cfg(P1), store, fixture_provider())
    assert store.event_ids() == [HEX]


# --- 2. 停用的活動在重啟登記成功後恢復 ---
def test_disabled_event_resumes_after_successful_registration():
    store = Store()
    setup(cfg(P1), store, fixture_provider())
    for _ in range(5):
        store.mark_failure(HEX, True, 5)
    assert store.event_ids() == []

    setup(cfg(P1), store, fixture_provider())
    h = store.health(HEX)
    assert store.event_ids() == [HEX] and not h.disabled and h.blocked_count == 0


def test_event_not_reenabled_when_registration_fails():
    store = Store()
    setup(cfg(P1), store, fixture_provider())
    for _ in range(5):
        store.mark_failure(HEX, True, 5)

    def blocked(req):
        return httpx.Response(403)

    setup(cfg(P1), store, TicketPlusProvider(make_client(httpx.MockTransport(blocked))))
    assert store.health(HEX).disabled


def test_disable_alert_is_sent_again_after_reenable():
    rec = Recorder()
    store = Store()
    setup(cfg(P1), store, fixture_provider())
    blocked = StatusResult([], blocked=True, ok=False, error="403")
    p = Poller(store, Script(blocked), Notif(), Settings(jitter=0, max_blocked=2), alerter=line_alerter(store, rec))
    p.run_due(T0)
    p.run_due(T0 + 10_000)
    setup(cfg(P1), store, fixture_provider())
    p.next_due.clear()
    p.run_due(T0 + 20_000)
    p.run_due(T0 + 30_000)
    assert len([t for t in rec.requests if "已自動停用" in t]) == 2


# --- 3. 狀態無法辨識或缺少票種時告警 ---
def test_provider_keeps_raw_status():
    store = Store()
    setup(cfg(P1), store, fixture_provider())
    r = fixture_provider(raw="newstate").fetch_status([P1], ["a"])
    assert r.items[0].status is S.UNKNOWN and r.items[0].raw_status == "newstate"


def test_unknown_status_alerts_once_after_threshold_and_keeps_state():
    rec = Recorder()
    unknown = StatusResult([ProductStatus("p1", "a1", "s1", "e1", S.UNKNOWN, raw_status="soldOut2")])
    store, _, p = poller(Script({"p1": S.SOLD_OUT}, unknown), alerter=lambda s: line_alerter(s, rec),
                         alert_after_failures=3)
    for i in range(6):
        p.run_due(T0 + i * 100)
    alerts = [t for t in rec.requests if "回應異常" in t]
    assert len(alerts) == 1 and "soldOut2" in alerts[0] and "連續 3 次" in alerts[0]
    assert store.last_status("p1") is S.SOLD_OUT


def test_missing_product_alerts_and_recovery_rearms():
    rec = Recorder()
    missing = StatusResult([ProductStatus("p1", "a1", "s1", "e1", S.SOLD_OUT)])
    ok = {"p1": S.SOLD_OUT, "p2": S.SOLD_OUT}
    _, _, p = poller(Script(missing, missing, ok, missing, missing, ok), products=("p1", "p2"),
                     alerter=lambda s: line_alerter(s, rec), alert_after_failures=2)
    for i in range(6):
        p.run_due(T0 + i * 100)
    alerts = [t for t in rec.requests if "回應異常" in t]
    assert len(alerts) == 2 and all("缺少票種 p2" in t for t in alerts)


def test_single_anomaly_below_threshold_does_not_alert():
    rec = Recorder()
    unknown = StatusResult([ProductStatus("p1", "a1", "s1", "e1", S.UNKNOWN, raw_status="x")])
    _, _, p = poller(Script(unknown, {"p1": S.SOLD_OUT}), alerter=lambda s: line_alerter(s, rec),
                     alert_after_failures=2)
    for i in range(4):
        p.run_due(T0 + i * 100)
    assert not [t for t in rec.requests if "回應異常" in t]


# --- 4. 交付暫停與過期 ---
@pytest.mark.parametrize("exc", [AuthError, QuotaError, RejectedError])
def test_line_config_errors_pause_delivery(exc):
    assert issubclass(exc, DeliveryUnavailable)
    assert not issubclass(TransientError, DeliveryUnavailable)


def test_unavailable_pauses_with_backoff_then_resumes():
    notif = Notif(exc=QuotaError("429"))
    store, _, p = poller(Script({"p1": S.SOLD_OUT, "p2": S.SOLD_OUT}, {"p1": S.AVAILABLE, "p2": S.AVAILABLE}),
                         notif=notif, products=("p1", "p2"), interval_seconds=60, max_event_age_seconds=86400)
    p.run_due(T0)
    p.run_due(T0 + 60)       # 偵測到兩筆，第一筆失敗即暫停 60 秒，不再嘗試第二筆
    assert notif.calls == 1
    p.dispatch(T0 + 90)      # 暫停中
    assert notif.calls == 1
    p.dispatch(T0 + 121)     # 再試一次失敗，暫停加倍為 120 秒
    assert notif.calls == 2
    p.dispatch(T0 + 200)
    assert notif.calls == 2
    notif.exc = None
    p.dispatch(T0 + 242)
    assert len(notif.sent) == 2


def test_transient_error_still_retries_every_round():
    notif = Notif(exc=TransientError("500"))
    _, _, p = poller(Script({"p1": S.SOLD_OUT}, {"p1": S.AVAILABLE}), notif=notif)
    for i in range(3):
        p.run_due(T0 + i * 60)
    p.dispatch(T0 + 130)
    assert notif.calls == 3


def test_stale_event_is_expired_not_sent():
    notif = Notif(exc=TransientError("500"))
    store, _, p = poller(Script({"p1": S.SOLD_OUT}, {"p1": S.AVAILABLE}), notif=notif, max_event_age_seconds=600)
    p.run_due(T0)
    p.run_due(T0 + 60)
    notif.exc = None
    p.dispatch(T0 + 60 + 601)
    assert notif.sent == [] and store.pending_events() == []
    row = store.conn.execute("SELECT outcome FROM deliveries").fetchone()
    assert row["outcome"] == "expired"


def test_non_release_changes_are_not_pending():
    store = Store()
    store.upsert_watch(Watch("p1", EV, "a1", "s1", "n", "a", 1))
    store.observe("p1", S.AVAILABLE, 1)
    store.observe("p1", S.SOLD_OUT, 2)
    store.observe("p1", S.ENDED, 3)
    assert store.pending_events() == []


def test_max_event_age_must_be_positive():
    with pytest.raises(ConfigError):
        parse_config('[settings]\nmax_event_age_seconds = 0\n[[events]]\n'
                     f'url = "https://ticketplus.com.tw/activity/{HEX}"\nproducts = ["{P1}"]\n')

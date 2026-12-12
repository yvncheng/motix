import json
import random

import httpx

from motix.detection.config import Settings
from motix.detection.poller import Poller
from motix.detection.store import Store, Watch
from motix.line.alerts import LineAlerter
from motix.line.client import LineClient, make_line_client
from motix.providers.models import ProductStatus, Status as S, StatusResult

EV = "e" * 32
# 2026-11-30 15:29 台北；一日 = 86400
T0 = 1796023740.0
BLOCKED = StatusResult([], blocked=True, ok=False, error="403")
FAILED = StatusResult([], ok=False, error="timeout")


class Recorder:
    def __init__(self, status=200):
        self.status = status
        self.requests = []

    def __call__(self, req):
        self.requests.append(json.loads(req.content)["messages"][0]["text"])
        return httpx.Response(self.status, json={"message": "x"})


def alerter(store, rec):
    client = LineClient("tok", make_line_client(httpx.MockTransport(rec)))
    return LineAlerter(client, "Uadmin", store)


class Prov:
    def __init__(self, results):
        self.results = results

    def fetch_status(self, pids, areas):
        r = self.results.pop(0) if self.results else StatusResult([ProductStatus("p1", "a1", "s1", "e1", S.SOLD_OUT)])
        return r


class Notif:
    def __init__(self, fail=False):
        self.fail = fail

    def notify(self, e):
        if self.fail:
            raise RuntimeError("x")


def make(results, rec, **settings):
    store = Store()
    store.upsert_watch(Watch("p1", EV, "a1", "s1", "全票", "搖滾", 100))
    p = Poller(store, Prov(results), Notif(), Settings(jitter=0, **settings), rng=random.Random(1),
               alerter=alerter(store, rec))
    return store, p


# --- 3.1 ---
def test_alert_dedup_and_rearm_and_restart(tmp_path):
    rec = Recorder()
    path = str(tmp_path / "a.db")
    store = Store(path)
    a = alerter(store, rec)
    a.event_failing(EV, 5, 1)
    a.event_failing(EV, 6, 2)
    assert len(rec.requests) == 1
    a2 = alerter(Store(path), rec)  # 重啟
    a2.event_failing(EV, 7, 3)
    assert len(rec.requests) == 1
    a2.event_recovered(EV)
    a2.event_failing(EV, 5, 4)
    assert len(rec.requests) == 2


def test_failed_alert_push_not_marked_sent():
    rec = Recorder(status=500)
    store = Store()
    a = alerter(store, rec)
    a.event_failing(EV, 5, 1)  # 不丟例外
    rec.status = 200
    a.event_failing(EV, 6, 2)
    assert len(rec.requests) == 2


# --- 3.2 ---
def test_disabled_alert_from_poller():
    rec = Recorder()
    store, p = make([BLOCKED] * 3, rec, max_blocked=3, alert_after_failures=99)
    for i in range(3):
        p.run_due(T0 + i * 10000)
    texts = [t for t in rec.requests if "自動停用" in t]
    assert len(texts) == 1


def test_failure_threshold_alert_once():
    rec = Recorder()
    store, p = make([FAILED] * 6, rec, alert_after_failures=3, max_blocked=99)
    for i in range(6):
        p.run_due(T0 + i * 1000)
    assert len([t for t in rec.requests if "連續請求失敗" in t]) == 1


def test_default_poller_has_no_alerts():
    store = Store()
    store.upsert_watch(Watch("p1", EV, "a1", "s1", "n", "a", 1))
    p = Poller(store, Prov([FAILED] * 10), Notif(), Settings(jitter=0, max_blocked=99, alert_after_failures=1))
    for i in range(3):
        p.run_due(T0 + i * 1000)  # 不丟例外


# --- 3.3 ---
def test_delivery_failure_alert_threshold():
    rec = Recorder()
    store = Store()
    store.upsert_watch(Watch("p1", EV, "a1", "s1", "n", "a", 1))
    seq = [S.SOLD_OUT] + [S.AVAILABLE] * 5

    class P2:
        def fetch_status(self, p, a):
            return StatusResult([ProductStatus("p1", "a1", "s1", "e1", seq.pop(0) if len(seq) > 1 else S.AVAILABLE)])

    p = Poller(store, P2(), Notif(fail=True), Settings(jitter=0, alert_after_failures=3, max_event_age_seconds=86400),
               alerter=alerter(store, rec))
    for i in range(5):
        p.run_due(T0 + i * 1000)
    assert len([t for t in rec.requests if "推播連續失敗" in t]) == 1


def test_alert_failure_does_not_recurse():
    rec = Recorder(status=500)
    store, p = make([FAILED] * 3, rec, alert_after_failures=1, max_blocked=99)
    for i in range(3):
        p.run_due(T0 + i * 1000)  # 不丟例外、不無限遞迴


# --- 3.4 ---
def test_heartbeat_once_per_taipei_day():
    rec = Recorder()
    store, p = make([], rec)
    for t in (T0, T0 + 3600, T0 + 7200):  # 同一個台北日
        p.run_due(t)
    assert len([x for x in rec.requests if "心跳" in x]) == 1
    p.run_due(T0 + 86400)
    hb = [x for x in rec.requests if "心跳" in x]
    assert len(hb) == 2 and "追蹤票種 1 個" in hb[0]

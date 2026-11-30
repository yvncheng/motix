import random

import pytest

from motix.detection.config import Settings
from motix.detection.notifier import format_event
from motix.detection.poller import Poller
from motix.detection.store import Store, Watch
from motix.providers.models import ProductStatus, Status as S, StatusResult

EV = "e" * 32
EV2 = "f" * 32


class FakeProvider:
    def __init__(self):
        self.calls = []
        self.script = []  # 每次呼叫回傳 StatusResult 或 dict[pid->Status]

    def fetch_status(self, product_ids, area_ids):
        self.calls.append(list(product_ids))
        r = self.script.pop(0) if self.script else {}
        if isinstance(r, StatusResult):
            return r
        return StatusResult([ProductStatus(p, "a1", "s1", "e1", st) for p, st in r.items()])


class FakeNotifier:
    def __init__(self):
        self.sent = []
        self.fail = False

    def notify(self, event):
        if self.fail:
            raise RuntimeError("boom")
        self.sent.append(event)


def make(products=("p1",), event=EV, **settings):
    store = Store()
    for p in products:
        store.upsert_watch(Watch(p, event, "a1", "s1", "全票", "搖滾區", 6880))
    prov, notif = FakeProvider(), FakeNotifier()
    poller = Poller(store, prov, notif, Settings(jitter=0, **settings), rng=random.Random(1))
    return store, prov, notif, poller


BLOCKED = StatusResult([], blocked=True, ok=False, error="403")
FAILED = StatusResult([], ok=False, error="timeout")


# --- 4.1 ---
def test_one_request_per_event_and_release_notified_once():
    store, prov, notif, poller = make(("p1", "p2"))
    prov.script = [{"p1": S.SOLD_OUT, "p2": S.SOLD_OUT}, {"p1": S.AVAILABLE, "p2": S.SOLD_OUT}, {"p1": S.AVAILABLE, "p2": S.SOLD_OUT}]
    for t in (0, 100, 200):
        poller.run_due(t)
    assert all(c == ["p1", "p2"] for c in prov.calls) and len(prov.calls) == 3
    assert len(notif.sent) == 1
    assert "釋票" in format_event(notif.sent[0]) and "6880" in format_event(notif.sent[0])


def test_ended_product_not_polled():
    store, prov, notif, poller = make(("p1", "p2"))
    prov.script = [{"p1": S.ENDED, "p2": S.SOLD_OUT}, {"p2": S.SOLD_OUT}]
    poller.run_due(0)
    poller.run_due(100)
    assert prov.calls == [["p1", "p2"], ["p2"]]


# --- 4.2 ---
def test_failure_missing_unknown_keep_state_and_no_false_alarm():
    store, prov, notif, poller = make()
    prov.script = [{"p1": S.SOLD_OUT}, FAILED, {}, {"p1": S.UNKNOWN}, {"p1": S.SOLD_OUT}]
    for t in (0, 100, 200, 300, 400):
        poller.run_due(t)
    assert store.last_status("p1") is S.SOLD_OUT
    assert store.changes() == [] and notif.sent == []


# --- 4.3 ---
def test_interval_and_jitter():
    store, prov, notif, poller = make()
    prov.script = [{"p1": S.SOLD_OUT}] * 5
    assert poller.run_due(0) == [EV]
    assert poller.run_due(30) == []
    assert poller.run_due(60) == [EV]
    assert len(prov.calls) == 2
    store2, _, _, p2 = make()
    p2.settings = Settings(jitter=0.1)
    vals = {p2.interval_for(EV) for _ in range(20)}
    assert all(54 <= v <= 66 for v in vals) and len(vals) > 1


# --- 4.4 ---
def test_backoff_cap_disable_and_isolation():
    store, prov, notif, poller = make(max_blocked=5)
    store.upsert_watch(Watch("q1", EV2, "a1", "s1", "n", "z", 1))
    prov.script = []
    seq = []

    def fetch(product_ids, area_ids):
        prov.calls.append(list(product_ids))
        return BLOCKED if product_ids == ["p1"] else StatusResult([ProductStatus("q1", "a1", "s1", "e2", S.SOLD_OUT)])

    prov.fetch_status = fetch
    t = 0.0
    for _ in range(5):
        poller.run_due(t)
        seq.append(poller.next_due[EV] - t)
        t = poller.next_due[EV]
    assert seq == [120, 240, 480, 960, 1920]
    assert store.health(EV).disabled
    assert EV not in store.event_ids() and EV2 in store.event_ids()
    n = len(prov.calls)
    poller.run_due(t + 1)
    assert prov.calls[n:] == [["q1"]]


def test_backoff_capped_at_one_hour():
    store, prov, notif, poller = make(max_blocked=99)
    for _ in range(6):
        store.mark_failure(EV, True, 99)
    assert poller.interval_for(EV) == 3600


# --- 5.1 ---
def test_failed_delivery_retried_then_not_repeated():
    store, prov, notif, poller = make()
    prov.script = [{"p1": S.SOLD_OUT}, {"p1": S.AVAILABLE}, {"p1": S.AVAILABLE}, {"p1": S.AVAILABLE}]
    poller.run_due(0)
    notif.fail = True
    poller.run_due(100)
    assert notif.sent == [] and len(store.pending_events()) == 1
    notif.fail = False
    poller.run_due(200)
    assert len(notif.sent) == 1
    poller.run_due(300)
    assert len(notif.sent) == 1


def test_cooldown_suppresses_second_release():
    store, prov, notif, poller = make(cooldown_seconds=600)
    seq = [S.SOLD_OUT, S.AVAILABLE, S.SOLD_OUT, S.AVAILABLE, S.SOLD_OUT, S.AVAILABLE]
    prov.script = [{"p1": s} for s in seq]
    for i in range(6):
        poller.run_due(i * 60)
    assert len(notif.sent) == 1
    assert len(store.changes()) == 5
    assert store.pending_events() == []
    # cooldown 過後再次釋票會通知
    prov.script = [{"p1": S.SOLD_OUT}, {"p1": S.AVAILABLE}]
    poller.run_due(1000)
    poller.run_due(1060)
    assert len(notif.sent) == 2

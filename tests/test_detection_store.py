import pytest

from motix.detection.logic import EventKind
from motix.detection.store import Store, Watch
from motix.providers.models import Status as S


def watch(pid="p1", event="e" * 32):
    return Watch(pid, event, "a1", "s1", "全票", "搖滾區", 6880)


@pytest.fixture
def store():
    s = Store()
    s.upsert_watch(watch())
    return s


def test_unchanged_status_writes_nothing(store):
    assert store.observe("p1", S.SOLD_OUT, 1) is None
    assert store.observe("p1", S.SOLD_OUT, 2) is None
    assert store.changes() == []


def test_change_written_and_state_updated(store):
    store.observe("p1", S.SOLD_OUT, 1)
    cid = store.observe("p1", S.AVAILABLE, 2)
    assert cid is not None
    rows = store.changes()
    assert [(r["from_status"], r["to_status"]) for r in rows] == [("sold_out", "available")]
    assert store.last_status("p1") is S.AVAILABLE


def test_unknown_does_not_change_state(store):
    store.observe("p1", S.SOLD_OUT, 1)
    assert store.observe("p1", S.UNKNOWN, 2) is None
    assert store.last_status("p1") is S.SOLD_OUT


def test_state_survives_restart(tmp_path):
    path = str(tmp_path / "m.db")
    s = Store(path)
    s.upsert_watch(watch())
    s.observe("p1", S.SOLD_OUT, 1)
    s.close()
    s2 = Store(path)
    cid = s2.observe("p1", S.AVAILABLE, 2)
    assert cid is not None  # 不是首次觀察


def test_delivery_unique_per_change(store):
    store.observe("p1", S.SOLD_OUT, 1)
    cid = store.observe("p1", S.AVAILABLE, 2)
    assert store.record_delivery(cid, "delivered", 3) is True
    assert store.record_delivery(cid, "delivered", 4) is False


def test_pending_events_only_release_kinds_without_delivery(store):
    store.observe("p1", S.SOLD_OUT, 1)
    c1 = store.observe("p1", S.AVAILABLE, 2)
    store.observe("p1", S.SOLD_OUT, 3)  # available -> sold_out 不是事件
    pending = store.pending_events()
    assert [(e.change_id, e.kind) for e in pending] == [(c1, EventKind.RELEASE)]
    store.record_delivery(c1, "delivered", 5)
    assert store.pending_events() == []
    assert store.last_delivered_at("p1") == 5


def test_ended_product_leaves_active_set(store):
    store.observe("p1", S.SOLD_OUT, 1)
    assert store.event_ids() == ["e" * 32]
    store.observe("p1", S.ENDED, 2)
    assert store.active_watches("e" * 32) == []
    assert store.event_ids() == []


def test_health_counters(store):
    ev = "e" * 32
    h = store.mark_failure(ev, blocked=False, max_blocked=3)
    assert (h.consecutive_failures, h.blocked_count, h.disabled) == (1, 0, False)
    store.mark_failure(ev, blocked=True, max_blocked=3)
    h = store.mark_failure(ev, blocked=True, max_blocked=3)
    assert (h.consecutive_failures, h.blocked_count) == (3, 2)
    store.mark_success(ev, 100)
    h = store.health(ev)
    assert (h.consecutive_failures, h.blocked_count, h.last_success_at) == (0, 0, 100)

import pytest

from motix.detection.logic import Decision, EventKind, cooldown_elapsed, decide
from motix.providers.models import Status as S


def test_first_observation_only_baseline():
    assert decide(None, S.AVAILABLE) == Decision(update_state=True)
    assert decide(None, S.SOLD_OUT) == Decision(update_state=True)


def test_release():
    assert decide(S.SOLD_OUT, S.AVAILABLE) == Decision(True, True, EventKind.RELEASE)


def test_sale_start():
    assert decide(S.NOT_STARTED, S.AVAILABLE) == Decision(True, True, EventKind.SALE_START)


@pytest.mark.parametrize("last,new", [
    (S.AVAILABLE, S.SOLD_OUT), (S.SOLD_OUT, S.ENDED), (S.AVAILABLE, S.ENDED),
    (S.SOLD_OUT, S.NOT_STARTED),
])
def test_other_changes_recorded_without_event(last, new):
    assert decide(last, new) == Decision(True, True, None)


def test_same_status_nothing():
    assert decide(S.SOLD_OUT, S.SOLD_OUT) == Decision()


@pytest.mark.parametrize("last", [None, S.SOLD_OUT, S.AVAILABLE])
def test_unknown_never_updates(last):
    assert decide(last, S.UNKNOWN) == Decision()


def test_cooldown():
    assert cooldown_elapsed(None, 100, 600)
    assert not cooldown_elapsed(100, 699, 600)
    assert cooldown_elapsed(100, 700, 600)
    assert cooldown_elapsed(100, 150, 30)

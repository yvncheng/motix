import json
import logging

import httpx
import pytest

from motix.detection.logic import EventKind
from motix.detection.store import ReleaseEvent, Watch
from motix.line.client import (
    CredentialsError, Credentials, LineClient, LineNotifier, load_credentials, make_line_client,
)
from motix.line.errors import AuthError, QuotaError, TransientError
from motix.line.messages import change_retry_key

TOKEN = "SECRET-TOKEN-123"
USER = "U1234567890abcdef"


def event(change_id=1):
    return ReleaseEvent(change_id, EventKind.RELEASE, Watch("p1", "c" * 32, "a", "s", "全票", "搖滾區", 6880), 1796023740.0)


def notifier(handler):
    calls = []

    def wrapped(req):
        calls.append(req)
        return handler(req)

    client = LineClient(TOKEN, make_line_client(httpx.MockTransport(wrapped)))
    return LineNotifier(client, Credentials(TOKEN, USER, USER)), calls


# --- 2.1 ---
def test_request_format():
    n, calls = notifier(lambda r: httpx.Response(200, json={}))
    n.notify(event())
    req = calls[0]
    assert req.method == "POST" and str(req.url) == "https://api.line.me/v2/bot/message/push"
    assert req.headers["Authorization"] == f"Bearer {TOKEN}"
    assert req.headers["X-Line-Retry-Key"] == change_retry_key(1)
    body = json.loads(req.content)
    assert body["to"] == USER and body["messages"][0]["type"] == "text"
    assert "【釋票】" in body["messages"][0]["text"]


def test_retry_uses_same_key_and_different_events_differ():
    n, calls = notifier(lambda r: httpx.Response(200, json={}))
    n.notify(event(1))
    n.notify(event(1))
    n.notify(event(2))
    keys = [c.headers["X-Line-Retry-Key"] for c in calls]
    assert keys[0] == keys[1] != keys[2]


# --- 2.2 ---
@pytest.mark.parametrize("status,exc", [(500, TransientError), (401, AuthError), (403, AuthError), (429, QuotaError)])
def test_failures_raise_and_no_internal_retry(status, exc):
    n, calls = notifier(lambda r: httpx.Response(status, json={"message": "nope"}))
    with pytest.raises(exc):
        n.notify(event())
    assert len(calls) == 1


def test_network_error_is_transient():
    def boom(req):
        raise httpx.ConnectError("conn failed", request=req)

    n, _ = notifier(boom)
    with pytest.raises(TransientError):
        n.notify(event())


# --- 2.3 ---
def test_missing_credentials_named():
    with pytest.raises(CredentialsError) as e:
        load_credentials({})
    assert "MOTIX_LINE_TOKEN" in str(e.value) and "MOTIX_LINE_USER_ID" in str(e.value)


def test_credentials_admin_defaults_to_user():
    c = load_credentials({"MOTIX_LINE_TOKEN": "t", "MOTIX_LINE_USER_ID": "U1"})
    assert c.admin_id == "U1"
    c = load_credentials({"MOTIX_LINE_TOKEN": "t", "MOTIX_LINE_USER_ID": "U1", "MOTIX_LINE_ADMIN_ID": "U2"})
    assert c.admin_id == "U2"


def test_no_secrets_in_logs_or_errors(caplog):
    n, _ = notifier(lambda r: httpx.Response(401, json={"message": "Authentication failed"}))
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(AuthError) as e:
            n.notify(event())
    blob = caplog.text + str(e.value) + repr(Credentials(TOKEN, USER, USER))
    assert TOKEN not in blob and USER not in blob


def test_no_request_without_credentials():
    with pytest.raises(CredentialsError):
        load_credentials({"MOTIX_LINE_TOKEN": "t"})

import json
from pathlib import Path

import httpx

from motix.detection.cli import main, setup
from motix.detection.config import parse_config
from motix.detection.poller import Poller
from motix.detection.store import Store
from motix.line.client import Credentials, LineClient, LineNotifier, make_line_client
from motix.providers.ticketplus import TicketPlusProvider, make_client

FIX = Path(__file__).parent / "fixtures"
HEX = "c28f10dad8b2acf1de5e6aff4051a269"
PID = "p000019937"
ENV = {"MOTIX_LINE_TOKEN": "tok", "MOTIX_LINE_USER_ID": "Uuser"}


# --- 4.1 ---
def test_test_line_without_credentials_exits_2(capsys):
    assert main(["--test-line"], env={}) == 2
    assert "MOTIX_LINE_TOKEN" in capsys.readouterr().err


def test_line_flag_without_credentials_exits_2(tmp_path, capsys):
    cfg = tmp_path / "w.toml"
    cfg.write_text(f'[[events]]\nurl = "https://ticketplus.com.tw/activity/{HEX}"\nproducts = ["{PID}"]\n', encoding="utf-8")
    assert main(["--config", str(cfg), "--line"], env={}) == 2


def test_test_line_success_and_failure():
    sent = []

    def ok(req):
        sent.append(json.loads(req.content))
        return httpx.Response(200, json={})

    assert main(["--test-line"], env=ENV, line_transport=httpx.MockTransport(ok)) == 0
    assert sent[0]["to"] == "Uuser" and "測試" in sent[0]["messages"][0]["text"]
    bad = httpx.MockTransport(lambda r: httpx.Response(401, json={"message": "bad"}))
    assert main(["--test-line"], env=ENV, line_transport=bad) == 1


# --- 4.2 ---
def test_end_to_end_line_release_sent_once_with_stable_retry_key():
    status = json.loads((FIX / "status.json").read_text(encoding="utf-8"))
    item = next(i for i in status["result"]["product"] if i["id"] == PID)
    seq = iter(["soldout", "onsale", "onsale", "onsale", "onsale"])
    state = {"probed": False}

    def ticketplus(req: httpx.Request):
        if "getS3" in req.url.path:
            name = req.url.params["path"].rsplit("/", 1)[1]
            return httpx.Response(200, json=json.loads((FIX / name).read_text(encoding="utf-8")))
        if "eventId" in req.url.query.decode():
            return httpx.Response(200, json={"errCode": "00", "result": {"event": [{"id": "e000001604"}]}})
        st = "soldout" if not state["probed"] else next(seq)
        state["probed"] = True
        return httpx.Response(200, json={"errCode": "00", "result": {"product": [{**item, "status": st}], "ticketArea": []}})

    line_calls = []
    fail_first = {"n": 1}

    def line(req: httpx.Request):
        line_calls.append(req)
        if fail_first["n"]:
            fail_first["n"] -= 1
            return httpx.Response(503, json={})
        return httpx.Response(200, json={})

    provider = TicketPlusProvider(make_client(httpx.MockTransport(ticketplus)))
    store = Store()
    cfg = parse_config(f'[[events]]\nurl = "https://ticketplus.com.tw/activity/{HEX}"\nproducts = ["{PID}"]\n')
    assert setup(cfg, store, provider) == 1
    client = LineClient("tok", make_line_client(httpx.MockTransport(line)))
    notifier = LineNotifier(client, Credentials("tok", "Uuser", "Uuser"))
    poller = Poller(store, provider, notifier, cfg.settings)
    for i in range(5):
        poller.run_due(i * 1000.0)

    assert len(line_calls) == 2  # 第一次 503，重送成功，之後不再送
    assert line_calls[0].headers["X-Line-Retry-Key"] == line_calls[1].headers["X-Line-Retry-Key"]
    assert "【釋票】" in json.loads(line_calls[1].content)["messages"][0]["text"]
    assert store.pending_events() == []

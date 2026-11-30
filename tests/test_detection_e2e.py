import json
from pathlib import Path

import httpx

from motix.detection.cli import main, setup
from motix.detection.config import parse_config
from motix.detection.poller import Poller
from motix.detection.store import Store
from motix.providers.ticketplus import TicketPlusProvider, make_client

FIX = Path(__file__).parent / "fixtures"
HEX = "c28f10dad8b2acf1de5e6aff4051a269"
PID = "p000019937"


def test_end_to_end_synthetic_sequence_delivers_once():
    status = json.loads((FIX / "status.json").read_text(encoding="utf-8"))
    item = next(i for i in status["result"]["product"] if i["id"] == PID)
    seq = iter(["soldout", "soldout", "onsale", "onsale", "onsale"])
    cur = {}

    def handler(req: httpx.Request):
        if "getS3" in req.url.path:
            return httpx.Response(200, json=json.loads((FIX / req.url.params["path"].rsplit("/", 1)[1]).read_text(encoding="utf-8")))
        if "eventId" in req.url.query.decode():
            return httpx.Response(200, json={"errCode": "00", "result": {"event": [{"id": "e000001604"}]}})
        if "setup" not in cur:
            cur["setup"] = True
            st = "soldout"  # 登記時的探測請求，不消耗序列
        else:
            st = next(seq)
        body = {"errCode": "00", "result": {"product": [{**item, "status": st}], "ticketArea": []}}
        return httpx.Response(200, json=body)

    provider = TicketPlusProvider(make_client(httpx.MockTransport(handler)))
    store = Store()
    cfg = parse_config(f'[[events]]\nurl = "https://ticketplus.com.tw/activity/{HEX}"\nproducts = ["{PID}"]\n')
    assert setup(cfg, store, provider) == 1

    sent = []

    class N:
        def notify(self, e):
            sent.append(e)

    poller = Poller(store, provider, N(), cfg.settings)
    for i in range(5):
        poller.run_due(i * 1000.0)
    assert len(sent) == 1 and sent[0].watch.product_id == PID


def test_cli_bad_config_exit_code(tmp_path, capsys):
    p = tmp_path / "bad.toml"
    p.write_text("", encoding="utf-8")
    assert main(["--config", str(p), "--db", str(tmp_path / "x.db")]) == 2

import io
import json
import random
from pathlib import Path

import httpx
import pytest

from motix.probe.cli import main, parse_duration
from motix.probe.records import RecordWriter, read_records
from motix.probe.report import (
    FAIL, PASS, SUSPICIOUS, Thresholds, compare, percentile, report_files, summarize,
)
from motix.probe.runner import ProbeConfigError, run_probe
from motix.providers.ticketplus import TicketPlusProvider, make_client

FIX = Path(__file__).parent / "fixtures"
HEX = "c28f10dad8b2acf1de5e6aff4051a269"
PID = "p000019937"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


class Env:
    """可控的假傳輸、時鐘與睡眠。"""

    def __init__(self, status_plan):
        self.plan = list(status_plan)  # 每個票況請求的回應：int 狀態碼或 "err"
        self.status_calls = 0
        self.other_hosts = []
        self.now = 0.0
        self.sleeps = []

    def handler(self, request):
        if request.url.host != "apis.ticketplus.com.tw":
            self.other_hosts.append(request.url.host)
            return httpx.Response(200, text="203.0.113.9")
        if "getS3" in request.url.path:
            return httpx.Response(200, json=load(request.url.params["path"].rsplit("/", 1)[1]))
        self.status_calls += 1
        step = self.plan[min(self.status_calls - 1, len(self.plan) - 1)]
        if step == "err":
            raise httpx.ConnectTimeout("t")
        if step == 200:
            return httpx.Response(200, json=load("status.json"), headers={"X-Cache": "HIT"})
        return httpx.Response(step)

    def clock(self):
        return self.now

    def sleep(self, s):
        self.sleeps.append(s)
        self.now += s

    def make_provider(self, obs):
        return TicketPlusProvider(make_client(httpx.MockTransport(self.handler)), observer=obs)


def run(env, **kw):
    buf = io.StringIO()
    args = dict(event_hex_id=HEX, product_ids=[PID], label="t", duration=600, interval=60,
                clock=env.clock, sleep=env.sleep, rng=random.Random(1))
    args.update(kw)
    reason = run_probe(env.make_provider, RecordWriter(buf), **args)
    return reason, [json.loads(line) for line in buf.getvalue().splitlines()]


def test_one_request_per_interval_with_jitter_and_no_body():
    env = Env([200])
    reason, recs = run(env)
    assert reason == "completed"
    assert env.status_calls == len([r for r in recs if r["type"] == "request"]) == len(env.sleeps) >= 9
    assert all(54 <= s <= 66 for s in env.sleeps[:-1])
    assert "result" not in json.dumps(recs)
    assert recs[0]["type"] == "start" and recs[0]["label"] == "t" and recs[-1]["type"] == "end"
    assert recs[1]["status_code"] == 200 and recs[1]["headers"] == {"x-cache": "HIT"}


def test_rejects_interval_below_floor():
    with pytest.raises(ProbeConfigError):
        run(Env([200]), interval=10)


def test_aborts_after_consecutive_blocked():
    env = Env([200, 429, 403, 429, 200])
    reason, recs = run(env)
    assert reason == "aborted_blocked" and env.status_calls == 4
    assert recs[-1]["reason"] == "aborted_blocked"
    assert [r["blocked"] for r in recs if r["type"] == "request"] == [False, True, True, True]


def test_recovery_resets_counter():
    env = Env([429, 429, 200, 429, 429, 200])
    reason, _ = run(env, duration=360)
    assert reason == "completed"


def test_network_error_not_blocked():
    _, recs = run(Env(["err"]), duration=120)
    r = recs[1]
    assert r["status_code"] is None and r["error_type"] == "ConnectTimeout"
    assert not r["blocked"] and not r["success"]


def test_interrupt_keeps_records_and_writes_end():
    env = Env([200])
    calls = {"n": 0}

    def sleep(s):
        calls["n"] += 1
        if calls["n"] == 3:
            raise KeyboardInterrupt
        env.sleep(s)

    reason, recs = run(env, sleep=sleep)
    assert reason == "interrupted"
    assert len([r for r in recs if r["type"] == "request"]) == 3
    assert recs[-1]["reason"] == "interrupted"


def test_no_third_party_request_by_default(tmp_path):
    env = Env([200])
    run(env)
    assert env.other_hosts == []


def test_report_verdicts_and_percentiles():
    def recs(flags, reason="completed"):
        out = [{"type": "start", "label": "x"}]
        for i, (ok, blocked) in enumerate(flags):
            out.append({"type": "request", "ts": f"t{i}", "success": ok, "blocked": blocked,
                        "status_code": 200 if ok else 429, "elapsed_ms": float(i + 1), "headers": {}})
        out.append({"type": "end", "reason": reason})
        return out

    assert summarize(recs([(True, False)] * 100))["verdict"] == PASS
    s = summarize(recs([(True, False)] * 99 + [(False, True)] * 1))
    assert s["verdict"] == SUSPICIOUS and s["blocked_at"] == ["t99"]
    assert summarize(recs([(True, False)] * 5 + [(False, True)] * 3, "aborted_blocked"))["verdict"] == FAIL
    assert summarize(recs([(True, False)] * 90 + [(False, False)] * 10))["verdict"] == FAIL
    assert summarize(recs([(True, False)] * 97 + [(False, False)] * 3))["verdict"] == SUSPICIOUS
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10
    assert Thresholds().env_diff_points == 5.0


def test_compare_flags_environment_gap():
    local = {"label": "local", "success_rate": 1.0}
    cloud = {"label": "azure", "success_rate": 0.9}
    assert "環境差異" in compare([local, cloud])[0]
    assert compare([local, {"label": "ok", "success_rate": 0.98}]) == []


def test_end_to_end_via_cli(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr('time.sleep', lambda s: None)
    cfg = tmp_path / "w.toml"
    cfg.write_text(f'[[events]]\nurl = "https://ticketplus.com.tw/activity/{HEX}"\nproducts = ["{PID}"]\n',
                   encoding="utf-8")
    out = tmp_path / "p.jsonl"
    env = Env([429])
    code = main(["run", "--config", str(cfg), "--label", "L", "--out", str(out), "--duration", "1h"],
                transport=httpx.MockTransport(env.handler))
    assert code == 3
    recs = read_records(str(out))
    assert recs[-1]["reason"] == "aborted_blocked"
    assert main(["report", str(out)]) == 0
    assert FAIL in capsys.readouterr().out
    assert "失敗" in report_files([str(out)])


def test_cli_argument_errors(tmp_path):
    cfg = tmp_path / "w.toml"
    cfg.write_text("", encoding="utf-8")
    assert main(["run", "--config", str(cfg), "--label", "x", "--interval", "5"]) == 2
    assert main(["run", "--config", str(cfg), "--label", "x"]) == 2
    assert main(["report", str(tmp_path / "missing.jsonl")]) == 2
    assert parse_duration("24h") == 86400 and parse_duration("90") == 90

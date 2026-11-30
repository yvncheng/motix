"""python -m motix.probe run|report"""
import argparse
import re
import sys

import httpx

from motix.detection.config import ConfigError, load_config
from motix.probe.records import RecordWriter
from motix.probe.report import report_files
from motix.probe.runner import ProbeConfigError, run_probe, validate_interval
from motix.providers.ticketplus import TicketPlusProvider, make_client

_UNITS = {"s": 1, "m": 60, "h": 3600}


def parse_duration(text: str) -> float:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smh]?)", text.strip())
    if not m:
        raise argparse.ArgumentTypeError(f"無效的時長: {text}（例如 24h、30m、90s）")
    return float(m.group(1)) * _UNITS[m.group(2) or "s"]


def fetch_egress_ip(url: str, transport=None) -> str | None:
    try:
        with make_client(transport) as c:
            return c.get(url).text.strip()[:64]
    except httpx.HTTPError:
        return None


def main(argv=None, transport=None) -> int:
    ap = argparse.ArgumentParser(prog="motix.probe")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="執行探測")
    run.add_argument("--config", required=True)
    run.add_argument("--label", required=True)
    run.add_argument("--duration", type=parse_duration, default=parse_duration("24h"))
    run.add_argument("--interval", type=float, default=60.0)
    run.add_argument("--max-blocked", type=int, default=3)
    run.add_argument("--out")
    run.add_argument("--egress-ip-url")
    rep = sub.add_parser("report", help="彙整結果檔")
    rep.add_argument("files", nargs="+")
    args = ap.parse_args(argv)

    if args.cmd == "report":
        try:
            print(report_files(args.files))
        except (OSError, ValueError) as e:
            print(f"讀取結果檔失敗: {e}", file=sys.stderr)
            return 2
        return 0

    try:
        validate_interval(args.interval)
        config = load_config(args.config)
    except (ProbeConfigError, ConfigError, OSError) as e:
        print(f"參數錯誤: {e}", file=sys.stderr)
        return 2
    ev = config.events[0]
    egress = fetch_egress_ip(args.egress_ip_url, transport) if args.egress_ip_url else None

    fp = open(args.out, "a", encoding="utf-8") if args.out else sys.stdout
    try:
        reason = run_probe(
            lambda obs: TicketPlusProvider(make_client(transport), observer=obs),
            RecordWriter(fp),
            event_hex_id=ev.event_hex_id, product_ids=ev.products, label=args.label,
            duration=args.duration, interval=args.interval, max_blocked=args.max_blocked,
            egress_ip=egress,
        )
    finally:
        if args.out:
            fp.close()
    print(f"探測結束: {reason}", file=sys.stderr)
    return {"completed": 0, "interrupted": 0, "aborted_blocked": 3, "setup_failed": 1}[reason]

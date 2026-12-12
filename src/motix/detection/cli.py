"""python -m motix --config watches.toml --db motix.db"""
import argparse
import logging
import os
import sys
import time

from motix.detection.config import ConfigError, load_config
from motix.detection.notifier import LogNotifier
from motix.detection.poller import Poller
from motix.detection.register import register_event
from motix.detection.store import Store
from motix.line.alerts import LineAlerter
from motix.line.client import (
    CredentialsError, LineClient, LineNotifier, load_credentials, make_line_client,
)
from motix.line.errors import LineError
from motix.line.messages import retry_key
from motix.providers.ticketplus import TicketPlusProvider, make_client

log = logging.getLogger("motix")


def setup(config, store: Store, provider) -> int:
    """登記所有活動，回傳成功登記的票種數。"""
    configured = {p for ev in config.events for p in ev.products}
    for pid in store.disable_watches_except(configured):
        log.info("票種 %s 已不在設定檔中，停止追蹤", pid)
    total = 0
    for ev in config.events:
        reg = register_event(store, provider, ev)
        if reg.reenabled:
            log.warning("活動 %s 先前被自動停用，已恢復輪詢", ev.url)
        for pid, why in reg.rejected.items():
            log.error("票種 %s 被拒絕: %s", pid, why)
        if reg.event_error:
            log.error("活動 %s 未登記: %s", ev.url, reg.event_error)
        for w in reg.registered:
            log.info("追蹤 %s %s NT$%s (%s)", w.area_name, w.name, w.price, w.product_id)
        total += len(reg.registered)
    return total


def run_test_line(env, transport=None) -> int:
    creds = load_credentials(env)
    client = LineClient(creds.token, make_line_client(transport))
    try:
        client.push(creds.user_id, "【測試】MOTIX LINE 通知設定正常", retry_key(f"test:{time.time()}"))
    except LineError as e:
        print(f"測試訊息失敗 ({type(e).__name__}): {e}", file=sys.stderr)
        return 1
    print("測試訊息已送出")
    return 0


def main(argv=None, env=None, line_transport=None) -> int:
    ap = argparse.ArgumentParser(prog="motix")
    ap.add_argument("--config")
    ap.add_argument("--db", default="motix.db")
    ap.add_argument("--line", action="store_true", help="以 LINE 推播通知與告警")
    ap.add_argument("--test-line", action="store_true", help="送出測試訊息後結束")
    args = ap.parse_args(argv)
    env = os.environ if env is None else env
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.test_line:
        try:
            return run_test_line(env, line_transport)
        except CredentialsError as e:
            print(f"設定錯誤: {e}", file=sys.stderr)
            return 2
    if not args.config:
        ap.error("需要 --config")

    creds = None
    if args.line:
        try:
            creds = load_credentials(env)
        except CredentialsError as e:
            print(f"設定錯誤: {e}", file=sys.stderr)
            return 2
    try:
        config = load_config(args.config)
    except (ConfigError, OSError) as e:
        print(f"設定錯誤: {e}", file=sys.stderr)
        return 2

    store = Store(args.db)
    provider = TicketPlusProvider(make_client())
    if setup(config, store, provider) == 0:
        print("沒有任何可追蹤的票種，結束", file=sys.stderr)
        return 1
    notifier, alerter = LogNotifier(), None
    if creds:
        client = LineClient(creds.token, make_line_client(line_transport))
        notifier = LineNotifier(client, creds)
        alerter = LineAlerter(client, creds.admin_id, store)
    Poller(store, provider, notifier, config.settings, alerter=alerter).run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


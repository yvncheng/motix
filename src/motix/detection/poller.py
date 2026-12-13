"""輪詢：單輪處理、排程、退避與停用。"""
import logging
import random
import time
from datetime import datetime, timedelta, timezone

from motix.detection.alerting import Alerter, NullAlerter
from motix.detection.config import Settings
from motix.detection.logic import cooldown_elapsed
from motix.detection.notifier import DeliveryUnavailable, Notifier
from motix.detection.store import Store
from motix.providers.models import Status

TAIPEI = timezone(timedelta(hours=8))

log = logging.getLogger("motix.poller")


class Poller:
    def __init__(self, store: Store, provider, notifier: Notifier, settings: Settings | None = None,
                 clock=time.time, rng: random.Random | None = None, alerter: Alerter | None = None):
        self.store = store
        self.provider = provider
        self.notifier = notifier
        self.alerter = alerter or NullAlerter()
        self._delivery_failures = 0
        self._delivery_paused_until = 0.0
        self._delivery_pauses = 0
        self._anomaly_polls: dict[str, int] = {}
        self._heartbeat_day: str | None = None
        self.settings = settings or Settings()
        self.clock = clock
        self.rng = rng or random.Random()
        self.next_due: dict[str, float] = {}

    # --- 單輪 ---
    def poll_event(self, event_hex_id: str, now: float) -> None:
        watches = self.store.active_watches(event_hex_id)
        if not watches:
            return
        product_ids = [w.product_id for w in watches]
        area_ids = list(dict.fromkeys(w.area_id for w in watches if w.area_id))
        result = self.provider.fetch_status(product_ids, area_ids)

        if not result.ok:
            h = self.store.mark_failure(event_hex_id, result.blocked, self.settings.max_blocked)
            log.warning("活動 %s 輪詢失敗 (blocked=%s): %s", event_hex_id, result.blocked, result.error)
            if h.disabled:
                log.error("活動 %s 連續被限流 %d 次，已自動停用", event_hex_id, h.blocked_count)
                self.alerter.event_disabled(event_hex_id, h.blocked_count, now)
            elif h.consecutive_failures >= self.settings.alert_after_failures:
                self.alerter.event_failing(event_hex_id, h.consecutive_failures, now)
            return

        self.store.mark_success(event_hex_id, now)
        self.alerter.event_recovered(event_hex_id)
        by_id = {i.product_id: i for i in result.items}
        anomalies = []
        for w in watches:
            item = by_id.get(w.product_id)
            if item is None:
                log.warning("回應缺少票種 %s，保留原狀態", w.product_id)
                anomalies.append(f"缺少票種 {w.product_id}")
                continue
            if item.status is Status.UNKNOWN:
                log.warning("票種 %s 的狀態 %r 無法辨識，保留原狀態", w.product_id, item.raw_status)
                anomalies.append(f"票種 {w.product_id} 狀態「{item.raw_status}」無法辨識")
            self.store.observe(w.product_id, item.status, now)
        self._check_anomalies(event_hex_id, anomalies, now)

    def _check_anomalies(self, event_hex_id: str, anomalies: list[str], now: float) -> None:
        """回應缺少票種或狀態無法辨識時，偵測其實已經失效；連續達門檻就告警，不要默默漏報。"""
        if not anomalies:
            self._anomaly_polls.pop(event_hex_id, None)
            self.alerter.anomaly_recovered(event_hex_id)
            return
        n = self._anomaly_polls[event_hex_id] = self._anomaly_polls.get(event_hex_id, 0) + 1
        if n >= self.settings.alert_after_failures:
            detail = "；".join(anomalies[:3])
            if len(anomalies) > 3:
                detail += f" 等 {len(anomalies)} 項"
            self.alerter.event_anomaly(event_hex_id, detail, n, now)

    def dispatch(self, now: float) -> None:
        if now < self._delivery_paused_until:
            return
        for ev in self.store.pending_events():
            if now - ev.detected_at > self.settings.max_event_age_seconds:
                log.warning("通知已過期，不再補發 change=%s", ev.change_id)
                self.store.record_delivery(ev.change_id, "expired", now)
                continue
            last = self.store.last_delivered_at(ev.watch.product_id)
            if not cooldown_elapsed(last, now, self.settings.cooldown_seconds):
                self.store.record_delivery(ev.change_id, "suppressed", now)
                continue
            try:
                self.notifier.notify(ev)
            except DeliveryUnavailable as e:
                # 憑證、額度或設定問題：後面的通知也一定失敗，暫停交付並逐步拉長間隔
                self._delivery_pauses += 1
                pause = min(self.settings.interval_seconds * 2 ** (self._delivery_pauses - 1),
                            max(self.settings.max_backoff_seconds, self.settings.interval_seconds))
                self._delivery_paused_until = now + pause
                log.error("交付暫停 %.0f 秒 (%s)，保留待重送 change=%s", pause, type(e).__name__, ev.change_id)
                self._delivery_failed(now)
                return
            except Exception:
                log.exception("交付失敗，保留待重送 change=%s", ev.change_id)
                self._delivery_failed(now)
                continue
            self._delivery_failures = 0
            self._delivery_pauses = 0
            self.alerter.delivery_recovered()
            self.store.record_delivery(ev.change_id, "delivered", now)

    def _delivery_failed(self, now: float) -> None:
        self._delivery_failures += 1
        if self._delivery_failures >= self.settings.alert_after_failures:
            self.alerter.delivery_failing(self._delivery_failures, now)

    # --- 排程 ---
    def interval_for(self, event_hex_id: str) -> float:
        s = self.settings
        base = s.interval_seconds * (2 ** self.store.health(event_hex_id).blocked_count)
        base = min(base, max(s.max_backoff_seconds, s.interval_seconds))
        return base * (1 + self.rng.uniform(-s.jitter, s.jitter))

    def run_due(self, now: float) -> list[str]:
        polled = []
        for ev in self.store.event_ids():
            if self.next_due.get(ev, 0) > now:
                continue
            try:
                self.poll_event(ev, now)
            except Exception:
                log.exception("活動 %s 輪詢發生未預期錯誤", ev)
                self.store.mark_failure(ev, False, self.settings.max_blocked)
            polled.append(ev)
            self.next_due[ev] = now + self.interval_for(ev)
        self.dispatch(now)
        self._maybe_heartbeat(now)
        return polled

    def _maybe_heartbeat(self, now: float) -> None:
        day = datetime.fromtimestamp(now, TAIPEI).strftime("%Y-%m-%d")
        if day == self._heartbeat_day:
            return
        self._heartbeat_day = day
        self.alerter.heartbeat(self.store.summary(), now)

    def seconds_until_next(self, now: float) -> float:
        dues = [self.next_due.get(ev, 0) for ev in self.store.event_ids()]
        return max(0.0, min(dues) - now) if dues else self.settings.interval_seconds

    def run_forever(self) -> None:
        try:
            while True:
                self.run_due(self.clock())
                time.sleep(min(self.seconds_until_next(self.clock()), self.settings.interval_seconds))
        except KeyboardInterrupt:
            log.info("收到中斷，結束")

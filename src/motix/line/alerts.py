"""管理者告警與每日心跳。告警失敗只記錄 log，不遞迴。"""
import logging

from motix.detection.alerting import anomaly_alert_key, disabled_alert_key
from motix.detection.store import Store
from motix.line.client import LineClient, mask
from motix.line.errors import LineError
from motix.line.messages import retry_key, taipei_time

log = logging.getLogger("motix.alert")


class LineAlerter:
    def __init__(self, client: LineClient, admin_id: str, store: Store):
        self.client = client
        self.admin_id = admin_id
        self.store = store

    def _send(self, key: str, text: str, now: float) -> bool:
        if self.store.alert_sent(key):
            return False
        try:
            self.client.push(self.admin_id, text, retry_key(f"alert:{key}"))
        except LineError as e:
            log.error("告警推播失敗 (%s) to=%s: %s", type(e).__name__, mask(self.admin_id), e)
            return False
        self.store.mark_alert(key, now)
        return True

    def event_disabled(self, event_hex_id, blocked_count, now):
        self._send(disabled_alert_key(event_hex_id),
                   f"【告警】活動 {event_hex_id} 連續被限流 {blocked_count} 次，已自動停用。", now)

    def event_failing(self, event_hex_id, failures, now):
        self._send(f"failing:{event_hex_id}",
                   f"【告警】活動 {event_hex_id} 連續請求失敗 {failures} 次。", now)

    def event_recovered(self, event_hex_id):
        self.store.clear_alert(f"failing:{event_hex_id}")

    def event_anomaly(self, event_hex_id, detail, polls, now):
        self._send(anomaly_alert_key(event_hex_id),
                   f"【告警】活動 {event_hex_id} 連續 {polls} 次回應異常：{detail}。"
                   "平台可能改版，這些票種目前偵測不到釋票。", now)

    def anomaly_recovered(self, event_hex_id):
        self.store.clear_alert(anomaly_alert_key(event_hex_id))

    def delivery_failing(self, failures, now):
        self._send("delivery", f"【告警】通知推播連續失敗 {failures} 次，請檢查 LINE 設定與額度。", now)

    def delivery_recovered(self):
        self.store.clear_alert("delivery")

    def heartbeat(self, summary, now):
        day = taipei_time(now).strftime("%Y-%m-%d")
        last = summary.get("last_success_at")
        last_txt = taipei_time(last).strftime("%m-%d %H:%M") if last else "尚無"
        text = (f"【心跳】{day} 運作中\n追蹤票種 {summary['watches']} 個\n"
                f"最近成功輪詢 {last_txt}\n停用活動 {summary['disabled_events']} 個")
        self._send(f"heartbeat:{day}", text, now)

"""以 Provider 目錄驗證設定並登記 watches。"""
from dataclasses import dataclass, field

from motix.detection.alerting import disabled_alert_key
from motix.detection.config import EventConfig
from motix.detection.store import Store, Watch
from motix.providers.ticketplus import ProviderError


@dataclass
class Registration:
    registered: list[Watch] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)  # product_id -> 原因
    event_error: str | None = None
    reenabled: bool = False  # 原本被自動停用，這次登記成功後恢復


def register_event(store: Store, provider, ev: EventConfig) -> Registration:
    reg = Registration()
    try:
        catalog = provider.fetch_catalog(ev.event_hex_id)
    except ProviderError as e:
        reg.event_error = f"取得活動目錄失敗: {e}"
        return reg

    valid = []
    for pid in ev.products:
        if catalog.product(pid) is None:
            reg.rejected[pid] = "活動目錄中找不到此票種"
        else:
            valid.append(pid)
    if not valid:
        return reg

    # 明碼 eventId 只出現在即時狀態回應中，需先取得才能查抽選旗標
    first = catalog.product(valid[0])
    probe = provider.fetch_status(valid[:1], [first["ticketAreaId"]])
    plain_id = next((i.event_id for i in probe.items if i.event_id), None)
    if not probe.ok or plain_id is None:
        reg.event_error = f"無法取得活動明碼 ID: {probe.error or '回應無 eventId'}"
        return reg
    try:
        lottery = provider.is_lottery(plain_id)
    except ProviderError as e:
        reg.event_error = f"無法確認活動是否為抽選: {e}"
        return reg
    if lottery:
        reg.event_error = "此活動為抽選制，不支援釋票偵測"
        return reg

    for pid in valid:
        p = catalog.product(pid)
        area = catalog.area_of(pid) or {}
        w = Watch(pid, ev.event_hex_id, p.get("ticketAreaId"), p.get("sessionId"),
                  p.get("name"), area.get("name"), p.get("price"))
        store.upsert_watch(w)
        reg.registered.append(w)
    # 剛才的票況請求成功，代表目前沒有被限流；重啟即視為要恢復輪詢
    reg.reenabled = store.reenable_event(ev.event_hex_id)
    store.clear_alert(disabled_alert_key(ev.event_hex_id))
    return reg

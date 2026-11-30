# Design

## Context

依賴 `ticketplus-provider` 的介面：`fetch_catalog`、`fetch_status`、`is_lottery`，狀態已正規化為 `available / sold_out / not_started / ended / unknown`。實測票況回應無 `count`，且尚無 `onsale` 樣本，因此偵測邏輯只依賴正規化狀態。動機見 proposal.md。

## Goals / Non-Goals

**Goals:**
- 單程序、單機即可長時間運作的 poller。
- 判定邏輯為純函式，可用狀態序列離線測試。

**Non-Goals:**
- 不做 LINE 推播與通知內容（`line-notification`）。
- 不做網頁介面、多使用者、雲端部署（`cloud-ip-spike`）。
- 不做票區層級過濾。

## Decisions

1. **儲存採 SQLite**：標準庫 `sqlite3`，免額外服務，支援重啟後延續與 `UNIQUE` 約束。
   - 替代方案：JSON 檔，缺少原子性與唯一約束，不採用。
2. **資料表**：`watches(product_id PK, event_hex_id, area_id, session_id, name, price, enabled)`、`product_state(product_id PK, last_status, updated_at)`、`status_changes(id PK, product_id, from_status, to_status, detected_at)`、`deliveries(change_id UNIQUE, delivered_at)`、`event_health(event_hex_id PK, last_success_at, consecutive_failures, blocked_count, disabled)`。
3. **判定為純函式**：`decide(last_status, new_status) -> change | None` 與 `is_release(from, to)`；與 I/O 分離。
4. **首次觀察**：`product_state` 無資料即視為基準，不產生事件。
5. **失敗不更新狀態**：只有成功且狀態非 `unknown` 才更新 `last_status`。
6. **cooldown 預設 10 分鐘**：依 `deliveries` 中同票種最近一次交付時間判斷；可設定。
7. **輪詢排程**：單一迴圈，各活動維護 `next_due`；基礎間隔 60 秒加 ±10% jitter；blocked 時間隔加倍，上限 1 小時；連續 5 次（可設定）停用。
8. **事件交付介面**：`Notifier.notify(event)`，POC 先提供記錄 log 的實作，`line-notification` 提供 LINE 實作。事件在寫入 `status_changes` 的同一交易內建立，交付成功後才寫 `deliveries`，失敗可重送。
9. **設定檔採 TOML**：標準庫 `tomllib` 可讀；每個活動列出網址與 `productId`。

## Risks / Trade-offs

- [1 分鐘間隔會漏掉數秒內被搶光的票] → POC 接受，於告警與文件註明；縮短間隔會增加對方負載，與友善原則衝突。
- [尚無 `onsale` 樣本，狀態對應未經實測] → 以錄製樣本與合成序列測試，第一次真實釋票時補樣本。
- [程序掛掉無人知曉] → 記錄健康狀態，由 `line-notification` 負責心跳與告警。
- [cooldown 可能壓掉第二次真實釋票] → 預設保守、可設定；`status_changes` 仍完整記錄。
- [被限流退避後延遲增加] → 接受，優先保護帳號 IP 不被封鎖。

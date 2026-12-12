# Proposal

## Why

POC 的偵測與通知流程已可運作，但有四個情況會造成漏報或誤報，且不會有任何告警：

1. 從 `watches.toml` 移除的票種仍留在資料庫中被輪詢與通知。
2. 活動被自動停用後，重啟也不會恢復，只能手動修改 SQLite。
3. 平台若改了狀態字串或回應少了票種，會被當成 `unknown` 默默忽略，偵測實際上已失效。
4. LINE 推播遇到憑證無效、額度用完等不會自行恢復的錯誤時每輪都重試；停機很久後重啟會補發早已無用的舊通知。另外，不需交付的狀態變化會一直留在待交付查詢中。

## What Changes

- 啟動時以設定檔為準：不在設定檔中的票種停止追蹤，也不再交付它們尚未送出的事件；重新加回設定即恢復。
- 活動重新登記成功（目錄與票況請求都成功）時解除自動停用並清除限流計數，之後再被停用會再次告警。
- 回應缺少被追蹤票種或狀態無法辨識時，連續達 `alert_after_failures` 次即告警管理者，訊息含平台原始狀態字串；恢復正常後解除，可再次告警。
- 交付遇到 `DeliveryUnavailable`（LINE 401／403／429／其他 4xx）時暫停交付並指數拉長暫停時間（上限 `max_backoff_seconds`），網路錯誤與 5xx 照舊每輪重試。
- 超過 `max_event_age_seconds`（預設 1800 秒）仍未送出的事件記為 `expired`，不再補發。
- 待交付查詢只列出釋票與開賣事件。

## Capabilities

### Modified Capabilities
- `release-detection`: 設定同步、停用恢復、回應異常告警、交付暫停與事件過期。
- `line-notification`: 新增「回應異常」管理者告警；區分需暫停交付的錯誤。

## Impact

- 不改資料表結構；`deliveries.outcome` 新增 `expired`。
- 新設定 `max_event_age_seconds`（選填）。
- 對 Ticket Plus 的請求量不變。

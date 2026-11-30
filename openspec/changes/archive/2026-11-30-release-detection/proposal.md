# Proposal

## Why

有了 `ticketplus-provider` 之後，系統仍需要持續輪詢被追蹤的票種、記錄狀態變化，並準確判定「釋票」與「開賣」事件，才能交給通知。這是 POC-A 的核心：在低頻、友善的前提下，不漏報也不誤報。

## What Changes

- 新增 Watch 設定載入：以設定檔列出活動網址與要追蹤的票種（`productId`），載入時以票區分組顯示並拒絕抽選活動。
- 新增 poller：每分鐘（含 jitter）對每個活動以一次請求取得被追蹤票種的狀態。
- 新增狀態儲存（SQLite）：保存每個票種的 `last_status`，僅在狀態變化時寫入 `status_changes`。
- 新增釋票／開賣判定：`sold_out → available` 為釋票，`not_started → available` 為開賣；首次觀察只建立基準，不觸發事件。
- 新增誤報與漏報防護：請求失敗或 `unknown` 不改變 `last_status`；短時間內來回翻轉以 cooldown 抑制。
- 新增限流處理：收到 blocked 時指數退避，連續多次後自動停用該活動並記錄。
- 已結束（`ended`）的票種自動停止輪詢。
- 偵測到事件後交給 notifier 介面；notifier 的實作屬 `line-notification`。

## Capabilities

### New Capabilities
- `release-detection`: 輪詢被追蹤票種、保存狀態、判定釋票與開賣事件並交付給 notifier，含退避與自動停用。

### Modified Capabilities
<!-- 無 -->

## Impact

- 新增 poller、儲存與 Watch 設定模組，依賴 `ticketplus-provider` 的介面。
- 新增 SQLite 資料檔與設定檔格式。
- 對 Ticket Plus 的請求量為每個被追蹤活動每分鐘一次。
- 不含通知內容與 LINE 整合（見 `line-notification`），也不含網頁介面與多使用者。

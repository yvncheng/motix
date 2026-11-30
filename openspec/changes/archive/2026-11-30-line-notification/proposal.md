# Proposal

## Why

`release-detection` 目前只把釋票／開賣事件交給 log 版 notifier，使用者仍然看不到通知。POC-A 要驗證的是「偵測到釋票後，能即時送到使用者的 LINE」，同時在 poller 失效或被限流時讓管理者知道，避免靜默漏報。

## What Changes

- 新增 LINE Messaging API 的 push 通知實作（實作 `Notifier` 介面），推播給單一使用者（POC 為開發者本人）。
- 訊息內容含：偵測時間、票區、票種名稱與價格、購票連結；不含剩餘張數（平台未提供）。
- 以 `X-Line-Retry-Key` 搭配由 `change_id` 決定的 UUID 做冪等重送，避免重試造成重複訊息。
- 區分可重試（網路錯誤、5xx）與不可重試（4xx，如 token 無效、額度用完）的失敗；失敗時不寫 `deliveries`，交由既有機制重送。
- 新增管理者告警：活動被自動停用、連續請求失敗、LINE 推播連續失敗，以及每日心跳（證明 poller 仍在運作）。告警同樣以 LINE 推播給管理者。
- 憑證（channel access token、目標 user ID）只從環境變數讀取，不寫入設定檔、資料庫或 log。
- 提供手動 `--test-line` 指令，送出一則測試訊息以確認設定。

## Capabilities

### New Capabilities
- `line-notification`: 以 LINE push 交付釋票／開賣通知與管理者告警，含訊息內容、冪等重送、失敗分類與憑證處理。

### Modified Capabilities
<!-- 無：`release-detection` 的需求不變，只新增告警 hook 作為實作細節 -->

## Impact

- 新增 LINE 客戶端與告警模組；poller 新增選用的告警回呼，預設不啟用，既有行為與測試不變。
- 新增依賴：沿用 `httpx` 與 `truststore`，不引入 `line-bot-sdk`。
- 需要使用者先建立 LINE Official Account 與 Messaging API channel，並取得 channel access token 與自己的 user ID。
- 對 LINE 的請求量為每個通知一次 push，外加每日一次心跳；需留意免費方案的每月訊息額度。
- 不含 webhook、follow 綁定、多使用者與網頁介面（POC 以環境變數指定目標 user ID）。

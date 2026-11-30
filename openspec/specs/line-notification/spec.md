# line-notification Specification

## Purpose

以 LINE Messaging API 將釋票與開賣事件推播給使用者，並在 poller 失效、被限流或推播失敗時通知管理者，同時保護憑證不外洩。

## Requirements

### Requirement: 推播釋票與開賣通知
系統 SHALL 在收到釋票或開賣事件時，以 LINE push 訊息送給設定的目標使用者，訊息 MUST 區分「釋票」與「開賣」。

#### Scenario: 釋票通知
- **WHEN** 系統收到一筆釋票事件
- **THEN** 目標使用者收到一則標示為釋票的 LINE 文字訊息

#### Scenario: 開賣通知
- **WHEN** 系統收到一筆開賣事件
- **THEN** 目標使用者收到一則標示為開賣的 LINE 文字訊息

### Requirement: 通知內容
通知訊息 MUST 包含偵測時間（台北時間）、票區名稱、票種名稱、價格與購票連結，且 MUST NOT 包含剩餘張數。

#### Scenario: 內容完整
- **WHEN** 產生一則通知
- **THEN** 訊息含偵測時間、票區、票種名稱、價格，以及指向該活動頁面的連結

#### Scenario: 無剩餘張數
- **WHEN** 產生一則通知
- **THEN** 訊息不出現任何剩餘張數或數量資訊

### Requirement: 冪等重送
系統 SHALL 對同一筆狀態變化使用固定的重送識別碼，使重試不會讓使用者收到重複訊息。

#### Scenario: 相同事件重試
- **WHEN** 同一筆事件因失敗被重試
- **THEN** 每次推播請求帶有相同的重送識別碼

#### Scenario: 不同事件
- **WHEN** 兩筆不同的狀態變化各自推播
- **THEN** 兩者的重送識別碼不同

### Requirement: 失敗分類與重送
系統 SHALL 在推播失敗時回報失敗，使事件維持待交付並可在之後重送；不可重試的錯誤（如憑證無效、額度用完）MUST 被記錄並與暫時性錯誤區分。

#### Scenario: 暫時性錯誤
- **WHEN** 推播遇到網路錯誤或 5xx 回應
- **THEN** 該次交付視為失敗，事件保持待交付，之後會重送

#### Scenario: 憑證無效
- **WHEN** LINE 回應 401 或 403
- **THEN** 系統記錄憑證錯誤，事件保持待交付，並不在同一輪內反覆重試

#### Scenario: 額度用完
- **WHEN** LINE 回應 429
- **THEN** 系統記錄額度或頻率限制，事件保持待交付

### Requirement: 憑證處理
系統 SHALL 只從環境變數讀取 channel access token 與目標 user ID，且 MUST NOT 將其寫入設定檔、資料庫、log 或錯誤訊息。

#### Scenario: 缺少憑證
- **WHEN** 啟用 LINE 通知但環境變數未設定
- **THEN** 系統在啟動時拒絕並指出缺少的變數名稱，不發出任何請求

#### Scenario: log 不含憑證
- **WHEN** 推播失敗並記錄錯誤
- **THEN** log 內容不包含 token 或完整的 user ID

### Requirement: 管理者告警
系統 SHALL 在活動被自動停用、同一活動連續請求失敗達門檻、或推播連續失敗時，向管理者推播告警，且同一告警條件 MUST NOT 重複洗版。

#### Scenario: 活動被停用
- **WHEN** 一個活動因連續被限流而被自動停用
- **THEN** 管理者收到一則說明該活動已停用的告警

#### Scenario: 連續失敗
- **WHEN** 同一活動的請求連續失敗達設定門檻
- **THEN** 管理者收到一則告警

#### Scenario: 不重複告警
- **WHEN** 同一告警條件持續存在
- **THEN** 在條件解除前，不會再次發出相同告警

### Requirement: 每日心跳
系統 SHALL 每日向管理者推播一次心跳，內容含近期輪詢是否正常與被追蹤票種數，使管理者能察覺 poller 已停止運作。

#### Scenario: 每日一次
- **WHEN** 系統持續運作超過一日
- **THEN** 每個日曆日（台北時間）至多推播一則心跳

### Requirement: 測試訊息
系統 SHALL 提供手動指令送出一則測試訊息，用於確認憑證與目標設定正確。

#### Scenario: 設定正確
- **WHEN** 使用者執行測試指令且憑證有效
- **THEN** 目標使用者收到測試訊息，指令以成功狀態結束

#### Scenario: 設定錯誤
- **WHEN** 使用者執行測試指令但憑證無效
- **THEN** 指令以失敗狀態結束並說明錯誤類型

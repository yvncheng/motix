# Spec Delta

## MODIFIED Requirements

### Requirement: 載入 Watch 設定
系統 SHALL 從設定檔載入追蹤清單，每筆包含活動網址與一或多個 `productId`，並 MUST 拒絕抽選活動與不存在於目錄的票種。設定檔為追蹤清單的唯一來源：不在設定檔中的票種 MUST 停止輪詢，且其尚未交付的事件 MUST NOT 被交付。

#### Scenario: 有效設定
- **WHEN** 設定檔列出活動網址與該活動目錄中存在的 `productId`
- **THEN** 系統建立對應的 Watch，並可顯示票種所屬票區與價格

#### Scenario: 抽選活動
- **WHEN** 設定的活動被判定為抽選活動
- **THEN** 系統拒絕建立該活動的 Watch，並回報原因

#### Scenario: 未知票種
- **WHEN** 設定中的 `productId` 不在活動目錄內
- **THEN** 系統拒絕該筆 Watch，並指出無效的 `productId`

#### Scenario: 移除票種
- **WHEN** 先前追蹤的 `productId` 已不在設定檔中，系統重新啟動
- **THEN** 該票種不再被輪詢，也不交付它尚未送出的事件

### Requirement: 避免因失敗造成誤報
系統 SHALL 在請求失敗、回應缺少該票種或狀態為 `unknown` 時保持 `last_status` 不變。回應缺少被追蹤票種或狀態無法辨識連續達門檻時，系統 MUST 告警，不得默默略過。

#### Scenario: 請求失敗後恢復
- **WHEN** 某輪請求失敗，下一輪票種狀態與失敗前相同
- **THEN** 不產生任何事件

#### Scenario: 平台狀態改版
- **WHEN** 某活動連續 `alert_after_failures` 輪回應中，有被追蹤票種的狀態無法辨識或缺少該票種
- **THEN** 管理者收到一則告警，內容含票種與平台原始狀態字串

### Requirement: 限流退避與自動停用
系統 SHALL 在票況請求回報 blocked 時對該活動以指數退避延後下一次請求，並在連續達到可設定的次數後停用該活動，且 MUST 記錄停用事實。活動重新登記成功時 MUST 解除停用。

#### Scenario: 被限流
- **WHEN** 某活動的票況請求回報 blocked
- **THEN** 該活動下一次請求間隔加倍，且不影響其他活動

#### Scenario: 連續被限流
- **WHEN** 某活動連續 blocked 達設定次數
- **THEN** 停止輪詢該活動並記錄停用

#### Scenario: 重啟後恢復
- **WHEN** 被停用的活動在系統重新啟動時登記成功
- **THEN** 恢復輪詢該活動，限流計數歸零

## ADDED Requirements

### Requirement: 交付暫停與事件過期
系統 SHALL 在交付遇到重試無益的錯誤時暫停交付並逐步拉長暫停時間，且 MUST NOT 交付偵測後超過 `max_event_age_seconds` 的事件。

#### Scenario: 憑證或額度問題
- **WHEN** 交付回報 `DeliveryUnavailable`
- **THEN** 本輪停止交付，暫停一段時間後再試，連續發生時暫停時間加倍，上限為 `max_backoff_seconds`

#### Scenario: 停機後重啟
- **WHEN** 待交付事件的偵測時間早於 `max_event_age_seconds` 之前
- **THEN** 該事件記為過期，不再交付

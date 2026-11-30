# release-detection Specification

## Purpose

持續輪詢被追蹤的票種，記錄狀態變化並判定釋票與開賣事件，交付給 notifier，同時在失敗與限流時保持低頻與安全。

## Requirements

### Requirement: 載入 Watch 設定
系統 SHALL 從設定檔載入追蹤清單，每筆包含活動網址與一或多個 `productId`，並 MUST 拒絕抽選活動與不存在於目錄的票種。

#### Scenario: 有效設定
- **WHEN** 設定檔列出活動網址與該活動目錄中存在的 `productId`
- **THEN** 系統建立對應的 Watch，並可顯示票種所屬票區與價格

#### Scenario: 抽選活動
- **WHEN** 設定的活動被判定為抽選活動
- **THEN** 系統拒絕建立該活動的 Watch，並回報原因

#### Scenario: 未知票種
- **WHEN** 設定中的 `productId` 不在活動目錄內
- **THEN** 系統拒絕該筆 Watch，並指出無效的 `productId`

### Requirement: 週期輪詢
系統 SHALL 每分鐘（加入隨機 jitter）對每個有被追蹤票種的活動發出一次票況請求，並 MUST NOT 對已結束的票種繼續輪詢。

#### Scenario: 每活動一次請求
- **WHEN** 一個活動有多個被追蹤票種
- **THEN** 每輪只對該活動發出一次票況請求

#### Scenario: 票種已結束
- **WHEN** 某票種的正規化狀態為 `ended`
- **THEN** 之後的輪詢不再包含該票種

### Requirement: 保存狀態與變化
系統 SHALL 為每個被追蹤票種保存 `last_status`，並僅在狀態與 `last_status` 不同時寫入一筆 `status_changes`，包含票種、前後狀態與偵測時間。

#### Scenario: 狀態未變
- **WHEN** 本輪狀態與 `last_status` 相同
- **THEN** 不寫入 `status_changes`

#### Scenario: 狀態改變
- **WHEN** 本輪狀態與 `last_status` 不同
- **THEN** 寫入一筆 `status_changes` 並更新 `last_status`

#### Scenario: 重新啟動後延續
- **WHEN** 系統重新啟動
- **THEN** 使用已保存的 `last_status`，不得將其視為首次觀察

### Requirement: 首次觀察只建立基準
系統 SHALL 在首次觀察某票種時僅保存其狀態作為基準，MUST NOT 因此產生釋票或開賣事件。

#### Scenario: 初次即為 available
- **WHEN** 新加入的票種首次觀察即為 `available`
- **THEN** 保存基準，不產生事件

### Requirement: 判定釋票與開賣
系統 SHALL 在狀態由 `sold_out` 變為 `available` 時產生釋票事件，在由 `not_started` 變為 `available` 時產生開賣事件，並將事件交給 notifier。

#### Scenario: 釋票
- **WHEN** 某票種 `last_status` 為 `sold_out` 且本輪為 `available`
- **THEN** 產生釋票事件並交給 notifier

#### Scenario: 開賣
- **WHEN** 某票種 `last_status` 為 `not_started` 且本輪為 `available`
- **THEN** 產生開賣事件並交給 notifier

#### Scenario: 其他變化不通知
- **WHEN** 狀態由 `available` 變為 `sold_out`
- **THEN** 寫入 `status_changes`，但不產生事件

### Requirement: 避免因失敗造成誤報
系統 SHALL 在請求失敗、回應缺少該票種或狀態為 `unknown` 時保持 `last_status` 不變。

#### Scenario: 請求失敗後恢復
- **WHEN** 某輪請求失敗，下一輪票種狀態與失敗前相同
- **THEN** 不產生任何事件

### Requirement: 事件 cooldown 與去重
系統 SHALL 對同一票種在可設定的 cooldown 內只交付一次事件，且同一筆 `status_changes` MUST NOT 被重複交付。

#### Scenario: 短時間來回翻轉
- **WHEN** 同一票種在 cooldown 內再次由 `sold_out` 變為 `available`
- **THEN** 寫入 `status_changes`，但不再交付事件

#### Scenario: 重複交付
- **WHEN** 同一筆 `status_changes` 已交付過
- **THEN** 不得再次交付

### Requirement: 限流退避與自動停用
系統 SHALL 在票況請求回報 blocked 時對該活動以指數退避延後下一次請求，並在連續達到可設定的次數後停用該活動，且 MUST 記錄停用事實。

#### Scenario: 被限流
- **WHEN** 某活動的票況請求回報 blocked
- **THEN** 該活動下一次請求間隔加倍，且不影響其他活動

#### Scenario: 連續被限流
- **WHEN** 某活動連續 blocked 達設定次數
- **THEN** 停止輪詢該活動並記錄停用

### Requirement: 健康狀態可查詢
系統 SHALL 記錄每個活動最後一次成功輪詢時間與連續失敗次數，供告警使用。

#### Scenario: 連續失敗
- **WHEN** 某活動連續請求失敗
- **THEN** 連續失敗次數遞增，成功後歸零

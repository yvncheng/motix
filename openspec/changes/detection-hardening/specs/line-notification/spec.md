# Spec Delta

## MODIFIED Requirements

### Requirement: 管理者告警
系統 SHALL 在活動被自動停用、同一活動連續請求失敗達門檻、同一活動回應連續異常達門檻、或推播連續失敗時，向管理者推播告警，且同一告警條件 MUST NOT 重複洗版。

#### Scenario: 活動被停用
- **WHEN** 一個活動因連續被限流而被自動停用
- **THEN** 管理者收到一則說明該活動已停用的告警

#### Scenario: 連續失敗
- **WHEN** 同一活動的請求連續失敗達設定門檻
- **THEN** 管理者收到一則告警

#### Scenario: 回應異常
- **WHEN** 同一活動的回應連續缺少被追蹤票種或含無法辨識的狀態達設定門檻
- **THEN** 管理者收到一則告警，說明偵測可能已失效

#### Scenario: 不重複告警
- **WHEN** 同一告警條件持續存在
- **THEN** 在條件解除前，不會再次發出相同告警

## ADDED Requirements

### Requirement: 推播錯誤分類
LINE 的 401、403、429 與其他 4xx MUST 被視為重試無益的交付錯誤，讓 poller 暫停交付；網路錯誤與 5xx 仍為可重試錯誤。

#### Scenario: 額度用完
- **WHEN** LINE push 回應 429
- **THEN** poller 暫停交付，不在每輪重複呼叫

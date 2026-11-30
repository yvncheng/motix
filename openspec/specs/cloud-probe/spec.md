# cloud-probe Specification

## Purpose

在任意執行環境以低頻、可自動中止的方式探測 Ticket Plus 的可達性，記錄每次請求結果並產出可比較的判定報告，用來評估資料中心 IP 是否被限流。

## Requirements

### Requirement: 低頻探測
系統 SHALL 以可設定的固定間隔（預設 60 秒，加入 jitter）對單一活動的指定票種發出票況請求，單次探測 MUST NOT 同時發出多個請求，且請求頻率 MUST NOT 高於 POC 營運頻率。

#### Scenario: 預設間隔
- **WHEN** 以預設設定啟動探測
- **THEN** 每個間隔只發出一次票況請求

#### Scenario: 拒絕過高頻率
- **WHEN** 設定的間隔低於允許的下限
- **THEN** 系統拒絕啟動並說明下限

### Requirement: 記錄每次請求
系統 SHALL 為每次請求記錄時間、HTTP 狀態碼、是否被判定為 blocked、耗時、CDN 快取標頭（若有）與錯誤類型，且 MUST NOT 記錄回應內容本文。

#### Scenario: 成功請求
- **WHEN** 請求成功
- **THEN** 記錄狀態碼、耗時與快取標頭，blocked 為否

#### Scenario: 被限流
- **WHEN** 回應為 HTTP 403、HTTP 429 或 `errCode 110`
- **THEN** 記錄為 blocked 並保留狀態碼

#### Scenario: 網路錯誤
- **WHEN** 請求逾時或連線失敗
- **THEN** 記錄錯誤類型，blocked 為否

### Requirement: 自動中止
系統 SHALL 在連續 blocked 達可設定門檻時立即中止探測並記錄中止原因，且 MUST NOT 以重試或退避之外的方式持續請求。

#### Scenario: 連續被限流
- **WHEN** 連續 blocked 次數達門檻
- **THEN** 探測中止，結果檔記錄中止原因與時間

#### Scenario: 恢復
- **WHEN** blocked 後的下一次請求成功
- **THEN** 連續 blocked 計數歸零，探測繼續

### Requirement: 固定時長與可中斷
系統 SHALL 在達到設定時長後自行結束，並 SHALL 在收到中斷訊號時安全結束且保留已寫入的結果。

#### Scenario: 達到時長
- **WHEN** 探測時間達到設定時長
- **THEN** 結束並寫入結束記錄

#### Scenario: 中斷
- **WHEN** 使用者中斷程序
- **THEN** 已寫入的記錄完整保留，且寫入中斷記錄

### Requirement: 環境標註
系統 SHALL 在結果開頭記錄探測的環境標籤與起始時間，並 MAY 在使用者明確指定時記錄對外出口 IP；預設 MUST NOT 向第三方查詢 IP。

#### Scenario: 預設不查 IP
- **WHEN** 未指定出口 IP 查詢
- **THEN** 不對任何第三方服務發出請求

#### Scenario: 標籤
- **WHEN** 以環境標籤啟動
- **THEN** 結果開頭記錄該標籤，供報告比較

### Requirement: 彙整報告與判定
系統 SHALL 從結果檔產出報告，包含請求總數、成功率、blocked 次數、狀態碼分佈、耗時百分位與快取標頭分佈，並依明確門檻給出「通過」「可疑」「失敗」判定。

#### Scenario: 通過
- **WHEN** 無 blocked 且成功率達門檻
- **THEN** 判定為通過

#### Scenario: 可疑
- **WHEN** 出現零星 blocked 但皆已恢復
- **THEN** 判定為可疑，並列出 blocked 發生時間

#### Scenario: 失敗
- **WHEN** 探測因連續 blocked 而中止
- **THEN** 判定為失敗

### Requirement: 多環境對照
系統 SHALL 能同時讀入多個環境的結果檔並並列比較，使本機基準與雲端結果可直接對照。

#### Scenario: 本機與雲端
- **WHEN** 提供本機與雲端兩份結果檔
- **THEN** 報告並列顯示兩者的成功率、blocked 次數與耗時，並指出差異

### Requirement: 唯讀且友善存取
系統 SHALL 僅發出公開資料的唯讀 GET 請求，使用明確的 User-Agent，沿用 Provider 的行為，且 MUST NOT 以打亂參數等方式繞過 CDN 快取。

#### Scenario: 請求特徵
- **WHEN** 探測發出請求
- **THEN** 請求與 Provider 相同，為 GET 並帶有可識別的 User-Agent

# ticketplus-provider Specification

## Purpose

提供對 Ticket Plus（遠大售票）的唯讀資料存取，取得活動目錄與票種即時票況並正規化，讓上層能以票種為單位偵測釋票。

## Requirements

### Requirement: 從網址取得活動 ID
系統 SHALL 從 Ticket Plus 活動網址解析出 32 碼 hex 活動 ID，並 MUST NOT 要求解密；後續查詢所需的 `productId`、`ticketAreaId` 及明文 `eventId` 皆取自目錄與票況回應。

#### Scenario: 解析網址
- **WHEN** 提供 `https://ticketplus.com.tw/activity/<32碼hex>`
- **THEN** 回傳該 32 碼 hex 活動 ID

#### Scenario: 網址無效
- **WHEN** 網址不符合活動網址格式
- **THEN** 回報無效網址，且不發出任何請求

### Requirement: 取得活動靜態目錄
系統 SHALL 取得活動的場次、票區、票種目錄，並建立 Event / Session / Area / Product 的對應關係；`productId` 與 `ticketAreaId` 為明文。

#### Scenario: 取得完整目錄
- **WHEN** 以活動網址上的 32 碼 hex 活動 ID 查詢
- **THEN** 回傳場次、票區、票種清單，並可由 `productId` 查出所屬票區與場次

#### Scenario: 目錄取得失敗
- **WHEN** 目錄端點回傳錯誤或非預期格式
- **THEN** 回報失敗並保留原因，不得回傳部分不完整的目錄

### Requirement: 取得票種即時票況
系統 SHALL 以單一請求取得一個活動內所有被指定票種的即時票況，每筆包含票種 ID、正規化狀態與剩餘張數（回應可能不含 `count`，此時為空）。

#### Scenario: 一次查詢多個票種
- **WHEN** 指定同一活動的多個 `productId` 與 `ticketAreaId`
- **THEN** 僅發出一次票況請求，並回傳每個票種的狀態，以及（若回應有）`count`

#### Scenario: 不繞過快取
- **WHEN** 發出票況請求
- **THEN** 請求參數 MUST NOT 以打亂順序或附加隨機值等方式刻意繞過 CDN 快取

### Requirement: 狀態正規化
系統 SHALL 將平台狀態正規化為 `available`、`sold_out`、`not_started`、`ended`、`unknown`。

#### Scenario: 平台狀態對應
- **WHEN** 平台狀態為 `soldout`、`pending`、`over` 或 `end`
- **THEN** 分別對應為 `sold_out`、`not_started`、`ended`、`ended`

#### Scenario: 未知狀態
- **WHEN** 平台狀態不在已知清單
- **THEN** 對應為 `unknown`

### Requirement: 可購判定
系統 SHALL 僅在平台狀態為 `onsale` 且（`count` 有值時 `count > 0`）時，將票種正規化為 `available`。

#### Scenario: 有票
- **WHEN** 狀態為 `onsale` 且 `count` 為 5
- **THEN** 正規化為 `available` 並附帶 `count = 5`

#### Scenario: onsale 但無剩餘
- **WHEN** 狀態為 `onsale` 且 `count` 為 0
- **THEN** 不得正規化為 `available`

#### Scenario: 未揭露剩餘張數
- **WHEN** 狀態為 `onsale` 且 `count` 無值
- **THEN** 正規化為 `available`，`count` 為空

### Requirement: 偵測抽選活動
系統 SHALL 以票況回應中的明文 `eventId` 查詢活動設定，並在 `campaign.isLottery` 為真時標記為抽選活動，供上層拒絕建立 Watch。

#### Scenario: 抽選活動
- **WHEN** 活動設定的 `campaign.isLottery` 為 true
- **THEN** 回報該活動為抽選活動

#### Scenario: 一般活動
- **WHEN** 活動設定沒有 `campaign` 或 `isLottery` 欄位
- **THEN** 視為非抽選活動

### Requirement: 偵測限流
系統 SHALL 在收到 HTTP 403、HTTP 429 或 `errCode 110` 時回報 blocked，且不得自行立即重試。

#### Scenario: 被限流
- **WHEN** 票況請求回傳 HTTP 429
- **THEN** 回報 blocked，由呼叫端決定退避

#### Scenario: 一般失敗
- **WHEN** 請求逾時或回傳非 JSON
- **THEN** 回報失敗但不標記為 blocked

### Requirement: 唯讀且友善存取
系統 SHALL 僅發出公開資料的唯讀 GET 請求，使用明確的 User-Agent，且 MUST NOT 登入、下單或進入購票流程。

#### Scenario: 請求特徵
- **WHEN** 發出任何對 Ticket Plus 的請求
- **THEN** 請求為 GET 並帶有可識別的 User-Agent

### Requirement: Contract test 偵測端點失效
系統 SHALL 提供 contract test，驗證目錄與票況回應的結構仍符合預期。

#### Scenario: 回應結構改變
- **WHEN** 票況回應缺少預期欄位
- **THEN** contract test 失敗並指出缺少的欄位

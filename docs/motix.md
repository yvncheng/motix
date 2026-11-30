# MOTIX 售票釋票通知系統  — 需求規格書（SRS）

- 版本：0.1 草稿
- 資訊時效：2026-11-26

## 1. 目的與範圍

### 1.1 目的
監控售票平台的場次狀態，當釋出票券時，透過 LINE 通知已訂閱的使用者。

### 1.2 範圍內
- 監控演出區域／票種層級剩餘張數狀態
- 釋票與開賣通知
- 網頁管理介面，使用者可建立／查詢／取消追蹤 場次
- 平台 Adapter 架構，供日後擴充

### 1.2.1 POC 範圍（POC-A：技術可行性）
- 單一使用者、LINE 推播給自己；Watch 以設定檔建立（活動網址 + 勾選票種），暫無網頁介面
- 先本機執行，再以雲端 spike 驗證資料中心 IP 是否被封鎖
- 儲存採 SQLite 或 JSON 檔
- 漏報緩解：poller 心跳，連續失敗時以 LINE 通知管理者
- 通知內容含偵測時間與票種名稱、票價（釋出的票可能數秒內被搶光；回應無剩餘張數）
- 拆分 OpenSpec changes：`ticketplus-provider`、`release-detection`、`line-notification`；之後再做 `cloud-ip-spike`

### 1.3 範圍外
- 登入、自動下單、代購、任何進入購票流程的行為（法規風險，禁止）


### 1.4 名詞
| 名詞 | 定義 |
|---|---|
| Event | 一個活動（Ticket Plus 為 32 碼 hex ID） |
| Session | 活動下的一個場次 |
| Area | 票區（ticketAreaId），僅用於分組 |
| Product | 票種（productId），偵測與追蹤的最小單位 |
| Watch | 使用者對某 Product 的追蹤 |
| 釋票 | Product 狀態由 sold_out 變為 available |
| 開賣 | Product 狀態由 not_started 變為 available |

## 2. 使用者與情境

| 角色 | 說明 |
|---|---|
| 一般使用者 | 以 LINE 接收通知 |
| 管理者（開發者本人） | 監控系統健康、LINE 用量、平台封鎖狀況、追蹤場次設定 |

### 主要情境
1. 管理者依據活動網址設定追蹤活動。
2. 系統偵測到釋票 → 推播通知（含購票連結）給所有追蹤該場次者。

## 3. 系統架構

### 3.1 元件
| 元件 | 觸發 | 職責 |
|---|---|---|
| line-webhook | HTTP | 驗簽、處理 follow / unfollow / message / postback（POC 不實作，目標 user ID 以環境變數指定；多使用者階段再做） |
| poller | Timer（每 1 分） | 取得待查 Session、呼叫 Provider、寫入 status_change |
| notifier | Queue 或函式呼叫 | 查追蹤者、去重、cooldown、Push |
| Provider Registry | — | 依網址找出對應平台 Adapter |
| DB | — | 追蹤、狀態、通知紀錄 |
| Application Insights | — | 日誌、告警 |

### 3.2 技術選型
| 層 | 選擇 | 備註 |
|---|---|---|
| 語言 | Python 3.12 | `httpx`、`truststore`；POC 直接以 `httpx` 呼叫 LINE push API，需要 webhook 時再引入 `line-bot-sdk` | 
| 運算 | 待定 | 每分鐘輪詢估算在免費額度內（推算值） |
| DB | 待定 |  |
| 訊息 | LINE Messaging API | LINE Notify 已於 2025-03-31 終止 |

### 3.3 流程
1. poller 取出有人追蹤且未結束的 distinct products，依 event 分組。
2. 對每個 event 以一次請求帶入該活動所有被追蹤的 productId／ticketAreaId，限速呼叫平台 API，逐 product 比對 `last_status`。
3. 狀態變化才寫入 `status_changes`；若為 sold_out → available，交給 notifier。
4. notifier 檢查 cooldown 與 `UNIQUE(watch_id, change_id)` 後 Push，並寫入 `notifications`。

## 4. 資料來源規格（Ticket Plus）

> 以下端點取自第三方開源專案，**非官方文件**，隨時可能變動。

| 用途 | 端點 |
|---|---|
| 活動清單 | `GET apis.ticketplus.com.tw/config/api/v1/getS3?path=main/mainEvents.json` |
| 活動資訊 | `.../getS3?path=event/{eventId}/event.json` |
| 場次清單 | `.../getS3?path=event/{eventId}/sessions.json` |
| 票種／區域 | `.../getS3?path=event/{eventId}/products.json` |
| 票區 | `.../getS3?path=event/{eventId}/ticketAreas.json` |
| 票種即時票況（輪詢用） | `GET .../config/api/v1/get?productId=p…,p…&ticketAreaId=a…,a…`，一次請求可帶整場所有 id；回應 `result.product[]` 含 `id`、`status`、`eventId`、`sessionId`、`ticketAreaId`、`saleStart`、`purchaseLimit` 等（2026-11-30 實測**無 `count`**） |
| 場次設定 | `GET .../config/api/v1/get?sessionId=s…`（非票況，勿用於輪詢） |
| 活動設定 | `GET .../config/api/v1/get?eventId=e…`（明文 ID；一般活動無 `campaign` 欄位，抽選活動的 `isLottery` 待驗證） |

- 網址與 S3 目錄使用 32 碼 hex ID；`products.json`／`ticketAreas.json` 的 `productId`、`ticketAreaId` 與票況回應的 `eventId`、`sessionId` 皆為明文，**不需要解密**，因此不取用前端 bundle 的 AES 金鑰。
- 即時票況端點前有 CDN 快取（TTL 約 1.5 秒）。本系統為 1 分鐘低頻輪詢，**不得**以打亂參數等方式繞過快取。
- 流量管制訊號：HTTP 403／429、`errCode 110`，視為被限流並退避。
- `campaign.isLottery = true` 為登記抽選活動，無釋票概念，**拒絕建立 Watch**。
- 以上資訊來源為第三方開源專案觀察，需以 contract test 驗證。
- 狀態對應：

| 平台 status | 正規化 Status |
|---|---|
| onsale | available |
| soldout | sold_out |
| pending | not_started |
| over / end | ended |
| 其他 | unknown |

- 可購判定：`status == onsale` 且（`count` 有值時 `count > 0`）才正規化為 available；實測回應無 `count`，通常僅看 status，通知內容不得依賴剩餘張數。

## 5. 風險與限制

| 風險 | 嚴重度 | 緩解 |
|---|---|---|
| 平台條款／robots.txt 不歡迎爬蟲（`Disallow: /`，僅放行少數路徑） | 高 | 只讀公開資料、低頻、明確 UA；正式版前洽詢官方 |
| 前端改版導致端點／回應結構失效 | 高 | Contract test + 告警 |
| 漏報（間隔過長、LINE 額度用完、poller 掛掉） | 高 |  |
| 法規（文創法 §10-1、刑法 §358 灰色地帶） | 中 | 僅通知、不代購；正式版前諮詢律師，本文件不作法律結論 |
| IP 被封（資料中心 IP） | 中 | jitter、退避、自動停用；以 `python -m motix.probe`（cloud-ip-spike）在雲端與本機對照探測 24 小時驗證 |
| 誤報（只剩特定區釋票） | 中 | cooldown；P2 區域過濾 |
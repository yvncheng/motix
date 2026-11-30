# Design

## Context

專案為全新起點，尚無程式碼。資料來源為非官方端點，觀察自第三方開源專案，回應格式尚未以實際請求驗證（POC 第一個任務即為驗證）。動機見 proposal.md。

已知事實（2026-11-30 以單次唯讀請求驗證，樣本在 `tests/fixtures/`）：
- 靜態目錄：`getS3?path=event/{32碼hex eventId}/{sessions|ticketAreas|products}.json`；`productId`、`ticketAreaId` 為明文，無需解密
- 即時票況：`get?productId=p…,p…&ticketAreaId=a…,a…`，回應 `result.product[]` 與 `result.ticketArea[]`；product 含 `id`、`status`、`eventId`（明文 `e…`）、`sessionId`（明文 `s…`）、`ticketAreaId`、`saleStart`、`purchaseLimit` 等，**沒有 `count`**；實測狀態值 `soldout`、`pending`
- 活動設定：`get?eventId=e…`（明文），`result.event` 為陣列；一般活動無 `campaign` 欄位。尚無抽選活動樣本可驗證 `isLottery` 位置
- 即時票況前有 CDN 快取（`X-Cache` 標頭可見），整場 252 個票種回應約 317 KB，故只應查被追蹤的票種
- 限流訊號：HTTP 403／429、`errCode 110`（來自第三方描述，尚未實測）
- 公司網路有 TLS 攔截，Python 預設 CA 不信任；以 `truststore` 使用作業系統信任庫，不得關閉憑證驗證

## Goals / Non-Goals

**Goals:**
- 提供與平台無關的 Provider 介面，Ticket Plus 為第一個實作。
- 先驗證資料可取得，再實作其餘功能。

**Non-Goals:**
- 不做 Provider Registry（POC 僅一個平台，保留介面即可）。
- 不處理排程、狀態比對、通知（屬其他 change）。
- 不使用 Session 層級的 `get?sessionId=`（那是設定，不是票況）。

## Decisions

1. **Provider 介面**：`parse_event_url(url) -> event_hex_id`、`fetch_catalog(event) -> Catalog`、`fetch_status(product_ids, area_ids) -> StatusResult`、`is_lottery(plain_event_id) -> bool`。`StatusResult` 含 `items[{product_id, area_id, status, count|None}]` 與 `blocked` 旗標。
   - 理由：上層只依賴正規化型別，日後換平台不需改偵測邏輯。
2. **一次請求查整場**：輪詢時帶入該活動所有被追蹤的 productId／ticketAreaId，每個活動每輪一次請求。
   - 替代方案：每個票種各打一次，呼叫量隨 Watch 數增加，不採用。
3. **不繞快取**：1 分鐘輪詢遠大於 1.5 秒 TTL，無需繞過；繞過會增加對方源站負載，與低頻友善原則衝突。
4. **HTTP 客戶端**：`httpx`，固定逾時與明確 User-Agent。
   - 替代方案：偽裝瀏覽器指紋的客戶端，與友善原則衝突，不採用。
5. **不做 ID 解密**：目錄與票況已提供明文 ID，因此不取用前端 bundle 的 AES 金鑰，免除金鑰失效與授權疑慮。
6. **TLS**：使用 `truststore` 讓 `httpx` 採用作業系統信任庫；不關閉憑證驗證。 **狀態正規化為純函式**：輸入平台狀態與 `count`，輸出正規化狀態，易於單元測試。
7. **blocked 不在 Provider 內重試**：回報給呼叫端，由 poller 決定退避與停用。
8. **Contract test**：以錄製的樣本回應做離線測試；另提供手動觸發的線上測試（預設不在 CI 執行，避免對平台造成負擔）。

## Risks / Trade-offs

- [端點或加密方式改版] → Contract test、解密失敗快速失敗並告警。
- [回應格式與第三方描述不符] → 第一個任務先用單次唯讀請求驗證，並依實際結果更新 spec。
- [業務風險] 實測僅見 soldout、pending，尚未見 onsale 回應與 `count` → 釋票偵測 change 上線前需在真實釋票時補樣本。
- [robots.txt 為 `Disallow: /`] → 僅讀公開資料、低頻、明確 UA；正式版前洽詢官方。
- [`count` 不存在] → 判定規則涵蓋無值情況；通知內容不得依賴剩餘張數。

## Open Questions

- 抽選活動的 `isLottery` 位置待抽選活動樣本驗證。

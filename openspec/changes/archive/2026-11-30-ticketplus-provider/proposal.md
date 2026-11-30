# Proposal

## Why

釋票通知系統（MOTIX）的 POC-A 目標是驗證技術可行性，而最大風險在於能否穩定取得 Ticket Plus（遠大售票）的票種即時票況。此資料來源為非官方端點，需先建立隔離的 Provider，並以 contract test 驗證，後續的釋票偵測與 LINE 通知才有可靠基礎。

## What Changes

- 新增 Ticket Plus Provider：以唯讀、低頻方式取得活動目錄與票種即時票況。
- 從活動網址解析 32 碼 hex 活動 ID；目錄與票況皆已提供明文 ID，**不需要解密**（驗證結果，見 design）。
- 抓取靜態目錄（`sessions.json`、`ticketAreas.json`、`products.json`），建立 Event / Session / Area / Product 對應。
- 以 `get?productId=…&ticketAreaId=…` 一次請求取得整場票種即時票況，並正規化為 `available / sold_out / not_started / ended / unknown`，附帶 `count`。
- 可購判定：`status == onsale` 且（`count` 有值時 `count > 0`）才為 `available`；實測回應不含 `count`，故通常僅看 status。
- 偵測抽選活動（`campaign.isLottery`），供上層拒絕建立 Watch。
- 偵測限流訊號（HTTP 403／429、`errCode 110`），回報為 blocked，由呼叫端退避。
- 明確不繞過 CDN 快取、不登入、不下單。
- 以 contract test 檢查端點與解密是否失效。

## Capabilities

### New Capabilities
- `ticketplus-provider`: 取得 Ticket Plus 活動目錄與票種即時票況，解密 ID、正規化狀態、偵測抽選活動與限流。

### Modified Capabilities
<!-- 無 -->

## Impact

- 新增 Python 程式碼（`httpx`、`truststore`），位於 Provider 模組。
- 依賴第三方非官方端點，改版可能失效，需 contract test 與告警。
- 需遵守 robots.txt 與低頻原則；正式版前須洽詢官方與法律意見（本變更不作法律結論）。
- `release-detection` 與 `line-notification` 兩個 change 將依賴此 Provider 介面。

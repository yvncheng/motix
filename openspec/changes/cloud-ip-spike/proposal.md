# Proposal

## Why

目前 MOTIX 只在本機驗證過。實際營運需要 24 小時運作的雲端環境，但雲端出口多為資料中心 IP，Ticket Plus（`robots.txt` 為 `Disallow: /`，且 CDN 有 403／429／`errCode 110` 限流訊號）可能對這類 IP 較嚴格。若在選定雲端平台與投入部署前不先驗證，可能做完才發現被擋。這是 SRS 風險表中「IP 被封（資料中心 IP）」的最後一塊未驗證項目。

## What Changes

- 新增一個獨立、低頻的 **probe**：沿用 `ticketplus-provider` 與 POC 相同的請求頻率（每分鐘一次、一個活動），記錄每次請求的 HTTP 狀態、是否 blocked、耗時、CDN 快取標頭與錯誤。
- probe 可在雲端環境以單一容器或程序執行固定時長（預設 24 小時），結果輸出為 JSON Lines，並可在本機同時執行同一個 probe 作為對照基準。
- 新增報告指令：彙整成功率、blocked 次數、狀態碼分佈、耗時百分位、快取命中比例，並依明確門檻給出「通過／可疑／失敗」判定。
- 保護機制：連續 blocked 達門檻即自動中止 probe，不持續加壓；不繞過 CDN 快取。
- 雲端平台不在此預先決定：由設計階段比較 Azure、AWS、GCP 與一般 VM 的做法，probe 以平台中立的方式打包。
- 實際在雲端執行屬於需要使用者同意的步驟（帳號、費用、對外請求），實作時先停下來確認。

## Capabilities

### New Capabilities
- `cloud-probe`: 以低頻、可中止的方式在任意環境探測 Ticket Plus 可達性，記錄結果並產出可比較的判定報告。

### Modified Capabilities
<!-- 無：既有 capability 的需求不變；Provider 只新增選用的回應觀察 hook，屬實作細節 -->

## Impact

- 新增 `motix.probe` 模組與 CLI，重用 `TicketPlusProvider`，新增一個選用的回應觀察回呼（預設無動作）。
- 新增容器或打包設定（平台中立），不引入雲端 SDK。
- 對 Ticket Plus 的額外請求量：24 小時約 1,440 次票況請求（單一活動，低於 POC 營運預期），加上一次目錄請求。
- 不改變 poller、通知與資料庫行為；不含雲端正式部署、排程與成本最佳化。
- 結論將決定後續：通過則進入雲端部署規劃；失敗則需評估住宅 IP／自架環境，或與平台聯繫取得授權。

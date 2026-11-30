# Design

## Context

`ticketplus-provider` 的 `fetch_status` 只回傳正規化結果與 `blocked` 旗標，不暴露 HTTP 狀態碼、耗時與回應標頭；探測需要這些資訊。雲端平台尚未決定，proposal 要求先以平台中立方式打包並於設計比較。動機見 proposal.md。

## Goals / Non-Goals

**Goals:**
- 在 24 小時內以與營運相同的低頻，回答「資料中心 IP 會不會被擋」。
- 結果可在本機與雲端對照，排除「端點本身改版或故障」的干擾。
- 平台中立、無雲端 SDK 依賴。

**Non-Goals:**
- 不做正式雲端部署、排程、成本最佳化、監控整合。
- 不做繞過封鎖的手段（住宅代理、換 IP、偽裝標頭）。
- 不改變 poller、通知與資料庫。

## Decisions

1. **獨立套件 `motix.probe`**，不寫入 `motix.db`：探測是一次性實驗，避免污染營運狀態。重用 `TicketPlusProvider` 與其 `httpx` client，確保請求特徵與營運完全一致。
2. **Provider 新增選用觀察 hook**：`TicketPlusProvider(client, observer=None)`，在每次回應或例外後呼叫 `observer(Observation)`（狀態碼、耗時、`X-Cache`／`Age`／`Via`／`CF-Ray` 之類標頭值、錯誤類型）；預設 `None`，既有行為與測試不變。不傳遞回應本文。
3. **結果格式為 JSON Lines**：第一行為 `start`（環境標籤、起始時間、設定），其後每行一筆 `request`，結尾一行 `end`（原因：`completed`／`aborted_blocked`／`interrupted`）。以 stdout 或 `--out` 檔輸出，雲端容器的標準輸出可直接被平台收集。
4. **CLI**：`python -m motix.probe run --config watches.toml --label azure-aci --duration 24h --interval 60 [--out probe.jsonl] [--egress-ip-url URL]`；`python -m motix.probe report a.jsonl b.jsonl`。沿用 `watches.toml` 的第一個活動與其票種清單，只用到單一活動。
5. **頻率下限**：間隔下限 30 秒（低於營運預設的一半即拒絕），預設 60 秒 ±10% jitter；不提供平行請求。
6. **自動中止**：連續 blocked 3 次中止（可設定）；blocked 時不額外重試，也不在中止前加壓，依平常間隔再試。
7. **判定門檻**（可設定，預設）：
   - 通過：blocked = 0 且成功率 ≥ 99%。
   - 可疑：有 blocked 但皆恢復，或成功率介於 95%–99%。
   - 失敗：因連續 blocked 中止，或成功率 < 95%。
   - 若多環境對照，雲端相較本機成功率差距 > 5 個百分點時標示「環境差異」。
8. **出口 IP 預設不查**：避免向第三方送請求；需要時以 `--egress-ip-url` 明確指定（例如使用者自己的服務），僅在開頭記錄一次。
9. **平台中立打包**：提供 `Dockerfile`（Python slim、固定版本依賴），不綁定任何雲端。以下比較僅供選擇，不寫入程式：
   | 選項 | 優點 | 缺點 |
   |---|---|---|
   | Azure Container Instances / Container Apps job | 與使用者既有 Azure 環境（Application Insights 規劃）一致，容器直接跑 24 小時 | 需 Azure 訂閱與費用 |
   | AWS Lambda + EventBridge | 免費額度大 | 單次執行不適合長時；每次呼叫 IP 可能不同，不能代表固定出口 |
   | GCP Cloud Run job | 計費細、容器 | 需 GCP 帳號 |
   | 一般 VM（任一雲） | 固定出口 IP，最接近長期營運 | 需自管、費用較固定 |
   - 建議優先以「固定出口」的容器或 VM 測試，且同時跑本機對照；若最終選 Serverless，需另外評估出口 IP 輪替。
10. **實際雲端執行需使用者同意**：因涉及帳號、費用與對外請求，apply 階段在雲端執行前先暫停確認。

## Risks / Trade-offs

- [24 小時只代表當下一段時間，平台封鎖策略可能延遲生效] → 報告註明限制，營運後仍保留退避與自動停用。
- [只測單一雲端區域的單一 IP] → 結論註明；若需要可重複對不同區域執行。
- [探測本身屬於對平台的額外請求，且 `robots.txt` 為 `Disallow: /`] → 頻率不高於營運、單一活動、唯讀；正式營運前仍須與平台確認授權。
- [Provider 新增 hook 可能影響既有測試] → hook 預設無動作，並由既有測試驗證不變。
- [雲端平台的出口 IP 可能是共享 IP，已被他人用壞] → 結果可能偏悲觀，報告以標籤與時間記錄以利解讀。
- [中止後無法續跑] → 預期行為；需人工評估後重啟。

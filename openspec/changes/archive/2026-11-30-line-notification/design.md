# Design

## Context

`release-detection` 已提供 `Notifier.notify(event)` 介面：交付失敗須丟出例外，成功後才寫 `deliveries`，失敗事件保持待交付並於下一輪重送。事件（`ReleaseEvent`）含 `change_id`、種類、Watch（票區、票名、價格、`event_hex_id`）與偵測時間。poller 目前只以 log 記錄停用與失敗。動機見 proposal.md。

## Goals / Non-Goals

**Goals:**
- 以最少依賴實作 LINE push，並可用假 HTTP 傳輸離線測試。
- 失敗可重送且重送不重複。
- 管理者能察覺停用、持續失敗與 poller 失效。

**Non-Goals:**
- 不做 webhook、follow 綁定、多使用者、訂閱管理（POC 單一使用者）。
- 不做 Flex Message 或 rich menu，僅文字訊息。
- 不做雲端部署（`cloud-ip-spike`）。

## Decisions

1. **直接以 `httpx` 呼叫 push API**，不使用 `line-bot-sdk`：只用到單一端點，少一個依賴，且可沿用 `truststore` 處理公司 TLS 攔截。端點為 `POST https://api.line.me/v2/bot/message/push`，`Authorization: Bearer <token>`。
   - 替代方案：`line-bot-sdk`。待日後需要 webhook 時再引入；此決定與 `docs/motix.md` 的技術選型略有出入，實作時同步更正文件。
2. **目標使用者以環境變數指定**：`MOTIX_LINE_TOKEN`、`MOTIX_LINE_USER_ID`，管理者預設同一人，可用 `MOTIX_LINE_ADMIN_ID` 覆寫。POC 單一使用者，不需要 webhook 綁定；user ID 由使用者自 LINE Developers Console 取得。
3. **冪等重送**：以 `uuid5(固定命名空間, f"change:{change_id}")` 產生 `X-Line-Retry-Key`。同一事件重試得到同一個 key，LINE 會忽略重複請求。告警與心跳使用以內容與日期決定的 key。
4. **失敗分類**：以例外型別區分 `TransientError`（網路例外、5xx）、`AuthError`（401/403）、`QuotaError`（429）、`RejectedError`（其他 4xx）。四者皆讓 `notify` 丟出例外，維持待交付；差別在於 log 等級與是否觸發告警。同一次 `notify` 內不自動重試，重送交由 poller 下一輪處理，避免在限流時加壓。
5. **訊息格式**（純文字、台北時間 UTC+8，使用固定偏移而非 `zoneinfo` 以免 Windows 缺 tzdata）：
   ```
   【釋票】2026-11-30 15:29
   搖滾區 全票
   NT$6,880
   https://ticketplus.com.tw/activity/<32碼>
   ```
   開賣以「【開賣】」標示。購票連結由 `event_hex_id` 組出。不顯示剩餘張數。
6. **告警 hook**：`Poller` 新增選用的 `alert` 回呼（`Alerter` 介面，預設無動作）。poller 在「活動被停用」與「連續失敗達門檻」時呼叫。告警以「條件鍵」去重：同一鍵在條件解除（成功輪詢或重新啟用）前不重發；鍵集合保存在記憶體，並寫入 SQLite 的 `alerts_sent(key PK, sent_at)` 以避免重啟後洗版。
7. **推播連續失敗告警**：交付失敗計數由 `LineNotifier` 維護，連續達門檻時向管理者告警；但若 LINE 本身不可用，此告警可能同樣失敗，只記錄 log，不遞迴告警。
8. **每日心跳**：poller 迴圈在每日首次輪詢後（台北時間日期改變時）呼叫 `Alerter.heartbeat(summary)`，`summary` 含被追蹤票種數、最近成功輪詢時間與停用活動數。以 `alerts_sent` 的日期鍵保證每日至多一次。
9. **憑證檢查**：啟用 LINE 時於啟動檢查環境變數，缺少即以明確訊息結束。錯誤訊息與 log 只記錄 HTTP 狀態與 LINE 回傳的 `message` 欄位，不記錄 header 或 body 中的 `to`。user ID 若需顯示則遮罩為前 4 碼加 `…`。
10. **啟用方式**：CLI 新增 `--line` 旗標啟用 `LineNotifier`；未指定時維持 log 版。另有 `--test-line` 送測試訊息後結束。

## Risks / Trade-offs

- [LINE 免費方案每月訊息額度有限（約 200 則）] → 通知少量且心跳每日一則已佔約 30 則；額度用完回 429 時記錄並告警，文件註明需確認方案額度。
- [LINE 不可用時告警也送不出] → 僅記錄 log，並在 README 建議搭配本機觀察；不遞迴。
- [重送 key 只在 LINE 端保留有限時間] → 失敗事件於下一輪（約 1 分鐘）即重送，落在有效期內；超出時最壞情況是重複一則。
- [poller 掛掉時心跳停止，但無外部監控者察覺] → POC 接受；管理者以「未收到每日心跳」作為訊號，文件註明。
- [token 外洩] → 僅環境變數、不入 log 與資料庫；`.gitignore` 不需處理檔案憑證。
- [以 `uuid5` 產生 key 時 `change_id` 在資料庫重建後可能重複] → POC 接受；重建資料庫等同重新開始。

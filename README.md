# MOTIX

售票釋票通知系統（POC）。規格見 `docs/motix.md` 與 `openspec/`。

## 開發

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest
```

## 執行釋票偵測

1. 複製 `watches.example.toml` 為 `watches.toml`，填入活動網址與要追蹤的 `productId`
   （票種清單可由活動目錄取得；未知票種與抽選活動會在啟動時被拒絕）。
2. 啟動（Ctrl+C 結束）：

```powershell
.\.venv\Scripts\python -m motix --config watches.toml --db motix.db
```

- 預設每 60 秒（±10% jitter）輪詢一次；通知先以 log 輸出，同一票種 10 分鐘 cooldown 內不重複通知。
- 狀態存於 SQLite（`--db`），重啟後延續，不會誤報。
- 被限流時自動指數退避（上限 1 小時），連續 5 次後停用該活動並記錄錯誤；重新啟動且活動登記成功時會恢復輪詢。
- 首次觀察只建立基準，不通知。
- 設定檔為追蹤清單的唯一來源：從 `watches.toml` 移除的票種，重啟後停止輪詢，也不再送出它尚未送出的通知。
- 回應缺少票種或出現無法辨識的狀態（平台可能改版）會記錄 log，連續達 `alert_after_failures` 次會告警管理者。
- 偵測後超過 `max_event_age_seconds`（預設 1800 秒）仍未送出的通知視為過期，不再補發。

## LINE 通知

1. 在 LINE Developers Console 建立 Messaging API channel，取得 *channel access token*；並取得自己的 *user ID*（Basic settings 的 "Your user ID"），且需先加該官方帳號為好友。
2. 以環境變數設定（不要寫入設定檔，也不要提交到版本控制）：

```powershell
$env:MOTIX_LINE_TOKEN = "<channel access token>"
$env:MOTIX_LINE_USER_ID = "<你的 user ID>"
$env:MOTIX_LINE_ADMIN_ID = "<管理者 user ID，可省略，預設同上>"
```

3. 先送測試訊息確認設定，再以 `--line` 啟動：

```powershell
.\.venv\Scripts\python -m motix --test-line
.\.venv\Scripts\python -m motix --config watches.toml --db motix.db --line
```

- 釋票／開賣訊息含偵測時間（台北時間）、票區、票種、價格與購票連結，不含剩餘張數。
- 管理者會收到：活動被自動停用、連續請求失敗（`alert_after_failures`，預設 5）、回應連續異常、推播連續失敗的告警，以及每日一則心跳。**若某天沒收到心跳，代表 poller 可能已停止。**
- LINE 免費方案每月訊息額度有限（約 200 則；以官方現況為準），額度用完時推播會回 429 並記錄 log，事件保持待交付。
- 憑證無效（401／403）、額度用完（429）或其他 4xx 時暫停交付，從一個輪詢間隔開始逐次加倍（上限 1 小時）；網路錯誤與 5xx 則每輪重試。
- 不使用 `--line` 時，通知僅輸出到 log。

## Ticket Plus Provider

- 僅對公開資料發出唯讀 GET，使用明確的 User-Agent，不登入、不下單。
- 一個活動每輪只發一次票況請求，且不以打亂參數等方式繞過 CDN 快取。
- 端點為第三方觀察所得的非官方資料，可能隨時改版。
- 公司網路若有 TLS 攔截，Provider 使用作業系統信任庫；不要關閉憑證驗證。

### 線上 contract test（手動）

預設不執行，會對平台發出約 4 次請求。請保持低頻，不要放進 CI 或排程。

```powershell
$env:MOTIX_LIVE_EVENT_URL = "https://ticketplus.com.tw/activity/<32碼hex>"
.\.venv\Scripts\python -m pytest -m live -o addopts=""
```

離線 contract test（`tests/test_contract_offline.py`）使用 `tests/fixtures/` 的錄製樣本，會隨一般測試執行。


## 雲端 IP 探測（cloud-ip-spike）

評估資料中心 IP 是否被限流。與營運相同的低頻（預設 60 秒 ±10%，下限 30 秒）、單一請求、唯讀；連續 3 次 blocked 自動中止。結果為 JSON Lines，不含回應本文。

```powershell
# 本機基準與雲端各跑一份（同時段）
python -m motix.probe run --config watches.toml --label local --duration 24h --out local.jsonl
# 雲端（平台中立容器）：docker build -t motix-probe . ; docker run motix-probe run --config /app/watches.toml --label cloud-x --duration 24h > cloud.jsonl
python -m motix.probe report local.jsonl cloud.jsonl
```

- 判定：通過＝blocked 為 0 且成功率 ≥99%；可疑＝有 blocked 但皆恢復，或成功率 95–99%；失敗＝因連續 blocked 中止或成功率 <95%。雲端相較本機成功率差距 >5 個百分點會標示「環境差異」。
- `--egress-ip-url` 可明確指定自己的服務來記錄出口 IP；預設不向任何第三方查詢。
- 限制：24 小時結果只代表該時段與該出口 IP；`robots.txt` 為 `Disallow: /`，正式營運前仍須與平台確認。雲端執行會產生約 1,440 次請求與雲端費用，需先取得同意。
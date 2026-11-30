# MOTIX TODO

## 現況
- 已完成並歸檔：`ticketplus-provider`、`release-detection`、`line-notification`
- 進行中：`cloud-ip-spike`（程式與報告已完成，剩 4.3 與第 5 章實際探測）
- 測試：119 通過（`.\.venv\Scripts\python -m pytest -q`）

## 待辦

### 1. 補完 Dockerfile 驗證（openspec 4.3）
- [ ] 安裝 Docker（本機目前沒有 `docker` 指令）或改用雲端平台的 build
- [ ] `docker build -t motix-probe .`
- [ ] `docker run motix-probe --help` 確認可執行
- [ ] 勾選 `openspec/changes/cloud-ip-spike/tasks.md` 的 4.3

### 2. 準備設定與參數
- [ ] `Copy-Item watches.example.toml watches.toml`，改成真實活動 URL 與 `productId`
  （Dockerfile 內建的是範例檔，雲端要用真實設定請改 COPY 或用 volume 掛載）
- [ ] （選用）`--egress-ip-url`：指定自己的服務以記錄出口 IP；預設不查詢
- [ ] LINE 變數（營運階段才需要）：`MOTIX_LINE_TOKEN`、`MOTIX_LINE_USER_ID`、`MOTIX_LINE_ADMIN_ID`

### 3. 實際探測（openspec 第 5 章，需先取得使用者同意）
- [ ] 5.1 確認雲端平台、帳號、費用；約 1,440 次請求／24 小時
- [ ] 5.2 同時段執行本機對照與雲端探測各 24 小時
- [ ] 5.3 產出對照報告並記錄結論
  - 通過 → 進入部署規劃
  - 失敗 → 評估替代方案（住宅 IP、其他平台等）
- [ ] 正式營運前與平台確認條款（`robots.txt` 為 `Disallow: /`）

### 4. 收尾
- [ ] 完成後 `/opsx-archive` 歸檔 `cloud-ip-spike`
- [ ] 更新 `docs/motix.md` 風險表結論

## 參數速查（`python -m motix.probe run`）
| 參數 | 預設 | 說明 |
|---|---|---|
| `--config` | 必填 | `watches.toml`，取第一個活動 |
| `--label` | 必填 | 環境標籤，如 `local`、`cloud-x` |
| `--duration` | `24h` | 支援 `90s`、`30m`、`24h` |
| `--interval` | `60` 秒 | 下限 30 秒，±10% jitter |
| `--max-blocked` | `3` | 連續 blocked 次數達標即中止（結束碼 3） |
| `--out` | stdout | JSON Lines 結果檔 |
| `--egress-ip-url` | 無 | 記錄出口 IP |

## 後續執行步驟

```powershell
# 0. 環境與測試
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest -q

# 1. 快速冒煙（2 分鐘，確認設定可用）
.\.venv\Scripts\python -m motix.probe run --config watches.toml --label smoke --duration 2m --out smoke.jsonl
.\.venv\Scripts\python -m motix.probe report smoke.jsonl

# 2. 本機 24h 基準（與雲端同時段開始）
.\.venv\Scripts\python -m motix.probe run --config watches.toml --label local --duration 24h --out local.jsonl

# 3. 雲端 24h（取得同意後）
docker build -t motix-probe .
docker run motix-probe run --config /app/watches.toml --label cloud-x --duration 24h > cloud.jsonl

# 4. 對照報告
.\.venv\Scripts\python -m motix.probe report local.jsonl cloud.jsonl
```

判定：通過＝blocked 0 且成功率 ≥99%；可疑＝有 blocked 但恢復，或 95–99%；失敗＝連續 blocked 中止或 <95%。雲端與本機成功率差 >5 個百分點會標示「環境差異」。

## 營運（探測通過後）
```powershell
.\.venv\Scripts\python -m motix --test-line
.\.venv\Scripts\python -m motix --config watches.toml --db motix.db --line
```

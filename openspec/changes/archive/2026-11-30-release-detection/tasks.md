# Tasks

## 1. 判定邏輯

- [x] 1.1 實作 `decide` 與釋票／開賣判定純函式，單元測試涵蓋釋票、開賣、其他變化不通知、首次觀察、`unknown` 不更新
- [x] 1.2 實作 cooldown 判定純函式，單元測試涵蓋 cooldown 內外與可設定時間

## 2. 儲存

- [x] 2.1 實作 SQLite schema 與資料存取（`watches`、`product_state`、`status_changes`、`deliveries`、`event_health`），測試確認 `deliveries.change_id` 唯一約束與重啟後延續狀態
- [x] 2.2 實作狀態更新交易：僅在狀態改變時寫入 `status_changes` 並更新 `last_status`，測試確認狀態未變時不寫入

## 3. Watch 設定

- [x] 3.1 實作 TOML 設定載入與驗證（網址、`productId` 清單），測試涵蓋有效、無效網址
- [x] 3.2 整合 Provider 目錄驗證：拒絕未知票種與抽選活動，以 `tests/fixtures/` 樣本測試，並確認顯示票區與價格

## 4. Poller

- [x] 4.1 實作單輪處理：每活動一次請求、逐票種判定、寫入變化並呼叫 notifier；以假 Provider 測試每活動僅一次請求與已結束票種不再輪詢
- [x] 4.2 實作失敗與缺漏處理（請求失敗、缺票種、`unknown`），測試確認 `last_status` 不變且恢復後不誤報
- [x] 4.3 實作排程（60 秒加 jitter、各活動 `next_due`），以可注入時鐘測試間隔
- [x] 4.4 實作限流指數退避與連續失敗自動停用，並更新 `event_health`；測試涵蓋退避上限、停用與其他活動不受影響

## 5. 交付與整合

- [x] 5.1 實作 `Notifier` 介面與 log 實作，交付成功後才寫 `deliveries`；測試確認失敗可重送、成功後不重複
- [x] 5.2 建立可執行入口（載入設定、啟動輪詢、可由 Ctrl+C 結束），以合成狀態序列端到端測試釋票事件被交付一次
- [x] 5.3 撰寫 README 的設定與執行說明，並確認文件中的指令可執行

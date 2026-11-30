# Tasks

## 1. 專案骨架與回應驗證

- [x] 1.1 建立 Python 3.12 專案結構與依賴（`httpx`、`cryptography`、`pytest`），確認 `pytest` 可執行
- [x] 1.2 對一個真實活動做單次唯讀請求（目錄與票況），將回應存為樣本 fixture，並確認 `result.product[]` 欄位與 `isLottery` 位置；若與 design 不符則更新 spec（已驗證：無需解密、無 `count`，已更新 spec/design）

## 2. 純邏輯

- [x] 2.1 實作狀態正規化與可購判定（含 `count` 無值、為 0 的情況），單元測試涵蓋 spec 中所有相關 scenario
- [x] 2.2 實作活動網址解析（32 碼 hex），單元測試涵蓋有效與無效網址

## 3. Provider 實作

- [x] 3.1 實作 HTTP 客戶端（固定逾時、明確 User-Agent、僅 GET），以測試確認請求特徵
- [x] 3.2 實作目錄取得與 Event / Session / Area / Product 對應，以 fixture 測試完整與失敗情境
- [x] 3.3 實作單次請求查詢整場票種票況，測試確認只發一次請求且參數未被打亂或加隨機值
- [x] 3.4 實作抽選活動偵測，以抽選與一般活動 fixture 測試
- [x] 3.5 實作限流偵測（403／429／`errCode 110`）並區分一般失敗，測試確認不自行重試

## 4. Contract test 與文件

- [x] 4.1 建立離線 contract test（驗證欄位結構），缺欄位時失敗並指出欄位
- [x] 4.2 建立手動觸發的線上 contract test，預設不在一般測試中執行，並於 README 說明用法與低頻原則

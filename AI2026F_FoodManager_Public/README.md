# 食在不浪費 — FoodManager 公開部署版

- 版本：1220完整初版（2026/12/26 部署檔案整合）
- 正式網站：https://foodmanager-nwem.onrender.com
- Render Root Directory：`AI2026F_FoodManager_Public`
- 部署方式：Dockerfile（由 Gunicorn 啟動 `code/public_app.py`）
- 健康檢查：`/healthz`

本資料夾保留公開展示需要的程式、示範資料、模型及網頁。效期規則庫維持 24 條，並合併最新食材狀態介面、照片上傳修正及條碼自動同步功能。無適用規則或未確認保存條件時，不任意估算效期。

## 目錄

- `code/`：Python 程式與公開版單元測試。
- `input/`：規則庫及公開展示所需資料。
- `output/`：已訓練 SVM 模型與示範分析結果。
- `web/`：HTML、CSS、JavaScript。
- `Dockerfile`、`render.yaml`、`requirements.txt`：部署設定與依賴。

## 部署

將整個 `AI2026F_FoodManager_Public` 資料夾放在 GitHub repository 的第一層，保留現有 Render Root Directory 設定。Commit 後部署最新版本。

公開版不含食材原始訓練照片、完整前處理資料與依賴私有資料的整合測試。完整課堂繳交專案請另外保存。公開網站的庫存為匿名瀏覽器工作階段暫存，不能作為長期儲存。食材效期僅供課堂規劃參考，食品標示與實際安全條件優先。

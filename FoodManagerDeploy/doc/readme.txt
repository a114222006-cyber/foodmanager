食在不浪費 — FoodManagerDeploy
版本：1220完整初版（v3.1 修正版）
整理日期：2026/12/28
公開網站：https://foodmanager-nwem.onrender.com

本資料夾為 GitHub / Render 精簡公開部署版，不是課堂完整繳交版。
code/：Python 載入、推論、搜尋、模型及 API；code/web/：HTML/CSS/JavaScript。
library/：第三方套件版本與安裝說明。
input/：規則、示範庫存、料理及模擬模型資料。
output/：部署需要的已訓練 SVM 與模型評估摘要。
doc/：部署與執行說明（私人書面報告、簡報及照片不公開）。

部署至既有 foodmanager GitHub repository：
1. 解壓縮 ZIP；GitHub main 根層使用一個 FoodManagerDeploy 目錄。
2. 檔案必須進入該目錄，不可再套一層同名資料夾。
3. 確保 Render 現有服務 Root Directory = FoodManagerDeploy。
4. Dockerfile Path = ./Dockerfile（相對於 Root Directory）。
5. 使用原有服務與 main 分支部署，無須建立新服務或更改網址。
6. 等待部署成功，重新整理正式網站並測試各項功能。
如果採手動覆寫方式，先備份舊版本；不可讓 Render 在上傳未完成時使用缺少必要檔案的版本。

選用本機測試（Python 3.12）：
    python -m pip install -r requirements.txt
    python code/app.py
瀏覽 http://127.0.0.1:8000/。
已附模型可直接使用；原始／前處理訓練照片及特徵不在公開版本，無法由本包重訓 SVM。
保留前處理與訓練原始程式供參考。要重訓請使用完整課堂版。
公開網站為暫存式匿名示範，服務重啟或工作階段到期會遺失庫存，並非正式食品安全或長期雲端儲存系統。
食材效期僅是規劃估算；無依據時不猜測。口味及浪費模型使用模擬資料。
公開前應確認資料、食譜及照片訓練成果的授權與組員同意。

本精簡部署資料夾於 2026/12/28 通過 10 項真實 Chromium 操作檢查（本機 Gunicorn），測試用照片從完整課堂版外部提供，不打包入公開版。未實際部署至 Render。

本次為 GitHub 網頁上傳用 ZIP，省略非必要的 .gitignore 與 .dockerignore 隱藏檔；不要混入課堂完整版、個人庫存、快取或其他私人資料。程式及模型與 12/28 已驗證的公開版本完全相同。

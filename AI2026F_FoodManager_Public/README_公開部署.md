# 食在不浪費｜Public 雲端課堂展示版

此資料夾是獨立的部署副本，不要用它取代原始課堂專案或訓練資料。
保留原本規則引擎、搜尋演算法、網頁與既有 SVM 模型，另新增匿名分離的暫存庫存。
部署成功後，任何持有公開網址的訪客都可使用，不必連同一個 Wi-Fi，也不需要你開著 Mac。
目前尚未在 Render 帳號內建置或發布，因此本 ZIP 並非已上線網站。

## 1. Render 部署流程

1. 下載並解壓縮這個 ZIP。進入內層 AI2026F_FoodManager_Public。
2. 在 GitHub 建立一個 **Private** repository。上傳此資料夾中的內容，確認 GitHub 根目錄有 Dockerfile、requirements.txt、render.yaml、code、input、web、output。不要把原本的完整訓練照片、個人庫存或任何密碼一起上傳。
3. 開啟 https://dashboard.render.com/ ，以自己的帳號登入。
4. New → Web Service，連接 GitHub 後選擇該 repository。
5. Language / Runtime 選 Docker（Dockerfile 已內含啟動指令及系統套件）。選擇 Free 方案，而非付費方案。Health Check Path 可設 /healthz。
6. Create Web Service。等待建置完成，Render 顯示 Live 後使用它提供的正式 HTTPS 網址（通常為 *.onrender.com）。不要把範例網址當成實際地址。
7. 用手機行動網路與電腦分別開啟該網址。新增食材後查看 Fire Log、料理搜尋，再用另一個瀏覽器確認不會看到前一個瀏覽器修改的庫存。

Render 會自動設定 RENDER_EXTERNAL_URL；本程式以該正式網址檢查 Host 與 Origin，不需手動填 IP。
如更改自訂網域，需設定 PUBLIC_ORIGIN 為完整 HTTPS 網址（不含結尾斜線）。
Dockerfile 使用 PORT 環境變數，預設 10000；Gunicorn 單 worker、2 threads，匿名暫存服務不得自行加多 workers。

Render 官方文件：
- https://render.com/docs/docker
- https://render.com/docs/web-services
- https://render.com/docs/free
- https://render.com/docs/environment-variables

## 2. 公開資料保護與限制
- 每個瀏覽器收到獨立、隨機匿名工作階段 cookie，只能操作自己的示範庫存。
- 不需要帳號，也沒有永久身分識別。閒置約 2 小時、清除 cookie 或服務重啟後，資料可能重設。請勿輸入個資、私人照片或正式食品庫存。
- 此部署包沒有原始食材照片與前處理訓練照片。原始的 ML 資料與書面作業請保留在原專案。
- 只使用示範資料（10 筆庫存、16 條規則、20 道簡化搜尋食譜、25 道獨立口味推薦食譜、200 筆模擬浪費紀錄）。效期與食譜估算不等於食品安全判斷。
- 公開版包含組員訓練好的 SVM 模型檔與辨識程式；部署前請確認模型及使用資料的授權和組員同意。此版本不公開模型下載。
- Dockerfile 已準備 OpenCV headless、pyzbar / ZBar、Pillow 等依賴；Python 套件與模型相容性、實際辨識及雲端資源需要建置後確認（模型檔記錄 scikit-learn 1.9.1，因此部署依賴先依此版本設定）。
- Decision Tree 已串接口味推薦頁，使用 40 位虛擬使用者的模擬資料；不是真人問卷、不修改原搜尋食譜。KNN、K-means、Linear Regression 仍待串接。詳見 README_決策樹整合.md。
- Free 方案可能在無流量約 15 分鐘後休眠，重新開啟需等待約一分鐘；執行時檔案可能在重啟後消失。免費方案記憶體有限，SVM 影像處理是否能在該方案穩定運作須實測。不要自動升級方案。
- 這是課堂匿名展示，不是有帳號、永久資料庫、服務保證的正式商業系統。

## 3. 開發與驗證
以保留的 Python API 與現有前端執行。

```bash
python3 code/test_forward_chaining.py
python3 code/test_menu_search.py
python3 code/test_public_app.py
python3 code/test_decision_tree.py
```

整合後 15 + 16 + 8 + 7 項測試通過；公開入口的 8 項檢查涵蓋兩個瀏覽器獨立庫存、真實推論／搜尋、跨來源防護、未登入工作階段拒絕修改、原始檔案無法 URL 下載及閒置清理。
尚未在 Render 執行 Docker 建置：本開發環境沒有 Docker、Gunicorn、OpenCV 及 ZBar；雲端發布後仍需驗證真實手機照片辨識。

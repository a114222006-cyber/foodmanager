# 食在不浪費 — Decision Tree 整合版

## 1. 新增功能

在原本 FoodManager 主程式接上組員的非深度學習決策樹。
網頁左側新增「口味推薦」，使用者選擇能接受的辣度、蛋奶素偏好、偏好料理類型、是否喜歡甜食後，按下「執行決策樹預測」。
後端使用 sklearn DecisionTreeClassifier（max_depth=4），實際以清理後的 400 筆模擬資料訓練，輸出每道料理分類（可能喜歡／可能不喜歡）及喜歡分數。分數是模型葉節點內的正類比例，不是經校準的真實使用者喜好機率。

## 2. 檔案對照

| 位置 | 用途 |
|---|---|
| code/app.py | 既有主程式，新增 POST /api/decision-tree 及模型狀態 |
| code/decision_tree.py | 保留組員原本的原始／前處理資料比較，新增可供主程式呼叫的模型訓練及推論函式 |
| code/make_taste_dataset.py | 組員的模擬偏好資料製作程式（平時使用網頁不用重跑） |
| code/test_decision_tree.py | 7 項整合測試 |
| input/taste_raw.csv | 420 列模擬原始資料（含刻意加入的髒資料） |
| input/taste_clean_truth.csv | 400 列模擬乾淨標準答案，供離線評估使用 |
| input/recipe_features.csv | 25 道食譜的決策樹特徵 |
| input/recipes_decision_tree.json | 組員食譜庫，保留 R001–R025 編號與原始來源欄位 |
| output/decision_tree_folds.csv | 深度 3、4、5 的 5 折交叉驗證結果 |
| output/decision_tree_summary.csv | 平均 Accuracy、Precision、Recall |
| output/decision_tree_example_tree.txt | 深度 4 第一折的樹文字示例 |
| web/index.html、web/app.js | 新增口味推薦頁與 AJAX API 呼叫 |

既有 input/recipes.json 為 M01–M20 搜尋用示範食譜，保持原檔不變；原本的規則推論、搜尋、庫存、SVM 與條碼辨識流程保持不變。兩套食譜編號與內容不同，未直接取代搜尋用知識庫。
本次只整合 Decision Tree，未接入同一附件中的 KNN，也不更動 K-means 或 Linear Regression 模組。
決策樹模型在程序第一次使用時訓練並快取，不另外下載模型或保存訪客口味資料。

## 3. 本機執行（Mac / Spyder 的 Anaconda Terminal）

解壓後進入 AI2026F_FoodManager_Public 資料夾（在終端機輸入 cd 加實際路徑），執行：

```bash
python3 code/app.py
```

開啟 http://127.0.0.1:8000 ，點選側欄「口味推薦」。
若缺少決策樹套件，可在目前的 Anaconda 環境補裝 numpy、pandas、scikit-learn。
部署用 requirements.txt 保留原本 SVM 相容版本鎖定，不宜自行降級或升級 SVM 依賴。

也可用以下指令重新執行組員原來的離線評估：

```bash
python3 code/decision_tree.py
python3 code/test_decision_tree.py
```

執行 make_taste_dataset.py 將重新產生模擬輸入資料，正常使用網站不需要做這一步。

## 4. 評估與限制

資料為 40 位虛擬使用者 × 10 道食譜，不是真人問卷。標籤由預設的料理與口味規則及隨機雜訊生成。
原始資料中刻意加入標籤不一致、缺值、別名與重複資料。
依模擬使用者分組的 5 折交叉驗證（同一位虛擬使用者不跨越訓練與測試，兩種方法使用相同測試集）在深度 4 的平均結果為：

| 資料 | Accuracy | Precision | Recall | 平均訓練筆數 |
|---|---:|---:|---:|---:|
| 原始 | 0.633 | 0.662 | 0.793 | 78.4 |
| 前處理後 | 0.735 | 0.719 | 0.916 | 320.0 |
| 多數類基準 | 0.595 | 0.595 | 1.000 | 320.0 |

以上數值只能展示清理與分類流程，不表示對真人的準確率。
食譜的料理類型、烹調方式、辣度及素食特徵由組員自行分類，並非來源原文。
偏好模型不考量食材庫存、效期、過敏原或食品安全。蛋奶素選項額外依組員的 vegetarian_ovo 特徵過濾，實際成分仍需使用者確認。

## 5. 驗證與部署

- 已在 Python 環境（scikit-learn 1.8.0）重跑離線評估，結果與組員原始報告相符。
- 既有規則引擎 15 項、搜尋 16 項、公開 WSGI 8 項與新增決策樹 7 項測試皆通過。
- 新決策樹測試涵蓋實際分類、不同偏好、輸入驗證、素食標示過濾、模型快取、庫存與搜尋原狀及公開 API。
- JavaScript 語法已檢查；本開發環境的 Chromium 執行檔缺失，未完成真實瀏覽器畫面操作驗證。
- Render / GitHub 部署未執行，原本 SVM 模型也未重新訓練或進行影像測試。上傳前保留目前的 Dockerfile 與 Render 設定；確認原部署的 scikit-learn 版本相容，再依原有部署流程重新建置。

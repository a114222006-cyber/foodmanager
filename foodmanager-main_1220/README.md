# 食在不浪費—AI 智慧食材效期管理與料理推薦系統

**專案名稱：** AI2026F_FoodManager_Public  
**課程：** AI2026F 人工智慧  
**版本：** 決策樹整合版（2026/12/20）

## 1. 專題簡介

本系統以食材管理及減少食材浪費為目標，將食材登入、影像與條碼辨識、效期估算、即期食材料理規劃、個人化口味分類整合至互動網頁。主要採用 Python、HTML、CSS、JavaScript，以及非深度學習的人工智慧方法。

使用者可以登錄食材、保存位置、放入日期及數量，查看效期推論結果，再透過搜尋演算法產生料理規劃；亦可輸入口味偏好，以決策樹分類可能喜歡的料理。所有效期與食譜估算只供課堂示範與規劃參考，不等同食品安全判定。

本資料夾為獨立公開部署副本，包含程式、必要示範資料與既有 SVM 模型；不包含原始食材照片及完整訓練資料，不應取代小組的原始課堂訓練專案。

## 2. 系統功能與 AI 方法

| AI 方法 | 功能 | 對應程式／資料 | 整合狀態 |
|---|---|---|---|
| Rule Base | 建立知識庫，保存食材效期與保存條件規則 | `input/rules.json` | 已整合 |
| Logic Reasoning | 依事實及規則進行前向推論 | `code/forward_chaining.py` | 已整合 |
| Searching | 比較料理組合的補買成本與估計浪費 | `code/menu_search.py` | 已整合 |
| Machine Learning：SVM | 五類食材影像分類 | `code/train_svm_improved.py`、`code/predict_food.py` | 已整合模型 |
| Machine Learning：Decision Tree | 料理口味偏好分類 | `code/decision_tree.py` | 已整合（模擬資料） |
| Machine Learning：KNN | 近鄰推薦 | — | 尚未整合 |
| Machine Learning：K-means | 食材使用行為分群 | — | 尚未整合 |
| Machine Learning：Linear Regression | 迴歸預測 | — | 尚未整合 |

### 2.1 Rule Base 與 Logic Reasoning

- 知識庫含 16 條示範規則，將食材種類、保存區域、保存條件及日期等事實與規則條件配對。
- 使用 Production System（產生式系統）與 Forward Chaining（前向推論）：建立工作記憶 → 規則比對 → 解決衝突（依優先序） → 執行規則 → 更新事實 → 重複推論，直到無可執行規則或達停止條件。
- 系統保留 Fired Rules 的執行順序、規則依據與推論結果，網頁「效期推論」可查看 Fire Log。
- 專家規則的來源資訊保留於規則庫；推論結果僅是示範估算，不能以此保證食材仍可食用。

### 2.2 Searching

以既有搜尋商品／食譜知識庫（20 道簡化示範食譜）與食材庫存為輸入，以補買成本、估計浪費等權重進行料理規劃，並比較不同搜尋方法：

| 演算法 | 搜尋優先依據 |
|---|---|
| BFS | 逐層展開 |
| UCS | 已累積的成本 g |
| Greedy Best-First Search | H1 + H2 + H3 |
| A* Search | g + H1 + H3 |
| A*（h = 0） | 以零啟發值進行對照 |

啟發式規則：
- H1：估計在期限前無法使用的食材所造成之最低浪費成本。
- H2：剩餘可用期限很短的未使用食材所形成的急迫度（只用於 Greedy）。
- H3：下一步料理的最低補買成本。

原有搜尋食譜與決策樹食譜庫使用不同編號，兩者暫不互相取代。

### 2.3 Machine Learning：SVM 食材影像辨識

辨識類別：蘋果（apple）、雞蛋（egg）、檸檬（lemon）、洋蔥（onion）、番茄（tomato）。

原始組員實驗每類 50 張、共 250 張照片；訓練集 200 張、測試集 50 張（每類 10 張測試照片）。資料包含原有照片、Grocery Store Dataset 及初步篩選的網路雞蛋照片，來源與授權仍應逐項確認。

前處理與特徵：
1. 影像統一尺寸為 224 × 224，以 GrabCut 嘗試去除背景，失敗時保留原影像。
2. 取 HSV 顏色、面積比例及圓度等特徵。
3. 改良版加入 HSV 顏色直方圖與 NumPy 實作的 HOG，總計 2,289 維特徵。
4. 基準模型在訓練流程內標準化；改良版使用訓練集交叉驗證選擇 SVM 參數。避免以全體樣本預先標準化後直接進行測試評估。
5. 使用者須確認辨識結果，再更新庫存。

#### 原有 SVM 實驗結果（組員 B 紀錄）

| 指標 | 基準 SVM | 改良版 SVM |
|---|---:|---:|
| 測試準確率 | 52.00% | 68.00% |
| Macro Precision | 0.5400 | 0.7143 |
| Macro Recall | 0.5200 | 0.6800 |
| Macro F1-score | 0.5028 | 0.6833 |
| 正確辨識張數 | 26/50 | 34/50 |

改良版最佳參數：C = 10、gamma = 0.0001；訓練集交叉驗證準確率 65.50%。在相同測試集上，改良版準確率增加 16 個百分點。

改良版混淆矩陣（列為實際類別，欄為預測類別）：

| Actual / Predicted | apple | egg | lemon | onion | tomato |
|---|---:|---:|---:|---:|---:|
| apple | 6 | 1 | 2 | 1 | 0 |
| egg | 2 | 8 | 0 | 0 | 0 |
| lemon | 1 | 0 | 7 | 2 | 0 |
| onion | 0 | 2 | 1 | 7 | 0 |
| tomato | 1 | 3 | 0 | 0 | 6 |

原組員單張辨識測試輸出為 `Predicted food: apple`，測試圖片來自既有資料集，非獨立外部驗證。原實驗環境記錄 Python 3.14.8、OpenCV 5.1.0。小型資料集、相似影像、各類資料來源差異及沿用相同測試集可能導致偏誤，因此仍應以開發過程未使用的新照片測試。此次整合沿用既有模型，未重新訓練 SVM。

### 2.4 Machine Learning：Decision Tree 料理口味分類

使用 sklearn 的 DecisionTreeClassifier（max_depth = 4），依據使用者選擇的辣度、素食偏好、偏好料理類型及甜食偏好，搭配食譜特徵進行分類。

- 原始資料：420 列模擬資料，刻意加入缺值、重複資料、不同標籤及類別別名。
- 前處理後資料：40 位虛擬使用者 × 10 道食譜，共 400 筆。
- 食譜特徵：25 道料理，原始來源欄位保留，料理類型、烹調方式、辣度及素食特徵為組員自行分類。
- 評估：依虛擬使用者分組進行 5 折交叉驗證，原始及前處理後方法使用相同測試資料；同一位使用者不會同時出現在訓練與測試資料。
- 網頁實際推論：第一次使用時，以清理後的完整模擬資料訓練並快取模型，再依偏好輸入預測各道料理，顯示可能喜歡／可能不喜歡及喜歡分數。不需要預先下載決策樹模型。

| 深度 4 資料組別 | Accuracy | Precision | Recall | 平均訓練筆數 |
|---|---:|---:|---:|---:|
| 原始 | 0.633 | 0.662 | 0.793 | 78.4 |
| 前處理後 | 0.735 | 0.719 | 0.916 | 320.0 |
| 多數類基準 | 0.595 | 0.595 | 1.000 | 320.0 |

前處理後準確率為 73.5%，較原始 63.3% 增加 10.2 個百分點。本結果只展示模擬資料前處理及分類流程，並非真實使用者準確率。分數是決策樹葉節點的正類比例，不是經校準的實際喜好機率。

決策樹不考量目前庫存、效期及過敏原；蛋奶素選項另依食譜資料的 vegetarian_ovo 欄位過濾，完整實際成分仍須自行確認。

## 3. 系統架構與運作流程

```text
使用者（瀏覽器）
       │
       ▼
web/index.html + style.css + app.js
       │ HTTP / JSON API
       ▼
code/app.py（FoodManager 主程式） ─ code/public_app.py（公開 WSGI 入口）
       │
       ├── forward_chaining.py + rules.json  → 效期推論與 Fire Log
       ├── menu_search.py + recipes.json     → 料理規劃
       ├── predict_food.py + SVM model       → 食材辨識
       └── decision_tree.py + taste 資料     → 口味偏好分類
```

網頁功能分為總覽、食材庫存、食材登入、效期推論、料理規劃、口味推薦及浪費分析。

## 4. 專案層級結構

以下以解壓縮後的實際專案根目錄 `AI2026F_FoodManager_Public/` 為準。外層 `foodmanager-main/` 為 ZIP 包裝資料夾。

```text
AI2026F_FoodManager_Public/
├── code/
│   ├── app.py
│   ├── public_app.py
│   ├── forward_chaining.py
│   ├── menu_search.py
│   ├── preprocess_data.py
│   ├── train_svm_improved.py
│   ├── predict_food.py
│   ├── make_taste_dataset.py
│   ├── decision_tree.py
│   ├── test_forward_chaining.py
│   ├── test_menu_search.py
│   ├── test_public_app.py
│   └── test_decision_tree.py
├── input/
│   ├── rules.json
│   ├── inventory.json
│   ├── inventory_insufficient.json
│   ├── search_inventory.json
│   ├── search_config.json
│   ├── search_config_no_purchase.json
│   ├── recipes.json
│   ├── recipes_demo.json
│   ├── raw_waste_log.csv
│   ├── recipe_features.csv
│   ├── recipes_decision_tree.json
│   ├── taste_raw.csv
│   └── taste_clean_truth.csv
├── output/
│   ├── search_demo_reasoning/
│   │   └── reasoning_result.json
│   ├── svm_improved/
│   │   ├── svm_model.joblib
│   │   └── svm_model_info.json
│   ├── decision_tree_folds.csv
│   ├── decision_tree_summary.csv
│   └── decision_tree_example_tree.txt
├── web/
│   ├── index.html
│   ├── style.css
│   └── app.js
├── Dockerfile
├── render.yaml
├── requirements.txt
└── README.md
```

### 4.1 程式及資料用途

| 路徑 | 功能 |
|---|---|
| `code/app.py` | FoodManager 本機主程式與 JSON API；含 POST /api/decision-tree |
| `code/public_app.py` | 公開部署 WSGI 入口、匿名暫存工作階段 |
| `code/forward_chaining.py` | 前向推論引擎 |
| `code/menu_search.py` | 菜單搜尋、成本與演算法比較 |
| `code/preprocess_data.py` | 原有影像前處理 |
| `code/train_svm_improved.py` | 改良版 SVM 訓練 |
| `code/predict_food.py` | SVM 單張食材照片辨識 |
| `code/make_taste_dataset.py` | 產生模擬口味資料 |
| `code/decision_tree.py` | 決策樹前處理、訓練、評估及線上預測 |
| `code/test_*.py` | 各功能自動化測試 |
| `input/rules.json` | 知識庫規則與來源 |
| `input/inventory*.json` | 推論測試庫存 |
| `input/search_inventory.json`、`search_config*.json` | 搜尋測試庫存與條件 |
| `input/recipes.json`、`recipes_demo.json` | 搜尋用 20 道示範食譜（M01–M20） |
| `input/raw_waste_log.csv` | 200 筆模擬浪費紀錄 |
| `input/recipe_features.csv` | 決策樹食譜特徵 |
| `input/recipes_decision_tree.json` | 決策樹 25 道食譜（R001–R025） |
| `input/taste_raw.csv` | 模擬原始口味資料 |
| `input/taste_clean_truth.csv` | 模擬乾淨標準答案（離線評估） |
| `output/search_demo_reasoning/` | 示範推論結果 |
| `output/svm_improved/` | 既有改良版 SVM 模型與模型資訊 |
| `output/decision_tree_folds.csv` | 各深度與各折評估結果 |
| `output/decision_tree_summary.csv` | 各深度平均 Accuracy、Precision、Recall |
| `output/decision_tree_example_tree.txt` | 深度 4 第一折決策樹文字範例 |
| `web/` | HTML 介面、CSS 樣式、JavaScript 互動 |
| `requirements.txt` | Python 套件清單（保留既有模型相容版本設定） |
| `Dockerfile`、`render.yaml` | Render 容器、啟動與健康檢查設定 |

本機首次運行可能產生 `data/` 資料夾，用來儲存本機狀態；其非原始交付資料，亦不應上傳私人庫存至公開網站。

## 5. 本機執行方式

### 5.1 環境

- 建議使用專案既有 Python／Anaconda 環境。
- Python 依賴請參照 `requirements.txt`。決策樹需要 numpy、pandas、scikit-learn；影像辨識另需 OpenCV、joblib、Pillow，以及條碼辨識的 pyzbar 與系統 ZBar 函式庫。
- 原模型資訊記錄的 scikit-learn 1.9.1 為本包原先的部署版本設定。請勿僅為重新安裝套件而任意更改 SVM 的版本；部署前仍需確認真實相容性。

若在現有 Anaconda 環境缺少決策樹相關套件，請先確認環境及既有模型版本，補齊 numpy、pandas、scikit-learn。

### 5.2 啟動系統（Mac Terminal／Anaconda 環境）

1. 解壓縮 ZIP。
2. 在 Terminal 使用 `cd` 進入內層 `AI2026F_FoodManager_Public`，例如：

   ```bash
   cd "/實際路徑/foodmanager-main/AI2026F_FoodManager_Public"
   ```

3. 啟動本機主程式：

   ```bash
   python3 code/app.py
   ```

4. 瀏覽器開啟 http://127.0.0.1:8000 。如要停止程式，在 Terminal 按 Control+C。

Windows 可依實際安裝環境使用 `python code/app.py`。

### 5.3 功能操作

1. 食材登入：輸入食材、保存資訊、數量等；影像或條碼辨識後須人工確認。
2. 食材庫存：管理已輸入的食材。
3. 效期推論：查看推論結果與 Fired Rules。
4. 料理規劃：比較搜尋演算法的料理規劃結果。
5. 口味推薦：選擇四項口味偏好後，按下「執行決策樹預測」。
6. 浪費分析：查看模擬浪費資料的描述性統計，並非 K-means 或 Linear Regression 的預測。

### 5.4 重新執行決策樹評估（非啟動網站必要步驟）

在專案根目錄執行：

```bash
python3 code/decision_tree.py
python3 code/test_decision_tree.py
```

如需重新建立模擬資料，另執行 `python3 code/make_taste_dataset.py`（會重新產生輸入資料，正常使用網站不必執行）。

### 5.5 SVM 原始訓練實驗（只在具備完整訓練資料的原課堂專案執行）

原課堂專案另外包含 `input/raw_images/`、`input/processed_images/`、`input/raw_food_features.csv`、`input/processed_food_features.csv`、`code/train_svm.py`、`output/svm/` 與 `doc/` 中的來源及檔名對照等；**上述資料不包含在本公開部署 ZIP 中**。

有完整原始資料及基準訓練程式時，才可在原課堂專案根目錄執行以下指令（以 macOS/Linux 路徑為例；Windows 可依環境使用 python）：

```bash
python3 -c "import runpy; runpy.run_path('code/preprocess_data.py')['process_food_images']()"
python3 code/train_svm.py
python3 code/train_svm_improved.py
python3 code/predict_food.py input/raw_images/apple/apple_001.jpg
```

本部署版已有 `output/svm_improved/svm_model.joblib`，正常使用網站不必重新訓練。

## 6. GitHub 與 Render 部署

若已建立 GitHub repository 或 Render 服務，更新原本部署根目錄中的檔案即可，不必重新建立服務。保持現有的 Root Directory 設定與相對路徑一致：若 GitHub 根目錄有外層包裝，Render 的根目錄應指向 `AI2026F_FoodManager_Public`；若直接上傳內層內容，則以 GitHub 根目錄為部署根目錄。

首次建立服務時，可依原部署規劃：

1. 建立 Private GitHub repository，上傳內層專案內容，確認部署根目錄內有 Dockerfile、requirements.txt、render.yaml、code/、input/、output/、web/。
2. 在 https://dashboard.render.com/ 連接 GitHub 並建立 Web Service。
3. Runtime 選 Docker；原設定使用 Free 方案，Health Check Path 設 `/healthz`。
4. 建置成功並顯示 Live 後，以 Render 提供的正式 HTTPS 網址開啟網站。
5. 使用電腦與手機各自開啟網站，驗證新增食材、Fire Log、料理搜尋、決策樹口味推薦，以及不同瀏覽器庫存隔離。

系統使用 Render 提供的 RENDER_EXTERNAL_URL 確認 Host 與 Origin；如使用自訂網域，將 PUBLIC_ORIGIN 設定為完整 HTTPS 網址（不含結尾斜線）。
Dockerfile 使用 PORT 環境變數（預設 10000），以 Gunicorn 單 worker、2 threads 啟動 `public_app:application`；因匿名庫存在程序內暫存，不宜自行增加 worker 數量。

原部署規劃參考：
- https://render.com/docs/docker
- https://render.com/docs/web-services
- https://render.com/docs/free
- https://render.com/docs/environment-variables

## 7. 測試與驗證

在專案根目錄執行：

```bash
python3 code/test_forward_chaining.py
python3 code/test_menu_search.py
python3 code/test_public_app.py
python3 code/test_decision_tree.py
```

| 測試項目 | 上次整合驗證 |
|---|---:|
| 規則引擎／前向推論 | 15 項通過 |
| 料理搜尋 | 16 項通過 |
| 公開 WSGI 入口 | 8 項通過 |
| Decision Tree | 7 項通過 |
| **合計** | **46 項通過** |

公開入口測試涵蓋瀏覽器間匿名庫存隔離、推論與搜尋、跨來源防護、未知工作階段拒絕存取、原始檔案不得由 URL 下載、閒置清理。
Decision Tree 測試涵蓋真實模型輸出、不同偏好、輸入驗證、素食標示過濾、模型快取、原庫存與搜尋食譜保持不變、公開 API。

決策樹上次整合以 scikit-learn 1.8.0 重跑離線評估，結果與組員報告相符。JavaScript 語法及後端 API 已驗證；當時環境的 Chromium 執行檔缺失，未完成實際瀏覽器畫面驗證。GitHub、Render/Docker 建置、真實手機拍照辨識及原部署版 SVM 的套件相容性仍需實際確認。此次 README 整理未更動程式或重新進行模型訓練。

## 8. 限制與公開展示注意事項

- 本專案僅為匿名、暫存的課堂示範，不是正式的永久資料庫或有帳號的商業服務。每個瀏覽器有獨立的工作階段 cookie；閒置約 2 小時、清除 cookie 或服務重啟後，資料可能重設。
- 示範資料包括 10 筆搜尋庫存、16 條規則、20 道搜尋食譜、25 道決策樹食譜、200 筆模擬浪費紀錄與模擬口味資料。
- 不應上傳個人資訊、私人照片、正式庫存或密碼。對外部署前須取得組員同意，確認模型、食譜及影像資料來源與授權。
- 影像辨識需使用者確認；效期估算、食譜與素食標籤都不能作食品安全、過敏原或實際飲食限制的保證。
- 決策樹評估只代表模擬資料；SVM 尚需獨立新照片驗證。不同模型的資料及指標不可直接比較。
- Free 方案可能休眠或限制記憶體，保留現有方案設定，實際運行狀況需部署後驗證。
- 下一階段仍需視實際分工確認並整合 KNN、K-means、Linear Regression，以及正式搜尋食譜資料。


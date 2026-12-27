- # 食在不浪費—AI 智慧食材效期管理與料理推薦系統

- **專案名稱：** AI2026F_FoodManager_Public
- **課程：** AI2026F 人工智慧
- **版本：** 1220完整初版（v3.1 修正版）
- **更新日期：** 2026/12/27
- **技術方向：** 非深度學習（Non-Deep Learning）
- **正式網站：** [食在不浪費－FoodManager](https://foodmanager-nwem.onrender.com)

## 1. 專題簡介

本系統以智慧食材管理與減少食材浪費為目標，結合食材登入、SVM 食材影像辨識、保存期限推論、料理規劃、個人化口味推薦及浪費分析。使用者可透過網頁管理食材庫存，根據保存條件查詢效期估算，並利用人工智慧方法輔助料理與採買規劃。

本專題整合四大類人工智慧方法：Rule Base、Logic Reasoning、Searching、Machine Learning。其中機器學習使用 SVM、Decision Tree、K-means 及 Linear Regression，未使用深度學習。

本 GitHub repository 為**公開網頁部署版**，保留執行系統所需的程式、示範資料及已訓練模型。完整原始資料、前處理資料、訓練成果、測試紀錄與課堂文件另存於私人課堂完整版，不以本公開副本取代正式繳交資料。

## 2. 系統功能與 AI 方法

| AI 方法 | 系統應用 | 主要程式或資料 | 狀態 |
|---|---|---|---|
| Rule Base（規則庫） | 食材保存條件及效期知識 | `input/rules.json` | 已整合 |
| Logic Reasoning（邏輯推論） | 前向推論及 Fired Rules 紀錄 | `code/forward_chaining.py` | 已整合 |
| Searching（搜尋） | 即期食材料理規劃與成本比較 | `code/menu_search.py` | 已整合 |
| SVM（支援向量機） | 五類食材影像分類 | `code/predict_food.py`、`code/train_svm_improved.py` | 已整合 |
| Decision Tree（決策樹） | 個人化口味及料理偏好分類 | `code/decision_tree.py` | 已整合 |
| K-means（分群） | 模擬食材消耗與浪費模式分析 | `code/kmeans_waste.py` | 已整合 |
| Linear Regression（線性迴歸） | 模擬情境下的食材消耗量預測 | `code/linear_regression.py` | 已整合 |

### 2.1 Rule Base 與 Logic Reasoning

- Knowledge Bank（知識庫）：共 24 條 IF–THEN 規則，R1–R12、R17–R24 為保存估算，R13–R16 為同格相容性。
- 規則與參考來源分開保存於 `input/rules.json`，來源原文與適用條件仍須由組員確認。
- 採用 Production System（產生式系統）及 Forward Chaining（前向推論）。
- 推論流程：輸入事實 → 建立工作記憶 → 比對規則 → 解決衝突（優先序）→ 觸發規則 → 更新事實 → 重複推論，直到無可觸發規則或達停止條件。
- 網頁顯示效期估算、匹配事實、規則依據、停止原因及依執行順序排列的 Fired Rules（Fire Log）。
- 資訊不足時保留未知狀態，不任意推定效期。

### 2026/12/25 蔬果規則補強

四個加工／處理狀態改為「生鮮／未加工」「生鮮／已前處理」「熟食／加工即食食品」「乾貨／調味品」。後端保留原有 raw/prepared/ready/dry 代碼，新增細項 fresh_cut（已切開／削皮的新鮮蔬果）與 ripe_tomato_whole（完整已熟成番茄）。完整生鮮與切開的食材分別比對，不會套用彼此的期限。切開／削皮日及熟成後開始保存日須手動確認；無法確認時選待確認／不確定，不猜測。

| 規則 | 適用條件（另需確認整段保存期間符合） | 品質／使用規劃估算天數 | 知識來源 |
|---|---|---:|---|
| R17 | 已切開／削皮的列名新鮮水果，冷藏 0–4°C | 2 | [9] Virginia Cooperative Extension、[11] FoodSafety.gov |
| R18 | 已切開／削皮的列名新鮮蔬菜（含番茄、洋蔥），冷藏 0–4°C | 2 | [9]、[11] |
| R19 | 完整已熟成番茄，冷藏 0–4°C | 1 | [4] Nebraska Extension |
| R20 | 完整已熟成番茄，陰涼室溫 10–21°C | 7 | [4] |
| R21 | 完整檸檬，適當包裝冷藏 0–4°C | 7 | [9]、[12] Nebraska 檸檬資料、[11] |
| R22 | 完整檸檬，避光室溫 10–21°C | 10 | [9]、[12]、[4] |
| R23 | 完整成熟乾燥球莖洋蔥，冷藏 0–4°C | 30 | [10] PNW Extension、[4] |
| R24 | 完整成熟乾燥球莖洋蔥，乾燥通風避光室溫 10–21°C | 14 | [10]、[4] |

來源 [4]：[Nebraska Extension Home Food Storage](https://food.unl.edu/free-resource/food-storage/)；[9]：[Virginia Cooperative Extension FST-234P，第 3 頁](https://www.pubs.ext.vt.edu/content/dam/pubs_ext_vt_edu/FST/FST-234/FST-234-PDF.pdf)；[10]：[Pacific Northwest Extension PNW 612，第 19 頁](https://extension.oregonstate.edu/sites/default/files/documents/pnw612.pdf)；[11]：[FoodSafety.gov 保存條件](https://www.foodsafety.gov/blog/maintain-food-safety-while-cutting-food-waste)；[12]：[Nebraska Extension Lemon](https://food.unl.edu/documents/Lemon.pdf)。數字按較短來源與區間下限選取，屬本系統提醒策略，不是食品安全／可食期限。0–4°C 與 10–21°C 為本系統保守適用範圍，並非所有食材的最佳儲存溫度。

仍未加入未確認成熟的完整番茄、冷凍蔬果、不明食材或通用乾貨／調味品期限；有商品標示時須以標示為優先。舊庫存中的檸檬／洋蔥須重新確認本版適用條件。SVM 只辨識食材種類，不代替人工判斷加工狀態、成熟程度、保存條件。原有 SVM、決策樹、K-means、迴歸模型與原始資料不需重訓或更動。

### 2.2 Searching 料理規劃

以庫存、25 道來源食譜（R001–R025，與口味推薦共用）、保存期限、補買條件及固定成本權重作為輸入，透過 FEFO（先到期先出）規劃 1–3 天料理。

| 演算法 | 搜尋策略 |
|---|---|
| BFS | 廣度優先展開，完整比較可行菜單 |
| UCS | 依累積成本 g 搜尋 |
| Greedy Best-First Search | 依 H1 + H2 + H3 選擇候選狀態 |
| A* Search | 依 g + H1 + H3 搜尋 |
| A*（h = 0） | 零啟發值的基準對照 |

啟發式規則：

- H1：無法在期限內使用的食材所造成之最低估計浪費成本。
- H2：尚未使用的即期食材急迫度（僅 Greedy 使用）。
- H3：下一步料理的最低補買成本。

以本版 25 道共用食譜及固定示範庫存執行之結果：

| 演算法 | 規劃成本（點） | 展開節點 |
|---|---:|---:|
| A* | 15200 | 18 |
| Greedy Best-First | 19000 | 3 |
| BFS | 15200 | 626 |
| UCS | 15200 | 30 |
| A*（h = 0） | 15200 | 30 |

成本為課堂示範點數而非實際金額；為避免直接加總克數與計件數，先依目錄量化因子（每克／毫升 2 點、半茶匙 5 點、計件等其他單位 200 點），再乘補買及浪費權重。此為課堂模型約定，不是食譜原文或實際價格；本版保留此量化方式。固定庫存示範 15200 點與舊版的 76 使用不同食譜需求及計分尺度，不可直接比較，不能據此推論成本上升或下降。當限制條件造成所有搜尋方法無解時，顯示無解狀態（`comparison_status=no_solution`），不誤判為找到一致的最佳解。

### 2.3 SVM 食材影像分類

辨識五類食材：蘋果（apple）、雞蛋（egg）、檸檬（lemon）、洋蔥（onion）、番茄（tomato）。

完整課堂版保留每類 50 張、共 250 張原始影像，以及 250 張前處理影像。以分層固定切分建立 200 張訓練集及 50 張測試集，每類測試 10 張。資料來源包含既有組員照片、Grocery Store Dataset 及先前蒐集的雞蛋影像；來源與授權在私人資料來源紀錄中保留，公開使用權利仍須確認。

模型實驗流程：

1. 將影像統一為 224 × 224，前處理流程使用 GrabCut 嘗試去除背景。
2. 基準 SVM 使用 HSV 平均色彩、面積比例與圓度等 5 維特徵。
3. 改良 SVM 另外使用原始影像的 HSV 直方圖及 NumPy HOG，共 2,289 維特徵。
4. StandardScaler 於訓練 Pipeline 內擬合；改良版於訓練集進行五折交叉驗證選擇參數。
5. 以固定測試集評估，並保存模型、預測結果及混淆矩陣。
6. 網頁使用已訓練的改良模型進行辨識，須由使用者確認辨識結果。

| 評估指標 | 基準 SVM | 改良 SVM |
|---|---:|---:|
| Accuracy | 52.0% | 68.0% |
| Macro Precision | 0.5400 | 0.7143 |
| Macro Recall | 0.5200 | 0.6800 |
| Macro F1-score | 0.5028 | 0.6833 |
| 正確辨識張數 | 26/50 | 34/50 |

改良版最佳參數為 C = 10、gamma = 0.0001，訓練交叉驗證準確率為 65.5%。相同測試集準確率提升 16 個百分點。

完整課堂版已重新處理影像、訓練兩個模型及輸出評估成果；公開版僅保留供辨識的模型與必要程式。測試影像為既有實驗資料，並非全新的外部測試集；五類以外的食材不保證正確辨識。

### 2.4 Decision Tree 料理口味推薦

以使用者辣度、素食偏好、菜系及甜食偏好，搭配與料理規劃共用的 25 道食譜（R001–R025）的特徵，分類可能喜歡或不喜歡的料理。

- 原始模擬資料 420 筆，liked 已統一為「喜歡」「不喜歡」，仍保留其他欄位的缺漏、重複與類別別名。標準答案維持數值 0/1 供模型評估。
- 前處理後為 40 位虛擬使用者 × 10 道料理，共 400 筆。
- 採用依使用者分組的五折交叉驗證，避免同一使用者同時出現在訓練與測試資料。
- 比較不同深度後，網頁採用 max_depth = 4 的 DecisionTreeClassifier。
- 本版提供重新執行後的前處理 CSV、各折評估、決策樹圖、混淆矩陣及折外預測結果。

| 深度 | 原始資料 Accuracy | 前處理後 Accuracy |
|---|---:|---:|
| 3 | 0.670 | 0.688 |
| 4 | 0.710 | 0.735 |
| 5 | 0.725 | 0.712 |

深度 4 前處理後 Precision 為 0.719、Recall 為 0.916；多數類基準 Accuracy 為 0.595。網頁使用清理後的模擬資料建立及快取模型。結果是模擬資料之分類示範，不代表真實使用者喜好準確率；喜歡分數為葉節點正類比例，不是經校準的機率。

### 2.5 K-means 食材浪費模式分群

使用 200 筆模擬食材浪費紀錄，前處理驗證資料唯一性、數量守恆及合理數值範圍。以消耗比例、浪費比例及保存天數為特徵，標準化後使用 KMeans 進行分群。

- 比較 k = 2、3、4、5 的 Silhouette Score（輪廓係數）。
- 本次最佳分群為 k = 2，輪廓係數 0.3760。
- 群組依平均浪費率排序。

| 分群結果 | 批次數 | 平均消耗率 | 平均浪費率 | 平均保存天數 |
|---|---:|---:|---:|---:|
| 較低浪費率群組 | 131 | 67.7% | 8.7% | 7.0 |
| 較高浪費率群組 | 69 | 18.5% | 53.2% | 8.3 |

網頁「浪費分析」可執行分群、檢視群組特徵與圖表。完整課堂版另保留群組紀錄、k 值比較及視覺化。分群對象為模擬食材批次，並非真實家庭或使用者；輪廓係數不是分類準確率。

### 2.6 Linear Regression 食材消耗量預測

使用 200 筆模擬浪費紀錄，以食材種類（OneHotEncoder）、購買數量及保存天數為輸入，消耗數量為預測目標。先分割 160 筆訓練資料及 40 筆測試資料，再擬合資料轉換器與 LinearRegression；不將剩餘、浪費數量或衍生消耗率放入輸入特徵，以避免目標資訊洩漏。

| 模型 | MAE | RMSE | R² |
|---|---:|---:|---:|
| Linear Regression | 2.918 | 3.701 | 0.315 |
| 訓練集消耗平均值基準 | 3.677 | 4.526 | -0.025 |
| 購買量一半基準 | 2.938 | 3.731 | 0.304 |

網頁可依食材種類、模擬購買量及假定保存天數顯示消耗量與未消耗量估算。完整課堂版另提供預測與實際值比較圖、測試預測 CSV 及模型評估。模型在模擬測試集僅略優於購買量一半的簡單基準，不代表能精準預測真實採買，未消耗量亦不等於浪費量。

## 3. 系統架構與運作流程

```text
使用者（電腦／手機瀏覽器）
            │
            ▼
      Web 前端介面
  HTML + CSS + JavaScript
            │ HTTP / JSON API
            ▼
       Python 後端
    app.py / public_app.py
            │
            ├── Rule Base + Forward Chaining → 效期推論與 Fire Log
            ├── Searching                   → 料理規劃與成本比較
            ├── SVM                         → 食材影像辨識
            ├── Decision Tree               → 口味推薦
            ├── K-means                     → 浪費模式分群
            └── Linear Regression           → 消耗量情境預測
            │
            ▼
     input/ 資料與 output/ 模型
```

## 4. GitHub 專案層級與資料夾用途

目前 GitHub repository 的專案結構應如下，根目錄放置本說明文件，不需要額外的 `foodmanager-main_1220` 資料夾。

```text
foodmanager/
├── README.md
└── AI2026F_FoodManager_Public/
    ├── code/
    │   ├── app.py
    │   ├── public_app.py
    │   ├── forward_chaining.py
    │   ├── menu_search.py
    │   ├── preprocess_data.py
    │   ├── train_svm_improved.py
    │   ├── predict_food.py
    │   ├── decision_tree.py
    │   ├── waste_data.py
    │   ├── kmeans_waste.py
    │   └── linear_regression.py
    ├── input/
    │   ├── rules.json
    │   ├── recipes.json
    │   ├── search_inventory.json
    │   ├── search_config.json
    │   ├── raw_waste_log.csv
    │   ├── taste_raw.csv
    │   ├── taste_preprocessed.csv
    │   ├── taste_clean_truth.csv
    │   ├── recipe_features.csv
    │   └── recipes_demo.json（20 道歷史測試專用）
    ├── output/
    │   ├── svm_improved/
    │   │   ├── svm_model.joblib
    │   │   └── svm_model_info.json
    │   └── decision_tree_summary.csv
    ├── web/
    │   ├── index.html
    │   ├── style.css
    │   └── app.js
    ├── .dockerignore
    ├── Dockerfile
    ├── render.yaml
    └── requirements.txt
```

上列以最新版公開部署 ZIP 的執行檔案為準；內層簡短的 README 如已移到 GitHub 根目錄，便不需重複保留。

| 資料夾／檔案 | 用途 |
|---|---|
| [code/](AI2026F_FoodManager_Public/code/) | Python 主程式、資料前處理及人工智慧方法 |
| [input/](AI2026F_FoodManager_Public/input/) | 知識規則庫、食譜、示範庫存與模擬訓練資料 |
| [output/](AI2026F_FoodManager_Public/output/) | 已訓練 SVM 模型、模型資訊及決策樹摘要 |
| [web/](AI2026F_FoodManager_Public/web/) | 網頁結構、樣式及互動程式 |
| [requirements.txt](AI2026F_FoodManager_Public/requirements.txt) | Python 套件及版本 |
| [Dockerfile](AI2026F_FoodManager_Public/Dockerfile) | 容器建置、系統函式庫與服務啟動設定 |
| [render.yaml](AI2026F_FoodManager_Public/render.yaml) | Render 部署參考設定及健康檢查路徑 |
| .dockerignore | 容器建置時排除不需要的資料 |
| README.md | 專案功能、方法、架構、實驗結果及操作說明 |

### 4.1 主要 Python 程式用途

| 程式 | 說明 |
|---|---|
| app.py | 本機網頁主程式、庫存管理及 API |
| public_app.py | 公開部署 WSGI 入口、獨立匿名工作階段 |
| forward_chaining.py | 產生式系統及前向推論引擎 |
| menu_search.py | BFS、UCS、Greedy、A* 料理規劃 |
| preprocess_data.py | 影像前處理與食材特徵處理 |
| train_svm_improved.py | SVM 改良特徵與訓練程式（完整重訓需私人訓練資料） |
| predict_food.py | 載入已訓練模型並辨識食材影像 |
| decision_tree.py | 口味資料前處理、訓練、評估與預測 |
| waste_data.py | 浪費紀錄共用資料前處理 |
| kmeans_waste.py | K-means 分群、評估與結果輸出 |
| linear_regression.py | 線性迴歸訓練、評估及情境預測 |

### 4.2 公開部署版與私人課堂完整版的差異

| 項目 | 公開部署版 | 私人課堂完整版 |
|---|---|---|
| 網頁及所有已整合 AI 功能 | 有 | 有 |
| SVM 已訓練改良模型 | 有 | 有 |
| SVM 原始及前處理影像、特徵 CSV | 不公開 | 有 |
| 基準模型訓練、完整評估及圖表 | 不全量公開 | 有 |
| 決策樹、K-means、迴歸完整離線成果 | 僅保留公開執行所需及決策樹摘要 | 有 |
| 自動測試程式、瀏覽器測試截圖 | 不包含 | 有 |
| doc/readme.txt、來源及設計說明 | 不包含 | 有 |
| library/ 套件說明 | 不包含 | 有（套件依 requirements.txt 安裝） |

完整的私人課堂專案名稱為 `AI2026F_FoodManager`，包含 code、input、output、doc、library、web 等資料夾。正式書面報告、簡報、組員分工與錄影等課程繳交要求須另行完成及確認。

## 5. 本機執行方式

### 5.1 執行環境

建議 Python 3.12，使用 Python、Anaconda 或終端機環境。專案依賴 NumPy、pandas、scikit-learn、OpenCV、Pillow、joblib、pyzbar、Matplotlib 等套件；實際安裝版本以 requirements.txt 為準。原驗證環境為 Linux、Python 3.12.16、scikit-learn 1.9.1。不同平台仍需確認套件與預訓練模型相容性。

本版已移除食材登入的條碼操作介面；保留原後端 API 及 Docker 依賴以相容舊程式，不必使用條碼。

### 5.2 安裝及啟動

下載並解壓縮 repository，於 Terminal 進入內層部署資料夾：

```bash
cd "/實際路徑/foodmanager-main/AI2026F_FoodManager_Public"
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python code/app.py
```

請將 cd 路徑修改為實際資料夾名稱。若已在相容的 Anaconda 環境，可直接啟用該環境、安裝依賴再執行，不需另外建立 venv。

開啟瀏覽器：http://127.0.0.1:8000

停止本機服務：於 Terminal 按 Control+C。

正常操作網頁不必重新訓練 SVM；本機資料可能儲存在執行時建立的 data/ 資料夾。不要將其中的私人庫存上傳至公開 repository。舊版既有檸檬與洋蔥的保存確認，使用本版新增規則前需重新確認。

### 5.3 網頁操作

1. **總覽：** 查看食材庫存、即期提醒與 AI 方法。
2. **食材登入：** 手動輸入或 SVM 照片辨識；只顯示與食材相符的目前狀態，人工確認後儲存。大型照片自動縮小。
3. **食材庫存：** 查看、編輯與刪除食材批次。
4. **效期推論：** 檢視保存估算、規則來源及依序 Fired Rules。
5. **料理規劃：** 選擇規劃天數及條件，比較搜尋方法，檢視正常與無解狀態。
6. **口味推薦：** 輸入偏好，執行決策樹分類。
7. **浪費分析：** 檢視描述性統計、執行 K-means 分群及 Linear Regression 預測。

## 6. GitHub 與 Render 部署

本 repository 使用 GitHub 保存公開部署程式，並以 Render 提供網頁服務。

系統展示網址：https://foodmanager-nwem.onrender.com （本次更新尚待部署後自行驗證）。

本專案現有的部署設定：

| 設定項目 | 設定值 |
|---|---|
| Branch | main |
| Root Directory | AI2026F_FoodManager_Public |
| Runtime | Docker |
| Dockerfile | ./Dockerfile |
| Health Check Path | /healthz |
| 啟動入口 | public_app:application |
| 服務程序 | Gunicorn，1 worker、2 threads |

更新既有服務時：

1. 確認 GitHub 根目錄包含 AI2026F_FoodManager_Public/ 與本 README。
2. 確認 Render 的 Root Directory 為 AI2026F_FoodManager_Public，與 GitHub 層級一致。
3. 確認 Render 部署最新 main commit；未自動部署時，使用 Manual Deploy → Deploy latest commit。
4. 確認建置及健康檢查成功，開啟正式網址測試各項功能。

公開模式以匿名工作階段隔離不同瀏覽器的暫存庫存；閒置約 2 小時、清除 cookie 或服務重啟後，資料可能重設。不適合自行增加 worker 數量或作正式永久資料庫使用。

## 7. 模型驗證與系統測試

以下為歷史版本測試紀錄（1220 完整初版經 2026/12/25 蔬果規則補強），非本次新版的測試數據。本次 1227 版驗證詳見 UPDATE_NOTES.md。

| 自動化測試 | 通過數 |
|---|---:|
| Rule Base／Forward Chaining | 20 |
| Searching | 16 |
| 公開 WSGI 入口 | 11 |
| Decision Tree | 7 |
| 完整模型與系統整合 | 10 |
| **合計** | **64** |

另以真實 Chromium 瀏覽器及本機 Gunicorn HTTP 服務完成 9 項操作檢查：

- 首頁及示範庫存
- SVM 實際食材照片辨識（舊條碼 API 僅相容保留，不屬本版展示）
- 新增食材與 Fire Log
- 切片蔬果表單、起算日及 R17 實際觸發
- 正常料理搜尋及無解狀態
- Decision Tree 口味推薦
- K-means 分群及 Linear Regression 預測
- 手機尺寸及獨立工作階段
- 無未捕捉的 JavaScript 錯誤

完整測試程式、測試輸出與畫面截圖存於私人課堂完整版的 code/ 及 output/verification/；公開部署 ZIP 另經公開 API 驗證。

完整課堂專案可在已安裝依賴的專案根目錄重新執行：

```bash
python code/run_all.py
python code/run_all.py --retrain
```

第一條指令執行測試，第二條指令重新前處理、訓練、評估、輸出圖表及測試。這兩條指令只適用於私人課堂完整版，不適用於缺少訓練資料與測試程式的公開部署版。

上述紀錄為先前本機驗證結果，並非本次 Render 上線結果。最新 GitHub commit 的實際 Render 建置、外部網頁及真實手機相機仍須部署後確認。

## 8. 開發技術

| 類別 | 技術 |
|---|---|
| 前端 | HTML、CSS、JavaScript |
| 後端 | Python、HTTP／JSON API、WSGI |
| 資料處理 | NumPy、pandas |
| SVM 食材影像及照片處理 | OpenCV、Pillow（pyzbar 僅供舊後端相容） |
| 機器學習 | scikit-learn |
| 視覺化 | Matplotlib、網頁圖表 |
| 版本管理 | GitHub |
| 網頁部署 | Docker、Gunicorn、Render |

## 9. 系統限制與後續發展

- 效期、料理及過敏原標籤僅供課堂示範與規劃參考，不能據此判斷食材是否安全可食用。
- SVM 僅訓練五類食材，需增加獨立、新來源的測試影像。
- 決策樹、K-means 及迴歸以模擬資料示範，仍需真實且依法取得的資料驗證。
- 搜尋及決策樹共用 input/recipes.json（25 道 R001–R025）；20 道 M01–M20 只保留作歷史測試。葷食 8 道、素食 17 道（包含 1 道全素候選）。已補主要缺料及其已知過敏標籤；新增原料用量依可查來源原始數量或標準體積換算（1 茶匙＝5 毫升、1 湯匙＝15 毫升），不再假設 1 份；範圍依上限規劃，未知量及未建模配料另列。原組員既有數量未全部重新查核；複合食品、高湯及配料成分須確認，不能作為完整採買清單或食品安全保證。新食材未新增效期規則，沒有規則時仍排除未知期限庫存。
- 公開服務為匿名暫存模式，資料不保證永久保存。
- 公開前應取得組員同意，確認模型、影像及食譜的公開授權；不得上傳私人照片、庫存、帳號密碼或個人資料。
- 未來可增加更多食材種類、真實使用紀錄及更完整的資料保存機制。KNN 為先前構想，尚未實作，不列為本版已完成方法。

## 10. 專題結論

本系統透過規則庫、邏輯推論、搜尋與非深度學習的機器學習方法，將食材影像辨識、效期估算、料理規劃、口味推薦與浪費分析整合至同一網頁，展示人工智慧應用於日常食材管理的可行性。使用者可依據系統提供的資訊輔助規劃，並在實際操作時自行確認食材、保存狀況及料理條件。

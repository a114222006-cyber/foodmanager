# 第三階段：Machine Learning（食材影像辨識）

## 1. 專題目的

智慧食材管理系統（AI2026F_FoodManager）第三階段使用傳統機器學習的支援向量機（SVM）辨識五種食材，供後續系統整合使用。本文件記錄組員 B 已完成的 SVM 子模組，不代表其他機器學習模型或整體系統均已完成。

## 2. 資料集與前處理

- 類別：apple（蘋果）、egg（雞蛋）、lemon（檸檬）、onion（洋蔥）、tomato（番茄）。
- 每類 50 張，合計 250 張；訓練集 200 張、測試集 50 張（各類 10 張測試照片）。
- 保留專案原有照片，另使用 Grocery Store Dataset 與初步篩選後的網路雞蛋照片補充。來源及授權仍須逐項確認，未確認授權的照片不宜對外散布。
- 前處理：統一影像尺寸 224 × 224、GrabCut 嘗試去除背景、提取 HSV 顏色、面積比例與圓度等特徵。去背失敗時保留未去背影像繼續處理。
- 基準模型使用未標準化的原始特徵，在訓練流程內處理標準化；不直接使用已對全體樣本標準化的 CSV 進行測試評估。
- 改良版增加 HSV 顏色直方圖及 HOG 特徵（NumPy 實作），共 2,289 維特徵，使用訓練集交叉驗證選擇 SVM 參數。

## 3. 執行方式

於 Windows CMD 進入內層 AI2026F_FoodManager 專案根目錄後執行。已確認環境可匯入 cv2、numpy、pandas、sklearn；實際執行環境為 Python 3.14.8、OpenCV 5.1.0。另需 joblib 儲存與載入模型。

### 影像前處理（僅更新影像與食材特徵資料）

```cmd
python -c "import runpy; runpy.run_path('code/preprocess_data.py')['process_food_images']()"
```

### 基準模型訓練

```cmd
python code\train_svm.py
```

### 改良版模型訓練

```cmd
python code\train_svm_improved.py
```

### 單張影像辨識

```cmd
python code\predict_food.py input\raw_images\apple\apple_001.jpg
```

本次功能測試輸出：`Predicted food: apple`。這張影像來自既有資料集，僅用於確認程式可執行，不屬於獨立外部驗證。系統整合時應由使用者確認辨識結果後才更新庫存。

## 4. 實驗結果

| 指標 | 基準 SVM | 改良版 SVM |
|---|---:|---:|
| 測試準確率 | 52.00% | 68.00% |
| Macro Precision | 0.5400 | 0.7143 |
| Macro Recall | 0.5200 | 0.6800 |
| Macro F1-score | 0.5028 | 0.6833 |
| 正確辨識數 | 26/50 | 34/50 |

改良版最佳參數：C = 10，gamma = 0.0001；訓練集交叉驗證準確率為 65.50%。在相同測試資料上，改良版準確率增加 16 個百分點。

### 改良版混淆矩陣（列：實際類別；欄：預測類別）

| Actual / Predicted | apple | egg | lemon | onion | tomato |
|---|---:|---:|---:|---:|---:|
| apple | 6 | 1 | 2 | 1 | 0 |
| egg | 2 | 8 | 0 | 0 | 0 |
| lemon | 1 | 0 | 7 | 2 | 0 |
| onion | 0 | 2 | 1 | 7 | 0 |
| tomato | 1 | 3 | 0 | 0 | 6 |

## 5. 檔案位置

| 路徑 | 功能 |
|---|---|
| `input/raw_images/` | 原始食材照片 |
| `input/processed_images/` | 前處理照片 |
| `input/raw_food_features.csv` | 原始影像特徵 |
| `input/processed_food_features.csv` | 前處理影像特徵 |
| `code/preprocess_data.py` | 資料前處理（小組既有程式） |
| `code/train_svm.py` | 基準模型訓練 |
| `code/train_svm_improved.py` | 改良版模型訓練 |
| `code/predict_food.py` | 單張照片辨識 |
| `output/svm/` | 基準模型及結果 |
| `output/svm_improved/` | 改良版模型、交叉驗證結果及預測紀錄 |
| `doc/grocery_sources/` | Grocery Store Dataset 來源資料 |
| `doc/image_rename_*.csv` | 照片新舊檔名對照 |

## 6. 限制與待整合事項

本次為小型資料集探索性比較，改良版沿用基準模型的測試集，不能視為獨立最終驗證；相似圖片及類別間不同的資料來源可能使評估產生偏誤。尚需以未參與開發的新照片測試、確認圖片授權、與組員確認其他模型及食譜資料庫分工，並完成整體系統整合。原有食材浪費資料為模擬紀錄，不屬於實際觀察資料。

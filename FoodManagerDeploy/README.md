# 食在不浪費—AI 智慧食材效期管理與料理推薦系統

- 專案名稱：FoodManagerDeploy
- 課程：AI2026F 人工智慧
- 版本：1220完整初版（v3.1 修正版）
- 更新日期：2026/12/28
- 技術方向：非深度學習（Non-Deep Learning）
- 正式網站：[FoodManager](https://foodmanager-nwem.onrender.com)

## 專題簡介

本專題整合食材庫存、影像辨識、效期推論、料理規劃、口味推薦及浪費分析，以人工智慧方法輔助減少食材浪費。

本版為 **GitHub 與 Render 公開展示版**，與完整課堂版程式同步。保留網站運行所需的模型及示範資料；不包含原始與前處理訓練照片、特徵資料、私人庫存、報告、簡報及完整實驗輸出。請另保留完整課堂版供繳交及重訓。

## 系統功能

| AI 方法 | 應用 | 程式與資料 |
| --- | --- | --- |
| Rule Base | 24 條規則及來源 | input/rules.json |
| Logic Reasoning | 前向推論、規則觸發順序 | code/forward_chaining.py |
| Searching | 25 道食譜、料理規劃與成本比較 | code/menu_search.py |
| SVM | 五類食材照片辨識 | code/predict_food.py |
| Decision Tree | 模擬個人口味偏好分類 | code/decision_tree.py |
| K-means | 模擬浪費紀錄分群 | code/kmeans_waste.py |
| Linear Regression | 模擬消耗量預測 | code/linear_regression.py |

規則庫與參考來源保存於 input/rules.json，推論無足夠事實或相符規則時不自行猜測期限。搜尋包含 A*、A*(h=0)、BFS、UCS 與 Greedy 比較，無解時明確顯示。SVM 採用既有已訓練模型，可辨識蘋果、番茄、雞蛋、洋蔥及檸檬；無須重新訓練即可使用。最新版網頁不再提供條碼操作。

## 資料夾結構

```text
FoodManagerDeploy/
├── code/
│   ├── app.py
│   ├── public_app.py
│   ├── (AI 方法與訓練參考程式)
│   └── web/ (HTML、CSS、JavaScript)
├── library/
├── input/
├── output/
├── doc/
├── README.md
├── requirements.txt
├── Dockerfile
└── render.yaml
```

## GitHub 與 Render

保持既有 GitHub main 分支的 `FoodManagerDeploy/` 為部署目錄，不要重複套層。Render 使用現有服務，Root Directory 設為 `FoodManagerDeploy`，Dockerfile Path 為 `./Dockerfile`。完成上傳後才部署，不需要建立新服務。詳細步驟見 doc/readme.txt。

公開展示記錄以暫存工作階段隔離，不提供持久保存或登入帳戶。效期為規劃估算，不能替代商品標示或食品安全判斷；影像分類不判斷食材是否變質。口味與浪費分析使用模擬資料。公開前確認資料及模型授權與小組同意。

## 本機執行（選用）

```bash
python -m pip install -r requirements.txt
python code/app.py
```

開啟 http://127.0.0.1:8000/。經測試的 Python 版本及套件見 requirements.txt；第三方依賴說明見 library/README.txt。完整課堂版包含 SVM 原始／前處理資料，公開版不支援重新訓練 SVM。

本次為 GitHub 網頁上傳用 ZIP，省略非必要的 .gitignore 與 .dockerignore 隱藏檔；不要混入課堂完整版、個人庫存、快取或其他私人資料。程式及模型與 12/28 已驗證的公開版本完全相同。

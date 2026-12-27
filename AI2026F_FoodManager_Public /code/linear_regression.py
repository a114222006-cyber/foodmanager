"""
@updated: 2026/12/28
@project: AI2026F - 食在不浪費

Problem:
    依模擬採買量、食材種類與保存天數預測消耗量。
Interface:
    python code/linear_regression.py；predict_consumption() 提供預測。
Strategy:
    分割訓練/測試資料，使用線性迴歸及兩種簡單基準比較誤差。

既有說明：
Linear Regression：模擬採買情境下的食材消耗量預測。
Interface: python code/linear_regression.py；predict_consumption(payload, base) 提供 API。
Strategy: 先切 80/20 訓練/測試，再以 ColumnTransformer + LinearRegression 訓練。
只使用食材、購買數量和使用者指定保存期間，不把消耗量導出的浪費/剩餘或比率當特徵。
"""
from functools import lru_cache
from pathlib import Path
import math

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.base import clone

from waste_data import BASE, FOODS, prepare_waste, save_preprocessed

FEATURES = ["food", "purchased_quantity", "storage_days"]
TARGET = "consumed_quantity"


def metrics(actual, predicted):
    """計算留出測試資料的 MAE、RMSE、R²；誤差以輸入紀錄的數量單位表示。"""
    return {"mae": float(mean_absolute_error(actual, predicted)),
            "rmse": math.sqrt(mean_squared_error(actual, predicted)),
            "r2": float(r2_score(actual, predicted))}


@lru_cache(maxsize=4)
def fit_regression(base=BASE):
    """固定切分並僅用訓練資料估計編碼與模型；比較訓練平均與半數購買量基準。"""
    df = prepare_waste(base)
    train, test = train_test_split(df, test_size=.2, random_state=42, stratify=df.food)
    preprocess = ColumnTransformer([
        ("food", OneHotEncoder(handle_unknown="ignore", drop="first"), ["food"]),
        ("numeric", "passthrough", ["purchased_quantity", "storage_days"]),
    ])
    model = make_pipeline(preprocess, LinearRegression())
    model.fit(train[FEATURES], train[TARGET])
    pred = model.predict(test[FEATURES])
    mean_model = make_pipeline(clone(preprocess), DummyRegressor(strategy="mean"))
    mean_model.fit(train[FEATURES], train[TARGET])
    baseline = mean_model.predict(test[FEATURES])
    half = test.purchased_quantity.to_numpy() * .5
    examples = test[["record_id", *FEATURES, TARGET]].copy()
    examples["predicted_consumption"] = pred
    examples["mean_baseline"] = baseline
    examples["half_purchase_baseline"] = half
    summary = {"model": "LinearRegression", "target": TARGET, "features": FEATURES,
               "train_rows": len(train), "test_rows": len(test),
               "metrics": metrics(test[TARGET], pred),
               "mean_baseline": metrics(test[TARGET], baseline),
               "half_purchase_baseline": metrics(test[TARGET], half),
               "coefficients": dict(zip(model[0].get_feature_names_out().tolist(), model[1].coef_.tolist())),
               "intercept": float(model[1].intercept_),
               "notice": "模擬資料、非實際消耗預測；原資料的天數為觀測保存天數，此處只做指定期間的情境示範。比較購買量一半的簡單基準，不保證優於它。"}
    return model, examples, summary


def predict_consumption(payload, base=BASE):
    """接受模型範圍內的食材、購買量與假定保存天數；將原始預測和有界情境估算分開。"""
    food = payload.get("food")
    if not isinstance(food, str) or food not in FOODS:
        raise ValueError("請選擇五類食材之一")
    for key, lo, hi in (("purchased_quantity", 2, 20), ("storage_days", 1, 14)):
        value = payload.get(key)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError(f"{key} 需為 {lo}～{hi} 的整數（模擬資料範圍）")
    model, _, summary = fit_regression(Path(base).resolve())
    row = pd.DataFrame([{key: payload[key] for key in FEATURES}])
    prediction = float(model.predict(row)[0])
    bounded = float(np.clip(prediction, 0, payload["purchased_quantity"]))
    return {"input": row.iloc[0].to_dict(), "raw_prediction": round(prediction, 3),
            "bounded_consumption": round(bounded, 3),
            "unconsumed_estimate": round(payload["purchased_quantity"] - bounded, 3),
            "evaluation": summary,
            "notice": "未消耗量包含可能剩餘或浪費，不等於浪費量；僅供模擬情境比較，不據此自動採買或扣庫存。"}


def main():
    """輸出測試集預測值、評估、係數與預測對照圖；不覆寫原始模擬資料。"""
    import json
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    save_preprocessed()
    _, examples, summary = fit_regression(BASE.resolve())
    out = BASE/"output/linear_regression"
    out.mkdir(parents=True, exist_ok=True)
    examples.to_csv(out/"test_predictions.csv", index=False, encoding="utf-8-sig")
    (out/"summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    pd.DataFrame([{"model": name, **summary[key]} for name,key in [
        ("Linear Regression","metrics"), ("Train mean baseline","mean_baseline"),
        ("Half purchase baseline","half_purchase_baseline")]]).to_csv(out/"metrics.csv", index=False)
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.scatter(examples[TARGET], examples.predicted_consumption, alpha=.75, label="Held-out predictions")
    lo = min(0, examples.predicted_consumption.min())
    hi = max(examples[TARGET].max(), examples.predicted_consumption.max())
    ax.plot([lo,hi], [lo,hi], "--", color="gray", label="Actual = predicted")
    ax.set(xlabel="Actual consumed quantity", ylabel="Predicted consumed quantity",
           title="Linear regression: simulated test records")
    ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(out/"actual_vs_predicted.png", dpi=180); plt.close(fig)
    fig, ax = plt.subplots(figsize=(10,4))
    ordered = examples.sort_values("record_id").reset_index(drop=True)
    ax.plot(ordered.index + 1, ordered[TARGET], label="Actual", marker="o", markersize=3)
    ax.plot(ordered.index + 1, ordered.predicted_consumption, label="Predicted", marker=".", linewidth=1.5)
    ax.set(xlabel="Test record (sorted by ID)", ylabel="Quantity", title="Held-out actual vs predicted")
    ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(out/"test_comparison.png", dpi=180); plt.close(fig)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

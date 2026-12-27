"""
@updated: 2026/12/28
@project: AI2026F - 食在不浪費

Problem:
    載入並驗證浪費分析所需的模擬批次紀錄。
Interface:
    由 kmeans_waste.py、linear_regression.py 及相關前處理程式呼叫。
Strategy:
    統一食材欄位、合法數量及保存天數，計算消耗和浪費比例。

既有說明：
讀取、驗證與前處理既有模擬食材浪費紀錄（不是使用者實際歷史）。
"""
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent.parent
FOODS = ("apple", "egg", "lemon", "onion", "tomato")
QUANTITIES = ["purchased_quantity", "consumed_quantity", "wasted_quantity", "remaining_quantity"]
COLUMNS = ["record_id", "food", *QUANTITIES, "storage_days", "data_source"]


def prepare_waste(base=BASE):
    """檢查資料欄位、唯一 ID、非負數量及守恆關係；計算不受單位尺度影響的比率。"""
    df = pd.read_csv(Path(base) / "input/raw_waste_log.csv")
    if not set(COLUMNS) <= set(df):
        raise ValueError("浪費資料缺少必要欄位")
    df = df[COLUMNS].drop_duplicates().copy()
    if df.empty or df.record_id.duplicated().any():
        raise ValueError("浪費紀錄 ID 必須唯一且不為空")
    if not df.food.isin(FOODS).all() or not df.data_source.eq("simulated").all():
        raise ValueError("此課堂示範只使用既有五類模擬資料")
    for col in ["record_id", *QUANTITIES, "storage_days"]:
        values = pd.to_numeric(df[col], errors="raise")
        if not np.isfinite(values).all() or (values < 0).any() or (values % 1 != 0).any():
            raise ValueError(f"{col} 須為有限非負整數")
        df[col] = values.astype(int)
    if (df.purchased_quantity <= 0).any() or (df.storage_days <= 0).any():
        raise ValueError("購買量及保存天數須大於零")
    if not (df.purchased_quantity == df.consumed_quantity + df.wasted_quantity + df.remaining_quantity).all():
        raise ValueError("購買量應等於消耗、浪費與剩餘量之和")
    for name in ("consumed", "wasted", "remaining"):
        df[name + "_rate"] = df[name + "_quantity"] / df.purchased_quantity
    df["consumption_per_day"] = df.consumed_quantity / df.storage_days
    return df


def save_preprocessed(base=BASE):
    """輸出清理後 CSV（原始數量、比例皆保留；不做全資料標準化）。"""
    path = Path(base) / "input/processed_waste_log.csv"
    prepare_waste(base).to_csv(path, index=False, encoding="utf-8-sig")
    return path


if __name__ == "__main__":
    print(save_preprocessed())

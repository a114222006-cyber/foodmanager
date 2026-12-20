"""產生【模擬】口味偏好資料集（非真人填答）。
輸出：
  taste_clean_truth.csv  無污染的標準答案（供評估測試集使用）
  taste_raw.csv          模擬「表單匯出」的原始資料（含重複、缺值、寫法不一致）
所有資料皆為模擬，只用來展示決策樹方法與前處理比較，不代表真實使用者。"""
from pathlib import Path
BASE = Path(__file__).resolve().parent.parent
INP, OUT = BASE/"input", BASE/"output"
OUT.mkdir(exist_ok=True)
import numpy as np, pandas as pd
rng = np.random.default_rng(2026)
feat = pd.read_csv(INP/"recipe_features.csv", encoding="utf-8-sig")
N_USERS, N_PER_USER = 40, 10
users = []
for i in range(N_USERS):
    users.append(dict(respondent_id=f"U{i+1:02d}",
        user_spice_tolerance=int(rng.choice([0,1,2], p=[.4,.4,.2])),
        user_vegetarian=int(rng.random() < .2),
        user_fav_cuisine=str(rng.choice(["中式","西式","中東","無"], p=[.35,.35,.1,.2])),
        user_sweet_lover=int(rng.random() < .4)))
rows = []
for u in users:
    for rid in rng.choice(feat.recipe_id, N_PER_USER, replace=False):
        r = feat[feat.recipe_id == rid].iloc[0]
        s = 0.0
        s -= 1.2 * max(0, r.spice_level - u["user_spice_tolerance"])
        if u["user_vegetarian"] and r.vegetarian_ovo == 0: s -= 2.5
        if r.cuisine == u["user_fav_cuisine"]: s += 1.2
        if r.spice_level == 0: s += 0.5          # 不辣的大眾口味略受歡迎
        if u["user_sweet_lover"] and r.main_ingredient in ("apple", "lemon"): s += 1.0
        s += rng.normal(0, 0.6)               # 偏好隨機雜訊
        rows.append({**u, "recipe_id": rid, "cuisine": r.cuisine, "cooking_method": r.cooking_method,
                     "spice_level": int(r.spice_level), "main_ingredient": r.main_ingredient,
                     "vegetarian_ovo": int(r.vegetarian_ovo), "liked": int(s > 0.6)})
clean = pd.DataFrame(rows)
clean.to_csv(INP/"taste_clean_truth.csv", index=False, encoding="utf-8-sig")

# ---- 製造「原始匯出」的髒資料 ----
raw = clean.copy()
raw["liked"] = raw["liked"].astype(object)
n = len(raw)
pos_f, neg_f = ["1", "喜歡", "like", "Y"], ["0", "不喜歡", "dislike", "N"]
raw["liked"] = [str(rng.choice(pos_f if v == 1 else neg_f, p=[.25,.35,.2,.2])) for v in clean["liked"]]
alias = {"西式": ["西餐", "Western"], "中式": ["中餐", "Chinese"]}
for col in ("cuisine", "user_fav_cuisine"):
    for idx in rng.choice(n, int(.10*n), replace=False):
        v = raw.at[idx, col]
        if v in alias: raw.at[idx, col] = rng.choice(alias[v])
for col in ("cooking_method", "spice_level", "user_spice_tolerance"):
    raw[col] = raw[col].astype(object)
    for idx in rng.choice(n, int(.07*n), replace=False): raw.at[idx, col] = np.nan
dups = raw.sample(int(.05*n), random_state=1)
raw = pd.concat([raw, dups]).sample(frac=1, random_state=3).reset_index(drop=True)
raw.to_csv(INP/"taste_raw.csv", index=False, encoding="utf-8-sig")
print("clean", clean.shape, "raw", raw.shape, "like rate", round(clean.liked.mean(), 3))

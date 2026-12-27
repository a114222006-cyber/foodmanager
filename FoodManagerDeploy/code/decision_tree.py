"""
@updated: 2026/12/28
@project: AI2026F - 食在不浪費

Problem:
    以模擬偏好資料分類使用者是否可能喜歡食譜。
Interface:
    python code/decision_tree.py；網站透過決策樹 API 取得預測；輸出評估與視覺化。
Strategy:
    按使用者分組交叉驗證，前處理僅由訓練折估計。

既有說明：
決策樹：預測「使用者是否喜歡某道食譜」。原始資料 vs 前處理後資料，同條件比較。
資料為【模擬】資料。切分方式：依使用者分組的 5 折交叉驗證（同一人不會同時在訓練與測試）。
測試集兩邊相同：都用「無污染的標準答案」中被留出使用者的列。前處理參數只用訓練折估計。
"""
from pathlib import Path
BASE = Path(__file__).resolve().parent.parent
INP, OUT = BASE/"input", BASE/"output"
import json
from functools import lru_cache
import numpy as np, pandas as pd
from sklearn.model_selection import GroupKFold
from sklearn.tree import DecisionTreeClassifier
from sklearn.metrics import accuracy_score, precision_score, recall_score
NUM = ["user_spice_tolerance","user_vegetarian","user_sweet_lover","spice_level","vegetarian_ovo"]
CAT = ["user_fav_cuisine","cuisine","cooking_method","main_ingredient"]
POS = {"1","喜歡","like","Y"}; NEG = {"0","不喜歡","dislike","N"}
CUI = {"西餐":"西式","Western":"西式","中餐":"中式","Chinese":"中式"}

def encode(df, cols=None):
    """將分類特徵 one-hot 編碼，預測時以訓練欄位重新對齊避免欄位不一致。"""
    X = pd.get_dummies(df[NUM+CAT].astype({c:str for c in CAT}), columns=CAT)
    X = X.astype(float)
    return X if cols is None else X.reindex(columns=cols, fill_value=0.0)

def prep_raw(df):
    """原始：只將有效喜歡／不喜歡標籤轉為 1/0（相容舊資料）；不做其他清理；缺值數字補 -1、類別補 'nan'。"""
    d = df.copy()
    d["y"] = d.liked.map(lambda v: 1 if str(v).strip() in POS else (0 if str(v).strip() in NEG else np.nan))
    d = d.dropna(subset=["y"]).copy()
    d["y"] = d["y"].astype(int)
    for c in NUM: d[c] = pd.to_numeric(d[c], errors="coerce").fillna(-1)
    for c in CAT: d[c] = d[c].fillna("nan")
    return d

def prep_clean(df, fit, feat):
    """前處理：標籤標準化、類別別名合併、去重複、用食譜主表／同一使用者其他列補缺值、
    仍缺者用「訓練折」眾數補（fit 只在訓練折計算）。"""
    d = df.copy()
    d["y"] = d.liked.map(lambda v: 1 if v in POS else (0 if v in NEG else np.nan))
    d = d.dropna(subset=["y"]); d["y"] = d.y.astype(int)
    for c in ("cuisine","user_fav_cuisine"): d[c] = d[c].replace(CUI)
    d = d.drop_duplicates(subset=["respondent_id","recipe_id"]).copy()
    for c in ("cooking_method","spice_level","cuisine","main_ingredient","vegetarian_ovo"):
        d[c] = d[c].fillna(d.recipe_id.map(feat[c]))
    for c in ("user_spice_tolerance","user_vegetarian","user_sweet_lover","user_fav_cuisine"):
        d[c] = d[c].fillna(d.groupby("respondent_id")[c].transform(lambda s: s.mode().iloc[0] if s.notna().any() else np.nan))
    if fit is None:
        fit = {c: d[c].mode().iloc[0] for c in NUM+CAT}
    for c in NUM+CAT: d[c] = d[c].fillna(fit[c])
    for c in NUM: d[c] = pd.to_numeric(d[c])
    return d, fit

def metrics(y, p):
    """計算測試資料的 Accuracy、Precision、Recall，對無正類預測採 zero_division=0。"""
    return dict(accuracy=accuracy_score(y,p), precision=precision_score(y,p,zero_division=0), recall=recall_score(y,p,zero_division=0))

def load_inputs(base=BASE):
    """讀入組員的既有資料；匯入本模組時不訓練、不覆寫實驗結果。"""
    inp = Path(base) / "input"
    clean = pd.read_csv(inp / "taste_clean_truth.csv")
    raw = pd.read_csv(inp / "taste_raw.csv", dtype={"liked": str})
    feat = pd.read_csv(inp / "recipe_features.csv", encoding="utf-8-sig").set_index("recipe_id")
    return clean, raw, feat


def evaluate(base=BASE):
    """保留組員原本的分組 5 折交叉驗證，輸出報告用結果。"""
    OUT = Path(base) / "output"
    OUT.mkdir(parents=True, exist_ok=True)
    clean, raw, feat = load_inputs(base)
    users = np.array(sorted(clean.respondent_id.unique()))
    gkf = GroupKFold(n_splits=5)
    res = []; tree_text = None; oof = []; example = None
    for depth in (3,4,5):
        for fold,(tr,te) in enumerate(gkf.split(users, groups=users)):
            tr_u, te_u = set(users[tr]), set(users[te])
            test = clean[clean.respondent_id.isin(te_u)].copy(); ytest = test.liked.values
            # 原始
            d = prep_raw(raw[raw.respondent_id.isin(tr_u)]); Xr = encode(d)
            m = DecisionTreeClassifier(max_depth=depth, random_state=0).fit(Xr, d.y)
            t = test.copy()
            for c in CAT: t[c] = t[c].astype(str)
            res.append(dict(depth=depth, fold=fold, data="原始", n_train=len(d), **metrics(ytest, m.predict(encode(t, Xr.columns)))))
            # 前處理後
            d2, fit = prep_clean(raw[raw.respondent_id.isin(tr_u)], None, feat); Xp = encode(d2)
            m2 = DecisionTreeClassifier(max_depth=depth, random_state=0).fit(Xp, d2.y)
            prediction = m2.predict(encode(t, Xp.columns))
            res.append(dict(depth=depth, fold=fold, data="前處理後", n_train=len(d2), **metrics(ytest, prediction)))
            if depth == 4:
                for user, recipe, actual, predicted in zip(test.respondent_id, test.recipe_id, ytest, prediction):
                    oof.append(dict(fold=fold, respondent_id=user, recipe_id=recipe, actual=int(actual), predicted=int(predicted)))
            # 基準：永遠猜訓練集多數類
            maj = int(d2.y.mean() >= .5)
            res.append(dict(depth=depth, fold=fold, data="多數類基準", n_train=len(d2), **metrics(ytest, np.full(len(ytest), maj))))
            if depth == 4 and fold == 0:
                from sklearn.tree import export_text
                tree_text = export_text(m2, feature_names=list(Xp.columns))
                example = (m2, list(Xp.columns))
    R = pd.DataFrame(res)
    summ = R.groupby(["depth","data"])[["accuracy","precision","recall","n_train"]].mean().round(3)
    R.to_csv(OUT/"decision_tree_folds.csv", index=False, encoding="utf-8-sig")
    summ.to_csv(OUT/"decision_tree_summary.csv", encoding="utf-8-sig")
    print(summ.to_string()); print("\n[前處理後資料、深度4、第1折的樹]\n"+tree_text)
    (OUT/"decision_tree_example_tree.txt").write_text(tree_text, encoding="utf-8")
    print("\n原始表列數", len(raw), "→ 原始可用", len(prep_raw(raw)), "→ 前處理後", len(prep_clean(raw,None,feat)[0]))

    # 匯出全量前處理結果供查核，評估依舊使用獨立訓練折的清理參數。
    prepared, _ = prep_clean(raw, None, feat)
    prepared.to_csv(Path(base)/"input/taste_preprocessed.csv", index=False, encoding="utf-8-sig")
    predictions = pd.DataFrame(oof)
    predictions.to_csv(OUT/"decision_tree_oof_predictions.csv", index=False, encoding="utf-8-sig")
    plot_evaluation(OUT, summ, predictions, example)
    return summ


def plot_evaluation(out, summary, predictions, example):
    """繪製深度比較、分組交叉驗證混淆矩陣與實際第一折決策樹。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import ConfusionMatrixDisplay, confusion_matrix
    from sklearn.tree import plot_tree

    # 圖表用英文軸名；樹中特徵類別採對應英文代碼避免跨平台中文字型缺失。
    translations = {"中式":"Chinese", "西式":"Western", "中東":"MiddleEastern", "無":"None",
                    "蒸":"Steam","煮":"Boil","炒":"StirFry","烤":"Bake","炸":"Fry","生食":"Raw",
                    "燉":"Stew","涼拌":"ColdDish","煎":"PanFry","拌":"Mix","其他":"Other"}
    def english_name(value):
        """轉換已知類別文字；其他非 ASCII 字元改用 Unicode 代碼保留唯一性。"""
        for cn, en in sorted(translations.items(), key=lambda x: -len(x[0])):
            value = value.replace(cn, en)
        return "".join(c if c.isascii() else f"U{ord(c):04X}" for c in value)
    fig, ax = plt.subplots(figsize=(8, 5))
    for name, label in (("原始","Raw"), ("前處理後","Preprocessed"), ("多數類基準","Majority baseline")):
        values = summary.xs(name, level="data")
        ax.plot(values.index, values.accuracy, marker="o", label=label)
    ax.set(xticks=[3,4,5], ylim=(0,1), xlabel="Maximum tree depth", ylabel="Mean accuracy",
           title="Decision tree grouped 5-fold CV (simulated data)")
    ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(out/"decision_tree_accuracy.png", dpi=180); plt.close(fig)
    matrix = confusion_matrix(predictions.actual, predictions.predicted, labels=[0,1])
    pd.DataFrame(matrix, index=["actual_0","actual_1"], columns=["predicted_0","predicted_1"]).to_csv(out/"decision_tree_confusion_matrix.csv")
    fig, ax = plt.subplots(figsize=(6,5))
    ConfusionMatrixDisplay(matrix, display_labels=["Dislike","Like"]).plot(ax=ax, colorbar=False, cmap="Greens")
    ax.set_title("Depth 4: out-of-fold predictions (400 simulated rows)")
    fig.tight_layout(); fig.savefig(out/"decision_tree_confusion_matrix.png", dpi=180); plt.close(fig)
    model, names = example
    fig, ax = plt.subplots(figsize=(23,10))
    plot_tree(model, feature_names=[english_name(n) for n in names],
              class_names=["Dislike","Like"], filled=True, rounded=True, fontsize=8, ax=ax)
    ax.set_title("Depth 4, first training fold (not the deployed full-data tree)")
    fig.tight_layout(); fig.savefig(out/"decision_tree.png", dpi=160); plt.close(fig)


@lru_cache(maxsize=4)
def train_for_web(base=BASE):
    """以清理後的全量模擬資料訓練深度 4 的線上示範模型。
    此模型與各折評估模型分開，評估成績不可當作真實使用者準確度。
    同一程序內快取模型，避免每次按下預測都重新訓練。
    """
    _, raw, feat = load_inputs(base)
    prepared, _ = prep_clean(raw, None, feat)
    X = encode(prepared)
    model = DecisionTreeClassifier(max_depth=4, random_state=0).fit(X, prepared.y)
    if set(model.classes_) != {0, 1}:
        raise ValueError("口味資料必須同時包含喜歡與不喜歡兩種標籤")
    with (Path(base) / "input/recipes.json").open(encoding="utf-8-sig") as f:
        recipe_book = json.load(f)
    recipes = {r["recipe_id"]: r for r in recipe_book["recipes"]}
    if set(feat.index) != set(recipes):
        raise ValueError("決策樹食譜特徵與食譜庫編號不一致")
    for rid, recipe in recipes.items():
        if ("vegetarian" in recipe["tags"]) != bool(feat.loc[rid, "vegetarian_ovo"]):
            raise ValueError("食譜飲食分類與決策樹特徵不一致：" + rid)
    return model, X.columns, feat, recipes, len(prepared), int(prepared.respondent_id.nunique())


def predict_preferences(preferences, base=BASE):
    """由使用者四項偏好及食譜五項特徵，分類各道料理是否可能喜歡。"""
    for field, allowed in (("user_spice_tolerance", {0, 1, 2}),
                           ("user_vegetarian", {0, 1}),
                           ("user_sweet_lover", {0, 1})):
        value = preferences.get(field)
        if type(value) is not int or value not in allowed:
            raise ValueError("請選擇有效的口味偏好")
    cuisine = preferences.get("user_fav_cuisine")
    if not isinstance(cuisine, str) or cuisine not in {"中式", "西式", "中東", "無"}:
        raise ValueError("請選擇有效的偏好料理類型")

    model, columns, feat, recipes, n_train, n_users = train_for_web(Path(base).resolve())
    rows = feat.reset_index().copy()
    for field in ("user_spice_tolerance", "user_vegetarian", "user_sweet_lover", "user_fav_cuisine"):
        rows[field] = preferences[field]
    # 素食選項另依組員資料標示過濾，模型分數不作為飲食禁忌判定。
    if preferences["user_vegetarian"] == 1:
        rows = rows[rows["vegetarian_ovo"] == 1].copy()
    X = encode(rows, columns)
    predictions = model.predict(X)
    positive_index = list(model.classes_).index(1)
    scores = model.predict_proba(X)[:, positive_index]
    results = []
    for (_, row), predicted, score in zip(rows.iterrows(), predictions, scores):
        recipe = recipes[row.recipe_id]
        results.append({
            "recipe_id": row.recipe_id, "name": recipe["name"],
            "cuisine": row.cuisine, "cooking_method": row.cooking_method,
            "spice_level": int(row.spice_level), "vegetarian_ovo": bool(row.vegetarian_ovo),
            "predicted_liked": bool(predicted), "like_score": round(float(score) * 100, 1),
            "source_url": recipe.get("data_source", ""),
        })
    results.sort(key=lambda r: (-r["like_score"], r["recipe_id"]))
    summary_path = Path(base) / "output/decision_tree_summary.csv"
    evaluation = []
    if summary_path.is_file():
        summary = pd.read_csv(summary_path)
        evaluation = summary[summary["depth"] == 4][["data", "accuracy", "precision", "recall", "n_train"]].to_dict("records")
    return {
        "model": "DecisionTreeClassifier", "max_depth": 4,
        "training_rows": n_train, "simulated_users": n_users,
        "total_recipes": len(recipes), "results": results,
        "evaluation": evaluation,
        "notice": "使用模擬偏好資料的課堂示範。分數為決策樹葉節點的喜歡比例，並非真實喜好機率。未考慮目前庫存、效期或過敏原；素食標示須自行確認完整成分。",
    }


if __name__ == "__main__":
    evaluate()

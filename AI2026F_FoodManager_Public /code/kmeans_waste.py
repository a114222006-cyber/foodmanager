"""
@updated: 2026/12/28
@project: AI2026F - 食在不浪費

Problem:
    探索模擬庫存批次的消耗與浪費模式。
Interface:
    python code/kmeans_waste.py；get_clustering() 提供網站統計。
Strategy:
    標準化特徵，以 silhouette 比較候選 k 值，產生群組描述。

既有說明：
K-means：以 200 筆既有模擬批次的消耗率、浪費率與保存天數探索浪費模式。
Interface: python code/kmeans_waste.py；get_clustering(base) 提供網站模型摘要。
Strategy: StandardScaler → KMeans；比較 k=2～5 的 silhouette score，不用真實標籤。
"""
from functools import lru_cache
from pathlib import Path

import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from waste_data import BASE, prepare_waste, save_preprocessed

FEATURES = ["consumed_rate", "wasted_rate", "storage_days"]


@lru_cache(maxsize=4)
def fit_clustering(base=BASE):
    """擬合無監督模型、以輪廓係數選 k，並將群組依平均浪費率由低到高編號。"""
    df = prepare_waste(base)
    scaled = StandardScaler().fit_transform(df[FEATURES])
    candidates, models = [], {}
    with threadpool_limits(limits=1):
        for k in range(2, 6):
            model = KMeans(n_clusters=k, n_init=20, random_state=42).fit(scaled)
            score = float(silhouette_score(scaled, model.labels_))
            candidates.append({"k": k, "silhouette": score, "inertia": float(model.inertia_)})
            models[k] = model
    best = max(candidates, key=lambda item: (item["silhouette"], -item["k"]))["k"]
    df["cluster"] = models[best].labels_
    means = df.groupby("cluster").wasted_rate.mean().sort_values()
    mapping = {int(label): i + 1 for i, label in enumerate(means.index)}
    df["cluster"] = df.cluster.map(mapping)
    profiles = []
    for cluster, group in df.groupby("cluster"):
        profiles.append({
            "cluster": int(cluster), "records": len(group),
            "mean_consumed_rate": float(group.consumed_rate.mean()),
            "mean_wasted_rate": float(group.wasted_rate.mean()),
            "mean_remaining_rate": float(group.remaining_rate.mean()),
            "mean_storage_days": float(group.storage_days.mean()),
        })
    return df, {"model": "KMeans", "features": FEATURES, "samples": len(df),
                "selected_k": best, "candidates": candidates, "profiles": profiles,
                "notice": "既有模擬批次的探索性分群；群組為相對模式，不是個人分類或食品安全判定。輪廓係數非分類準確率。"}


def get_clustering(base=BASE):
    """提供網站摘要，保持庫存及資料集不變。"""
    return fit_clustering(Path(base).resolve())[1]


def main():
    """輸出群組標籤、群組特徵、k 選擇比較與兩張可解讀的視覺化。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import json

    save_preprocessed()
    df, result = fit_clustering(BASE.resolve())
    out = BASE / "output/kmeans"
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "clustered_records.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(result["profiles"]).to_csv(out / "cluster_profiles.csv", index=False)
    pd.DataFrame(result["candidates"]).to_csv(out / "k_comparison.csv", index=False)
    (out / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    fig, ax = plt.subplots(figsize=(8, 5))
    for cluster, group in df.groupby("cluster"):
        ax.scatter(group.consumed_rate * 100, group.wasted_rate * 100, s=28, alpha=.7, label=f"Cluster {cluster}")
    ax.set(xlabel="Consumed / purchased (%)", ylabel="Wasted / purchased (%)",
           title="K-means: simulated food records (2D projection)")
    ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(out/"clusters.png", dpi=180); plt.close(fig)
    fig, ax = plt.subplots(figsize=(7, 4))
    scores = pd.DataFrame(result["candidates"])
    ax.plot(scores.k, scores.silhouette, marker="o")
    ax.set(xticks=scores.k, xlabel="Number of clusters (k)", ylabel="Silhouette score",
           title="Choose k on simulated records")
    ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(out/"silhouette.png", dpi=180); plt.close(fig)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""
@updated: 2026/12/28
@project: AI2026F - 食在不浪費

Problem:
    訓練改良版 SVM，改善五類食材分類。
Interface:
    python code/train_svm_improved.py；輸出 output/svm_improved/。
Strategy:
    使用 HSV 直方圖及 HOG，交叉驗證搜尋參數，再評估固定留出測試。

既有說明：
FoodManager: exploratory improved SVM with HSV histograms and HOG.
Run from the project with python code/train_svm_improved.py.
"""
from pathlib import Path
import json
import cv2
import joblib
import sklearn
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

FOODS = ['apple', 'egg', 'lemon', 'onion', 'tomato']
BASIC = ['hue', 'saturation', 'value', 'area_ratio', 'circularity']
def hog_features(gray):
    """NumPy HOG: 8x8 cells, 9 unsigned bins, 2x2-cell L2-Hys blocks."""
    gray = np.asarray(gray, dtype=np.float32) / 255.0
    gy, gx = np.gradient(gray)
    magnitude = np.hypot(gx, gy)
    angle = (np.degrees(np.arctan2(gy, gx)) % 180.0) / 20.0
    low = np.floor(angle).astype(np.int32)
    frac = angle - low
    cells = np.zeros((8, 8, 9), dtype=np.float32)
    for y in range(8):
        for x in range(8):
            sl = np.s_[y*8:(y+1)*8, x*8:(x+1)*8]
            b = low[sl].ravel() % 9
            f = frac[sl].ravel()
            m = magnitude[sl].ravel()
            cells[y, x] = (np.bincount(b, weights=m*(1-f), minlength=9)
                           + np.bincount((b+1)%9, weights=m*f, minlength=9))
    blocks = []
    for y in range(7):
        for x in range(7):
            v = cells[y:y+2, x:x+2].ravel().copy()
            v /= np.sqrt(np.dot(v, v) + 1e-8)
            v = np.minimum(v, 0.2)
            v /= np.sqrt(np.dot(v, v) + 1e-8)
            blocks.append(v)
    return np.concatenate(blocks)


def extract_image_features(path):
    """讀取原始圖片並縮至 64×64，計算全圖及四象限 HSV 直方圖與 HOG 特徵。"""
    image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f'Cannot read image: {path}')
    image = cv2.resize(image, (64, 64), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    features = []
    # Global and four spatial color histograms (normalized per region).
    for region in [hsv, hsv[:32, :32], hsv[:32, 32:], hsv[32:, :32], hsv[32:, 32:]]:
        hist = np.histogram2d(region[:, :, 0].ravel(), region[:, :, 1].ravel(), bins=(12, 8), range=((0, 180), (0, 256)))[0].ravel()
        features.extend(hist / max(hist.sum(), 1))
        hist = np.histogram(region[:, :, 2], bins=8, range=(0, 256))[0].ravel()
        features.extend(hist / max(hist.sum(), 1))
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    features.extend(hog_features(gray))
    return np.asarray(features, dtype=np.float32)


def main():
    """重用基準切分，合併基本與 HSV/HOG 特徵，以訓練集五折網格搜尋選參數，再評估測試集並存檔。"""
    project = Path(__file__).resolve().parent.parent
    split = pd.read_csv(project / 'output/svm/svm_split.csv', encoding='utf-8-sig')
    raw = pd.read_csv(project / 'input/raw_food_features.csv', encoding='utf-8-sig')
    keys = ['food', 'filename']
    df = split.merge(raw[keys + BASIC], on=keys, how='left', validate='one_to_one')
    if len(df) != 250 or len(raw) != 250 or df[BASIC].isna().any().any():
        raise ValueError('Expected 250 matched records with valid baseline features.')
    expected = {'train': 40, 'test': 10}
    for part, count in expected.items():
        if not (df.loc[df.split == part, 'food'].value_counts().reindex(FOODS, fill_value=0) == count).all():
            raise ValueError(f'Unexpected {part} split counts.')
    if not df.split.isin(expected).all() or not df.food.isin(FOODS).all():
        raise ValueError('Unexpected labels or split values.')
    print('Extracting HSV and HOG features...', flush=True)
    extras = []
    for i, row in enumerate(df.itertuples(index=False), 1):
        extras.append(extract_image_features(project / 'input/raw_images' / row.food / row.filename))
        if i % 50 == 0:
            print(f'Images: {i}/250', flush=True)
    X = np.column_stack([df[BASIC].to_numpy(dtype=float), np.stack(extras)])
    if not np.isfinite(X).all():
        raise ValueError('Non-finite features detected.')
    y = df.food.to_numpy()
    train = df.split.eq('train').to_numpy()
    test = df.split.eq('test').to_numpy()
    pipeline = make_pipeline(StandardScaler(), SVC(kernel='rbf'))
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    grid = {'svc__C': [0.1, 1, 10, 100], 'svc__gamma': ['scale', 0.0001, 0.001]}
    search = GridSearchCV(pipeline, grid, scoring='accuracy', cv=cv, n_jobs=1, error_score='raise')
    print('Training SVM: 5-fold cross-validation on training data only...', flush=True)
    search.fit(X[train], y[train])
    pred = search.predict(X[test])
    acc = accuracy_score(y[test], pred)
    report = classification_report(y[test], pred, labels=FOODS, digits=4, zero_division=0)
    matrix = pd.DataFrame(confusion_matrix(y[test], pred, labels=FOODS), index=FOODS, columns=FOODS)
    matrix.index.name = 'actual / predicted'
    result = (f'SVM improved (HSV histograms + HOG + basic features)\nTraining: {train.sum()}\nTesting: {test.sum()}\n'
              f'Features: {X.shape[1]}\nBest parameters: {search.best_params_}\n'
              f'Training CV accuracy: {search.best_score_:.2%}\nTest accuracy: {acc:.2%}\n\n{report}\n'
              f'Confusion matrix:\n{matrix.to_string()}\n\n'
              'Limitations: reused baseline test split for exploratory comparison; not an independent final validation. '
              'Image-level split may contain similar photos and class-specific source bias. Image rights are not established.\n')
    out = project / 'output/svm_improved'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'svm_result.txt').write_text(result, encoding='utf-8')
    matrix.to_csv(out / 'svm_confusion_matrix.csv', encoding='utf-8-sig')
    p = df.loc[test, keys].rename(columns={'food': 'actual'}).copy()
    p['predicted'] = pred
    p.to_csv(out / 'svm_predictions.csv', index=False, encoding='utf-8-sig')
    split.to_csv(out / 'svm_split.csv', index=False, encoding='utf-8-sig')
    pd.DataFrame(search.cv_results_).to_csv(out / 'svm_cv_results.csv', index=False, encoding='utf-8-sig')
    joblib.dump(search.best_estimator_, out / 'svm_model.joblib')
    (out / 'svm_model_info.json').write_text(json.dumps({'sklearn_version': sklearn.__version__, 'classes': FOODS, 'basic_features': BASIC, 'image_features': 'HSV histograms (global + four quadrants) followed by NumPy HOG (8x8 cells, 9 bins, 2x2 L2-Hys blocks)', 'feature_count': X.shape[1], 'best_params': search.best_params_, 'cv_accuracy': search.best_score_, 'test_accuracy': acc, 'split_source': 'output/svm/svm_split.csv', 'extractor': 'code/train_svm_improved.py', 'random_state': 42}, indent=2), encoding='utf-8')
    print(result)
    print(f'Finished. Results saved to: {out}')


if __name__ == '__main__':
    main()

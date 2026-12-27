"""
@updated: 2026/12/28
@project: AI2026F - 食在不浪費

Problem:
    使用已訓練的改良 SVM 辨識五類食材照片。
Interface:
    python code/predict_food.py "圖片路徑"；網站亦重用辨識方法。
Strategy:
    以訓練相同的 HSV/HOG 特徵與模型預測，不判斷食品效期。

既有說明：
Predict one food image with the improved SVM, using the training feature functions.
Usage: python code/predict_food.py "path/to/photo.jpg"
Also exposes predict_food(path) for integration with the FoodManager project.
"""
from pathlib import Path
import argparse
import cv2
import joblib
import numpy as np
from preprocess_data import extract_features
from train_svm_improved import BASIC, FOODS, extract_image_features

PROJECT = Path(__file__).resolve().parent.parent
MODEL_PATH = PROJECT / 'output' / 'svm_improved' / 'svm_model.joblib'


def predict_food(image_path):
    """Return one of the five English food labels; no automatic inventory changes."""
    path = Path(image_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f'Image not found: {path}')
    image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f'Cannot read image: {path}')
    basic = extract_features(image)
    x = np.concatenate([np.array([basic[k] for k in BASIC], dtype=float), extract_image_features(path)])
    if not np.isfinite(x).all():
        raise ValueError('Non-finite image features.')
    if not MODEL_PATH.is_file():
        raise FileNotFoundError(f'Trained model not found: {MODEL_PATH}')
    # Load only the model generated locally by our training script.
    model = joblib.load(MODEL_PATH)
    if model.n_features_in_ != len(x):
        raise ValueError('Model and image feature dimensions do not match.')
    label = str(model.predict(x.reshape(1, -1))[0])
    if label not in FOODS:
        raise ValueError(f'Unexpected model label: {label}')
    return label


def main():
    """解析使用者指定的照片路徑、執行單張辨識並輸出食材代碼及人工確認提醒。"""
    parser = argparse.ArgumentParser(description='Predict one food image (five supported classes).')
    parser.add_argument('image', help='Path to a food image')
    args = parser.parse_args()
    try:
        label = predict_food(args.image)
    except (OSError, ValueError, cv2.error) as exc:
        parser.exit(1, f'Error: {exc}\n')
    print(f'Image: {args.image}')
    print(f'Predicted food: {label}')
    print('Supported classes: ' + ', '.join(FOODS))
    print('Experimental prediction only; confirm the result before updating inventory.')


if __name__ == '__main__':
    main()

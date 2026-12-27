"""
@updated: 2026/12/28
@project: AI2026F - 食在不浪費

Problem:
    處理原始影像與模擬浪費資料供訓練／分析使用。
Interface:
    python code/preprocess_data.py；原始與前處理資料位於 input/。
Strategy:
    讀取有效圖片並統一影像規格，產出批次資料及特徵。

既有說明：
食材影像前處理及模擬浪費資料建立。數值尺度由各模型在訓練流程內處理。
"""
from pathlib import Path
import cv2
import numpy as np
import pandas as pd

# 專題資料夾路徑
BASE_DIR = Path(__file__).resolve().parent.parent
INPUT_DIR = BASE_DIR / "input"
RAW_DIR = INPUT_DIR / "raw_images"
PROCESSED_DIR = INPUT_DIR / "processed_images"

# 食材種類
FOODS = ["apple", "egg", "lemon", "onion", "tomato"]

# 統一圖片尺寸
IMAGE_SIZE = (224, 224)

# 支援的圖片格式
EXTENSIONS = [".jpg", ".jpeg", ".png", ".webp"]


def extract_features(image, mask=None):
    """擷取食材的顏色、面積比例與圓度特徵。"""

    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)

    if mask is None:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        mask = cv2.Canny(gray, 50, 150)

        mean = cv2.mean(hsv)
    else:
        mean = cv2.mean(hsv, mask=mask)

    contours, _ = cv2.findContours(
        mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    area_ratio = 0
    circularity = 0

    if contours:
        contour = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(contour)
        perimeter = cv2.arcLength(contour, True)

        area_ratio = area / (
            image.shape[0] * image.shape[1]
        )

        if perimeter > 0:
            circularity = 4 * np.pi * area / perimeter**2

    return {
        "hue": mean[0],
        "saturation": mean[1],
        "value": mean[2],
        "area_ratio": area_ratio,
        "circularity": circularity
    }


def remove_background(image):
    """使用 GrabCut 嘗試移除食材背景。"""

    height, width = image.shape[:2]

    mask = np.zeros((height, width), np.uint8)

    bg_model = np.zeros((1, 65), np.float64)
    fg_model = np.zeros((1, 65), np.float64)

    rect = (2, 2, width - 4, height - 4)

    try:
        cv2.grabCut(
            image,
            mask,
            rect,
            bg_model,
            fg_model,
            5,
            cv2.GC_INIT_WITH_RECT
        )

        mask = np.where(
            (mask == 2) | (mask == 0),
            0,
            255
        ).astype("uint8")

        if cv2.countNonZero(mask) == 0:
            raise ValueError("No foreground found")

    except (cv2.error, ValueError):
        print("Warning: background removal failed")
        mask = np.full((height, width), 255, np.uint8)

    result = np.full_like(image, 255)
    result[mask > 0] = image[mask > 0]

    return result, mask


def process_food_images():
    """處理所有食材照片並產生兩份特徵資料集。"""

    raw_records = []
    processed_records = []

    for food in FOODS:

        source_folder = RAW_DIR / food
        target_folder = PROCESSED_DIR / food

        target_folder.mkdir(parents=True, exist_ok=True)

        if not source_folder.exists():
            print(f"Missing folder: {food}")
            continue

        for file in sorted(source_folder.iterdir()):

            if file.suffix.lower() not in EXTENSIONS:
                continue

            # 讀取原始照片
            image = cv2.imread(str(file))

            if image is None:
                print(f"Cannot read: {file.name}")
                continue

            # 擷取原始影像特徵
            raw_features = extract_features(image)

            raw_records.append({
                "filename": file.name,
                "food": food,
                **raw_features
            })

            # 統一尺寸
            resized = cv2.resize(image, IMAGE_SIZE)

            # 去除背景
            processed, mask = remove_background(resized)

            # 儲存處理後照片
            output_name = file.stem + ".jpg"
            output_path = target_folder / output_name

            cv2.imwrite(str(output_path), processed)

            # 擷取處理後影像特徵
            processed_features = extract_features(
                processed, mask
            )

            processed_records.append({
                "filename": file.name,
                "food": food,
                **processed_features
            })

            print(f"Processed: {food}/{file.name}")

    if not raw_records:
        raise ValueError("No valid food images found.")

    raw_df = pd.DataFrame(raw_records)
    processed_df = pd.DataFrame(processed_records)

    # 儲存原始食材特徵資料
    raw_df.to_csv(
        INPUT_DIR / "raw_food_features.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # 保留未縮放的特徵，避免先使用全量資料估計標準化參數。
    # 儲存前處理後資料
    processed_df.to_csv(
        INPUT_DIR / "processed_food_features.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print(f"Total processed images: {len(raw_df)}")
    print("Food feature CSV files created.")


def create_waste_dataset():
    """建立200筆模擬食材浪費與消耗紀錄。"""

    rng = np.random.default_rng(42)
    records = []

    for i in range(200):

        food = rng.choice(FOODS)

        purchased = int(rng.integers(2, 21))
        consumed = int(rng.integers(0, purchased + 1))
        wasted = int(rng.integers(0, purchased - consumed + 1))
        remaining = purchased - consumed - wasted

        storage_days = int(rng.integers(1, 15))

        records.append({
            "record_id": i + 1,
            "food": food,
            "purchased_quantity": purchased,
            "consumed_quantity": consumed,
            "wasted_quantity": wasted,
            "remaining_quantity": remaining,
            "storage_days": storage_days,
            "data_source": "simulated"
        })

    raw_df = pd.DataFrame(records)

    # 儲存原始模擬資料
    raw_df.to_csv(
        INPUT_DIR / "raw_waste_log.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # 與 K-means、Linear Regression 共用前處理程式，保留原始單位。
    from waste_data import save_preprocessed
    save_preprocessed(BASE_DIR)
    print("200 simulated waste records created.")
    print("Waste log CSV files created.")


# 預設只重新處理已取得的真實食材照片；模擬浪費資料保留原本輸入。
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="食材前處理")
    parser.add_argument("--generate-simulated-waste", action="store_true", help="明確要求時才重建模擬浪費紀錄")
    args = parser.parse_args()
    if args.generate_simulated_waste:
        create_waste_dataset()
    else:
        process_food_images()

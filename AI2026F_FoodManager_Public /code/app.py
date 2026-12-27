#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@date: 2026/12/12
@updated: 2026/12/28
@project: AI2026F - 食在不浪費

Problem:
    整合食材庫存、影像輸入、效期推論、料理搜尋、口味推薦及浪費分析。

Interface:
    公開網站：https://foodmanager-nwem.onrender.com
    使用方式：直接透過瀏覽器開啟網站，無須安裝 Python 或輸入終端機指令。

Strategy:
    使用 JSON API 整合 Rule Base、Logic Reasoning、Searching、
    SVM、Decision Tree、K-means 與 Linear Regression（非深度學習）。
    依食材名稱提供單一狀態選項；後端轉換成既有推論事實。
    照片依真實格式及像素驗證；網頁不再提供條碼操作，舊後端相容程式保留。
    公開網站透過 Docker、Gunicorn 與 public_app.py 部署在 Render。
"""
import argparse
import base64
import binascii
import csv
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import tempfile
from threading import RLock
from urllib.parse import urlsplit
from uuid import uuid4

from forward_chaining import load_bank, infer, format_report, COMPARTMENT_STORAGE
from menu_search import build_problem, compare, format_report as format_search

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "code" / "web"
MAX_BODY = 12 * 1024 * 1024
MAX_IMAGE = 7 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
FORMS = {"unknown": "未知／待確認", "fresh_whole": "完整新鮮蔬果",
         "raw_shell": "帶殼生雞蛋", "hard_boiled": "全熟水煮蛋",
         "raw_ground": "新鮮生絞肉", "raw_cut": "新鮮牛／羊／豬整塊生肉",
         "ripening": "熟成中香蕉",
         "fresh_cut": "已切開／削皮的新鮮蔬果",
         "ripe_tomato_whole": "完整已熟成番茄（未切）"}
# 保留原四類加工分類作為資料欄位；網頁只讓使用者選擇一個實際狀態。
PROCESSING_CATEGORIES = {
    "raw": "生鮮／未加工",
    "prepared": "生鮮／已前處理",
    "ready": "熟食／加工即食食品",
    "dry": "乾貨／調味品",
}
CATEGORY_FORMS = {
    "raw": ("fresh_whole", "raw_shell", "ripening", "ripe_tomato_whole"),
    "prepared": ("fresh_cut", "raw_ground", "raw_cut"),
    "ready": ("hard_boiled",),
    "dry": (),
}
FORM_CATEGORY = {form:category for category, forms in CATEGORY_FORMS.items() for form in forms}

# 這裡只是介面選項／事實對應，不是保存期限規則；天數仍只來自 rules.json。
PRODUCE_CODES = frozenset(("apple", "spinach", "leaf_lettuce", "lettuce", "leafy_greens",
    "cabbage", "carrot", "cauliflower", "broccoli", "pear", "banana", "avocado",
    "peach", "celery", "potato", "onion", "garlic", "citrus", "lemon", "orange", "tomato"))


def food_state_options(code):
    """依已確認的食材代碼，列出使用者能理解的狀態及既有推論事實。"""
    if code == "egg":
        choices = [("raw_shell", "帶殼生雞蛋"), ("hard_boiled", "全熟水煮蛋")]
    elif code == "ground_meat":
        choices = [("raw_ground", "生絞肉（未煮熟）")]
    elif code == "whole_cut_meat":
        choices = [("raw_cut", "整塊新鮮生肉（牛／羊／豬）")]
    elif code == "tomato":
        choices = [("ripe_tomato_whole", "整顆、已成熟"),
                   ("fresh_whole", "整顆未切、未成熟或不確定成熟度"),
                   ("fresh_cut", "已切開")]
    elif code == "banana":
        choices = [("ripening", "完整、尚在熟成中"),
                   ("fresh_whole", "完整、已成熟或不確定成熟度"),
                   ("fresh_cut", "已切開或剝皮")]
    elif code in PRODUCE_CODES:
        whole = "整顆成熟乾燥洋蔥、未切" if code == "onion" else "完整、未切開或削皮"
        choices = [("fresh_whole", whole), ("fresh_cut", "已切開或削皮")]
    else:
        choices = []
    choices.append(("unknown", "其他／不確定"))
    return [{"value": form, "label": label, "form": form,
             "processing_state": FORM_CATEGORY.get(form, "unknown")} for form, label in choices]


class PhotoError(ValueError):
    """可安全呈現給使用者的照片錯誤，不含內部路徑或例外細節。"""

    def __init__(self, code, message):
        """保存易於測試的錯誤類別與中文訊息。"""
        self.code = code
        super().__init__(message)


MODEL_CODES = {"apple": "蘋果", "egg": "雞蛋", "lemon": "檸檬", "onion": "洋蔥", "tomato": "番茄"}
STATIC = {"/": ("index.html","text/html; charset=utf-8"), "/style.css": ("style.css","text/css; charset=utf-8"),
          "/app.js": ("app.js","text/javascript; charset=utf-8")}
NOTICE = "課堂示範與庫存規劃估算；不是食品安全判定。商品標示、實際保存條件及過敏原確認優先。"


def read_json(path):
    """從指定路徑讀取 UTF-8 JSON（接受 BOM），將解析後的資料交給呼叫者。"""
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, obj):
    """寫入暫存檔再原子替換，避免半寫入資料；不改原本 input。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        tmp = f.name
    try:
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def text_field(value, label, max_len=80):
    """驗證使用者欄位為非空字串且符合長度限制，回傳去除空白的值。"""
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_len:
        raise ValueError(f"{label} 必須填寫（最多 {max_len} 字）")
    return value.strip()


def has_module(name):
    """檢查選用的 Python 套件是否可找到；僅用於介面就緒狀態。"""
    return importlib.util.find_spec(name) is not None


class BarcodeConflict(ValueError):
    """條碼已對應其他食材；保留原對應與新名稱，讓前端先確認。"""

    def __init__(self, code, existing, requested):
        """保存必要的衝突資訊，不變更任何庫存或條碼資料。"""
        self.details = {
            "error_code": "barcode_conflict",
            "barcode": code,
            "existing": existing,
            "requested": requested,
        }
        super().__init__("此條碼已有不同的食材對應，請確認是否更新。")


class FoodManager:
    """應用程式核心，封裝資料檔、庫存 CRUD、前向推論、搜尋及模型 API；以暫用資料目錄隔離測試或工作階段。"""
    def __init__(self, root=ROOT, data_dir=None, clock=date.today):
        """初始化規則庫、食材別名、暫存路徑與鎖；首次執行建立示範庫存及條碼庫。"""
        self.root = Path(root)
        self.data = Path(data_dir) if data_dir else self.root / "data"
        self.clock = clock
        self.lock = RLock()
        self.bank = load_bank(self.root / "input/rules.json")
        self.aliases = {s.casefold(): code for code, names in self.bank["food_aliases"].items() for s in [code,*names]}
        self.names = {code: names[0] for code, names in self.bank["food_aliases"].items()}
        self.state_file = self.data / "inventory_state.json"
        self.barcode_file = self.data / "barcode_catalog.json"
        self.data.mkdir(exist_ok=True, parents=True)
        if not self.state_file.exists():
            write_json(self.state_file, self.demo_items())
        if not self.barcode_file.exists():
            write_json(self.barcode_file, {})

    def recipe_data(self):
        """讀取獨立搜尋食譜庫與單位目錄，不修改來源資料。"""
        return read_json(self.root / "input/recipes.json")

    def today(self):
        """透過可注入的時鐘回傳 ISO 日期，方便固定日期測試。"""
        return self.clock().isoformat()

    def demo_items(self):
        """依原始示範庫存的已存放天數重建今日相對日期與批次資料。"""
        demo = read_json(self.root / "input/search_inventory.json")
        today = self.clock()
        items = []
        for raw in demo["items"]:
            row = dict(raw)
            age = row.pop("stored_days", None)
            if age is None:
                age = (date.fromisoformat(demo["as_of"]) - date.fromisoformat(row["stored_on"])).days
            row["stored_on"] = (today - timedelta(days=age)).isoformat()
            row["source"] = "demo"
            items.append(row)
        return {"items": items}

    def state(self):
        """讀取目前工作階段的庫存檔案。"""
        return read_json(self.state_file)

    def run_reasoning(self, state=None):
        """將現有批次傳給前向推論引擎，並合併前端需要的輸入來源及加工狀態。"""
        state = self.state() if state is None else state
        result = infer({"as_of":self.today(),"items":state["items"]}, self.bank)
        meta = {x["id"]: x for x in state["items"]}
        for item in result["items"]:
            item["source"] = meta[item["id"]].get("source","manual")
            item["barcode"] = meta[item["id"]].get("barcode","")
            # 舊資料沒有加工分類時，以原先已確認的細部狀態相容顯示。
            item["processing_state"] = meta[item["id"]].get(
                "processing_state", FORM_CATEGORY.get(item["form"], "unknown"))
        return result

    def saved_reasoning(self, result):
        """將推論 JSON 與可讀 Fire Log 存至工作階段資料夾。"""
        write_json(self.data / "latest_reasoning.json", result)
        (self.data / "latest_reasoning.txt").write_text(format_report(result), encoding="utf-8")

    def normalize_food(self, value):
        """驗證食材名稱並依知識庫別名轉換為標準代碼及顯示名稱。"""
        name = text_field(value,"食材名稱")
        code = self.aliases.get(name.casefold(),name.casefold())
        return code, self.names.get(code,name)

    @staticmethod
    def normalize_barcode(value):
        """驗證條碼字元與長度，只接受限定的英數及符號。"""
        if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}",value.strip()):
            raise ValueError("請輸入有效條碼文字")
        return value.strip()

    def validate_item(self, raw, item_id, source="manual"):
        """檢查加工細項、保存位置、數量、食譜單位、日期、溫度及保存確認資訊，建立標準批次。"""
        code,name = self.normalize_food(raw.get("food",""))
        options = {option["value"]: option for option in food_state_options(code)}
        if "food_state" in raw:
            # 新表單只送出一個選項，後端負責轉成兩個舊欄位。
            choice = raw["food_state"]
            if not isinstance(choice, str) or choice not in options:
                raise ValueError("所選食材狀態與食材名稱不相符，請重新選擇")
            form = options[choice]["form"]
            processing_state = options[choice]["processing_state"]
        else:
            # 相容課堂舊 API、測試及已保存批次的資料格式。
            form = raw.get("form", "unknown")
            if not isinstance(form, str) or form not in options:
                raise ValueError("所選食材狀態與食材名稱不相符，請重新選擇")
            processing_state = raw.get("processing_state", FORM_CATEGORY.get(form, "unknown"))
            if not isinstance(processing_state, str) or processing_state not in {*PROCESSING_CATEGORIES, "unknown"}:
                raise ValueError("請選擇有效的加工狀態")
            if form != "unknown" and processing_state != FORM_CATEGORY[form]:
                raise ValueError("加工狀態與食材狀態不相符，請重新確認")
        compartment = raw.get("compartment")
        if compartment not in COMPARTMENT_STORAGE:
            raise ValueError("請選擇有效的存放格")
        quantity = raw.get("quantity")
        if type(quantity) is not int or not 1 <= quantity <= 10000:
            raise ValueError("數量須為 1–10000 的整數")
        unit = text_field(raw.get("unit",""),"單位",10)
        expected_unit = self.recipe_data()["unit_catalog"].get(code,{}).get("unit")
        if expected_unit and unit != expected_unit:
            raise ValueError(f"{name} 的食譜單位為「{expected_unit}」，請保持一致")
        try:
            stored_on = date.fromisoformat(raw.get("stored_on",""))
        except (ValueError,TypeError):
            raise ValueError("請填寫有效的放入日期")
        if stored_on > self.clock():
            raise ValueError("放入日期不可晚於今天")
        proper = raw.get("proper_storage")
        if proper is not None and type(proper) is not bool:
            raise ValueError("保存條件確認值無效")
        temp = raw.get("temperature_c")
        if temp is not None and (type(temp) not in (int,float) or not math.isfinite(temp) or not -60 <= temp <= 80):
            raise ValueError("溫度須為 -60 至 80°C 間數值或留空")
        row = {"id":item_id,"food":name,"form":form,"processing_state":processing_state,
               "quantity":quantity,"unit":unit,
               "storage":COMPARTMENT_STORAGE[compartment],"compartment":compartment,
               "stored_on":stored_on.isoformat(),"temperature_c":temp,"proper_storage":proper,
               "source":source}
        if raw.get("barcode"):
            row["barcode"] = self.normalize_barcode(raw["barcode"])
        return row

    def update_item(self, raw, item_id=None):
        """新增或編輯批次；驗證、檢查條碼衝突並推論後，才寫入庫存與對應庫。"""
        state = self.state()
        items = state["items"]
        if item_id is None:
            if len(items) >= 150:
                raise ValueError("示範系統最多支援 150 個庫存批次")
            row = self.validate_item(raw,"F-"+uuid4().hex[:12])
            items.append(row)
        else:
            previous = next((x for x in items if x["id"]==item_id),None)
            if previous is None:
                raise ValueError("此食材批次不存在")
            row = self.validate_item(raw,item_id,previous.get("source","manual"))
            items[:] = [row if x["id"]==item_id else x for x in items]
        # 與食材庫存分開的條碼庫，必須在儲存前先確認是否已有不同對應。
        # dispatch() 的同一把鎖涵蓋整個請求，避免並行操作在檢查後改寫對應。
        catalog = sync_status = None
        if row.get("barcode"):
            code = row["barcode"]
            catalog, sync_status = self.plan_barcode_mapping(
                code, row["food"], raw.get("expected_barcode_food_code"))
        # 無效表單、衝突未確認或推論失敗時，兩份資料都不寫入。
        result = self.run_reasoning(state)
        write_json(self.state_file,state)
        if sync_status in ("created", "updated"):
            write_json(self.barcode_file, catalog)
        self.saved_reasoning(result)
        # 回傳操作結果供前端提示；不混入原本的推論輸出檔。
        if sync_status is not None:
            result["barcode_sync"] = sync_status
        return result

    def remove_item(self, item_id):
        """將單一批次 ID 委派給批次刪除方法。"""
        return self.remove_items([item_id])

    def remove_items(self, item_ids):
        """只刪除指定批次；全部驗證後才更新，避免部分刪除。"""
        if not isinstance(item_ids,list) or not 1 <= len(item_ids) <= 150:
            raise ValueError("請勾選至少一個食材批次")
        if any(not isinstance(item_id,str) or not item_id for item_id in item_ids):
            raise ValueError("食材批次 ID 無效")
        selected = set(item_ids)
        state = self.state()
        existing = {x["id"] for x in state["items"]}
        if not selected <= existing:
            raise ValueError("部分食材批次已不存在，請重新整理庫存")
        state["items"] = [x for x in state["items"] if x["id"] not in selected]
        result = self.run_reasoning(state)
        write_json(self.state_file,state)
        self.saved_reasoning(result)
        return result

    def reset(self, mode):
        """依使用者選擇重新建立示範或空庫存，重新推論並儲存結果。"""
        if mode not in ("demo","empty"):
            raise ValueError("不支援的初始化方式")
        state = self.demo_items() if mode=="demo" else {"items":[]}
        result = self.run_reasoning(state)
        write_json(self.state_file,state)
        self.saved_reasoning(result)
        return result

    def barcode_lookup(self, code):
        """查詢工作階段的條碼商品對應，未命中時明確回報。"""
        code = self.normalize_barcode(code)
        record = read_json(self.barcode_file).get(code)
        return {"code":code,"found":record is not None,"record":record}

    def plan_barcode_mapping(self, code, food, expected_food_code=None):
        """規劃條碼對應的新增、沿用或更新；未確認的衝突一律不寫入。

        expected_food_code 是使用者確認時看到的舊食材代碼；若其他操作
        已更換對應，必須再確認。食材別名經正規化後不算名稱衝突。
        回傳（規劃後的條碼字典、同步狀態），由呼叫端決定何時儲存。
        """
        code = self.normalize_barcode(code)
        food_code, name = self.normalize_food(food)
        catalog = read_json(self.barcode_file)
        record = {"food": name, "food_code": food_code}
        existing = catalog.get(code)
        if existing is None:
            catalog[code] = record
            return catalog, "created"
        if existing["food_code"] == food_code:
            return catalog, "matched"
        if expected_food_code != existing["food_code"]:
            raise BarcodeConflict(code, existing, record)
        catalog[code] = record
        return catalog, "updated"

    def barcode_save(self, data):
        """手動建立或更新條碼對應，也使用相同的防止錯誤覆蓋邏輯。"""
        code = self.normalize_barcode(data.get("barcode"))
        catalog, status = self.plan_barcode_mapping(
            code, data.get("food", ""), data.get("expected_barcode_food_code"))
        if status in ("created", "updated"):
            write_json(self.barcode_file, catalog)
        result = self.barcode_lookup(code)
        result["barcode_sync"] = status
        return result

    def scan_image(self, data):
        """檢查實際編碼、像素及完整性，再由 SVM 或 ZBar 辨識；不修改庫存。"""
        mode = data.get("mode")
        if mode not in ("food", "barcode"):
            raise PhotoError("invalid_mode", "辨識模式無效，請選擇食材辨識或掃描條碼。")
        encoded = data.get("image", "")
        if not isinstance(encoded, str):
            raise PhotoError("invalid_base64", "照片上傳資料格式不正確，請重新選擇照片。")
        if len(encoded) > ((MAX_IMAGE + 2) // 3) * 4:
            raise PhotoError("image_size", "上傳照片超過 7 MB，請縮小照片後再試。")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError, binascii.Error):
            raise PhotoError("invalid_base64", "照片上傳資料不完整，請重新選擇照片。")
        if not raw:
            raise PhotoError("empty_image", "沒有讀取到照片，請重新選擇檔案。")
        if len(raw) > MAX_IMAGE:
            raise PhotoError("image_size", "上傳照片超過 7 MB，請縮小照片後再試。")
        # 不依賴檔名副檔名或瀏覽器 MIME；直接判斷檔案內容。
        if raw.startswith(b"\xff\xd8\xff"):
            suffix, expected = ".jpg", "JPEG"
        elif raw.startswith(b"\x89PNG\r\n\x1a\n"):
            suffix, expected = ".png", "PNG"
        elif raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
            suffix, expected = ".webp", "WEBP"
        elif raw[4:8] == b"ftyp":
            raise PhotoError("unsupported_image", "照片內容不是 JPG、PNG 或 WebP（可能為 HEIC／HEIF）。請用預覽程式輸出成 JPEG，不要只改副檔名。")
        else:
            raise PhotoError("unsupported_image", "照片內容不是 JPG、PNG 或 WebP；請重新輸出正確格式。")
        from io import BytesIO
        try:
            from PIL import Image, ImageOps
        except ImportError as exc:
            raise PhotoError("image_service", "網站影像處理套件尚未就緒，請稍後再試。") from exc
        try:
            # 先檢查圖像大小及格式；通過後再完整解碼，以抓出內容不完整的圖片。
            with Image.open(BytesIO(raw)) as check:
                if check.format != expected:
                    raise PhotoError("unsupported_image", "照片內容與支援格式不符，請重新輸出。")
                if check.width * check.height > MAX_IMAGE_PIXELS:
                    raise PhotoError("image_dimensions", "照片解析度過高（超過 1600 萬像素），請縮小後再試。")
                check.verify()
            with Image.open(BytesIO(raw)) as image:
                image.load()
                # 條碼使用 EXIF 校正方向，原有 SVM 特徵流程及有效原圖不重新編碼。
                barcode_image = ImageOps.exif_transpose(image).convert("RGB") if mode == "barcode" else None
        except PhotoError:
            raise
        except Image.DecompressionBombError as exc:
            raise PhotoError("image_dimensions", "照片解析度過高，請縮小後再試。") from exc
        except (OSError, ValueError, SyntaxError, TypeError) as exc:
            raise PhotoError("invalid_image", "照片格式標頭正確，但內容無法完整解碼。請重新拍攝或用預覽程式輸出 JPEG。") from exc
        if mode == "food":
            try:
                from predict_food import predict_food
                with tempfile.TemporaryDirectory() as tmp:
                    img = Path(tmp) / ("upload" + suffix)
                    img.write_bytes(raw)
                    code = predict_food(img)
                return {"mode": "food", "food_code": code, "food": MODEL_CODES.get(code, code),
                        "notice": "SVM 僅辨識五類。請確認名稱並自行選擇食材狀態。"}
            except Exception as exc:
                # 照片已通過驗證，因此模型失敗不應誤報為照片格式錯誤。
                print(f"SVM processing error: {type(exc).__name__}: {exc}", flush=True)
                raise PhotoError("svm_unavailable", "照片格式驗證已通過，但 SVM 暫時無法辨識；請換一張清晰照片或使用手動登錄。") from exc
        try:
            from pyzbar.pyzbar import decode
            codes = []
            for item in decode(barcode_image):
                try:
                    code = self.normalize_barcode(item.data.decode("utf-8"))
                except (UnicodeError, ValueError):
                    continue
                codes.append(code)
            checks = [self.barcode_lookup(code) for code in dict.fromkeys(codes)]
            return {"mode": "barcode", "codes": checks,
                    "notice": "已完成照片解碼；請確認條碼與商品名稱。"}
        except Exception as exc:
            print(f"Barcode processing error: {type(exc).__name__}: {exc}", flush=True)
            raise PhotoError("barcode_unavailable", "照片格式驗證已通過，但條碼辨識暫時無法使用；請改為手動輸入條碼或稍後再試。") from exc

    def decision_tree_ready(self):
        """檢查決策樹輸入資料和必要套件是否存在。"""
        files = ("taste_raw.csv", "taste_clean_truth.csv", "recipe_features.csv",
                 "recipes.json")
        return all((self.root / "input" / f).is_file() for f in files) and all(
            has_module(name) for name in ("numpy", "pandas", "sklearn"))

    def predict_preferences(self, preferences):
        """獨立的口味分類，不改變食材庫存、效期規則或搜尋成本。"""
        if not self.decision_tree_ready():
            raise ValueError("決策樹資料或套件未就緒，請檢查 input 與 requirements.txt")
        try:
            from decision_tree import predict_preferences
            return predict_preferences(preferences, self.root)
        except ImportError as exc:
            raise ValueError("決策樹套件無法載入，請確認依賴版本") from exc

    def waste_models_ready(self):
        """確認浪費資料與必要 ML 套件是否存在；不將套件存在誤當作已完成實測。"""
        return (self.root / "input/raw_waste_log.csv").is_file() and all(
            has_module(name) for name in ("numpy", "pandas", "sklearn", "threadpoolctl"))

    def get_waste_clusters(self):
        """以既有模擬資料執行 K-means，回傳群組特徵及 k 比較，保持庫存不變。"""
        if not self.waste_models_ready():
            raise ValueError("缺少模型套件或模擬浪費資料")
        from kmeans_waste import get_clustering
        return get_clustering(self.root)

    def estimate_consumption(self, scenario):
        """接收採買情境、執行 Linear Regression，回傳預測及獨立測試指標。"""
        if not self.waste_models_ready():
            raise ValueError("缺少模型套件或模擬浪費資料")
        from linear_regression import predict_consumption
        return predict_consumption(scenario, self.root)

    def meta(self):
        """提供前端食材目錄、加工分類、規則與食譜數目、模型就緒狀態。"""
        recipes = self.recipe_data()
        catalog = recipes["unit_catalog"]
        foods = [{"code":k,"name":v,"unit":catalog.get(k,{}).get("unit","份")} for k,v in self.names.items()]
        for k,v in catalog.items():
            if k not in self.names:
                foods.append({"code":k,"name":v.get("name",k),"unit":v["unit"]})
        return {"date":self.today(),"foods":foods,"forms":FORMS,
                "processing_categories":PROCESSING_CATEGORIES,"category_forms":CATEGORY_FORMS,
                "food_aliases":self.aliases,
                "food_state_options":{code:food_state_options(code) for code in self.names},
                "default_food_state_options":food_state_options(""),
                "max_image_bytes":MAX_IMAGE,"max_image_pixels":MAX_IMAGE_PIXELS,
                "compartments":list(COMPARTMENT_STORAGE),"rule_count":len(self.bank["rules"]),
                "recipe_count":len(recipes["recipes"]),"recipe_note":recipes.get("description",""),
                "svm_dependencies":all(has_module(x) for x in ("cv2","numpy","pandas","sklearn","joblib")),
                "svm_model_present":(self.root/"output/svm_improved/svm_model.joblib").is_file(),
                "barcode_dependencies":has_module("pyzbar") and has_module("PIL"),
                "decision_tree_ready":self.decision_tree_ready(),
                "waste_models_ready":self.waste_models_ready(),
                "notice":NOTICE}

    def analytics(self):
        """只彙整 CSV 觀測紀錄，不宣稱這是尚未完成的 ML 結果。"""
        path = self.root/"input/raw_waste_log.csv"
        rows = []
        if path.is_file():
            with path.open(encoding="utf-8-sig",newline="") as f:
                rows = list(csv.DictReader(f))
        groups = {}
        source_counts = {}
        for r in rows:
            source = r.get("data_source","unspecified")
            source_counts[source] = source_counts.get(source,0)+1
            # 各食材原始單位不一定相同，只呈現組內浪費率。
            key = (source,r.get("food","unknown"))
            try:
                purchase,waste = int(r["purchased_quantity"]),int(r["wasted_quantity"])
                if not 0<=waste<=purchase:
                    continue
            except (ValueError,KeyError,TypeError):
                continue
            t = groups.setdefault(key,{"source":source,"food":self.names.get(key[1],key[1]),"records":0,"purchased":0,"wasted":0})
            t["records"]+=1;t["purchased"]+=purchase;t["wasted"]+=waste
        for t in groups.values():
            t["rate"]=round(100*t["wasted"]/t["purchased"],1) if t["purchased"] else None
        return {"source_counts":source_counts,"groups":list(groups.values()),
                "notice":"此區為原始模擬紀錄的描述性統計；下方分開顯示 K-means 與 Linear Regression。各食材分開計算，不合併不同單位。"}

    def search(self, config):
        """使用最新推論、食譜和使用者設定建立搜尋問題，執行比較並輸出報告。"""
        result = self.run_reasoning()
        cfg = read_json(self.root/"input/search_config.json")
        cfg.update({k:config[k] for k in ("days","allow_purchase","avoid_allergens","required_tags","excluded_food_codes") if k in config})
        recipe_data = self.recipe_data()
        if len(recipe_data["recipes"])>60:
            raise ValueError("本機示範完整 BFS 比較最多支援 60 道食譜")
        report = compare(build_problem(result,recipe_data,cfg))
        write_json(self.data/"latest_search.json",report)
        (self.data/"latest_search.txt").write_text(format_search(report),encoding="utf-8")
        return report

    def dispatch(self, method, path, body=None):
        """在工作階段鎖內按 HTTP 方法和路徑分派庫存、推論、搜尋、影像及模型操作。"""
        body = body or {}
        with self.lock:
            if method=="GET":
                if path=="/api/meta":return self.meta()
                if path=="/api/inventory":return self.run_reasoning()
                if path=="/api/rules":
                    return {"rules":self.bank["rules"],"sources":self.bank["sources"]}
                if path=="/api/analytics":return self.analytics()
                if path=="/api/kmeans":return self.get_waste_clusters()
                if path=="/api/recipes":
                    return self.recipe_data()
            if method=="POST":
                if path=="/api/items":return self.update_item(body)
                if path=="/api/items/bulk-delete":return self.remove_items(body.get("ids"))
                if path=="/api/reset":return self.reset(body.get("mode"))
                if path=="/api/search":return self.search(body)
                if path=="/api/decision-tree":return self.predict_preferences(body)
                if path=="/api/regression":return self.estimate_consumption(body)
                if path=="/api/scan":return self.scan_image(body)
                if path=="/api/barcode/lookup":return self.barcode_lookup(body.get("barcode"))
                if path=="/api/barcode/save":return self.barcode_save(body)
                if path=="/api/reason":
                    r=self.run_reasoning();self.saved_reasoning(r);return r
            if path.startswith("/api/items/"):
                item_id=path.removeprefix("/api/items/")
                if method=="PUT":return self.update_item(body,item_id)
                if method=="DELETE":return self.remove_item(item_id)
            raise LookupError("找不到 API")


def handle(manager, method, path, body):
    """呼叫 API 分派方法並將驗證、路由與未預期錯誤轉為 HTTP 狀態及 JSON。"""
    try:
        return 200,manager.dispatch(method,path,body)
    except PhotoError as exc:
        return 400, {"error": str(exc), "error_code": exc.code}
    except BarcodeConflict as exc:
        # 409 明確告知前端需要使用者確認，且保留既有資料。
        return 409, {"error": str(exc), **exc.details}
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return 400,{"error":str(exc)}
    except LookupError as exc:
        return 404,{"error":str(exc)}
    except Exception as exc:
        # 本機錯誤不回傳 traceback 或底層秘密。
        print(f"API error: {type(exc).__name__}: {exc}",flush=True)
        return 500,{"error":"處理失敗；請檢查終端機或依 README 執行模型訓練。"}


# 預設保持原本本機模式。只有使用 --lan-ip 才對指定區域網路介面開放。
LAN_NETWORKS = tuple(ipaddress.IPv4Network(net) for net in
                     ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def private_lan_ip(value):
    """驗證指定的 IPv4 位址是否在允許的私人區域網路網段內。"""
    try:
        addr = ipaddress.IPv4Address(value)
    except (ValueError, TypeError):
        raise argparse.ArgumentTypeError("請提供 Mac Wi-Fi 的有效私人 IPv4 位址")
    if not any(addr in network for network in LAN_NETWORKS):
        raise argparse.ArgumentTypeError("LAN 模式只接受 10.x、172.16–31.x 或 192.168.x 的私人 IPv4 位址")
    return str(addr)


def allowed_request(host, remote_ip, origin=None, bind_ip="127.0.0.1", port=8000):
    """檢查目標 Host、連線來源與 Origin；不信任代理轉發的來源標頭。"""
    hosts = {"127.0.0.1", "localhost"} if bind_ip == "127.0.0.1" else {bind_ip}
    allowed_hosts = {f"{name}:{port}" for name in hosts}
    if port == 80:
        allowed_hosts.update(hosts)
    host = (host or "").lower()
    if host not in allowed_hosts:
        return False
    try:
        remote = ipaddress.IPv4Address(remote_ip)
    except (ValueError, TypeError):
        return False
    if bind_ip == "127.0.0.1":
        if not remote.is_loopback:
            return False
    elif not any(remote in network for network in LAN_NETWORKS):
        return False
    # 同一頁面發出的 API 請求可通過；不允許第三方網站跨來源操作。
    if origin is not None and origin != f"http://{host}":
        return False
    return True


def serve_stdlib(manager, port, bind_ip="127.0.0.1"):
    """以 Python 標準函式庫 HTTPServer 提供本機靜態網頁及 JSON API。"""
    class Handler(BaseHTTPRequestHandler):
        """本機 HTTPServer 的請求處理器，將 HTTP 方法及路徑轉交應用程式，回傳 JSON 或網頁資產。"""
        def send_payload(self,status,payload,mime):
            """將文字、JSON 或位元資料轉成 HTTP 回應並設定內容標頭。"""
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(payload)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers();self.wfile.write(payload)
        def respond(self):
            """解析本機 HTTP 請求、限制來源與資料大小後回傳靜態內容或 API 結果。"""
            path=urlsplit(self.path).path
            if not allowed_request(self.headers.get("Host"), self.client_address[0],
                                   self.headers.get("Origin"), bind_ip, port):
                self.send_payload(403, b"Access denied", "text/plain");return
            if self.command=="GET" and path in STATIC:
                name,mime=STATIC[path]
                self.send_payload(200,(WEB/name).read_bytes(),mime);return
            body={}
            if self.command in ("POST","PUT","DELETE"):
                try:
                    size=int(self.headers.get("Content-Length","0"))
                    if not 0<=size<=MAX_BODY:raise ValueError("請求太大")
                    if size:
                        if not self.headers.get("Content-Type","").startswith("application/json"):
                            raise ValueError("請使用 JSON")
                        body=json.loads(self.rfile.read(size))
                        if not isinstance(body,dict):raise ValueError("請求資料須為 JSON 物件")
                except (ValueError,UnicodeError) as exc:
                    self.send_payload(400,json.dumps({"error":str(exc)},ensure_ascii=False).encode(),"application/json; charset=utf-8");return
            status,result=handle(manager,self.command,path,body)
            self.send_payload(status,json.dumps(result,ensure_ascii=False,allow_nan=False).encode(),"application/json; charset=utf-8")
        do_GET=do_POST=do_PUT=do_DELETE=respond
    with ThreadingHTTPServer((bind_ip,port),Handler) as server:
        print(f"FoodManager 已啟動（Python HTTP） http://{bind_ip}:{port}",flush=True)
        server.serve_forever()


def create_flask_app(manager, bind_ip="127.0.0.1", port=8000):
    """安裝 Flask 時採用原企劃書指定的 Flask 框架；API 不重複實作。"""
    from flask import Flask, request, jsonify, send_from_directory
    app=Flask(__name__,static_folder=None)
    app.config["MAX_CONTENT_LENGTH"]=MAX_BODY
    @app.before_request
    def check_host():
        """在 Flask 處理請求前驗證 Host、來源及綁定位址限制。"""
        if not allowed_request(request.host, request.remote_addr,
                               request.headers.get("Origin"), bind_ip, port):
            return jsonify(error="此連線不符合本機／區域網路限制"),403
    @app.get("/")
    def index():
        """回傳本機網站 HTML 入口。"""
        return send_from_directory(WEB,"index.html")
    @app.get("/style.css")
    def css():
        """回傳固定 CSS 樣式資源。"""
        return send_from_directory(WEB,"style.css")
    @app.get("/app.js")
    def js():
        """回傳固定 JavaScript 互動資源。"""
        return send_from_directory(WEB,"app.js")
    @app.route("/api/<path:name>",methods=["GET","POST","PUT","DELETE"])
    def api_route(name):
        """解析 Flask JSON 請求、呼叫共同 API 邏輯並回傳狀態。"""
        if request.method in ("POST","PUT") and not request.is_json:
            return jsonify(error="請使用 JSON"),400
        data=request.get_json(silent=True) if request.is_json else {}
        if not isinstance(data,dict):return jsonify(error="請求資料須為 JSON 物件"),400
        status,result=handle(manager,request.method,"/api/"+name,data)
        return jsonify(result),status
    return app


def main():
    """解析連接埠、資料夾與 LAN 選項，建立管理器並啟動可用的本機服務。"""
    parser=argparse.ArgumentParser(description="食在不浪費本機網頁（可選手機區域網路模式）")
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--data-dir",type=Path,default=ROOT/"data")
    parser.add_argument("--stdlib",action="store_true",help="使用內建 HTTP 伺服器")
    parser.add_argument("--lan-ip",type=private_lan_ip,default=None,
                        help="指定 Mac 的私人 Wi-Fi IPv4 位址，讓可信任區域網路可存取")
    args=parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port 必須介於 1 至 65535")
    bind_ip=args.lan_ip or "127.0.0.1"
    manager=FoodManager(data_dir=args.data_dir)
    if args.lan_ip:
        print(f"手機與電腦請開啟：http://{bind_ip}:{args.port}",flush=True)
        print("提醒：LAN 模式沒有帳號密碼，連線者可查看及修改共享庫存；僅限可信任 Wi-Fi，勿設定路由器連接埠轉發。",flush=True)
    try:
        if not args.stdlib and has_module("flask"):
            print(f"FoodManager 已啟動（Flask） http://{bind_ip}:{args.port}",flush=True)
            create_flask_app(manager,bind_ip,args.port).run(host=bind_ip,port=args.port,debug=False,threaded=True)
        else:
            serve_stdlib(manager,args.port,bind_ip)
    except OSError as exc:
        parser.exit(1, f"無法啟動伺服器：{exc}。請確認 Wi-Fi IP 正確且連接埠未被占用。\n")


if __name__=="__main__":
    main()

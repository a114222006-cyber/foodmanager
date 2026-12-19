#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@date: 2026/12/12
@project: AI2026F - 食在不浪費 / Phase 4
Problem: 將庫存管理、影像/條碼輸入、規則推論與菜單搜尋整合成互動網頁。
Interface: python3 code/app.py；瀏覽 http://127.0.0.1:8000
           手機區域網路：python3 code/app.py --lan-ip <Mac 的 Wi-Fi IPv4 位址>
           LAN 模式只監聽指定的私人 IPv4 位址；無登入驗證，僅限可信任 Wi-Fi。
Strategy: 使用 JSON API 與獨立本機資料檔；重用第一、二階段演算法。
          Flask 可用時採用 Flask；否則以 Python HTTPServer 提供相同介面。
          決策樹使用獨立食譜及模擬偏好資料；其餘未交付的模型仍標示待整合。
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
WEB = ROOT / "web"
MAX_BODY = 12 * 1024 * 1024
MAX_IMAGE = 7 * 1024 * 1024
FORMS = {"unknown": "未知／待確認", "fresh_whole": "完整新鮮蔬果",
         "raw_shell": "帶殼生雞蛋", "hard_boiled": "全熟水煮蛋",
         "raw_ground": "新鮮生絞肉", "raw_cut": "新鮮牛／羊／豬整塊生肉",
         "ripening": "熟成中香蕉"}
# UI 顯示四種加工分類；原本專家規則使用的細部狀態仍獨立保存。
PROCESSING_CATEGORIES = {
    "raw": "生鮮未處理",
    "prepared": "已前處理 / 半成品",
    "ready": "熟食 / 即食",
    "dry": "乾貨與調味品",
}
CATEGORY_FORMS = {
    "raw": ("fresh_whole", "raw_shell", "ripening"),
    "prepared": ("raw_ground", "raw_cut"),
    "ready": ("hard_boiled",),
    "dry": (),
}
FORM_CATEGORY = {form:category for category, forms in CATEGORY_FORMS.items() for form in forms}

MODEL_CODES = {"apple": "蘋果", "egg": "雞蛋", "lemon": "檸檬", "onion": "洋蔥", "tomato": "番茄"}
STATIC = {"/": ("index.html","text/html; charset=utf-8"), "/style.css": ("style.css","text/css; charset=utf-8"),
          "/app.js": ("app.js","text/javascript; charset=utf-8")}
NOTICE = "課堂示範與庫存規劃估算；不是食品安全判定。商品標示、實際保存條件及過敏原確認優先。"


def read_json(path):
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
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_len:
        raise ValueError(f"{label} 必須填寫（最多 {max_len} 字）")
    return value.strip()


def has_module(name):
    return importlib.util.find_spec(name) is not None


class FoodManager:
    def __init__(self, root=ROOT, data_dir=None, clock=date.today):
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
        return read_json(self.root / "input/recipes.json")

    def today(self):
        return self.clock().isoformat()

    def demo_items(self):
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
        return read_json(self.state_file)

    def run_reasoning(self, state=None):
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
        write_json(self.data / "latest_reasoning.json", result)
        (self.data / "latest_reasoning.txt").write_text(format_report(result), encoding="utf-8")

    def normalize_food(self, value):
        name = text_field(value,"食材名稱")
        code = self.aliases.get(name.casefold(),name.casefold())
        return code, self.names.get(code,name)

    @staticmethod
    def normalize_barcode(value):
        if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}",value.strip()):
            raise ValueError("請輸入有效條碼文字")
        return value.strip()

    def validate_item(self, raw, item_id, source="manual"):
        code,name = self.normalize_food(raw.get("food",""))
        form = raw.get("form","unknown")
        if form not in FORMS:
            raise ValueError("請選擇有效的效期推論細項")
        processing_state = raw.get("processing_state", FORM_CATEGORY.get(form, "unknown"))
        if not isinstance(processing_state,str) or processing_state not in {*PROCESSING_CATEGORIES,"unknown"}:
            raise ValueError("請選擇有效的加工狀態")
        if form != "unknown" and form not in CATEGORY_FORMS.get(processing_state,()):
            raise ValueError("加工狀態與效期推論細項不一致，請重新確認")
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
        result = self.run_reasoning(state)
        write_json(self.state_file,state)
        self.saved_reasoning(result)
        return result

    def remove_item(self, item_id):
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
        if mode not in ("demo","empty"):
            raise ValueError("不支援的初始化方式")
        state = self.demo_items() if mode=="demo" else {"items":[]}
        result = self.run_reasoning(state)
        write_json(self.state_file,state)
        self.saved_reasoning(result)
        return result

    def barcode_lookup(self, code):
        code = self.normalize_barcode(code)
        record = read_json(self.barcode_file).get(code)
        return {"code":code,"found":record is not None,"record":record}

    def barcode_save(self, data):
        code = self.normalize_barcode(data.get("barcode"))
        food_code,food = self.normalize_food(data.get("food",""))
        catalog = read_json(self.barcode_file)
        catalog[code] = {"food":food,"food_code":food_code}
        write_json(self.barcode_file,catalog)
        return self.barcode_lookup(code)

    def scan_image(self, data):
        mode = data.get("mode")
        if mode not in ("food","barcode"):
            raise ValueError("辨識模式無效")
        try:
            raw = base64.b64decode(data.get("image",""),validate=True)
        except (ValueError,TypeError,binascii.Error):
            raise ValueError("照片格式無效")
        if not raw or len(raw)>MAX_IMAGE:
            raise ValueError("請選擇 7MB 以內的照片")
        # 只接收常見影像標頭；不要以原始使用者檔名寫入。
        if not (raw.startswith(b"\xff\xd8\xff") or raw.startswith(b"\x89PNG\r\n\x1a\n") or
                (raw.startswith(b"RIFF") and raw[8:12]==b"WEBP")):
            raise ValueError("請上傳 JPG、PNG 或 WebP 照片")
        suffix = ".jpg" if raw.startswith(b"\xff\xd8\xff") else (".png" if raw.startswith(b"\x89PNG") else ".webp")
        if mode=="food":
            try:
                # 延遲匯入：未安裝 OpenCV 時，其他功能仍可運作。
                from predict_food import predict_food
                with tempfile.TemporaryDirectory() as tmp:
                    img = Path(tmp)/("upload"+suffix)
                    img.write_bytes(raw)
                    code = predict_food(img)
                return {"mode":"food","food_code":code,"food":MODEL_CODES.get(code,code),
                        "notice":"SVM 僅辨識五類，未提供可信度分數；請確認或修正，並自行設定加工及保存狀態。"}
            except (ImportError,OSError,ValueError,RuntimeError,AttributeError,TypeError) as exc:
                raise ValueError(f"SVM 暫無法辨識：{exc}。請確認 OpenCV、模型套件及版本，或手動輸入。") from exc
        try:
            from PIL import Image
            from io import BytesIO
            from pyzbar.pyzbar import decode
            with Image.open(BytesIO(raw)) as img:
                if img.width*img.height > 16_000_000:
                    raise ValueError("圖片尺寸太大")
                codes = [x.data.decode("utf-8") for x in decode(img.convert("RGB"))]
            checks = [self.barcode_lookup(c) for c in dict.fromkeys(codes)]
            return {"mode":"barcode","codes":checks,"notice":"已從影像取得條碼，請確認商品對應；本機資料庫未知時可手動登錄。"}
        except (ImportError,OSError,ValueError,RuntimeError,UnicodeError) as exc:
            raise ValueError(f"條碼辨識暫不可用：{exc}。可手動輸入條碼。") from exc

    def decision_tree_ready(self):
        files = ("taste_raw.csv", "taste_clean_truth.csv", "recipe_features.csv",
                 "recipes_decision_tree.json")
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

    def meta(self):
        recipes = self.recipe_data()
        catalog = recipes["unit_catalog"]
        foods = [{"code":k,"name":v,"unit":catalog.get(k,{}).get("unit","份")} for k,v in self.names.items()]
        for k,v in catalog.items():
            if k not in self.names:
                foods.append({"code":k,"name":v.get("name",k),"unit":v["unit"]})
        return {"date":self.today(),"foods":foods,"forms":FORMS,
                "processing_categories":PROCESSING_CATEGORIES,"category_forms":CATEGORY_FORMS,
                "compartments":list(COMPARTMENT_STORAGE),"rule_count":len(self.bank["rules"]),
                "recipe_count":len(recipes["recipes"]),"recipe_note":recipes.get("description",""),
                "svm_dependencies":all(has_module(x) for x in ("cv2","numpy","pandas","sklearn","joblib")),
                "svm_model_present":(self.root/"output/svm_improved/svm_model.joblib").is_file(),
                "barcode_dependencies":has_module("pyzbar") and has_module("PIL"),
                "decision_tree_ready":self.decision_tree_ready(),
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
                "notice":"原始紀錄的描述性統計（非 K-means 或 Linear Regression）。各食材分開計算，不合併不同單位。"}

    def search(self, config):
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
        body = body or {}
        with self.lock:
            if method=="GET":
                if path=="/api/meta":return self.meta()
                if path=="/api/inventory":return self.run_reasoning()
                if path=="/api/rules":
                    return {"rules":self.bank["rules"],"sources":self.bank["sources"]}
                if path=="/api/analytics":return self.analytics()
                if path=="/api/recipes":
                    return self.recipe_data()
            if method=="POST":
                if path=="/api/items":return self.update_item(body)
                if path=="/api/items/bulk-delete":return self.remove_items(body.get("ids"))
                if path=="/api/reset":return self.reset(body.get("mode"))
                if path=="/api/search":return self.search(body)
                if path=="/api/decision-tree":return self.predict_preferences(body)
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
    try:
        return 200,manager.dispatch(method,path,body)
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
    class Handler(BaseHTTPRequestHandler):
        def send_payload(self,status,payload,mime):
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(payload)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers();self.wfile.write(payload)
        def respond(self):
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
        if not allowed_request(request.host, request.remote_addr,
                               request.headers.get("Origin"), bind_ip, port):
            return jsonify(error="此連線不符合本機／區域網路限制"),403
    @app.get("/")
    def index():
        return send_from_directory(WEB,"index.html")
    @app.get("/style.css")
    def css():
        return send_from_directory(WEB,"style.css")
    @app.get("/app.js")
    def js():
        return send_from_directory(WEB,"app.js")
    @app.route("/api/<path:name>",methods=["GET","POST","PUT","DELETE"])
    def api_route(name):
        if request.method in ("POST","PUT") and not request.is_json:
            return jsonify(error="請使用 JSON"),400
        data=request.get_json(silent=True) if request.is_json else {}
        if not isinstance(data,dict):return jsonify(error="請求資料須為 JSON 物件"),400
        status,result=handle(manager,request.method,"/api/"+name,data)
        return jsonify(result),status
    return app


def main():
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

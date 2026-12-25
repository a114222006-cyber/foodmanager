#!/usr/bin/env python3
"""Public demo WSGI adapter. Retains the original FoodManager inference/search backend.
For production: gunicorn --chdir code --bind 0.0.0.0:${PORT:-10000} --workers 1 --threads 2 public_app:application
One worker is required: anonymous browser sessions are kept in this process.
Demo only, not durable storage or user authentication.
"""
import json
import os
import re
import secrets
import shutil
import tempfile
import time
from collections import OrderedDict, deque
from http.cookies import SimpleCookie
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit
from app import FoodManager, ROOT, WEB, STATIC, MAX_BODY, handle

COOKIE = "food_demo"
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
TTL = 2 * 60 * 60
MAX_SESSIONS = 100
MAX_REQUESTS = 90
WINDOW = 60


class DemoSessions:
    """Random opaque cookies reference independent temporary JSON stores (not identities)."""
    def __init__(self, temp_root=None, clock=time.monotonic):
        """建立暫存目錄、工作階段字典及同步鎖，並接受測試時鐘。"""
        self.root = Path(temp_root or tempfile.mkdtemp(prefix="food_demo_"))
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.clock = clock
        self.entries = OrderedDict()
        self.lock = RLock()

    def _prune(self, now):
        # Do not delete active sessions while a request is processing.
        """清除超過閒置時限且沒有正在處理請求的工作階段及資料夾。"""
        for token, entry in list(self.entries.items()):
            if entry["active"] == 0 and now - entry["last"] > TTL:
                shutil.rmtree(entry["manager"].data, ignore_errors=True)
                del self.entries[token]

    def acquire(self, token=None, create=False):
        """驗證或建立不具身分意義的匿名工作階段，限制請求及同時人數。"""
        with self.lock:
            now = self.clock()
            self._prune(now)
            if token and TOKEN_RE.fullmatch(token) and token in self.entries:
                entry = self.entries[token]
            elif create:
                if len(self.entries) >= MAX_SESSIONS:
                    raise RuntimeError("展示服務目前使用人數較多，請稍後再試。")
                token = secrets.token_urlsafe(32)
                # Paths are constructed only from server-generated tokens.
                entry = {"manager":FoodManager(data_dir=self.root/token),
                         "last":now,"active":0,"requests":deque()}
                self.entries[token] = entry
            else:
                return None,None
            while entry["requests"] and now - entry["requests"][0] > WINDOW:
                entry["requests"].popleft()
            if len(entry["requests"]) >= MAX_REQUESTS:
                raise RuntimeError("請求太頻繁，請稍等一分鐘再試。")
            entry["requests"].append(now)
            entry["last"] = now
            entry["active"] += 1
            return token,entry["manager"]

    def release(self, token):
        """減少工作階段活躍請求計數並更新最後存取時間。"""
        with self.lock:
            entry = self.entries.get(token)
            if entry is not None:
                entry["active"] = max(0,entry["active"]-1)
                entry["last"] = self.clock()


def make_application(sessions=None, public_origin=None):
    """根據指定公開網址建構具工作階段隔離、來源驗證及靜態資源限制的 WSGI 應用。"""
    sessions = sessions if sessions is not None else DemoSessions()
    # Render provides the public URL; local verification can specify PUBLIC_ORIGIN.
    origin = (public_origin or os.environ.get("PUBLIC_ORIGIN") or
              os.environ.get("RENDER_EXTERNAL_URL") or "http://127.0.0.1:8000").rstrip("/")
    parsed = urlsplit(origin)
    if parsed.scheme not in ("http","https") or not parsed.netloc or parsed.path or parsed.query or parsed.fragment:
        raise ValueError("PUBLIC_ORIGIN must be a complete website origin (scheme + host)")
    secure = parsed.scheme == "https"

    def response(start_response, status, data, content_type="application/json; charset=utf-8", cookie=None):
        """序列化 JSON 或位元內容，寫入安全標頭及工作階段 Cookie。"""
        payload=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
        headers=[("Content-Type",content_type),("Content-Length",str(len(payload))),
                 ("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),
                 ("Referrer-Policy","no-referrer"),("X-Frame-Options","DENY")]
        if cookie:
            headers.append(("Set-Cookie",f"{COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Lax; Max-Age={TTL}" + ("; Secure" if secure else "")))
        start_response(status,headers)
        return [payload]

    def json_error(start_response, status, message):
        """以共用回應函式回傳指定 HTTP 錯誤及可讀訊息。"""
        return response(start_response,status,{"error":message})

    def application(environ,start_response):
        """接收 WSGI 請求，驗證 Host/Origin、Cookie、大小與 JSON 後委派給 FoodManager。"""
        method=environ.get("REQUEST_METHOD","GET")
        path=environ.get("PATH_INFO","/")
        if path=="/healthz" and method=="GET":
            return response(start_response,"200 OK",{"status":"ok"})
        if environ.get("HTTP_HOST","").lower()!=parsed.netloc.lower():
            return json_error(start_response,"403 Forbidden","請使用部署服務提供的正式網址。")
        if method not in ("GET","POST","PUT","DELETE"):
            return json_error(start_response,"405 Method Not Allowed","不支援此操作。")
        # Public demonstration, no cross-origin API access; mutation must come from same origin.
        client_origin=environ.get("HTTP_ORIGIN")
        if client_origin is not None and client_origin!=origin:
            return json_error(start_response,"403 Forbidden","不允許跨來源操作。")
        if method!="GET" and client_origin!=origin:
            return json_error(start_response,"403 Forbidden","請從本網站操作。")
        if method=="GET" and path in STATIC and path!="/":
            filename,mime=STATIC[path]
            return response(start_response,"200 OK",(WEB/filename).read_bytes(),mime)
        if path!="/" and not path.startswith("/api/"):
            return json_error(start_response,"404 Not Found","找不到頁面。")
        if path=="/" and method!="GET":
            return json_error(start_response,"405 Method Not Allowed","不支援此操作。")

        jar=SimpleCookie()
        try:jar.load(environ.get("HTTP_COOKIE",""))
        except Exception:pass
        key=jar[COOKIE].value if COOKIE in jar else None
        try:token,manager=sessions.acquire(key,create=(method=="GET"))
        except RuntimeError as exc:return json_error(start_response,"429 Too Many Requests",str(exc))
        if manager is None:
            return json_error(start_response,"401 Unauthorized","展示工作階段已失效，請重新整理網頁。")
        try:
            if path=="/":
                filename,mime=STATIC[path]
                return response(start_response,"200 OK",(WEB/filename).read_bytes(),mime,token)
            body={}
            if method in ("POST","PUT","DELETE"):
                try:
                    n=int(environ.get("CONTENT_LENGTH") or "0")
                    if not 0<=n<=MAX_BODY:
                        return json_error(start_response,"413 Payload Too Large","請求超過大小限制。")
                    if n:
                        if environ.get("CONTENT_TYPE","").split(";")[0]!="application/json":
                            return json_error(start_response,"415 Unsupported Media Type","請使用 JSON。")
                        body=json.loads(environ["wsgi.input"].read(n))
                        if not isinstance(body,dict):raise ValueError
                    if path=="/api/scan":
                        # Reject unusually large decoded image dimensions before native OpenCV.
                        import base64
                        from io import BytesIO
                        from PIL import Image
                        image=base64.b64decode(body.get("image",""),validate=True)
                        try:
                            with Image.open(BytesIO(image)) as im:
                                if im.width*im.height > 16_000_000:
                                    return json_error(start_response,"400 Bad Request","圖片解析度太大；請壓縮後再試。")
                        except Image.DecompressionBombError:
                            return json_error(start_response,"400 Bad Request","圖片解析度太大；請壓縮後再試。")
                except (ValueError,TypeError,OSError,ImportError):
                    return json_error(start_response,"400 Bad Request","請求資料或照片格式不正確。")
            code,res=handle(manager,method,path,body)
            status={200:"200 OK",400:"400 Bad Request",404:"404 Not Found",409:"409 Conflict",500:"500 Internal Server Error"}.get(code,"500 Internal Server Error")
            # Do not return stack traces, paths or native errors to public visitors.
            if code>=500:res={"error":"伺服器處理失敗，請稍後再試。"}
            elif code==400 and path=="/api/scan":res={"error":"辨識未成功；請確認照片、模型及條碼，或改用手動輸入。"}
            return response(start_response,status,res,cookie=token)
        finally:
            sessions.release(token)
    return application

application=make_application()

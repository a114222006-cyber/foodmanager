"""Public demo tests with real WSGI requests, no cloud account required."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from public_app import DemoSessions, make_application

ORIGIN="https://demo.example.test"
HOST="demo.example.test"
class TestPublicDemo(unittest.TestCase):
    def setUp(self):
        """建立暫存工作階段目錄與測試 WSGI 應用。"""
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store=DemoSessions(self.tmp.name)
        self.app=make_application(self.store,ORIGIN)

    def send(self,path="/",method="GET",body=None,cookie=None,origin=None,host=HOST):
        """組裝模擬 WSGI 請求及收集 HTTP 狀態、標頭、Cookie 和回應內容。"""
        result={}
        raw=json.dumps(body).encode() if body is not None else b""
        env={"REQUEST_METHOD":method,"PATH_INFO":path,"HTTP_HOST":host,
             "CONTENT_LENGTH":str(len(raw)),"CONTENT_TYPE":"application/json",
             "wsgi.input":BytesIO(raw)}
        if origin is not None:env["HTTP_ORIGIN"]=origin
        if cookie:env["HTTP_COOKIE"]=cookie
        def start(status,headers):
            """記錄 WSGI start_response 傳回的狀態及標頭。"""
            result.update(status=int(status.split()[0]),headers=dict(headers))
        output=b"".join(self.app(env,start))
        result["body"]=json.loads(output) if "application/json" in result["headers"]["Content-Type"] else output
        result["cookie"]=result["headers"].get("Set-Cookie","").split(";")[0]
        return result

    def test_01_public_assets(self):
        """驗證首頁、靜態資源與健康檢查可用。"""
        r=self.send()
        self.assertEqual(r["status"],200)
        self.assertIn("Secure",r["headers"]["Set-Cookie"])
        for path in ("/app.js","/style.css","/healthz"):
            self.assertEqual(self.send(path)["status"],200)

    def test_02_browser_sessions_independent(self):
        """驗證兩個匿名瀏覽器庫存彼此隔離。"""
        a=self.send()["cookie"];b=self.send()["cookie"]
        self.assertNotEqual(a,b)
        self.assertEqual(len(self.send("/api/inventory",cookie=a)["body"]["items"]),10)
        r=self.send("/api/reset","POST",{"mode":"empty"},cookie=a,origin=ORIGIN)
        self.assertEqual(r["status"],200)
        self.assertEqual(len(self.send("/api/inventory",cookie=a)["body"]["items"]),0)
        self.assertEqual(len(self.send("/api/inventory",cookie=b)["body"]["items"]),10)

    def test_03_real_inference_and_search(self):
        """驗證實際前向推論與搜尋的示範結果符合預期。"""
        cookie=self.send()["cookie"]
        r=self.send("/api/reason","POST",{},cookie,ORIGIN)
        self.assertEqual(r["body"]["rules_in_bank"],24)
        r=self.send("/api/search","POST",{"days":3},cookie,ORIGIN)
        self.assertEqual(r["status"],200)
        self.assertEqual(r["body"]["results"][0]["total_cost"],60)

    def test_04_cross_origin_and_host_rejected(self):
        """驗證跨來源或錯誤 Host 被拒絕。"""
        cookie=self.send()["cookie"]
        self.assertEqual(self.send("/api/reset","POST",{"mode":"empty"},cookie,"https://other.example")["status"],403)
        self.assertEqual(self.send("/api/reset","POST",{"mode":"empty"},cookie)["status"],403)
        self.assertEqual(self.send("/",host="other.example")["status"],403)

    def test_05_no_cookie_cannot_mutate(self):
        """驗證缺少工作階段的請求不可修改資料。"""
        r=self.send("/api/reset","POST",{"mode":"empty"},origin=ORIGIN)
        self.assertEqual(r["status"],401)

    def test_06_no_raw_file_download(self):
        """驗證不能直接下載內部程式、規則庫或模型。"""
        for path in ("/input/rules.json","/output/svm_improved/svm_model.joblib","/code/app.py"):
            self.assertEqual(self.send(path)["status"],404)

    def test_07_unknown_cookie_no_access(self):
        """驗證偽造與未知工作階段不得修改資料。"""
        self.assertEqual(self.send("/api/reset","POST",{"mode":"empty"},"food_demo=forged",ORIGIN)["status"],401)

    def test_08_session_expiry(self):
        """驗證閒置超時的工作階段會被清除。"""
        now=[0]
        store=DemoSessions(Path(self.tmp.name)/"expiry",clock=lambda:now[0])
        key,manager=store.acquire(create=True);store.release(key)
        self.assertTrue(manager.data.exists())
        now[0]=7201
        self.assertEqual(store.acquire(key), (None,None))
        self.assertFalse(manager.data.exists())

    def test_09_new_processing_meta(self):
        """前端從 /api/meta 取得正確分類及細項，而不是硬編碼。"""
        cookie=self.send()["cookie"]
        r=self.send("/api/meta",cookie=cookie)
        self.assertEqual(r["status"],200)
        meta=r["body"]
        self.assertEqual(meta["rule_count"],24)
        self.assertEqual(meta["processing_categories"]["raw"],"生鮮／未加工")
        self.assertIn("fresh_cut",meta["category_forms"]["prepared"])
        self.assertIn("ripe_tomato_whole",meta["category_forms"]["raw"])

    def test_10_new_forms_via_public_api(self):
        """公開版由真正 API 登錄切片蘋果、熟成番茄並驗證 Fire Log。"""
        cookie=self.send()["cookie"]
        meta=self.send("/api/meta",cookie=cookie)["body"]
        for food,category,form,rule,days in [
            ("蘋果","prepared","fresh_cut","R17",2),
            ("番茄","raw","ripe_tomato_whole","R19",1),
            ("檸檬","raw","fresh_whole","R21",7),
            ("洋蔥","raw","fresh_whole","R23",30),
        ]:
            with self.subTest(food=food,form=form):
                body={"food":food,"processing_state":category,"form":form,"quantity":1,"unit":"顆",
                      "compartment":"冷藏","stored_on":meta["date"],"temperature_c":4,"proper_storage":True}
                r=self.send("/api/items","POST",body,cookie,ORIGIN)
                self.assertEqual(r["status"],200,r["body"])
                self.assertEqual(r["body"]["items"][-1]["shelf_rule"],rule)
                self.assertEqual(r["body"]["items"][-1]["remaining_days"],days)
                self.assertIn(rule,[x["rule_id"] for x in r["body"]["fire_log"]])

    def test_11_new_form_validation_and_unknown(self):
        """拒絕細項不相符的資料；保存未確認則可以登錄但不任意估值。"""
        cookie=self.send()["cookie"]
        meta=self.send("/api/meta",cookie=cookie)["body"]
        body={"food":"蘋果","processing_state":"prepared","form":"fresh_cut","quantity":1,"unit":"顆",
              "compartment":"冷藏","stored_on":meta["date"],"temperature_c":4,"proper_storage":None}
        for invalid in [{"processing_state":"raw"},{"food":"雞蛋"},{"food":"蘋果","processing_state":"raw","form":"ripe_tomato_whole"}]:
            r=self.send("/api/items","POST",{**body,**invalid},cookie,ORIGIN)
            self.assertEqual(r["status"],400,r["body"])
        r=self.send("/api/items","POST",body,cookie,ORIGIN)
        self.assertEqual(r["status"],200)
        self.assertIsNone(r["body"]["items"][-1]["remaining_days"])


    def test_12_public_barcode_sync_and_conflict(self):
        """公開 WSGI 入口可正確同步、回傳 HTTP 409，且不同瀏覽器維持隔離。"""
        a=self.send()["cookie"];b=self.send()["cookie"]
        meta=self.send("/api/meta",cookie=a)["body"]
        raw={"food":"瓶裝飲用水","barcode":"4710088425324","processing_state":"ready",
             "form":"unknown","quantity":1,"unit":"瓶","compartment":"冷藏",
             "stored_on":meta["date"],"temperature_c":None,"proper_storage":None}
        saved=self.send("/api/items","POST",raw,a,ORIGIN)
        self.assertEqual(saved["status"],200,saved["body"])
        self.assertEqual(saved["body"]["barcode_sync"],"created")
        query={"barcode":raw["barcode"]}
        self.assertTrue(self.send("/api/barcode/lookup","POST",query,a,ORIGIN)["body"]["found"])
        self.assertFalse(self.send("/api/barcode/lookup","POST",query,b,ORIGIN)["body"]["found"])
        proposed={**raw,"food":"其他飲用水"}
        conflict=self.send("/api/items","POST",proposed,a,ORIGIN)
        self.assertEqual(conflict["status"],409,conflict["body"])
        self.assertEqual(conflict["body"]["error_code"],"barcode_conflict")
        self.assertEqual(len(self.send("/api/inventory",cookie=a)["body"]["items"]),11)
        confirmed=self.send("/api/items","POST",{**proposed,"expected_barcode_food_code":
                              conflict["body"]["existing"]["food_code"]},a,ORIGIN)
        self.assertEqual(confirmed["status"],200,confirmed["body"])
        self.assertEqual(confirmed["body"]["barcode_sync"],"updated")
        self.assertEqual(self.send("/api/barcode/lookup","POST",query,a,ORIGIN)["body"]["record"]["food"],proposed["food"])


    def test_13_public_photo_errors_and_unified_state(self):
        """公開入口保留實際照片錯誤原因，單一狀態 API 與別名皆可正常運作。"""
        import base64
        cookie=self.send()["cookie"]
        payload={"mode":"barcode","image":base64.b64encode(b"\x00\x00\x00\x18ftypheic").decode()}
        bad=self.send("/api/scan","POST",payload,cookie,ORIGIN)
        self.assertEqual(bad["status"],400,bad["body"])
        self.assertEqual(bad["body"]["error_code"],"unsupported_image")
        self.assertIn("HEIC",bad["body"]["error"])
        meta=self.send("/api/meta",cookie=cookie)["body"]
        self.assertIn("food_state_options",meta)
        body={"food":"西紅柿","food_state":"ripe_tomato_whole","quantity":1,"unit":"顆",
              "compartment":"冷藏","stored_on":meta["date"],"temperature_c":4,"proper_storage":True}
        r=self.send("/api/items","POST",body,cookie,ORIGIN)
        self.assertEqual(r["status"],200,r["body"])
        self.assertEqual(r["body"]["items"][-1]["shelf_rule"],"R19")
        self.assertEqual(r["body"]["items"][-1]["processing_state"],"raw")


if __name__=="__main__":unittest.main(verbosity=2)

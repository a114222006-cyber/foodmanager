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
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store=DemoSessions(self.tmp.name)
        self.app=make_application(self.store,ORIGIN)

    def send(self,path="/",method="GET",body=None,cookie=None,origin=None,host=HOST):
        result={}
        raw=json.dumps(body).encode() if body is not None else b""
        env={"REQUEST_METHOD":method,"PATH_INFO":path,"HTTP_HOST":host,
             "CONTENT_LENGTH":str(len(raw)),"CONTENT_TYPE":"application/json",
             "wsgi.input":BytesIO(raw)}
        if origin is not None:env["HTTP_ORIGIN"]=origin
        if cookie:env["HTTP_COOKIE"]=cookie
        def start(status,headers):
            result.update(status=int(status.split()[0]),headers=dict(headers))
        output=b"".join(self.app(env,start))
        result["body"]=json.loads(output) if "application/json" in result["headers"]["Content-Type"] else output
        result["cookie"]=result["headers"].get("Set-Cookie","").split(";")[0]
        return result

    def test_01_public_assets(self):
        r=self.send()
        self.assertEqual(r["status"],200)
        self.assertIn("Secure",r["headers"]["Set-Cookie"])
        for path in ("/app.js","/style.css","/healthz"):
            self.assertEqual(self.send(path)["status"],200)

    def test_02_browser_sessions_independent(self):
        a=self.send()["cookie"];b=self.send()["cookie"]
        self.assertNotEqual(a,b)
        self.assertEqual(len(self.send("/api/inventory",cookie=a)["body"]["items"]),10)
        r=self.send("/api/reset","POST",{"mode":"empty"},cookie=a,origin=ORIGIN)
        self.assertEqual(r["status"],200)
        self.assertEqual(len(self.send("/api/inventory",cookie=a)["body"]["items"]),0)
        self.assertEqual(len(self.send("/api/inventory",cookie=b)["body"]["items"]),10)

    def test_03_real_inference_and_search(self):
        cookie=self.send()["cookie"]
        r=self.send("/api/reason","POST",{},cookie,ORIGIN)
        self.assertEqual(r["body"]["rules_in_bank"],24)
        r=self.send("/api/search","POST",{"days":3},cookie,ORIGIN)
        self.assertEqual(r["status"],200)
        self.assertEqual(r["body"]["results"][0]["total_cost"],15200)
        self.assertEqual(r["body"]["eligible_recipe_count"],25)
        self.assertTrue(r["body"]["optimal_baseline_agreement"])
        self.assertTrue(all(x["recipe_id"].startswith("R") for x in r["body"]["results"][0]["menu"]))
        self.assertTrue(all(x["source_url"].startswith("https://") for x in r["body"]["results"][0]["menu"]))

    def test_food_filters_share_catalog(self):
        cookie=self.send()["cookie"]
        recipes=self.send("/api/recipes",cookie=cookie)["body"]["recipes"]
        self.assertEqual(len(recipes),25)
        for tag,count in (("meat",8),("vegetarian",17),("vegan",1)):
            r=self.send("/api/search","POST",{"days":1,"required_tags":[tag]},cookie,ORIGIN)
            self.assertEqual(r["status"],200)
            self.assertEqual(r["body"]["eligible_recipe_count"],count)
            self.assertTrue(all(tag in next(x["tags"] for x in recipes if x["recipe_id"]==m["recipe_id"]) for m in r["body"]["results"][0]["menu"]))
        r=self.send("/api/search","POST",{"days":3,"required_tags":["vegan"]},cookie,ORIGIN)
        self.assertEqual(r["body"]["comparison_status"],"no_solution")

    def test_04_cross_origin_and_host_rejected(self):
        cookie=self.send()["cookie"]
        self.assertEqual(self.send("/api/reset","POST",{"mode":"empty"},cookie,"https://other.example")["status"],403)
        self.assertEqual(self.send("/api/reset","POST",{"mode":"empty"},cookie)["status"],403)
        self.assertEqual(self.send("/",host="other.example")["status"],403)

    def test_05_no_cookie_cannot_mutate(self):
        r=self.send("/api/reset","POST",{"mode":"empty"},origin=ORIGIN)
        self.assertEqual(r["status"],401)

    def test_06_no_raw_file_download(self):
        for path in ("/input/rules.json","/output/svm_improved/svm_model.joblib","/code/app.py"):
            self.assertEqual(self.send(path)["status"],404)

    def test_07_unknown_cookie_no_access(self):
        self.assertEqual(self.send("/api/reset","POST",{"mode":"empty"},"food_demo=forged",ORIGIN)["status"],401)

    def test_08_session_expiry(self):
        now=[0]
        store=DemoSessions(Path(self.tmp.name)/"expiry",clock=lambda:now[0])
        key,manager=store.acquire(create=True);store.release(key)
        self.assertTrue(manager.data.exists())
        now[0]=7201
        self.assertEqual(store.acquire(key), (None,None))
        self.assertFalse(manager.data.exists())

if __name__=="__main__":unittest.main(verbosity=2)

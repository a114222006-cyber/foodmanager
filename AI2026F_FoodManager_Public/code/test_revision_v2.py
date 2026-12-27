"""Tests for food-state UI contract, recipe completeness and image validation."""
import base64
import csv
from io import BytesIO
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
from PIL import Image
from app import FoodManager, handle
from menu_search import build_problem, search, compare, load_json

ROOT = Path(__file__).resolve().parent.parent

class TestRevisionV2(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.m = FoodManager(data_dir=self.tmp.name)

    def test_food_specific_state_contract(self):
        meta = self.m.meta()
        self.assertEqual(meta["rule_count"], 24)
        for code, expected in (("apple", {"fresh_whole","fresh_cut","unknown"}),("egg", {"raw_shell","hard_boiled","unknown"}),("banana", {"ripening","fresh_whole","fresh_cut","unknown"}),("tomato", {"ripe_tomato_whole","fresh_whole","fresh_cut","unknown"})):
            self.assertEqual({o["value"] for o in meta["food_state_options"][code]}, expected)
        raw={"food":"蘋果","food_state":"fresh_cut","quantity":1,"unit":"顆","compartment":"冷藏","stored_on":self.m.today(),"proper_storage":None,"temperature_c":None}
        self.assertEqual(self.m.validate_item(raw,"X")["form"],"fresh_cut")
        self.assertEqual(self.m.validate_item(raw,"X")["processing_state"],"prepared")
        with self.assertRaises(ValueError):
            self.m.validate_item({**raw,"food_state":"raw_shell"},"X")
        with self.assertRaises(ValueError):
            self.m.validate_item({**raw,"food":"番茄","food_state":"ripening"},"X")

    def test_new_ingredient_codes_and_no_invented_expiry(self):
        for name,code in (("蝦仁","shrimp"),("全麥圓麵包","bread_roll"),("吐司","wholemeal_bread"),("低筋麵粉","wheat_flour"),("鮮奶","milk")):
            self.assertEqual(self.m.normalize_food(name)[0],code)
        raw={"food":"蝦仁","food_state":"unknown","quantity":1,"unit":"尾","compartment":"冷藏","stored_on":self.m.today(),"proper_storage":True,"temperature_c":3}
        row=self.m.validate_item(raw,"X")
        result=self.m.run_reasoning({"items":[row]})["items"][0]
        self.assertEqual(result["food_code"],"shrimp")
        self.assertIsNone(result["remaining_days"])

    def test_canonical_chinese_labels(self):
        with (ROOT/"input/taste_raw.csv").open(encoding="utf-8-sig",newline="") as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(rows),420)
        self.assertEqual({r["liked"] for r in rows},{"喜歡","不喜歡"})
        with (ROOT/"input/taste_clean_truth.csv").open(encoding="utf-8-sig",newline="") as f:
            truth={(r["respondent_id"],r["recipe_id"]):int(r["liked"]) for r in csv.DictReader(f)}
        self.assertTrue(all(truth[r["respondent_id"],r["recipe_id"]]==int(r["liked"]=="喜歡") for r in rows))
        self.assertEqual(len(truth),400)

    def test_essential_ingredients_and_allergen_filter(self):
        book=self.m.recipe_data()
        by_id={r["recipe_id"]:r for r in book["recipes"]}
        checks={"R004":{"bread_roll"},"R005":{"shrimp"},"R006":{"shrimp_weight"},"R007":{"wheat_flour","milk"},"R008":{"self_raising_flour","milk"},"R009":{"wheat_flour","milk"},"R010":{"wheat_flour","milk"},"R023":{"wholemeal_bread"},"R025":{"wheat_flour","butter","sugar"}}
        for rid,codes in checks.items():
            self.assertTrue(codes <= {i["food_code"] for i in by_id[rid]["ingredients"]})
        for allergen,ids in (("gluten",{"R004","R007","R008","R009","R010","R014","R021","R023","R024","R025"}),("dairy",{"R007","R008","R009","R010","R014","R021","R024","R025"}),("shellfish",{"R005","R006"}),("sesame",{"R017"})):
            p=build_problem({"items":[],"as_of":"2026-12-27"},book,{"days":1,"avoid_allergens":[allergen]})
            self.assertTrue(ids.isdisjoint({r.recipe_id for r in p.recipes}))
        # Each example lacks its defining ingredient; no-purchase must be impossible.
        for rid,missing in (("R005","shrimp"),("R006","shrimp_weight"),("R004","bread_roll"),("R023","wholemeal_bread"),("R025","wheat_flour")):
            r=by_id[rid]
            items=[{"id":str(i),"food_code":x["food_code"],"food":x["food_code"],"unit":x["unit"],"quantity":x["quantity"],"remaining_days":3} for i,x in enumerate(r["ingredients"]) if x["food_code"]!=missing]
            p=build_problem({"items":items,"as_of":"2026-12-27"},{**book,"recipes":[r]},{"days":1,"allow_purchase":False})
            self.assertIsNone(search(p,"A*").node)
            p=build_problem({"items":items,"as_of":"2026-12-27"},{**book,"recipes":[r]},{"days":1,"allow_purchase":True})
            report=compare(p)
            self.assertTrue(report["optimal_baseline_agreement"])
            self.assertIn(missing,{x["food_code"] for x in report["results"][0]["menu"][0]["purchased"]})

    def test_actual_photo_decode_and_safe_errors(self):
        # Real Pillow JPEG/PNG/WebP decode; SVM output stubbed independently of OpenCV dependency.
        module=types.SimpleNamespace(predict_food=lambda path:"apple")
        with patch.dict("sys.modules",{"predict_food":module}):
            for fmt in ("JPEG","PNG","WEBP"):
                buf=BytesIO()
                Image.new("RGB",(80,60),"green").save(buf,format=fmt)
                status,r=handle(self.m,"POST","/api/scan",{"mode":"food","image":base64.b64encode(buf.getvalue()).decode()})
                self.assertEqual(status,200,r)
                self.assertEqual(r["food_code"],"apple")
            for data in (b"not an image",b"\xff\xd8\xffbroken"):
                status,r=handle(self.m,"POST","/api/scan",{"mode":"food","image":base64.b64encode(data).decode()})
                self.assertEqual(status,400,r)
            buf=BytesIO()
            Image.new("RGB",(4100,4100),"green").save(buf,format="JPEG")
            status,r=handle(self.m,"POST","/api/scan",{"mode":"food","image":base64.b64encode(buf.getvalue()).decode()})
            self.assertEqual(status,400,r)
            self.assertEqual(r["error_code"],"image_dimensions")

    def test_asset_barcode_removed(self):
        html=(ROOT/"web/index.html").read_text()
        js=(ROOT/"web/app.js").read_text()
        self.assertNotIn("掃描條碼",html)
        self.assertNotIn("barcode",js)
        self.assertIn('id="food-state"',html)
        self.assertNotIn('id="processing-state"',html)
        self.assertNotIn('id="form-state"',html)
        self.assertIn("food_state:",js)
        self.assertIn("preparePhoto",js)

"""整合驗證：真實 SVM 影像、合成條碼測試圖、分群、迴歸、資料及無解狀態。"""
import base64
import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd
from app import FoodManager, handle
from decision_tree import prep_clean, load_inputs
from kmeans_waste import get_clustering
from linear_regression import fit_regression, FEATURES
from waste_data import prepare_waste

ROOT = Path(__file__).resolve().parent.parent


class TestCompleteProject(unittest.TestCase):
    """以獨立暫存庫存驗證全部新增功能，避免覆蓋真實使用者的資料。"""
    def setUp(self):
        """建立獨立 FoodManager；測試完成自動刪除暫存資料。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.manager = FoodManager(data_dir=tmp.name)

    def test_svm_dataset_and_split(self):
        """確認真實照片、前處理照片、兩份 CSV 與固定測試切分均完整。"""
        for folder in ("raw_images", "processed_images"):
            self.assertEqual([len(list((ROOT/"input"/folder/f).glob("*"))) for f in ("apple","egg","lemon","onion","tomato")], [50]*5)
        for name in ("raw_food_features.csv", "processed_food_features.csv"):
            self.assertEqual(len(pd.read_csv(ROOT/"input"/name)), 250)
        split = pd.read_csv(ROOT/"output/svm/svm_split.csv")
        self.assertEqual(split.groupby(["food","split"]).size().unstack()["test"].tolist(), [10]*5)
        for folder in ("svm","svm_improved"):
            pred = pd.read_csv(ROOT/"output"/folder/"svm_predictions.csv")
            self.assertEqual(len(pred), 50)
            self.assertEqual(set(zip(pred.actual,pred.filename)), set(zip(split[split.split=="test"].food,split[split.split=="test"].filename)))

    def test_svm_actual_images(self):
        """五類全部 50 張原測試照片經真實 API 辨識並比對重訓模型紀錄。"""
        pred = pd.read_csv(ROOT/"output/svm_improved/svm_predictions.csv")
        before=self.manager.state()
        for row in pred.itertuples():
            image=(ROOT/"input/raw_images"/row.actual/row.filename).read_bytes()
            status, result=handle(self.manager,"POST","/api/scan",{"mode":"food","image":base64.b64encode(image).decode()})
            self.assertEqual(status,200,result)
            self.assertEqual(result["food_code"],row.predicted)
        self.assertEqual(before,self.manager.state())

    def test_barcode_and_manual_catalog(self):
        """解碼 EAN-13 合成測試圖，驗證查詢、儲存對應與重新查詢。"""
        image=(ROOT/"input/test_images/barcode_ean13.png").read_bytes()
        body={"mode":"barcode","image":base64.b64encode(image).decode()}
        status,result=handle(self.manager,"POST","/api/scan",body)
        self.assertEqual(status,200,result)
        code=result["codes"][0]["code"]
        self.assertEqual(code,"2001234567893")
        self.assertFalse(result["codes"][0]["found"])
        self.assertEqual(handle(self.manager,"POST","/api/barcode/save",{"barcode":code,"food":"蘋果"})[0],200)
        self.assertTrue(handle(self.manager,"POST","/api/scan",body)[1]["codes"][0]["found"])

    def barcode_item(self, food="瓶裝飲用水", barcode="4710088425324"):
        """建立完整的示範食材輸入，供條碼同步測試共用。"""
        return {"food": food, "barcode": barcode, "quantity": 1, "unit": "瓶",
                "processing_state": "ready", "form": "unknown", "compartment": "冷藏",
                "stored_on": self.manager.today(), "temperature_c": None, "proper_storage": None}

    def test_barcode_auto_create_and_lookup(self):
        """新增食材後不必再手動儲存條碼，查詢直接命中；未知效期仍不猜測。"""
        raw = self.barcode_item()
        status, result = handle(self.manager, "POST", "/api/items", raw)
        self.assertEqual(status, 200, result)
        self.assertEqual(result["barcode_sync"], "created")
        self.assertEqual(result["items"][-1]["barcode"], raw["barcode"])
        self.assertIsNone(result["items"][-1]["remaining_days"])
        status, lookup = handle(self.manager, "POST", "/api/barcode/lookup", {"barcode": raw["barcode"]})
        self.assertEqual(status, 200)
        self.assertTrue(lookup["found"])
        self.assertEqual(lookup["record"]["food"], raw["food"])
        status, result = handle(self.manager, "POST", "/api/items", raw)
        self.assertEqual(status, 200, result)
        self.assertEqual(result["barcode_sync"], "matched")

    def test_barcode_edit_existing_batch(self):
        """既有庫存補填條碼後自動建立對應，且不增加庫存批次。"""
        raw = self.barcode_item()
        status, result = handle(self.manager, "POST", "/api/items", {**raw, "barcode": ""})
        self.assertEqual(status, 200, result)
        item_id = result["items"][-1]["id"]
        count = len(result["items"])
        status, result = handle(self.manager, "PUT", "/api/items/"+item_id, raw)
        self.assertEqual(status, 200, result)
        self.assertEqual(result["barcode_sync"], "created")
        self.assertEqual(len(result["items"]), count)
        self.assertTrue(self.manager.barcode_lookup(raw["barcode"])["found"])

    def test_barcode_conflict_and_confirm(self):
        """相同條碼不同品名先回傳 409；確認後才更新對應，原庫存不改名。"""
        raw = self.barcode_item()
        status, _ = handle(self.manager, "POST", "/api/items", raw)
        self.assertEqual(status, 200)
        before = self.manager.state()
        proposed = {**raw, "food": "其他飲用水"}
        status, conflict = handle(self.manager, "POST", "/api/items", proposed)
        self.assertEqual(status, 409, conflict)
        self.assertEqual(conflict["error_code"], "barcode_conflict")
        self.assertEqual(conflict["existing"]["food"], raw["food"])
        self.assertEqual(self.manager.state(), before)
        self.assertEqual(self.manager.barcode_lookup(raw["barcode"])["record"]["food"], raw["food"])
        status, result = handle(self.manager, "POST", "/api/items",
                                {**proposed, "expected_barcode_food_code": conflict["existing"]["food_code"]})
        self.assertEqual(status, 200, result)
        self.assertEqual(result["barcode_sync"], "updated")
        self.assertEqual(self.manager.state()["items"][:-1], before["items"])
        self.assertEqual(self.manager.barcode_lookup(raw["barcode"])["record"]["food"], proposed["food"])

    def test_barcode_stale_confirmation_and_manual_save(self):
        """手動更新同樣需要確認；舊確認值不能覆蓋另一筆已更新的對應。"""
        raw = self.barcode_item()
        code = raw["barcode"]
        status, first = handle(self.manager, "POST", "/api/barcode/save", {"barcode": code, "food": "品名 A"})
        self.assertEqual(status, 200, first)
        status, conflict = handle(self.manager, "POST", "/api/barcode/save", {"barcode": code, "food": "品名 B"})
        self.assertEqual(status, 409, conflict)
        old = conflict["existing"]["food_code"]
        status, result = handle(self.manager, "POST", "/api/barcode/save",
                                {"barcode": code, "food": "品名 C", "expected_barcode_food_code": old})
        self.assertEqual(status, 200, result)
        before = self.manager.state()
        status, conflict = handle(self.manager, "POST", "/api/items",
                                  {**raw, "food": "品名 B", "expected_barcode_food_code": old})
        self.assertEqual(status, 409, conflict)
        self.assertEqual(self.manager.state(), before)
        self.assertEqual(self.manager.barcode_lookup(code)["record"]["food"], "品名 C")

    def test_barcode_invalid_item_not_saved(self):
        """不合法的庫存表單不可先寫入條碼；不填條碼仍能正常新增。"""
        raw = self.barcode_item()
        before = self.manager.state()
        status, result = handle(self.manager, "POST", "/api/items", {**raw, "quantity": 0})
        self.assertEqual(status, 400, result)
        self.assertFalse(self.manager.barcode_lookup(raw["barcode"])["found"])
        self.assertEqual(self.manager.state(), before)
        status, result = handle(self.manager, "POST", "/api/items", {**raw, "barcode": ""})
        self.assertEqual(status, 200, result)
        self.assertNotIn("barcode_sync", result)

    def test_unified_food_state(self):
        """單一狀態欄轉為舊有推論事實，仍使用 R17；不接受不相符的狀態。"""
        meta = self.manager.meta()
        self.assertEqual(meta["food_aliases"]["蘋果"], "apple")
        self.assertEqual({x["value"] for x in meta["food_state_options"]["apple"]},
                         {"fresh_whole", "fresh_cut", "unknown"})
        self.assertEqual({x["value"] for x in meta["food_state_options"]["egg"]},
                         {"raw_shell", "hard_boiled", "unknown"})
        raw = {"food":"蘋果", "food_state":"fresh_cut", "quantity":1, "unit":"顆",
               "compartment":"冷藏", "stored_on":self.manager.today(),
               "proper_storage":True, "temperature_c":4}
        status, result = handle(self.manager, "POST", "/api/items", raw)
        self.assertEqual(status, 200, result)
        self.assertEqual(result["items"][-1]["processing_state"], "prepared")
        self.assertEqual(result["items"][-1]["shelf_rule"], "R17")
        before = self.manager.state()
        status, result = handle(self.manager, "POST", "/api/items", {**raw, "food_state":"raw_shell"})
        self.assertEqual(status, 400, result)
        self.assertEqual(self.manager.state(), before)

    def test_uncovered_food_state_and_tomato(self):
        """未知飲用水與未確認成熟番茄可以登錄，但不可自行估算期限。"""
        raw = {"food":"瓶裝飲用水", "food_state":"unknown", "quantity":1, "unit":"瓶",
               "compartment":"冷藏", "stored_on":self.manager.today(),
               "proper_storage":True, "temperature_c":4}
        status, result = handle(self.manager, "POST", "/api/items", raw)
        self.assertEqual(status, 200, result)
        self.assertIsNone(result["items"][-1]["remaining_days"])
        for choice, expected in (("fresh_whole", None), ("ripe_tomato_whole", "R19")):
            status, result = handle(self.manager, "POST", "/api/items",
                {**raw, "food":"西紅柿", "food_state":choice, "unit":"顆"})
            self.assertEqual(status, 200, result)
            self.assertEqual(result["items"][-1]["shelf_rule"], expected)

    def test_barcode_image_formats(self):
        """實際解碼 JPEG、PNG、WebP；不依賴上傳檔名或宣告 MIME。"""
        from io import BytesIO
        from PIL import Image
        with Image.open(ROOT/"input/test_images/barcode_ean13.png") as original:
            for fmt in ("JPEG", "PNG", "WEBP"):
                with self.subTest(format=fmt):
                    out=BytesIO()
                    original.convert("RGB").save(out,format=fmt)
                    status, result = handle(self.manager, "POST", "/api/scan",
                        {"mode":"barcode","image":base64.b64encode(out.getvalue()).decode(),
                         "filename":"I.JPG","mime":"application/octet-stream"})
                    self.assertEqual(status, 200, result)
                    self.assertEqual(result["codes"][0]["code"], "2001234567893")

    def test_photo_error_details(self):
        """針對內容錯誤、空檔、Base64、過大解析度與 HEIF 回傳不同原因。"""
        from io import BytesIO
        from PIL import Image
        big=BytesIO()
        Image.new("RGB",(4001,4000),"white").save(big,format="PNG")
        for raw, expected in [
            (b"", "empty_image"),
            (b"not actually an image", "unsupported_image"),
            (b"\x89PNG\r\n\x1a\nwrong", "invalid_image"),
            (b"\x00\x00\x00\x18ftypheic", "unsupported_image"),
            (big.getvalue(), "image_dimensions"),
        ]:
            with self.subTest(expected=expected):
                status, result = handle(self.manager, "POST", "/api/scan",
                    {"mode":"food", "image":base64.b64encode(raw).decode()})
                self.assertEqual(status, 400, result)
                self.assertEqual(result["error_code"], expected)
        status, result=handle(self.manager,"POST","/api/scan",{"mode":"food","image":"!!!"})
        self.assertEqual((status,result["error_code"]),(400,"invalid_base64"))

    def test_valid_photo_model_failure_not_format(self):
        """圖片已通過驗證，但模型發生錯誤時應清楚回報，不誤認照片格式錯誤。"""
        from unittest.mock import patch
        img=next((ROOT/"input/raw_images/apple").glob("*.jpg")).read_bytes()
        with patch("predict_food.predict_food",side_effect=RuntimeError("simulated model error")):
            status,result=handle(self.manager,"POST","/api/scan",
                {"mode":"food","image":base64.b64encode(img).decode()})
        self.assertEqual((status,result["error_code"]),(400,"svm_unavailable"))
        self.assertIn("照片格式驗證已通過",result["error"])

    def test_bad_image(self):
        """拒絕偽裝 PNG 標頭、不完整圖片，以及不支援的辨識模式。"""
        for body in ({"mode":"food","image":base64.b64encode(b"\x89PNG\r\n\x1a\nwrong").decode()},
                     {"mode":"invalid","image":"x"}):
            self.assertEqual(handle(self.manager,"POST","/api/scan",body)[0],400)

    def test_no_solution_status(self):
        """清空庫存且禁止補買；所有方法無解時不得標成最佳成本一致。"""
        self.manager.reset("empty")
        status,result=handle(self.manager,"POST","/api/search",{"days":3,"allow_purchase":False})
        self.assertEqual(status,200)
        self.assertEqual(result["comparison_status"],"no_solution")
        self.assertFalse(result["optimal_baseline_agreement"])
        self.assertTrue(all(r["status"]=="no_solution" for r in result["results"]))

    def test_waste_preprocessing(self):
        """驗證模型共用的 200 筆原始/清理後資料與數量比例守恆。"""
        df=prepare_waste()
        self.assertEqual(len(df),200)
        self.assertTrue(((df.consumed_rate+df.wasted_rate+df.remaining_rate-1).abs()<1e-9).all())
        prepared=pd.read_csv(ROOT/"input/processed_waste_log.csv")
        self.assertEqual(set(prepared.record_id),set(df.record_id))

    def test_kmeans_api(self):
        """確認分群真實回傳候選 k、最高輪廓係數與全部批次群組。"""
        status,result=handle(self.manager,"GET","/api/kmeans",{})
        self.assertEqual(status,200,result)
        self.assertEqual(result["samples"],200)
        self.assertEqual(sum(x["records"] for x in result["profiles"]),200)
        self.assertEqual(result["selected_k"],max(result["candidates"],key=lambda x:(x["silhouette"],-x["k"]))["k"])
        self.assertEqual(result,get_clustering())

    def test_regression_api(self):
        """驗證隔離目標的特徵、160/40 切分、真實模型預測與情境邊界。"""
        payload={"food":"apple","purchased_quantity":10,"storage_days":7}
        before=self.manager.state()
        status,result=handle(self.manager,"POST","/api/regression",payload)
        self.assertEqual(status,200,result)
        model, test, summary=fit_regression(ROOT)
        self.assertEqual(summary["train_rows"],160)
        self.assertEqual(summary["test_rows"],40)
        self.assertEqual(len(set(test.record_id)),40)
        self.assertNotIn("consumed_quantity",FEATURES)
        self.assertNotIn("remaining_quantity",FEATURES)
        expected=model.predict(pd.DataFrame([payload]))[0]
        self.assertAlmostEqual(result["raw_prediction"],expected,places=3)
        self.assertTrue(0<=result["bounded_consumption"]<=10)
        self.assertEqual(before,self.manager.state())

    def test_regression_validation(self):
        """拒絕未知食材及超出既有模擬資料範圍的數字。"""
        for payload in ({"food":"unknown","purchased_quantity":10,"storage_days":7},
                        {"food":"apple","purchased_quantity":100,"storage_days":7},
                        {"food":"apple","purchased_quantity":10,"storage_days":0}):
            self.assertEqual(handle(self.manager,"POST","/api/regression",payload)[0],400)

    def test_decision_tree_artifacts(self):
        """確認真正清理後資料、400 筆折外預測及三張評估圖存在。"""
        _,raw,feat=load_inputs()
        clean,_=prep_clean(raw,None,feat)
        saved=pd.read_csv(ROOT/"input/taste_preprocessed.csv")
        self.assertEqual(len(saved),len(clean))
        predictions=pd.read_csv(ROOT/"output/decision_tree_oof_predictions.csv")
        self.assertEqual(len(predictions),400)
        self.assertEqual(predictions.groupby("respondent_id").fold.nunique().max(),1)
        for name in ("decision_tree.png","decision_tree_accuracy.png","decision_tree_confusion_matrix.png"):
            self.assertGreater((ROOT/"output"/name).stat().st_size,1000)


if __name__ == "__main__":
    unittest.main(verbosity=2)

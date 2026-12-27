"""決策樹與既有 FoodManager API 整合測試。"""
import tempfile
import unittest

from app import FoodManager, handle
from decision_tree import train_for_web
from test_public_app import TestPublicDemo, ORIGIN


PAYLOAD = {
    "user_spice_tolerance": 0, "user_vegetarian": 0,
    "user_fav_cuisine": "中式", "user_sweet_lover": 0,
}


class TestDecisionTree(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.manager = FoodManager(data_dir=tmp.name)

    def predict(self, **updates):
        return handle(self.manager, "POST", "/api/decision-tree", {**PAYLOAD, **updates})

    def test_meta_ready(self):
        self.assertTrue(self.manager.meta()["decision_tree_ready"])
        self.assertEqual(self.manager.meta()["recipe_count"], 25)

    def test_prediction_is_model_output(self):
        status, result = self.predict()
        self.assertEqual(status, 200)
        self.assertEqual(result["training_rows"], 400)
        self.assertEqual(result["simulated_users"], 40)
        self.assertEqual(result["total_recipes"], 25)
        self.assertEqual(len(result["results"]), 25)
        self.assertEqual({r["recipe_id"] for r in result["results"]}, {r["recipe_id"] for r in self.manager.recipe_data()["recipes"]})
        scores = [r["like_score"] for r in result["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(all(0 <= s <= 100 for s in scores))
        self.assertTrue(any(r["predicted_liked"] for r in result["results"]))
        self.assertTrue(any(not r["predicted_liked"] for r in result["results"]))
        self.assertEqual(len(result["evaluation"]), 3)

    def test_different_preferences_change_model_predictions(self):
        a = {r["recipe_id"]: r["like_score"] for r in self.predict()[1]["results"]}
        b = {r["recipe_id"]: r["like_score"] for r in self.predict(user_fav_cuisine="西式", user_spice_tolerance=2, user_sweet_lover=1)[1]["results"]}
        self.assertNotEqual(a, b)

    def test_vegetarian_filter_and_no_mutation(self):
        before = self.manager.state()
        status, result = self.predict(user_vegetarian=1)
        self.assertEqual(status, 200)
        self.assertEqual(len(result["results"]), 17)
        self.assertTrue(all(r["vegetarian_ovo"] for r in result["results"]))
        self.assertEqual(before, self.manager.state())
        self.assertEqual(self.manager.recipe_data()["recipes"][0]["recipe_id"], "R001")

    def test_validation(self):
        for update in ({"user_spice_tolerance": 5}, {"user_spice_tolerance": True},
                       {"user_vegetarian": 2}, {"user_fav_cuisine": []},
                       {"user_sweet_lover": "yes"}):
            with self.subTest(update=update):
                self.assertEqual(self.predict(**update)[0], 400)

    def test_model_cached(self):
        base = self.manager.root.resolve()
        self.assertIs(train_for_web(base)[0], train_for_web(base)[0])


class TestPublicDecisionTree(TestPublicDemo):
    def test_decision_tree_public_api(self):
        cookie = self.send()["cookie"]
        response = self.send("/api/decision-tree", "POST", PAYLOAD, cookie, ORIGIN)
        self.assertEqual(response["status"], 200)
        self.assertEqual(len(response["body"]["results"]), 25)
        self.assertEqual(self.send("/api/decision-tree", "POST", PAYLOAD, cookie, "https://other.example")["status"], 403)
        self.assertEqual(self.send("/input/taste_raw.csv")["status"], 404)


if __name__ == "__main__":
    # 只執行本檔的新增測試；公共入口原測試由 test_public_app.py 執行。
    suite = unittest.TestSuite()
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(TestDecisionTree))
    suite.addTest(TestPublicDecisionTree("test_decision_tree_public_api"))
    runner = unittest.TextTestRunner(verbosity=2)
    raise SystemExit(0 if runner.run(suite).wasSuccessful() else 1)

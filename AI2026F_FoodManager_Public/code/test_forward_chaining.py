#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@date: 2026/12/12
@project: AI2026F - 食在不浪費
Problem: 驗證第一階段規則庫、前向推理、Fire Log、停止條件與資料不足處理。
Interface: python3 code/test_forward_chaining.py
Strategy: unittest；使用模擬事實、不使用第三方套件、不修改正式規則庫。
"""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from forward_chaining import load_bank, infer, load_json, build_working_memory, build_conflict_set

ROOT = Path(__file__).resolve().parent.parent
BANK = load_bank(ROOT / "input/rules.json")


def item(i, food, form="fresh_whole", storage="refrigerated", compartment="冷藏",
         temp=4, days=0, proper=True):
    """建立具有指定食材、保存條件、日期的測試批次。"""
    return {"id": str(i), "food": food, "form": form, "storage": storage,
            "compartment": compartment, "temperature_c": temp,
            "stored_days": days, "proper_storage": proper, "quantity": 1}


def inventory(*items):
    """包裝數個測試批次及固定推論日期。"""
    return {"as_of": "2026-12-12", "items": list(items)}


def ids(result):
    """取得依實際觸發順序排列的規則 ID。"""
    return [s["rule_id"] for s in result["fire_log"]]


class TestProductionSystem(unittest.TestCase):
    def test_01_bank_sources(self):
        """24 條規則且每一條都有可追蹤來源。"""
        self.assertEqual(len(BANK["rules"]), 24)
        self.assertEqual({r["rule_id"] for r in BANK["rules"]}, {f"R{i}" for i in range(1,25)})
        for r in BANK["rules"]:
            for src in r["source_id"]:
                self.assertTrue(BANK["sources"][src]["url"])
                self.assertIsNot(BANK["sources"][src].get("verified"), False)

    def test_02_all_shelf_life_rules(self):
        """逐一覆蓋 R1～R12。"""
        cases = [
            ("egg","raw_shell","refrigerated","冷藏",4,21),
            ("ground_meat","raw_ground","refrigerated","冷藏",4,1),
            ("ground_meat","raw_ground","frozen","冷凍",-18,90),
            ("whole_cut_meat","raw_cut","refrigerated","冷藏",4,3),
            ("whole_cut_meat","raw_cut","frozen","冷凍",-18,120),
            ("egg","hard_boiled","refrigerated","冷藏",4,7),
            ("spinach","fresh_whole","refrigerated","蔬菜層",4,3),
            ("apple","fresh_whole","refrigerated","水果層",4,28),
            ("apple","fresh_whole","room","室溫櫥櫃",20,21),
            ("cabbage","fresh_whole","refrigerated","蔬菜層",4,7),
            ("carrot","fresh_whole","refrigerated","蔬菜層",4,14),
            ("cauliflower","fresh_whole","refrigerated","蔬菜層",4,3)
        ]
        for n, (food,form,storage,comp,temp,days) in enumerate(cases,1):
            with self.subTest(rule=f"R{n}"):
                result=infer(inventory(item(1,food,form,storage,comp,temp)),BANK)
                self.assertEqual(ids(result),[f"R{n}"])
                self.assertEqual(result["items"][0]["shelf_life_days"],days)
                self.assertEqual(result["stop_reason"],"goal_reached")

    def test_03_original_demo_R13(self):
        """企劃書菠菜／蘋果案例：依序 R7、R8、R13。"""
        result=infer(load_json(ROOT/"input/inventory.json"),BANK)
        self.assertEqual(ids(result),["R7","R8","R13"])
        self.assertEqual(result["match_rounds"],4)
        self.assertEqual([x["remaining_days"] for x in result["items"]],[1,26])
        self.assertTrue(result["items"][0]["compatibility_priority"])
        self.assertEqual(result["stop_reason"],"goal_reached")
        self.assertEqual([x["step"] for x in result["fire_log"]],[1,2,3])

    def test_04_R14_no_premature_stop(self):
        """驗證R14 相容性規則不因提前停止而漏執行。"""
        result=infer(inventory(item(1,"apple"),item(2,"carrot")),BANK)
        self.assertEqual(ids(result),["R8","R11","R14","R15"])
        self.assertEqual(result["items"][1]["remaining_days"],14)

    def test_05_R15_only(self):
        """驗證僅符合 R15 時正確觸發該規則。"""
        result=infer(inventory(item(1,"apple"),item(2,"onion")),BANK)
        self.assertEqual(ids(result),["R8","R23","R15"])
        self.assertEqual(result["items"][0]["remaining_days"],28)
        self.assertEqual(result["items"][1]["remaining_days"],30)
        self.assertEqual(result["stop_reason"],"goal_reached")

    def test_06_R16(self):
        """驗證核對 R16 的觸發與結論。"""
        result=infer(inventory(item(1,"lemon"),item(2,"garlic")),BANK)
        self.assertEqual(ids(result),["R21","R16"])
        self.assertEqual(result["unresolved_ids"],["2"])

    def test_07_separate_compartments(self):
        """驗證不同存放格不應誤觸發同格相容性規則。"""
        result=infer(inventory(item(1,"apple",compartment="水果層"),
                               item(2,"spinach",compartment="蔬菜層")), BANK)
        self.assertEqual(ids(result),["R7","R8"])

    def test_08_repeat_batches_and_no_repeat_fire(self):
        """驗證同食材不同批次各自處理且同一規則不重複觸發。"""
        result=infer(inventory(item(1,"apple"),item(2,"spinach"),item(3,"spinach")),BANK)
        self.assertEqual(ids(result),["R7","R7","R8","R13","R13"])
        self.assertEqual(result["match_rounds"],len(result["fire_log"])+1)
        keys={(x["rule_id"],tuple(sorted(x["target"]))) for x in result["fire_log"]}
        self.assertEqual(len(keys),len(result["fire_log"]))

    def test_09_unknown_food_or_form(self):
        """驗證未知食材或加工狀態不被任意推論。"""
        for food in ("unknown", "tomato", "egg"):
            with self.subTest(food=food):
                result=infer(inventory(item(1,food)),BANK)
                self.assertEqual(ids(result),[])
                self.assertIsNone(result["items"][0]["remaining_days"])
                self.assertEqual(result["stop_reason"],"no_rules_left")

    def test_10_invalid_conditions_and_date(self):
        """驗證無效保存條件或日期應被拒絕或不推論。"""
        for entry in (item(1,"apple",temp=8),
                      item(1,"apple",proper=False),
                      item(1,"apple",temp=None),
                      item(1,"apple",proper=None),
                      item(1,"apple",storage="room",compartment="室溫櫥櫃",temp=30)):
            result=infer(inventory(entry),BANK)
            self.assertIsNone(result["items"][0]["remaining_days"])
        with self.assertRaises(ValueError):
            infer(inventory(item(1,"apple",days=-1)),BANK)

    def test_11_zero_or_negative_remaining(self):
        """驗證期限已達或超過的批次狀態正確。"""
        for days in (28,29):
            result=infer(inventory(item(1,"apple",days=days)),BANK)
            self.assertEqual(result["items"][0]["remaining_days"],28-days)
            self.assertFalse(result["items"][0]["planning_priority"])

    def test_12_derived_fact_re_match(self):
        """測試專用規則：其 IF 依賴 R8 的推論結果，證明不是只掃描一次。
        正式 Knowledge Bank 保持 24 條，不寫入此測試規則。
        """
        test_bank=deepcopy(BANK)
        test_rule=deepcopy(test_bank["rules"][12])
        test_rule["rule_id"]="R99"
        test_rule["conditions"]["left"]={"all":[
            {"field":"food_code","op":"eq","value":"apple"},
            {"field":"shelf_life_days","op":"eq","value":28}]}
        test_bank["rules"].append(test_rule)
        data=inventory(item(1,"apple"),item(2,"spinach"))
        initial=build_conflict_set(test_bank["rules"],build_working_memory(data,test_bank),set())
        self.assertNotIn("R99",[c[0]["rule_id"] for c in initial])
        result=infer(data,test_bank)
        self.assertEqual(ids(result),["R7","R8","R13","R99"])
        self.assertEqual(result["stop_reason"],"goal_reached")
        self.assertEqual(len(BANK["rules"]),24)

    def test_13_edit_knowledge_bank_not_engine(self):
        """修改測試副本的 THEN，驗證數值確實從 JSON 提供，而非程式寫死。"""
        test_bank=deepcopy(BANK)
        test_bank["rules"][7]["conclusion"]["shelf_life_days"]=30
        result=infer(inventory(item(1,"apple",days=2)),test_bank)
        self.assertEqual(result["items"][0]["remaining_days"],28)

    def test_14_missing_days_and_empty_inventory(self):
        """驗證處理缺少天數及空庫存。"""
        result=infer(inventory(item(1,"apple",days=None)),BANK)
        self.assertEqual(ids(result),["R8"])
        self.assertIsNone(result["items"][0]["remaining_days"])
        self.assertEqual(result["stop_reason"],"no_rules_left")
        self.assertEqual(infer(inventory(),BANK)["stop_reason"],"no_rules_left")

    def test_15_ripening_banana_condition(self):
        """驗證僅按規則適用的香蕉熟成狀態比對。"""
        result=infer(inventory(item(1,"banana",form="ripening"),item(2,"spinach")),BANK)
        self.assertEqual(ids(result),["R7","R13"])
        result=infer(inventory(item(1,"banana",form="fresh_whole"),item(2,"spinach")),BANK)
        self.assertEqual(ids(result),["R7"])


    def test_16_all_new_produce_rules(self):
        """逐一驗證 R17～R24 與各自文獻、條件及 THEN。"""
        for n, food, form, place, comp, temp, days in [
            (17,"apple","fresh_cut","refrigerated","水果層",4,2),
            (18,"cabbage","fresh_cut","refrigerated","蔬菜層",4,2),
            (19,"tomato","ripe_tomato_whole","refrigerated","冷藏",4,1),
            (20,"tomato","ripe_tomato_whole","room","室溫櫥櫃",20,7),
            (21,"lemon","fresh_whole","refrigerated","水果層",4,7),
            (22,"lemon","fresh_whole","room","室溫櫥櫃",20,10),
            (23,"onion","fresh_whole","refrigerated","蔬菜層",4,30),
            (24,"onion","fresh_whole","room","室溫櫥櫃",20,14),
        ]:
            with self.subTest(rule=n):
                result=infer(inventory(item(1,food,form,place,comp,temp)),BANK)
                self.assertEqual(ids(result),[f"R{n}"])
                self.assertEqual(result["items"][0]["shelf_life_days"],days)
                self.assertTrue(result["fire_log"][0]["sources"])

    def test_17_cut_never_uses_whole_rules(self):
        """切蘋果、檸檬、番茄、洋蔥和蔬菜不會套用完整品項規則。"""
        for food,rule in [("蘋果","R17"),("檸檬","R17"),("番茄","R18"),
                          ("洋蔥","R18"),("菠菜","R18"),("紅蘿蔔","R18")]:
            with self.subTest(food=food):
                result=infer(inventory(item(1,food,"fresh_cut",days=1)),BANK)
                self.assertEqual(ids(result),[rule])
                self.assertEqual(result["items"][0]["remaining_days"],1)

    def test_18_new_rules_require_confirmed_storage(self):
        """溫度未知、超溫、凍結、保存未確認及切品室溫均不能套用。"""
        for entry in [
            item(1,"apple","fresh_cut",temp=None),item(1,"apple","fresh_cut",temp=5),
            item(1,"apple","fresh_cut",temp=-1),item(1,"apple","fresh_cut",proper=None),
            item(1,"apple","fresh_cut",proper=False),
            item(1,"apple","fresh_cut",storage="room",compartment="室溫櫥櫃",temp=20),
            item(1,"tomato","ripe_tomato_whole",storage="room",compartment="室溫櫥櫃",temp=30),
            item(1,"lemon",storage="room",compartment="室溫櫥櫃",temp=25),
            item(1,"onion",storage="room",compartment="室溫櫥櫃",temp=None),
        ]:
            with self.subTest(entry=entry):
                result=infer(inventory(entry),BANK)
                self.assertIsNone(result["items"][0]["remaining_days"])
                self.assertEqual(ids(result),[])

    def test_19_scope_and_maturity(self):
        """未確認成熟番茄、不明食品、非蔬果均維持未知，不猜測通用天數。"""
        for food,form in [("tomato","fresh_whole"),("tomato","unknown"),("egg","fresh_cut"),
                          ("ground_meat","fresh_cut"),("不明食品","fresh_cut"),("apple","ripe_tomato_whole")]:
            with self.subTest(food=food,form=form):
                result=infer(inventory(item(1,food,form)),BANK)
                self.assertEqual(ids(result),[])
                self.assertIsNone(result["items"][0]["shelf_life_days"])

    def test_20_new_shelf_and_original_compatibility_order(self):
        """新增保存規則優先於原本同格相容性，不互斥也不扣減期限。"""
        result=infer(inventory(item(1,"lemon"),item(2,"onion")),BANK)
        self.assertEqual(ids(result),["R21","R23","R16"])
        self.assertEqual([x["remaining_days"] for x in result["items"]],[7,30])
        self.assertTrue(all(x["warnings"] for x in result["items"]))
        self.assertEqual(result["stop_reason"],"goal_reached")


if __name__ == "__main__":
    unittest.main(verbosity=2)

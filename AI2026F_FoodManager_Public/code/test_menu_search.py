#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@date: 2026/12/12
@project: AI2026F - 食在不浪費
Problem: 驗證搜尋、狀態轉移、成本、下界與邊界條件。
Interface: python3 code/test_menu_search.py
Strategy: unittest、手算案例及小型完整列舉作為比較，不使用第三方套件。
"""
import json
from functools import lru_cache
from pathlib import Path
import random
import unittest
from menu_search import (build_problem, compare, search, result_dict, transition,
                         expand, Node, heuristic_parts, h1_unavoidable_waste,
                         h3_min_next_purchase, available_recipes, load_json)

ROOT = Path(__file__).resolve().parent.parent


def batch(i,code,qty,remaining,unit="份"):
    return {"id":str(i),"food":code,"food_code":code,"quantity":qty,
            "remaining_days":remaining,"unit":unit}


def recipe(i,needs,allergens=None,tags=None):
    return {"recipe_id":str(i),"name":str(i),
            "ingredients":[{"food_code":k,"quantity":q,"unit":"份"} for k,q in needs.items()],
            "allergens":allergens or [],"tags":tags or []}


def fixture(items,recipes,days=3,**config):
    codes={i["food_code"] for i in items}|{x["food_code"] for r in recipes for x in r["ingredients"]}
    return build_problem({"items":items,"as_of":"2026-12-12"},
                         {"unit_catalog":{k:{"unit":"份"} for k in codes},"recipes":recipes},
                         {"days":days,**config})


def costs(problem):
    return {r["algorithm"]:r["total_cost"] for r in compare(problem)["results"]}


def run_action(problem,state,rid):
    return transition(problem,state,next(r for r in problem.recipes if r.recipe_id==rid))


class TestMenuSearch(unittest.TestCase):
    def test_01_real_stage1_demo(self):
        p=build_problem(load_json(ROOT/"output/search_demo_reasoning/reasoning_result.json"),
                        load_json(ROOT/"input/recipes_demo.json"),load_json(ROOT/"input/search_config.json"))
        self.assertEqual(len(p.batches),10)
        self.assertEqual(len(p.recipes),20)
        self.assertEqual(heuristic_parts(p,p.initial_state()),(10,40,0))
        r=compare(p)
        self.assertTrue(r["optimal_baseline_agreement"])
        c={x["algorithm"]:x["total_cost"] for x in r["results"]}
        self.assertEqual(c["A*"],60)
        self.assertGreaterEqual(c["Greedy Best-First"],c["A*"])
        self.assertEqual(next(x for x in r["results"] if x["algorithm"]=="BFS")["goal_nodes"],6840)

    def test_02_hand_calculated_optimum(self):
        # 先用只剩 1 天的 A，再用 B、C；反過來會浪費並補買。
        p=fixture([batch("A","a",1,1),batch("B","b",1,2),batch("C","c",1,3)],
                  [recipe("1",{"a":1}),recipe("2",{"b":1}),recipe("3",{"c":1})])
        for algo in ("A*","BFS","UCS","A* (h=0)"):
            r=result_dict(p,search(p,algo))
            self.assertEqual(r["total_cost"],0)
            self.assertEqual([x["recipe_id"] for x in r["menu"]],["1","2","3"])

    def test_03_purchase_and_expiry_once(self):
        p=fixture([batch("A","a",3,1)],
                  [recipe("1",{"a":1,"b":2}),recipe("2",{"a":1}),recipe("3",{"a":1})])
        s,step=run_action(p,p.initial_state(),"1")
        self.assertEqual(step.purchase_cost,2)
        self.assertEqual(step.waste_cost,10)
        self.assertEqual(step.wasted[0]["quantity"],2)
        self.assertEqual(s.quantities,(0,))
        s,step=run_action(p,s,"2")
        self.assertEqual(step.purchase_cost,1)
        self.assertEqual(step.waste_cost,0)
        s,step=run_action(p,s,"3")
        self.assertEqual(step.purchase_cost,1)
        self.assertEqual(step.waste_cost,0)

    def test_04_fefo_multiple_batches(self):
        p=fixture([batch("late","a",3,6),batch("early","a",2,1)],
                  [recipe("1",{"a":3})],days=1)
        s,step=run_action(p,p.initial_state(),"1")
        self.assertEqual([(u["id"],u["quantity"]) for u in step.used],[("early",2),("late",1)])
        self.assertEqual(step.waste_cost,0)
        self.assertEqual(s.quantities,(0,2))

    def test_05_leftover_not_waste(self):
        p=fixture([batch("A","a",5,7)],[recipe("1",{"a":1})],days=1)
        r=result_dict(p,search(p,"A*"))
        self.assertEqual(r["waste_cost"],0)
        self.assertEqual(r["remaining_inventory"][0]["quantity"],4)
        self.assertEqual(r["remaining_inventory"][0]["remaining_days"],6)

    def test_06_excluded_unknown_and_past(self):
        p=fixture([batch("unknown","a",8,None),batch("past","a",8,0),
                   batch("negative","a",8,-2)],[recipe("1",{"a":1})],days=1)
        self.assertEqual(len(p.batches),0)
        self.assertEqual(len(p.excluded_inventory),3)
        r=result_dict(p,search(p,"A*"))
        self.assertEqual(r["purchase_cost"],1)
        self.assertEqual(r["waste_cost"],0)

    def test_07_no_purchase_no_solution(self):
        p=fixture([batch("A","a",1,4)],[recipe("1",{"a":2})],
                  days=1,allow_purchase=False)
        self.assertTrue(all(v is None for v in costs(p).values()))

    def test_08_no_purchase_feasible(self):
        p=fixture([batch("A","a",3,3)],[recipe(i,{"a":1}) for i in range(3)],
                  allow_purchase=False)
        self.assertTrue(all(v==0 for v in costs(p).values()))

    def test_09_recipe_filter(self):
        p=fixture([], [recipe("1",{"x":1},["egg"],["vegetarian"]),
                       recipe("2",{"a":1},[],["vegetarian"]),
                       recipe("3",{"b":1},[],[]),
                       recipe("4",{"c":1},[],["vegetarian"])],
                  days=1,avoid_allergens=["egg"],required_tags=["vegetarian"],excluded_food_codes=["c"])
        self.assertEqual([r.recipe_id for r in p.recipes],["2"])
        self.assertEqual(len(p.excluded_recipes),3)
        self.assertEqual(search(p,"A*").node.steps[0].recipe.recipe_id,"2")

    def test_diet_options_and_invalid_filters(self):
        data = load_json(ROOT/"input/recipes.json")
        for tag, count in [("meat",8),("vegetarian",17),("vegan",1)]:
            p = build_problem({"items":[],"as_of":"2026-12-12"},data,{"days":1,"required_tags":[tag]})
            self.assertEqual(len(p.recipes),count)
            self.assertTrue(all(tag in r.tags for r in p.recipes))
        for config in ({"excluded_food_codes":["appel"]},{"avoid_allergens":["unknown"]},{"required_tags":["unknown"]}):
            with self.assertRaises(ValueError):
                build_problem({"items":[],"as_of":"2026-12-12"},data,config)

    def test_shared_formal_catalog_and_search(self):
        data = load_json(ROOT/"input/recipes.json")
        self.assertEqual({r["recipe_id"] for r in data["recipes"]}, {f"R{i:03d}" for i in range(1,26)})
        meat = {r["recipe_id"] for r in data["recipes"] if "meat" in r["tags"]}
        self.assertEqual(meat, {"R005","R006","R011","R012","R013","R014","R015","R016"})
        self.assertTrue(all(not ({"meat","vegetarian"} <= set(r["tags"])) for r in data["recipes"]))
        config = load_json(ROOT/"input/search_config.json")
        p = build_problem(load_json(ROOT/"output/search_demo_reasoning/reasoning_result.json"), data, config)
        r = compare(p)
        self.assertEqual(r["eligible_recipe_count"],25)
        self.assertTrue(r["optimal_baseline_agreement"])
        for result in r["results"]:
            self.assertEqual(len(result["menu"]),3)
            self.assertTrue(all(x["recipe_id"].startswith("R") for x in result["menu"]))
        p = build_problem({"items": [], "as_of": "2026-12-12"}, data, {"days":1,"required_tags":["meat"],"avoid_allergens":["shellfish"]})
        self.assertEqual(len(p.recipes),6)
        p = build_problem({"items": [], "as_of": "2026-12-12"}, data, {"days":3,"required_tags":["vegan"]})
        self.assertEqual(len(p.recipes),1)
        self.assertIsNone(search(p,"A*").node)

    def test_10_no_duplicate_recipe_and_insufficient_count(self):
        p=fixture([], [recipe("1",{"a":1}),recipe("2",{"b":1})],days=3)
        self.assertIsNone(search(p,"A*").node)
        p=fixture([], [recipe("1",{"a":1}),recipe("2",{"b":1})],days=2)
        s,_=run_action(p,p.initial_state(),"1")
        self.assertIsNone(run_action(p,s,"1"))

    def test_11_invalid_inventory_unit(self):
        with self.assertRaises(ValueError):
            fixture([batch("A","a",1,1,"公斤")],[recipe("1",{"a":1})],days=1)

    def test_12_h1_bound_uses_quantity_and_no_double_count(self):
        # 兩批次同食材；到 day1 的 5 單位最多使用 2，差 3；
        # 到 day2 的 8 單位最多使用 4，差 4。不能把 3+4 重複計算。
        p=fixture([batch("A","a",5,1),batch("B","a",3,2),batch("C","orphan",1,2)],
                  [recipe("1",{"a":2}),recipe("2",{"a":2})],days=2)
        self.assertEqual(h1_unavoidable_waste(p,p.initial_state()),25)
        self.assertEqual(search(p,"A*").node.g,25)

    def test_13_h3_positive_and_goal_zero(self):
        p=fixture([], [recipe("1",{"a":3}),recipe("2",{"a":2})],days=1)
        self.assertEqual(h3_min_next_purchase(p,p.initial_state()),2)
        s,_=run_action(p,p.initial_state(),"2")
        self.assertEqual(heuristic_parts(p,s),(0,0,0))

    def test_14_heuristic_admissibility_exhaustive_small_cases(self):
        # 對固定 seed 的小型問題枚舉每個可達狀態與其真正最低後續成本。
        rng=random.Random(42)
        for n in range(20):
            items=[batch(i,k,rng.randint(1,4),rng.randint(1,4)) for i,k in enumerate(["a","a","b","c"])]
            recipes=[recipe(i,{k:rng.randint(1,3) for k in rng.sample(["a","b","c","d"],rng.randint(1,3))})
                     for i in range(5)]
            p=fixture(items,recipes,days=3,allow_purchase=(n%3!=0))
            @lru_cache(None)
            def optimum(s):
                if s.day==p.config.days:return 0
                children=list(expand(p,Node(s,0,())))
                return min((child.g+optimum(child.state) for child in children),default=float("inf"))
            root=p.initial_state()
            opt=optimum(root)
            def walk(s):
                h1,_,h3=heuristic_parts(p,s)
                self.assertLessEqual(h1+h3,optimum(s))
                for child in expand(p,Node(s,0,())):
                    walk(child.state)
            walk(root)
            for algo in ("A*","BFS","UCS","A* (h=0)"):
                r=search(p,algo)
                self.assertEqual(r.node.g if r.node else float("inf"),opt)

    def test_15_cost_decomposition_and_plan_length(self):
        p=fixture([batch("A","a",1,1)], [recipe(i,{"a":2}) for i in range(3)])
        for algo in ("A*","Greedy Best-First","BFS","UCS"):
            r=result_dict(p,search(p,algo))
            self.assertEqual(r["total_cost"],r["purchase_cost"]+r["waste_cost"])
            self.assertEqual(len(r["menu"]),3)
            self.assertEqual(len({d["recipe_id"] for d in r["menu"]}),3)
            self.assertEqual(r["purchase_cost"],5)

    def test_16_zero_weights(self):
        p=fixture([batch("A","a",1,1)], [recipe(1,{"b":1})],days=1,
                  purchase_weight=0,waste_weight=0)
        self.assertEqual(search(p,"A*").node.g,0)
        self.assertEqual(heuristic_parts(p,p.initial_state()),(0,0,0))

if __name__=="__main__":
    unittest.main(verbosity=2)

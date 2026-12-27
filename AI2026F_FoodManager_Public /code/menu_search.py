#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@date: 2026/12/12
@project: AI2026F - 食在不浪費 / Phase 2

Problem:
    未來三天每天安排一道不重複料理，以補買成本及估算期限內浪費成本最低為目標。
Interface:
    input : 第一階段 reasoning_result.json、input/recipes.json、input/search_config.json
    output: output/search_comparison.txt、output/search_comparison.json
Strategy:
    A* (g + H1 + H3)、Greedy Best-First (H1 + H2 + H3)、
    BFS (逐層完整列舉取最小成本)、UCS (g)；A* h=0 另作 UCS 驗證。
    不使用 Deep Learning；只使用 Python 內建套件。
@updated: 2026/12/28（補充程式文件與註解）
"""
import argparse
from collections import Counter, deque
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count
import json
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parent.parent
NOTICE = ("課堂模擬：成本為量化點數，非實際金額；每克／毫升 2 點、每半茶匙 5 點、其他計件及原份量單位 200 點，再乘補買或浪費權重。新版食譜及量化尺度不同，與舊版成本 76 不可直接比較。第一階段的保存天數是規劃估算，"
          "不是食物安全或可食性判定；只估算食譜已列庫存食材，非完整採買清單；飲食及過敏標籤不保證實際食品安全。")


def load_json(path):
    """讀取 JSON 示範庫存、推論結果或搜尋設定。"""
    with Path(path).open(encoding="utf-8-sig") as f:
        return json.load(f)


def positive_integer(value, name):
    """驗證數值為正整數，拒絕布林值與不合規輸入。"""
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} 必須為正整數")
    return value


def nonnegative_integer(value, name):
    """驗證成本權重等欄位為非負整數。"""
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} 必須為非負整數")
    return value


def string_set(values, name):
    """將字串清單轉為不可變集合，驗證其型態以供標籤比對。"""
    if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError(f"{name} 必須為非空白字串清單")
    return frozenset(x.strip().casefold() for x in values)


@dataclass(frozen=True)
class Ingredient:
    """一項食譜需求：食材代碼、單位及整數數量；以相同代碼與單位匹配庫存。"""
    food_code: str
    unit: str
    quantity: int

    @property
    def key(self):
        """回傳食材代碼與單位的組合鍵，用於匹配庫存及食譜需求。"""
        return (self.food_code, self.unit)


@dataclass(frozen=True)
class Recipe:
    """單道候選料理的 ID、食材需求、飲食／過敏標籤、來源及規劃備註。"""
    recipe_id: str
    name: str
    ingredients: tuple
    allergens: frozenset
    tags: frozenset
    source_url: str = ""
    planning_note: str = ""


@dataclass(frozen=True)
class Batch:
    """可供搜尋的個別庫存批次；保留數量、單位及初始剩餘天數，供 FEFO 使用。"""
    batch_id: str
    food_code: str
    food: str
    unit: str
    quantity: int
    remaining_days: int

    @property
    def key(self):
        """回傳食材代碼與單位的組合鍵，用於匹配庫存及食譜需求。"""
        return (self.food_code, self.unit)


@dataclass(frozen=True)
class Config:
    """設定規劃天數、補買與浪費權重、能否補買及各項飲食限制。"""
    days: int
    purchase_weight: int
    waste_weight: int
    allow_purchase: bool
    avoid_allergens: frozenset
    required_tags: frozenset
    excluded_food_codes: frozenset


@dataclass(frozen=True)
class State:
    # 每步已過天數；庫存以 batch index 保存數量。剩餘天數 = 初始天數 - day。
    """搜尋狀態包含已規劃天數、各批次剩餘量與已選食譜，避免重複料理。"""
    day: int
    quantities: tuple
    chosen: frozenset


@dataclass
class Step:
    """單日狀態轉移結果，記錄使用、補買、到期浪費數量與各項成本。"""
    day: int
    recipe: Recipe
    used: tuple
    purchased: tuple
    wasted: tuple
    purchase_cost: int
    waste_cost: int


@dataclass
class Node:
    """搜尋節點保存狀態、累積成本 g 與從起點到此的料理步驟。"""
    state: State
    g: int
    steps: tuple


@dataclass
class SearchResult:
    """單一演算法的結果與效能統計；node 可為 None，表示未找到解。"""
    algorithm: str
    node: object
    expanded: int
    generated: int
    goals: int
    time_ms: float


@dataclass(frozen=True)
class Problem:
    """完整搜尋問題：有效批次、候選食譜、設定、排除原因及單位成本點數。"""
    batches: tuple
    recipes: tuple
    config: Config
    excluded_inventory: tuple
    excluded_recipes: tuple
    as_of: str
    data_note: str
    cost_factors: dict

    def initial_state(self):
        """建立第 0 天狀態，保留所有可用批次的初始數量及空食譜集合。"""
        return State(0, tuple(b.quantity for b in self.batches), frozenset())


def load_config(raw):
    """驗證規劃天數、成本權重、補買開關以及食材/標籤限制。"""
    days = positive_integer(raw.get("days", 3), "days")
    if days > 3:
        raise ValueError("本階段驗證 1–3 天，避免 BFS 空間超出本課題範圍")
    purchase = raw.get("allow_purchase", True)
    if type(purchase) is not bool:
        raise ValueError("allow_purchase 必須為 true 或 false")
    return Config(days, nonnegative_integer(raw.get("purchase_weight", 1), "purchase_weight"),
                  nonnegative_integer(raw.get("waste_weight", 5), "waste_weight"), purchase,
                  string_set(raw.get("avoid_allergens", []), "avoid_allergens"),
                  string_set(raw.get("required_tags", []), "required_tags"),
                  string_set(raw.get("excluded_food_codes", []), "excluded_food_codes"))


def build_problem(reasoning, recipe_data, config_raw):
    """讀取第一階段推論結果；排除已到期或未知期限批次，驗證單位與資料。"""
    config = load_config(config_raw)
    catalog = recipe_data["unit_catalog"]
    unknown_food = config.excluded_food_codes - set(catalog)
    if unknown_food:
        raise ValueError("未知排除食材代碼：" + "、".join(sorted(unknown_food)))
    known_tags = {"meat", "vegetarian", "vegan"} | {t for r in recipe_data["recipes"] for t in string_set(r["tags"], "tags")}
    if config.required_tags - known_tags:
        raise ValueError("未知飲食標籤：" + "、".join(sorted(config.required_tags - known_tags)))
    known_allergens = {t for r in recipe_data["recipes"] for t in string_set(r["allergens"], "allergens")}
    if config.avoid_allergens - known_allergens:
        raise ValueError("食譜資料未提供此過敏原標籤，無法確認排除：" + "、".join(sorted(config.avoid_allergens - known_allergens)))
    recipes, excluded_recipes, recipe_ids = [], [], set()
    for raw in recipe_data["recipes"]:
        rid = raw["recipe_id"]
        name = raw["name"]
        if not isinstance(rid, str) or not rid.strip() or rid in recipe_ids:
            raise ValueError("recipe_id 須唯一且非空白")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{rid} 缺少食譜名稱")
        recipe_ids.add(rid)
        ing = []
        seen = set()
        for x in raw["ingredients"]:
            food = x["food_code"]
            unit = x["unit"]
            if food not in catalog or catalog[food]["unit"] != unit:
                raise ValueError(f"{rid} 的 {food} 單位與 unit_catalog 不一致")
            if food in seen:
                raise ValueError(f"{rid} 的 {food} 重複；請合併數量")
            seen.add(food)
            ing.append(Ingredient(food, unit, positive_integer(x["quantity"], "ingredient quantity")))
        if not ing:
            raise ValueError(f"{rid} 沒有食材")
        # 正式食譜必須明確提供標籤；缺少資料不能當成無過敏原。
        allergens = string_set(raw["allergens"], "allergens")
        tags = string_set(raw["tags"], "tags")
        reasons = []
        if allergens & config.avoid_allergens:
            reasons.append("過敏原標籤符合排除設定")
        if not config.required_tags <= tags:
            reasons.append("不符合飲食標籤")
        if any(food in config.excluded_food_codes or catalog[food].get("canonical_food", food) in config.excluded_food_codes for food in seen):
            reasons.append("含排除食材")
        if reasons:
            excluded_recipes.append({"recipe_id": rid, "name": name, "reason": "；".join(reasons)})
        else:
            recipes.append(Recipe(rid, name, tuple(ing), allergens, tags, raw.get("data_source", ""), raw.get("planning_note", "") + (" 手動確認（未計入缺料／成本）：" + raw["unquantified_ingredients"] if raw.get("unquantified_ingredients") else "")))
    batches, excluded, batch_ids = [], [], set()
    for raw in reasoning["items"]:
        bid, code, name, unit = (raw[k] for k in ("id","food_code","food","unit"))
        if not isinstance(bid, str) or not bid.strip() or bid in batch_ids:
            raise ValueError("庫存批次 id 須唯一且非空白")
        batch_ids.add(bid)
        qty = positive_integer(raw["quantity"], f"{bid} quantity")
        remaining = raw["remaining_days"]
        if remaining is not None and type(remaining) is not int:
            raise ValueError(f"{bid} remaining_days 必須為整數或 null")
        if remaining is None or remaining <= 0:
            excluded.append({"id": bid, "food_code": code, "food": name, "unit": unit,
                             "quantity": qty, "remaining_days": remaining,
                             "reason": "期限未知，需人工確認" if remaining is None else "規劃開始前已達估算期限"})
            continue
        if code in catalog and catalog[code]["unit"] != unit:
            raise ValueError(f"庫存 {bid} 的 {code} 單位與食譜不一致，請先統一單位")
        batches.append(Batch(bid, code, name, unit, qty, remaining))
    # FEFO（First Expired, First Out）：日期較近的批次優先扣除；同天依 ID。
    batches.sort(key=lambda b:(b.remaining_days,b.batch_id))
    recipes.sort(key=lambda r:r.recipe_id)
    return Problem(tuple(batches),tuple(recipes),config,tuple(excluded),tuple(excluded_recipes),
                   reasoning["as_of"], recipe_data.get("description",""), {k:positive_integer(v.get("cost_factor",1),"cost_factor") for k,v in catalog.items()})


def available_recipes(problem,state):
    """列出尚未被選入目前計畫的可用食譜。"""
    return [r for r in problem.recipes if r.recipe_id not in state.chosen]


def missing_quantities(problem, state, recipe):
    """根據當日開始時的可用批次計算缺料數量，再乘每種食材的單位點數相加（不修改狀態）。"""
    stocks = Counter()
    for b, q in zip(problem.batches,state.quantities):
        stocks[b.key] += q
    return sum(max(0, i.quantity-stocks[i.key])*problem.cost_factors.get(i.food_code,1) for i in recipe.ingredients)


def transition(problem,state,recipe):
    """選一道菜；先 FEFO 使用庫存，再補買不足，日末移除達估算期限的庫存。"""
    if state.day >= problem.config.days or recipe.recipe_id in state.chosen:
        return None
    if recipe not in problem.recipes:
        return None
    if not problem.config.allow_purchase and missing_quantities(problem,state,recipe):
        return None
    qty = list(state.quantities)
    used, bought, waste = [], [], []
    for ing in recipe.ingredients:
        need = ing.quantity
        for index, batch in enumerate(problem.batches):
            if batch.key != ing.key or not qty[index]:
                continue
            take = min(need,qty[index])
            if take:
                qty[index] -= take
                need -= take
                used.append({"id":batch.batch_id,"food_code":batch.food_code,
                             "food":batch.food,"unit":batch.unit,"quantity":take,
                             "remaining_days_at_start":batch.remaining_days-state.day})
            if need == 0:
                break
        if need:
            bought.append({"food_code":ing.food_code,"unit":ing.unit,"quantity":need})
    # 正剩餘天數的庫存才會進入 State；日末剩餘變成 0 的批次立即歸零。
    # 剛好最後一天的食材可在當日起始使用；未用的單位只計浪費一次。
    next_day = state.day + 1
    for i,batch in enumerate(problem.batches):
        if qty[i] and batch.remaining_days <= next_day:
            waste.append({"id":batch.batch_id,"food_code":batch.food_code,
                          "food":batch.food,"unit":batch.unit,"quantity":qty[i]})
            qty[i] = 0
    pc = sum(x["quantity"]*problem.cost_factors.get(x["food_code"],1) for x in bought)*problem.config.purchase_weight
    wc = sum(x["quantity"]*problem.cost_factors.get(x["food_code"],1) for x in waste)*problem.config.waste_weight
    return (State(next_day,tuple(qty),state.chosen | frozenset([recipe.recipe_id])),
            Step(next_day,recipe,tuple(used),tuple(bought),tuple(waste),pc,wc))


def h1_unavoidable_waste(problem,state):
    """H1（可採納下界）：對各食材及截止日估計無法挽救的單位數。

    到截止日 d 之前，最多可選 d-state.day 道不同食譜。忽略其他限制後，
    取該食材需求量最高的幾道食譜，其需求總和為可使用量的上界。
    該日以前到期的庫存若仍高於此上界，差額必然浪費。
    同一食材各截止日取最大差額（不重複加總）；各食材的差額乘其單位成本點數後再加總。
    完全沒有食譜使用的食材是可使用量上界為 0 的特例。
    """
    if state.day == problem.config.days:
        return 0
    demand = {}
    for recipe in available_recipes(problem,state):
        for ing in recipe.ingredients:
            demand.setdefault(ing.key,[]).append(ing.quantity)
    for amounts in demand.values():
        amounts.sort(reverse=True)
    expiring = {}
    for b,q in zip(problem.batches,state.quantities):
        if q and b.remaining_days <= problem.config.days:
            expiring.setdefault(b.key,[]).append((b.remaining_days,q))
    unavoidable = 0
    for key,batches in expiring.items():
        lower = 0
        for deadline in sorted({d for d,_ in batches}):
            expiring_qty = sum(q for d,q in batches if d <= deadline)
            capacity = sum(demand.get(key,[])[:deadline-state.day])
            lower = max(lower,expiring_qty-capacity)
        unavoidable += lower*problem.cost_factors.get(key[0],1)
    return problem.config.waste_weight * unavoidable


def h2_urgency(problem,state):
    """H2：下一天料理前仍剩 1 天的未使用庫存量，乘單位點數與浪費權重。
    整數日模型中剩餘 <1 的批次已在日末移除，故用 1 天表示最後使用日。
    可能高估，僅用於 Greedy，不用於 A*；不保證貪婪一定較省。
    """
    if state.day == problem.config.days:
        return 0
    return problem.config.waste_weight * sum(
        q*problem.cost_factors.get(b.food_code,1) for b,q in zip(problem.batches,state.quantities)
        if b.remaining_days-state.day == 1)


def h3_min_next_purchase(problem,state):
    """H3（下界）：任何可行下一道菜至少需要的補買成本；只計下一步。"""
    if state.day == problem.config.days or not problem.config.allow_purchase:
        return 0
    missing = [missing_quantities(problem,state,r) for r in available_recipes(problem,state)]
    return min(missing,default=0) * problem.config.purchase_weight


def heuristic_parts(problem,state):
    """計算 H1 浪費下界、H2 急迫度及 H3 最低補買成本。"""
    return (h1_unavoidable_waste(problem,state),h2_urgency(problem,state),
            h3_min_next_purchase(problem,state))


def priority(problem,node,algorithm):
    """依 UCS、A* 或 Greedy 的定義回傳開放集合排序值。"""
    if algorithm in ("UCS","A* (h=0)"):
        return node.g
    if algorithm == "A*":
        return node.g+h1_unavoidable_waste(problem,node.state)+h3_min_next_purchase(problem,node.state)
    if algorithm == "Greedy Best-First":
        return sum(heuristic_parts(problem,node.state))
    raise ValueError(f"未知演算法 {algorithm}")


def expand(problem,node):
    """遍歷可用食譜並套用狀態轉移，產生合法後繼及累積成本。"""
    for recipe in available_recipes(problem,node.state):
        next_state = transition(problem,node.state,recipe)
        if next_state is None:
            continue
        state,step = next_state
        yield Node(state,node.g+step.purchase_cost+step.waste_cost,node.steps+(step,))


def search(problem,algorithm):
    """四種演算法共同使用相同的狀態、轉移、成本與目標。"""
    start = perf_counter()
    root = Node(problem.initial_state(),0,())
    expanded = generated = goals = 0
    best = None
    if len(problem.recipes) < problem.config.days:
        return SearchResult(algorithm,None,0,0,0,(perf_counter()-start)*1000)
    if algorithm == "BFS":
        queue = deque([root])
        # 完整列舉深度為 days 的可行葉節點，不取遇到的第一個解。
        while queue:
            node = queue.popleft()
            if node.state.day == problem.config.days:
                goals += 1
                if best is None or node.g < best.g:
                    best = node
                continue
            expanded += 1
            for child in expand(problem,node):
                generated += 1
                queue.append(child)
    else:
        serial = count()
        heap = [(priority(problem,root,algorithm),next(serial),root)]
        # day + 庫存批次數量 + 已選食譜集合足以決定後續；保留較低 g 的路徑。
        # 新路徑更低成本時重新入 heap（reopen），pop 時跳過已過時的高 g。
        best_g = {root.state:0}
        while heap:
            _,_,node = heappop(heap)
            if node.g != best_g[node.state]:
                continue
            if node.state.day == problem.config.days:
                goals += 1
                best = node
                break
            expanded += 1
            for child in expand(problem,node):
                generated += 1
                if child.g < best_g.get(child.state,float("inf")):
                    best_g[child.state] = child.g
                    heappush(heap,(priority(problem,child,algorithm),next(serial),child))
    return SearchResult(algorithm,best,expanded,generated,goals,(perf_counter()-start)*1000)


def result_dict(problem,result):
    """將搜尋節點、菜單、庫存、各項成本及演算法統計轉換成 JSON 資料。"""
    out = {"algorithm":result.algorithm,"status":"ok" if result.node else "no_solution",
           "expanded_nodes":result.expanded,"generated_nodes":result.generated,
           "goal_nodes":result.goals,"elapsed_ms":round(result.time_ms,3)}
    if result.node is None:
        return {**out,"total_cost":None,"purchase_cost":None,"waste_cost":None,
                "menu":[],"remaining_inventory":[]}
    node = result.node
    plan = []
    for s in node.steps:
        plan.append({"day":s.day,"recipe_id":s.recipe.recipe_id,"name":s.recipe.name,
                     "used":list(s.used),"purchased":list(s.purchased),"wasted":list(s.wasted),
                     "purchase_cost":s.purchase_cost,"waste_cost":s.waste_cost,
                     "source_url":s.recipe.source_url,"planning_note":s.recipe.planning_note})
    remaining = [{"id":b.batch_id,"food_code":b.food_code,"food":b.food,"unit":b.unit,
                  "quantity":q,"remaining_days":b.remaining_days-node.state.day}
                 for b,q in zip(problem.batches,node.state.quantities) if q]
    return {**out,"total_cost":node.g,
            "purchase_cost":sum(s.purchase_cost for s in node.steps),
            "waste_cost":sum(s.waste_cost for s in node.steps),
            "menu":plan,"remaining_inventory":remaining}


def compare(problem):
    """以同一問題比較五個設定，區分找到最佳基準解、無解及結果不一致。"""
    names = ["A*","Greedy Best-First","BFS","UCS","A* (h=0)"]
    results = [result_dict(problem,search(problem,name)) for name in names]
    costs = {r["algorithm"]:r["total_cost"] for r in results}
    # 比較基準結論；若皆無解，不應宣稱已找到最佳成本。
    optimal_agreement = costs["A*"] is not None and costs["A*"] == costs["UCS"] == costs["BFS"] == costs["A* (h=0)"]
    no_solution = all(r["status"] == "no_solution" for r in results)
    comparison_status = "no_solution" if no_solution else (
        "optimal_agreement" if optimal_agreement and costs["A*"] is not None else "inconsistent")
    initial = problem.initial_state()
    h1,h2,h3 = heuristic_parts(problem,initial)
    return {"as_of":problem.as_of,"notice":NOTICE,"data_note":problem.data_note,
            "config":{"days":problem.config.days,"purchase_weight":problem.config.purchase_weight,
                      "waste_weight":problem.config.waste_weight,"allow_purchase":problem.config.allow_purchase,
                      "avoid_allergens":sorted(problem.config.avoid_allergens),
                      "required_tags":sorted(problem.config.required_tags),
                      "excluded_food_codes":sorted(problem.config.excluded_food_codes)},
            "eligible_recipe_count":len(problem.recipes),"eligible_batch_count":len(problem.batches),
            "initial_heuristics":{"H1":h1,"H2":h2,"H3":h3},
            "excluded_inventory":list(problem.excluded_inventory),
            "excluded_recipes":list(problem.excluded_recipes),
            "results":results,"optimal_baseline_agreement":optimal_agreement,
            "comparison_status": comparison_status}


def food_qty(rows):
    """格式化批次食材及數量為報告文字。"""
    if not rows:
        return "無"
    return "、".join(f'{x.get("food",x["food_code"])} {x["quantity"]}{x["unit"]}'
                    + (f'({x["id"]})' if "id" in x else "") for x in rows)


def format_report(report):
    """輸出啟發值、演算法比較、各天菜單、使用與補買及浪費明細。"""
    c = report["config"]
    lines = ["========== 食在不浪費：Searching 菜單規劃 ==========",
             f'推論日期：{report["as_of"]}｜規劃 {c["days"]} 天，每天一道、不重複',
             report["notice"],report["data_note"],
             f'可用庫存批次：{report["eligible_batch_count"]}；符合條件食譜：{report["eligible_recipe_count"]}',
             f'補買權重={c["purchase_weight"]}；浪費權重={c["waste_weight"]}；允許補買={c["allow_purchase"]}',
             f'排除過敏原標籤：{c["avoid_allergens"]}；需要飲食標籤：{c["required_tags"]}；排除食材：{c["excluded_food_codes"]}',
             f'初始 Heuristic：H1={report["initial_heuristics"]["H1"]}；H2={report["initial_heuristics"]["H2"]}；H3={report["initial_heuristics"]["H3"]}',
             "H1：規劃期截止日前最多能使用的數量仍不足時，計入必然浪費下界；H3：下一步最低補買成本（A* 使用 H1+H3）",
             "H2：最後可用日未使用庫存量的急迫度；僅 Greedy 使用",
             ""]
    for x in report["excluded_inventory"]:
        lines.append(f'排除庫存 {x["id"]} {x["food"]} {x["quantity"]}{x["unit"]}：{x["reason"]}')
    for x in report["excluded_recipes"]:
        lines.append(f'排除食譜 {x["recipe_id"]} {x["name"]}：{x["reason"]}')
    lines += ["", "========== 四種搜尋演算法比較（另含 h=0 驗證） ==========",
              "演算法                 總成本(點)  補買(點)  浪費(點)  展開   產生   目標   毫秒"]
    for r in report["results"]:
        numbers = ["無解" if r[k] is None else str(r[k]) for k in ("total_cost","purchase_cost","waste_cost")]
        lines.append(f'{r["algorithm"]:<22}{numbers[0]:>6}{numbers[1]:>7}{numbers[2]:>7}'
                     f'{r["expanded_nodes"]:>7}{r["generated_nodes"]:>7}{r["goal_nodes"]:>7}{r["elapsed_ms"]:>10.3f}')
    status_label = {"optimal_agreement":"PASS：最佳成本基準一致", "no_solution":"無解：所有演算法皆無可行菜單", "inconsistent":"FAIL：基準不一致"}
    lines.append(status_label[report["comparison_status"]])
    lines += ["展開 = 產生後繼的非目標節點；產生 = 合法後繼（含之後被去重者）；目標 = 已檢查的目標節點。",
              "BFS 完整枚舉所有可行三天菜單再取最低成本；Greedy 不保證最小成本。",
              "", "========== 各演算法菜單與成本明細 =========="]
    for r in report["results"]:
        lines.append(f'[{r["algorithm"]}]')
        if r["status"] != "ok":
            lines.append("  無可行菜單：請確認食譜數、飲食條件、單位、已知庫存或補買設定。")
            continue
        for day in r["menu"]:
            lines += [f'  第 {day["day"]} 天：{day["recipe_id"]} {day["name"]}',
                      f'    使用庫存：{food_qty(day["used"])}',
                      f'    補買：{food_qty(day["purchased"])}（成本 {day["purchase_cost"]}）',
                      f'    日末浪費：{food_qty(day["wasted"])}（成本 {day["waste_cost"]}）']
        lines.append(f'  未到估算期限的剩餘庫存：{food_qty(r["remaining_inventory"])}')
        lines.append(f'  最終成本：{r["purchase_cost"]} + {r["waste_cost"]} = {r["total_cost"]}')
        lines.append("")
    return "\n".join(lines)+"\n"


def main():
    """讀取命令列路徑、建立搜尋問題並輸出比較 JSON 和文字報告。"""
    p=argparse.ArgumentParser(description="食在不浪費：A*、Greedy Best-First、BFS、UCS")
    p.add_argument("--reasoning",type=Path,default=ROOT/"output/search_demo_reasoning/reasoning_result.json",
                   help="第一階段推論 JSON（預設使用 10 批次示範輸出）")
    p.add_argument("--recipes",type=Path,default=ROOT/"input/recipes.json")
    p.add_argument("--config",type=Path,default=ROOT/"input/search_config.json")
    p.add_argument("--output-dir",type=Path,default=ROOT/"output")
    args=p.parse_args()
    try:
        problem=build_problem(load_json(args.reasoning),load_json(args.recipes),load_json(args.config))
        report=compare(problem)
        text=format_report(report)
        args.output_dir.mkdir(parents=True,exist_ok=True)
        (args.output_dir/"search_comparison.txt").write_text(text,encoding="utf-8")
        (args.output_dir/"search_comparison.json").write_text(
            json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(text,end="")
        if report["comparison_status"] == "inconsistent":
            p.exit(2,"驗證失敗：A* 與基準成本不一致，請檢查演算法。\n")
    except (OSError,ValueError,TypeError,KeyError) as exc:
        p.exit(1,f"資料或設定錯誤：{exc}\n")


if __name__ == "__main__":
    main()

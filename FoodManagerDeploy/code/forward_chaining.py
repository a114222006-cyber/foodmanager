#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@date: 2026/12/12
@project: AI2026F - 食在不浪費 / Phase 1

Problem:
    從獨立 Knowledge Bank 推論食材保存期限、剩餘天數與同格相容性。
Interface:
    input : input/rules.json、input/inventory.json
    output: output/reasoning_result.txt、output/reasoning_result.json
Strategy:
    Production System / Forward Chaining:
    Match → Conflict Set → Resolve → Fire → 更新 Working Memory → 重新 Match。
    不在 Python 寫死 R1～R16 的食材與期限；專家知識由 JSON 提供。
    未能推論時回報資料不足，不猜測保存期限。
@updated: 2026/12/28（補充程式文件與註解）
"""
import argparse
from copy import deepcopy
from datetime import date
from itertools import permutations
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORAGE = {"refrigerated": "refrigerated", "冷藏": "refrigerated",
           "frozen": "frozen", "冷凍": "frozen",
           "room": "room", "室溫": "room"}
FORM = {"新鮮完整": "fresh_whole", "帶殼生蛋": "raw_shell",
        "水煮蛋": "hard_boiled", "全熟水煮蛋": "hard_boiled",
        "生絞肉": "raw_ground", "整塊生肉": "raw_cut", "熟成中": "ripening",
        "已切開／削皮的新鮮蔬果": "fresh_cut",
        "完整已熟成番茄（未切）": "ripe_tomato_whole"}
COMPARTMENT_STORAGE = {"冷藏": "refrigerated", "蔬菜層": "refrigerated",
                       "水果層": "refrigerated", "冷凍": "frozen",
                       "室溫櫥櫃": "room"}
STORAGE_NAMES = {"refrigerated": "冷藏", "frozen": "冷凍", "room": "室溫"}
NOTICE = ("課堂規劃估算，不是食品安全或可食性判定。來源建議須符合保存條件；"
          "應優先遵循商品標示及實際食品安全指引。冷凍天數僅表示品質估算。")


def load_json(path):
    """讀取外部規則庫或庫存 JSON，保留 UTF-8 中文內容。"""
    with Path(path).open(encoding="utf-8-sig") as f:
        return json.load(f)


def load_bank(path):
    """讀取獨立規則庫並檢查必要欄位；不將專家知識寫進引擎。"""
    bank = load_json(path)
    rules = bank["rules"]
    source_ids = set(bank["sources"])
    ids = [r["rule_id"] for r in rules]
    if not rules or len(ids) != len(set(ids)):
        raise ValueError("規則庫為空或規則編號重複")
    for r in rules:
        if not r["source_id"] or not set(r["source_id"]) <= source_ids:
            raise ValueError(f'{r["rule_id"]} 缺少有效的來源')
        if r["conditions"]["scope"] not in {"item", "pair"}:
            raise ValueError("未知的比對範圍")
        if r["conclusion"]["action"] not in {"set_shelf_life", "add_warning"}:
            raise ValueError("未知的規則動作")
    return bank


def build_working_memory(inventory, bank):
    """轉換輸入事實；不信任由使用者直接傳入的推論結果。"""
    aliases = {}
    for code, names in bank["food_aliases"].items():
        for name in [code, *names]:
            aliases[name.casefold()] = code
    as_of = date.fromisoformat(inventory["as_of"])
    items = inventory["items"]
    if not isinstance(items, list):
        raise ValueError("items 必須是清單")
    memory = {}
    for raw in items:
        item_id = str(raw["id"]).strip()
        if not item_id or item_id in memory:
            raise ValueError("食材 id 必須有值且不重複")
        name = str(raw["food"]).strip()
        if not name:
            raise ValueError(f"{item_id} 缺少食材名稱")
        food_code = aliases.get(name.casefold(), name.casefold())
        form_input = raw.get("form", "unknown")
        form = FORM.get(form_input, form_input)
        storage = STORAGE.get(raw.get("storage"))
        if storage is None:
            raise ValueError(f"{item_id} 儲存位置須為 refrigerated、frozen 或 room")
        compartment = str(raw.get("compartment", "")).strip()
        expected = COMPARTMENT_STORAGE.get(compartment)
        if expected and expected != storage:
            raise ValueError(f"{item_id} 儲存位置與存放格不一致")
        temp = raw.get("temperature_c")
        if temp is not None and (type(temp) not in (int, float) or not math.isfinite(temp)):
            raise ValueError(f"{item_id} temperature_c 必須為數值或 null")
        proper = raw.get("proper_storage")
        if proper is not None and type(proper) is not bool:
            raise ValueError(f"{item_id} proper_storage 必須為 true、false 或 null")
        stored_on = raw.get("stored_on")
        stored_days = raw.get("stored_days")
        if stored_on is not None:
            calculated = (as_of - date.fromisoformat(stored_on)).days
            if stored_days is not None and stored_days != calculated:
                raise ValueError(f"{item_id} 日期與已放天數不一致")
            stored_days = calculated
        if stored_days is not None and (type(stored_days) is not int or stored_days < 0):
            raise ValueError(f"{item_id} 已放天數必須是非負整數")
        quantity = raw.get("quantity", 1)
        if type(quantity) is not int or quantity <= 0:
            raise ValueError(f"{item_id} quantity 必須為正整數")
        memory[item_id] = {
            "id": item_id, "food": name, "food_code": food_code,
            "form": form, "quantity": quantity, "unit": raw.get("unit", "份"),
            "storage": storage, "compartment": compartment,
            "temperature_c": temp, "proper_storage": proper,
            "stored_on": stored_on, "stored_days": stored_days,
            "shelf_life_days": None, "remaining_days": None,
            "estimate_type": None, "shelf_rule": None,
            "warnings": [], "compatibility_priority": False
        }
    return memory


def predicate_matches(predicate, facts):
    """通用條件比對：AND / OR / eq / in / lte / gte。"""
    if "all" in predicate:
        return all(predicate_matches(p, facts) for p in predicate["all"])
    if "any" in predicate:
        return any(predicate_matches(p, facts) for p in predicate["any"])
    actual = facts.get(predicate["field"])
    expected = predicate["value"]
    op = predicate["op"]
    if actual is None:
        return False
    if op == "eq":
        return actual == expected and (type(expected) is not bool or type(actual) is bool)
    if op == "in":
        return actual in expected
    if op in {"lte", "gte"}:
        if type(actual) not in (int, float):
            return False
        return actual <= expected if op == "lte" else actual >= expected
    raise ValueError(f"不支援的比對運算子：{op}")


def matched_evidence(predicate, facts):
    """僅列出成立的 IF 條件與實際事實，供 Fire Log 稽核。"""
    if "all" in predicate or "any" in predicate:
        group = predicate.get("all", predicate.get("any", []))
        return [e for p in group if predicate_matches(p, facts)
                for e in matched_evidence(p, facts)]
    return [{"field": predicate["field"], "actual": facts[predicate["field"]],
             "op": predicate["op"], "expected": predicate["value"]}]


def match_rule(rule, memory):
    """由 Working Memory 找出規則所符合的每個單一批次或同格配對。"""
    cond = rule["conditions"]
    if cond["scope"] == "item":
        predicate = {"all": cond["all"]} if "all" in cond else {"any": cond["any"]}
        for item_id, item in sorted(memory.items()):
            if predicate_matches(predicate, item):
                yield (item_id,), {item_id: matched_evidence(predicate, item)}
        return
    for left_id, right_id in permutations(sorted(memory), 2):
        left, right = memory[left_id], memory[right_id]
        if cond.get("same_compartment"):
            if (not left["compartment"] or
                left["storage"] != right["storage"] or
                left["compartment"] != right["compartment"]):
                continue
        if predicate_matches(cond["left"], left) and predicate_matches(cond["right"], right):
            yield (left_id, right_id), {
                left_id: matched_evidence(cond["left"], left),
                right_id: matched_evidence(cond["right"], right),
                "same_compartment": left["compartment"] if cond.get("same_compartment") else None
            }


def build_conflict_set(rules, memory, fired):
    """Match 所有規則；同一規則與食材批次組合最多觸發一次。"""
    conflict = {}
    for rule in rules:
        for targets, evidence in match_rule(rule, memory):
            key = (rule["rule_id"], tuple(sorted(targets)))
            if key not in fired and key not in conflict:
                conflict[key] = (rule, targets, evidence, key)
    return list(conflict.values())


def resolve_conflict(conflict):
    """先期限規則，後相容性規則；同類依規則數字及批次 id 排序。"""
    def rule_order(candidate):
        """依規則優先序、編號及批次決定確定性的衝突解決排序。"""
        rid = candidate[0]["rule_id"]
        return (candidate[0]["priority"], int(rid[1:]), candidate[1])
    return min(conflict, key=rule_order)


def execute_then(rule, targets, memory):
    """通用動作執行器：結論欄位控制動作，不寫死任何 R 編號。"""
    result = rule["conclusion"]
    if result["action"] == "set_shelf_life":
        item = memory[targets[0]]
        days = result["shelf_life_days"]
        if item["shelf_rule"] is not None:
            raise ValueError(f'{item["id"]} 命中互斥期限規則，請檢查 Knowledge Bank')
        item["shelf_life_days"] = days
        item["estimate_type"] = result["estimate_type"]
        item["shelf_rule"] = rule["rule_id"]
        age = item["stored_days"]
        item["remaining_days"] = days - age if age is not None else None
        return {**result, "stored_days": age, "remaining_days": item["remaining_days"]}
    if result["action"] == "add_warning":
        left, right = (memory[i] for i in targets)
        warning = {
            "rule_id": rule["rule_id"], "type": result["warning_type"],
            "targets": list(targets), "compartment": left["compartment"],
            "message": f'{left["food"]} 與 {right["food"]}：{result["message"]}'
        }
        left["warnings"].append(deepcopy(warning))
        right["warnings"].append(deepcopy(warning))
        if result["priority_use_right"]:
            right["compatibility_priority"] = True
        return warning
    raise ValueError("未知動作")


def goal_reached(memory, conflict_set):
    """所有剩餘天數均推得，且無等待處理的相容性／其他規則。"""
    return bool(memory) and all(x["remaining_days"] is not None for x in memory.values()) and not conflict_set


def planning_status(item):
    """系統參數，不屬於專家規則；只在推論後計算。"""
    days = item["remaining_days"]
    if days is None:
        return "資料不足／無法推論", False
    if days <= 0:
        return "已達或超過估算期限；不得依本估算判斷可食", False
    if days < 3:
        return "即期規劃提醒", True
    if item["compatibility_priority"]:
        return "相容性優先規劃提醒", True
    return "未達系統即期門檻", False


def infer(inventory, bank):
    """Production System 主迴圈（每次只 Fire 一個規則，然後重新 Match）。"""
    memory = build_working_memory(inventory, bank)
    fired = set()
    log = []
    match_rounds = 0
    while True:
        conflict = build_conflict_set(bank["rules"], memory, fired)
        match_rounds += 1
        if goal_reached(memory, conflict):
            stop_reason = "goal_reached"
            break
        if not conflict:
            stop_reason = "no_rules_left"
            break
        rule, targets, evidence, key = resolve_conflict(conflict)
        before = {i: deepcopy(memory[i]) for i in targets}
        conclusion = execute_then(rule, targets, memory)
        after = {i: deepcopy(memory[i]) for i in targets}
        fired.add(key)
        log.append({
            "step": len(log) + 1, "rule_id": rule["rule_id"],
            "category": rule["category"], "target": list(targets),
            "matched_facts": evidence, "conclusion": conclusion,
            "before": before, "after": after,
            "source_id": rule["source_id"], "source_note": rule["source_note"],
            "sources": [{"id": i, **bank["sources"][i]} for i in rule["source_id"]]
        })
    for item in memory.values():
        item["status"], item["planning_priority"] = planning_status(item)
    return {
        "as_of": inventory["as_of"], "notice": NOTICE,
        "stop_reason": stop_reason, "match_rounds": match_rounds,
        "rules_in_bank": len(bank["rules"]), "fire_count": len(log),
        "fire_log": log, "items": list(memory.values()),
        "unresolved_ids": [i for i, x in memory.items() if x["remaining_days"] is None],
        "system_parameters": {"near_expiry_days_lt": 3, "urgent_days_lt": 1}
    }


def brief_state(snapshot):
    """文字報表顯示重點；JSON 另保留每個批次完整的前後狀態。"""
    def value(v):
        """格式化推論前後的欄位值；未知時使用明確標示。"""
        return "未知" if v is None else str(v)
    return "；".join(
        f'{item["food"]}（{key}）：期限={value(item["shelf_life_days"])}，'
        f'剩餘={value(item["remaining_days"])}，警示數={len(item["warnings"])}，'
        f'相容性優先={item["compatibility_priority"]}'
        for key, item in snapshot.items())


def brief_evidence(step):
    """將匹配事實整理成可閱讀的規則觸發依據。"""
    field_names = {"food_code": "食材分類", "form": "效期推論細項", "storage": "儲存位置",
                   "proper_storage": "保存條件確認", "temperature_c": "溫度°C"}
    parts = []
    for key, evidence in step["matched_facts"].items():
        if key == "same_compartment":
            parts.append(f"同一存放格={evidence}")
            continue
        parts.append(step["before"][key]["food"] + "（" + "、".join(
            f'{field_names.get(e["field"], e["field"])}={STORAGE_NAMES.get(e["actual"], e["actual"]) if isinstance(e["actual"], str) else e["actual"]}'
            for e in evidence) + "）")
    return "；".join(parts)


def format_report(result):
    """依 Fire 的實際時間順序輸出，不將未觸發的規則混入紀錄。"""
    lines = [
        "========== 食在不浪費：Production System ==========",
        f'推論日期：{result["as_of"]}',
        result["notice"],
        f'Knowledge Bank：{result["rules_in_bank"]} 條規則',
        f'Match 回合：{result["match_rounds"]}；Fire 次數：{result["fire_count"]}',
        "", "========== Fire Log（依實際觸發順序） =========="
    ]
    for step in result["fire_log"]:
        names = "、".join(step["before"][i]["food"] for i in step["target"])
        lines.extend([f'Step {step["step"]}：Fire {step["rule_id"]}（{names}）',
                      f'  匹配事實：{brief_evidence(step)}',
                      f'  執行前：{brief_state(step["before"])}',
                      f'  THEN：{json.dumps(step["conclusion"], ensure_ascii=False)}',
                      f'  執行後：{brief_state(step["after"])}',
                      f'  來源說明：{step["source_note"]}'])
        for source in step["sources"]:
            lines.append(f'  [{source["id"]}] {source["title"]}：{source["url"]}')
        lines.append("")
    if not result["fire_log"]:
        lines.extend(["沒有規則被觸發。", ""])
    lines.append("========== 最終 Working Memory ==========")
    for item in result["items"]:
        shelf = item["shelf_life_days"]
        remaining = item["remaining_days"]
        shelf_text = str(shelf) + " 天" if shelf is not None else "未知"
        rem_text = str(remaining) + " 天" if remaining is not None else "未知"
        lines.extend([
            f'{item["id"]} {item["food"]}｜{item["quantity"]}{item["unit"]}｜'
            f'{STORAGE_NAMES[item["storage"]]}／{item["compartment"] or "未填存放格"}',
            f'  保存估算：{shelf_text}；已放：{item["stored_days"]} 天；剩餘：{rem_text}',
            f'  狀態：{item["status"]}；相容性優先標記：{item["compatibility_priority"]}'
        ])
        for warning in item["warnings"]:
            lines.append(f'  [{warning["rule_id"]}] {warning["message"]}')
        if remaining is None:
            lines.append("  無法推論：請檢查食材種類、加工狀態、日期、儲存位置、溫度及保存條件；也可能無對應規則。")
    if result["stop_reason"] == "goal_reached":
        lines.append("結束原因：目標已達成，所有可觸發規則均已處理。")
    else:
        lines.append("結束原因：Conflict Set 為空；部分目標資料不足／無法推論。")
    lines.append("========== 推論結束 ==========")
    return "\n".join(lines) + "\n"


def main():
    """讀取命令列的知識庫及庫存，執行推論並輸出 JSON 和 Fire Log。"""
    parser = argparse.ArgumentParser(description="食在不浪費：Production System 前向推理")
    parser.add_argument("--rules", type=Path, default=ROOT / "input/rules.json")
    parser.add_argument("--inventory", type=Path, default=ROOT / "input/inventory.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output")
    args = parser.parse_args()
    try:
        result = infer(load_json(args.inventory), load_bank(args.rules))
        report = format_report(result)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"輸入或規則庫錯誤：{exc}\n")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "reasoning_result.txt").write_text(report, encoding="utf-8")
    (args.output_dir / "reasoning_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(report, end="")


if __name__ == "__main__":
    main()

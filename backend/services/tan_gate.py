# -*- coding: utf-8 -*-
"""联读门闩 · 皮革鞣制台（leathertan-13：离厂封存血缘同源联查）。"""
from __future__ import annotations
from typing import Any
from db import connect


def _packs() -> dict[str, list[dict[str, Any]]]:
    with connect() as conn:
        packs = {
        "hides": conn.execute("SELECT * FROM raw_hide ORDER BY id DESC LIMIT 8").fetchall(),
        "limes": conn.execute("SELECT * FROM lime_unhair ORDER BY id DESC LIMIT 8").fetchall(),
        "pickles": conn.execute("SELECT * FROM pickle_bath ORDER BY id DESC LIMIT 8").fetchall(),
        "drums": conn.execute("SELECT * FROM tan_drum ORDER BY id DESC LIMIT 8").fetchall(),
        "neuts": conn.execute("SELECT * FROM neutral_retan ORDER BY id DESC LIMIT 8").fetchall(),
        "dyes": conn.execute("SELECT * FROM dye_fatliquor ORDER BY id DESC LIMIT 8").fetchall(),
        "dries": conn.execute("SELECT * FROM dry_set ORDER BY id DESC LIMIT 8").fetchall(),
        "certs": conn.execute("SELECT * FROM tan_cert ORDER BY id DESC LIMIT 8").fetchall(),
        }
    return {k: [dict(r) for r in rows] for k, rows in packs.items()}


def snapshot(ref: str = "") -> dict[str, Any]:
    out = _packs()
    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    from services.rules import rules_bundle
    result: dict[str, Any] = {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "readiness": {
            "summary_zh": "联读齐套概览（leathertan-13 已接离厂封存血缘同源联查）",
            "checks": checks,
        },
    }
    # leathertan-13：离厂册与跨表血缘集合走 ship_ledger 唯一同源层
    try:
        from services import ship_ledger
        result["ship_book"] = ship_ledger.list_book(50)
        if ref:
            bl = ship_ledger.bloodline(ref)
            result["bloodline"] = bl
            if bl.get("sealed"):
                checks.append({
                    "title": "ship_seal",
                    "ok": True,
                    "detail": f"离厂封存命中 {bl['shipment']['ship_no']} · 血缘集合 {sum(len(v) for v in bl['rows'].values())} 行 · 教练轨不混入",
                })
                result["readiness"]["checks"] = checks
    except Exception as e:  # 总闸联读不应因领域层异常拖垮基础概览
        result["ship_lookup_error"] = str(e)
    return result


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试硫", "试排", "试压", "试灰", "试酸", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    # 离厂封存/教练旁路的仓管勾检提示
    try:
        from services import ship_ledger, coach_svc
        for ship in ship_ledger.list_book(50):
            items.append({
                "kind": "离厂封存",
                "ref": ship["ship_no"],
                "text": f"已烙{ship['status']}（戳={ship['stamp']}）：{ship['seal_reason']}",
            })
        for pkg in coach_svc.list_packages(50):
            if pkg.get("state") in {"意向", "入册"}:
                items.append({
                    "kind": "教练练习旁路",
                    "ref": pkg["coach_badge"],
                    "text": f"意图包 {pkg['intent_no']} 状态 {pkg['state']} v{pkg['version']}，"
                            "仅入旁路账册/归档层，不蹭现行读轨",
                })
    except Exception:
        pass
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '皮革鞣制台', "triage": t, "chain": '生皮点收 → 浸灰脱毛 → 软化浸酸 → 鞣制转鼓 → 中和复鞣 → 染色加脂 → 干燥定型 → 出厂鞣制签', "rules": rules_bundle()}

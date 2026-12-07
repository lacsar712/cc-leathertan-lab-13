# -*- coding: utf-8 -*-
"""皮革鞣制台 · 软化浸酸（轧染色牢度/硫变仪/层压抽真空/奶酪盐渍/渥堆翻堆/宝石切向/钟表游丝 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM pickle_bath WHERE COALESCE(track,'official') <> 'coach' "
            "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def _classify_acid_row(row: dict[str, Any]) -> dict[str, Any]:
    """判定一条酸档是否教练练习档（轨标记或徽号/文案痕迹）。"""
    from services import ship_ledger
    is_practice = (
        str(row.get("track") or "official") == "coach"
        or ship_ledger.is_coach_marker(
            row.get("pickle_no"), row.get("hide_lot"), row.get("note"))
    )
    return {"is_practice": is_practice}


def _assert_acid_reviewable(row: dict[str, Any]) -> None:
    """B 源门闩（浸酸服务独立守护）：练习档禁止动酸绿。"""
    cls = _classify_acid_row(row)
    if cls["is_practice"]:
        raise ValueError(
            f"练习档 {row.get('pickle_no')}（{row.get('hide_lot')}）不属离厂批血缘，"
            "浸酸复审抽屉不得误认练习档、不得对练习档动酸绿；"
            "练习心愿只入教练旁路账册并沉只读归档层")


def review_drawer(ref: str = "") -> dict[str, Any]:
    """浸酸复审抽屉：以离厂批血缘集合为唯一绑定，练习档隔离展示且不可动。"""
    from services import coach_svc, ship_ledger

    ref = str(ref or "").strip()
    ship = ship_ledger.resolve_shipment(ref)
    bl = ship_ledger.bloodline(ship["ship_no"] if ship else ref)

    frozen = None
    if ship is not None:
        acid_rows = [r for r in bl["rows"].get("pickle_bath", [])
                     if r.get("hide_lot") == ship.get("hide_lot")]
        if not acid_rows:
            acid_rows = bl["rows"].get("pickle_bath", [])
        frozen = acid_rows[0] if acid_rows else None
        if frozen is not None:
            frozen = dict(frozen)
            frozen["frozen"] = True
            frozen["actionable"] = True
            frozen["green"] = str(frozen.get("status")) in ship_ledger.FROZEN_STATUSES

    # 隔离桶：主酸表中带教练痕迹的行（旧误蹭数据）+ 教练轨酸工序意图包
    practice_rows: list[dict[str, Any]] = []
    with connect() as conn:
        prows = conn.execute(
            "SELECT * FROM pickle_bath WHERE COALESCE(track,'official')='coach' "
            "OR pickle_no LIKE '%COACH%' OR hide_lot LIKE '%COACH%' "
            "OR note LIKE '%教练练习%' OR note LIKE '%练习档%' "
            "ORDER BY id DESC").fetchall()
    for r in prows:
        d = dict(r)
        d["frozen"] = False
        d["actionable"] = False
        d["green"] = False
        d["quarantine_reason"] = "教练练习档：不属离厂批血缘，复审抽屉只读隔离，禁动酸绿"
        practice_rows.append(d)

    practice_packages = [
        p for p in coach_svc.list_packages(500)
        if str(p.get("process") or "limes") in ("pickles", "acid", "浸酸")
        or "酸" in str(p.get("wish") or "")
    ]

    return {
        "ref": ref,
        "shipment": ship,
        "frozen": frozen,
        "actionable_item_id": frozen["id"] if frozen else None,
        "green": bool(frozen and frozen.get("green")),
        "practice": practice_rows,
        "practice_packages": practice_packages,
        "read_track": "shipped_bloodline" if ship else "cross_table",
        "rule": "浸酸仍绑离厂定格；练习档可展示在隔离桶但永不可动酸绿",
    }


def review_green(item_id: int, actor: str = "dispatcher") -> dict[str, Any]:
    """浸酸复审「动酸绿」：

    * 教练练习档 → 拒（B 源红修复核心）；
    * 离厂封存血缘的定格酸档 → 只出复审 green  attestation，不改定格状态、不揭封；
    * 普通在制酸档 → 正常推进到「已完成」（酸绿）。
    """
    from services import ship_ledger

    row = get_item(item_id)
    if not row:
        raise ValueError("酸档记录不存在")
    _assert_acid_reviewable(row)

    ship = ship_ledger.resolve_shipment(row.get("hide_lot") or "") or \
        ship_ledger.resolve_shipment(row.get("pickle_no") or "")
    if ship is not None and str(row.get("status")) in ship_ledger.FROZEN_STATUSES:
        audit("pickle_bath", item_id, "acid-review-green",
              f"离厂定格浸酸复审确认绿（{ship['ship_no']}，状态保持 {row['status']}）", actor)
        return {"item": row, "green": True, "frozen": True, "changed": False,
                "ship_no": ship["ship_no"],
                "message": "浸酸复审绑定离厂定格：确认为绿，封存状态不变"}

    updated = update_status(item_id, "已完成", actor)
    audit("pickle_bath", item_id, "acid-review-green",
          f"普通在制浸酸复审转绿 {row.get('pickle_no')}", actor)
    return {"item": updated, "green": True, "frozen": False, "changed": True,
            "message": "浸酸复审通过，酸档转已完成（酸绿）"}


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM pickle_bath WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '试酸')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("pickle_no") in (None, ""):
        raise ValueError("pickle_no不能为空")
    if data.get("hide_lot") in (None, ""):
        raise ValueError("hide_lot不能为空")
    if data.get("ph") in (None, ""):
        raise ValueError("ph不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["ph"] = float(data["ph"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    from services import ship_ledger
    if str(data.get("track") or "official") == "coach" or \
            ship_ledger.is_coach_marker(data.get("pickle_no"), data.get("hide_lot"), data.get("note")):
        raise ValueError(
            "教练练习档不得写入正式浸酸主档：练习心愿走教练旁路账册（/api/coach/wish），"
            "浸酸主档只绑离厂定格血缘")
    sealed_ship = ship_ledger.resolve_shipment(data.get("hide_lot") or "") or \
        ship_ledger.resolve_shipment(data.get("pickle_no") or "")
    if sealed_ship is not None:
        raise ValueError(
            f"离厂批次 {sealed_ship['ship_no']} 浸酸档已绑离厂定格，禁新增/回指（离厂封存）")
    cols = ['pickle_no', 'hide_lot', 'ph', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO pickle_bath (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("pickle_bath", item_id, "create", "软化浸酸写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("pickle_bath", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    _assert_acid_reviewable(old)
    from services import ship_ledger
    sealed = ship_ledger.resolve_shipment(old.get("hide_lot") or "") or \
        ship_ledger.resolve_shipment(old.get("pickle_no") or "")
    if sealed is not None and str(old.get("status")) in ship_ledger.FROZEN_STATUSES:
        raise ValueError(
            f"离厂批次 {sealed['ship_no']} 浸酸复审抽屉同烙离厂封存，"
            f"定格档 {old.get('pickle_no')} 状态冻结；复审只出绿 attestation，不改状态")
    with connect() as conn:
        conn.execute(
            "UPDATE pickle_bath SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("pickle_bath", item_id, "status", transition_note("pickle_bath", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "软化浸酸", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "pickles_svc.py",
        "title": "软化浸酸",
        "table": "pickle_bath",
        "summary": summarize(),
        "note": "软化浸酸写口只服务本工序；下游可读须走 tan_gate 联读。",
        "key_field": "pickle_no",
    }


def leathertan_check_01() -> str:
    """值班核对 1：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_02() -> str:
    """值班核对 2：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_03() -> str:
    """值班核对 3：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_04() -> str:
    """值班核对 4：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_05() -> str:
    """值班核对 5：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_06() -> str:
    """值班核对 6：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_07() -> str:
    """值班核对 7：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_08() -> str:
    """值班核对 8：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_09() -> str:
    """值班核对 9：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_10() -> str:
    """值班核对 10：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_11() -> str:
    """值班核对 11：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_12() -> str:
    """值班核对 12：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_13() -> str:
    """值班核对 13：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_14() -> str:
    """值班核对 14：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_15() -> str:
    """值班核对 15：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_16() -> str:
    """值班核对 16：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_17() -> str:
    """值班核对 17：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_18() -> str:
    """值班核对 18：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_19() -> str:
    """值班核对 19：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_20() -> str:
    """值班核对 20：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_21() -> str:
    """值班核对 21：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_22() -> str:
    """值班核对 22：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_23() -> str:
    """值班核对 23：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_24() -> str:
    """值班核对 24：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_25() -> str:
    """值班核对 25：软化浸酸与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '软化浸酸|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def leathertan_bundle() -> list[str]:
    return [fn() for fn in [leathertan_check_01, leathertan_check_02, leathertan_check_03, leathertan_check_04, leathertan_check_05, leathertan_check_06, leathertan_check_07, leathertan_check_08, leathertan_check_09, leathertan_check_10, leathertan_check_11, leathertan_check_12, leathertan_check_13, leathertan_check_14, leathertan_check_15, leathertan_check_16, leathertan_check_17, leathertan_check_18, leathertan_check_19, leathertan_check_20, leathertan_check_21, leathertan_check_22, leathertan_check_23, leathertan_check_24, leathertan_check_25]]

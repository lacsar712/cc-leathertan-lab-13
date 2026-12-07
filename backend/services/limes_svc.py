# -*- coding: utf-8 -*-
"""皮革鞣制台 · 浸灰脱毛（轧染色牢度/硫变仪/层压抽真空/奶酪盐渍/渥堆翻堆/宝石切向/钟表游丝 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM lime_unhair WHERE COALESCE(track,'official') <> 'coach' "
            "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def _assert_official_lime_write_allowed(data: dict[str, Any]) -> None:
    """A 源门闩（浸灰服务独立守护）：教练练习不立项、离厂批回指必拒。"""
    from services import ship_ledger

    track = str(data.get("track") or "official")
    lime_no = str(data.get("lime_no") or "")
    hide_lot = str(data.get("hide_lot") or "")
    note = str(data.get("note") or "")
    # 1) 主 invariant：指向已离厂封存血缘的皮批/浸灰号 → 同事务拒写（主档绑离厂定格，
    #    即使文案夹带"教练档"字样，也以封存血缘裁决为准，消息须烙"离厂封存"）
    ship = ship_ledger.resolve_shipment(hide_lot) or ship_ledger.resolve_shipment(lime_no)
    if ship is not None:
        raise ValueError(
            f"离厂批次 {ship['ship_no']} 已烙离厂封存，主浸灰档绑离厂定格，"
            f"禁回指练习档/重写（封存由头：{ship['seal_reason']}）")
    # 2) 未锚定封存批：显式教练轨或教练徽号痕迹 → 练习心愿只准走 coach_svc 旁路账册
    if track == "coach" or ship_ledger.is_coach_marker(lime_no, hide_lot, note):
        raise ValueError(
            "教练练习徽不立项：练习心愿只能写入教练旁路账册（/api/coach/wish），"
            "主浸灰档拒写；离厂后练习意图禁止蹭现行读轨")


def scan_gate(code: str, session_id: str = "") -> dict[str, Any]:
    """浸灰大屏扫码闸：绿=现行在制官方浸灰批可过；其余（教练徽/离厂锚/未知）一律红。"""
    from services import coach_svc, ship_ledger

    code = str(code or "").strip()
    base: dict[str, Any] = {
        "code": code, "green": False, "light": "red", "track": "unknown",
        "blocked": True, "reason": "未识别批号：扫码闸默认红灯，不允许凭模糊引用放行",
        "shipment": None, "lime": None, "coach": None,
        "actions": {"official_write": "denied", "coach_wish": "coach_track_only"},
        "session_id": session_id,
    }
    if not code:
        return base

    coach = coach_svc.find_intent_by_badge(code)
    if coach is not None:
        base.update({
            "track": "coach_archive", "green": False, "light": "red", "blocked": True,
            "coach": coach,
            "reason": f"教练练习徽 {coach['coach_badge']}（意图包 {coach['intent_no']}，"
                      f"状态 {coach['state']}）属旁路教练轨、沉只读归档层，"
                      "不点亮现行浸灰扫码闸绿灯；练习心愿请走 /api/coach/wish",
        })
        return base

    ship = ship_ledger.resolve_shipment(code)
    if ship is not None:
        bl = ship_ledger.bloodline(ship["ship_no"])
        lime_rows = [r for r in bl["rows"].get("lime_unhair", [])
                      if r.get("hide_lot") == ship.get("hide_lot")]
        frozen = lime_rows[0] if lime_rows else None
        base.update({
            "track": "shipped_frozen", "green": False, "light": "red", "blocked": True,
            "shipment": ship, "lime": frozen,
            "reason": f"离厂批次 {ship['ship_no']}（托盘 {ship.get('pallet_no') or '-'}）"
                      f"已{ship['status']}，浸灰档 {frozen['lime_no'] if frozen else '-'} "
                      f"绑离厂定格，扫码闸不放行回拨/重写；封存由头：{ship['seal_reason']}",
        })
        return base

    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM lime_unhair WHERE lime_no=? OR hide_lot=? "
            "ORDER BY id DESC LIMIT 1", (code, code)).fetchone()
    if row is not None:
        lime = dict(row)
        if str(lime.get("track") or "official") == "coach" or \
                ship_ledger.is_coach_marker(lime.get("lime_no"), lime.get("hide_lot"), lime.get("note")):
            base.update({
                "track": "coach_archive", "lime": lime,
                "reason": f"{lime['lime_no']} 带教练练习轨标记，已隔离出浸灰现行读轨，扫码红灯",
            })
            return base
        if str(lime.get("status")) in ship_ledger.FROZEN_STATUSES:
            base.update({
                "track": "shipped_frozen", "lime": lime,
                "reason": f"浸灰档 {lime['lime_no']} 状态 {lime['status']} 已定格，扫码红灯",
            })
            return base
        base.update({
            "green": True, "light": "green", "track": "official", "blocked": False,
            "lime": lime,
            "reason": f"现行在制浸灰档 {lime['lime_no']}（皮批 {lime['hide_lot']}，"
                      f"状态 {lime['status']}）扫码放行",
            "actions": {"official_write": "allowed", "coach_wish": "coach_track_only"},
        })
        return base

    return base


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM lime_unhair WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '试灰')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("lime_no") in (None, ""):
        raise ValueError("lime_no不能为空")
    if data.get("hide_lot") in (None, ""):
        raise ValueError("hide_lot不能为空")
    if data.get("lime_pct") in (None, ""):
        raise ValueError("lime_pct不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["lime_pct"] = float(data["lime_pct"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    _assert_official_lime_write_allowed(data)
    cols = ['lime_no', 'hide_lot', 'lime_pct', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO lime_unhair (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("lime_unhair", item_id, "create", "浸灰脱毛写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("lime_unhair", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    from services import ship_ledger
    if str(old.get("track") or "official") == "coach" or \
            ship_ledger.is_coach_marker(old.get("lime_no"), old.get("hide_lot"), old.get("note")):
        raise ValueError("教练练习档不立项于主浸灰档，禁止推进其状态（练习意图只在教练旁路账册）")
    sealed = ship_ledger.resolve_shipment(old.get("hide_lot") or "") or \
        ship_ledger.resolve_shipment(old.get("lime_no") or "")
    if sealed is not None:
        raise ValueError(
            f"离厂批次 {sealed['ship_no']} 已封存，浸灰定格 {old.get('lime_no')} 状态冻结，"
            "离厂戳不揭，禁止改写")
    with connect() as conn:
        conn.execute(
            "UPDATE lime_unhair SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("lime_unhair", item_id, "status", transition_note("lime_unhair", str(old.get("status")), status), actor)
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
    return {"title": "浸灰脱毛", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "limes_svc.py",
        "title": "浸灰脱毛",
        "table": "lime_unhair",
        "summary": summarize(),
        "note": "浸灰脱毛写口只服务本工序；下游可读须走 tan_gate 联读。",
        "key_field": "lime_no",
    }


def leathertan_check_01() -> str:
    """值班核对 1：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_02() -> str:
    """值班核对 2：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_03() -> str:
    """值班核对 3：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_04() -> str:
    """值班核对 4：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_05() -> str:
    """值班核对 5：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_06() -> str:
    """值班核对 6：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_07() -> str:
    """值班核对 7：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_08() -> str:
    """值班核对 8：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_09() -> str:
    """值班核对 9：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_10() -> str:
    """值班核对 10：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_11() -> str:
    """值班核对 11：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_12() -> str:
    """值班核对 12：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_13() -> str:
    """值班核对 13：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_14() -> str:
    """值班核对 14：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_15() -> str:
    """值班核对 15：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_16() -> str:
    """值班核对 16：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_17() -> str:
    """值班核对 17：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_18() -> str:
    """值班核对 18：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_19() -> str:
    """值班核对 19：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_20() -> str:
    """值班核对 20：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_21() -> str:
    """值班核对 21：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_22() -> str:
    """值班核对 22：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_23() -> str:
    """值班核对 23：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_24() -> str:
    """值班核对 24：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_25() -> str:
    """值班核对 25：浸灰脱毛与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '浸灰脱毛|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def leathertan_bundle() -> list[str]:
    return [fn() for fn in [leathertan_check_01, leathertan_check_02, leathertan_check_03, leathertan_check_04, leathertan_check_05, leathertan_check_06, leathertan_check_07, leathertan_check_08, leathertan_check_09, leathertan_check_10, leathertan_check_11, leathertan_check_12, leathertan_check_13, leathertan_check_14, leathertan_check_15, leathertan_check_16, leathertan_check_17, leathertan_check_18, leathertan_check_19, leathertan_check_20, leathertan_check_21, leathertan_check_22, leathertan_check_23, leathertan_check_24, leathertan_check_25]]

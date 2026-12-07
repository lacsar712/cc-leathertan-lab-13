# -*- coding: utf-8 -*-
"""LT13 · A 源（shipback_a）：离厂拨练三号 —— 浸灰练习屏扫码闸不得假绿。

任务书三红之一：「失败测甲批面已练习扫码闸仍绿灯」。
守护面（须由浸灰服务 + 证印离厂册分服务救绿，不得单点齐救）：
  1. 三号离厂批已封存，教练练习徽 COACH-LIME-03 已在旁路教练包中「批面已练习」；
  2. 浸灰扫码闸扫教练徽 / 扫离厂批锚点，必须红灯，且官方写口 denied；
  3. 离厂批血缘主浸灰档 LIME-LT13-03 冻结，任何回指/重写主浸灰档必须被拒；
  4. 练习心愿只能落教练旁路账册，不得蹭 /api/limes 现行读轨；
  5. 证印离厂册的离厂戳不可揭（封存证状态回退必须被 certs 服务拒）；
  6. 对照：未离厂的现行浸灰批扫码仍绿灯（闸不是逢码必红）。

红阶段（领域模块尚未实现）：本文件应整体见红——既复现旧骨架「通用写口不设防、
扫码闸不存在」的挂红，也锁定目标契约。
"""
from __future__ import annotations

import pytest

import lt13_support as S


@pytest.fixture()
def scn(tmp_path):
    return S.build_scenario(tmp_path)


# ---- 0. 三号夹具本身必须立得住（复现「离厂拨练三号」事实） -----------------
def test_a0_ship_three_fixture_is_sealed(scn):
    conn = S.direct_conn()
    try:
        ship = conn.execute(
            "SELECT * FROM ship_book WHERE ship_no=?", (S.SHIP_NO,)).fetchone()
        cert = conn.execute(
            "SELECT * FROM tan_cert WHERE cert_no=?", (S.CERT_NO,)).fetchone()
        lime = conn.execute(
            "SELECT * FROM lime_unhair WHERE lime_no=?", (S.LIME_NO,)).fetchone()
        coach = conn.execute(
            "SELECT * FROM coach_intent WHERE intent_no=?",
            (S.COACH_INTENT_NO,)).fetchone()
    finally:
        conn.close()
    assert ship is not None and ship["status"] == "离厂封存"
    assert ship["stamp"] == "离厂戳·不揭"
    assert S.SEAL_REASON in ship["seal_reason"]
    assert cert is not None and cert["status"] == "已签发"
    assert S.SHIP_NO in cert["note"] and S.SEAL_REASON in cert["note"]
    assert lime is not None and lime["status"] == "已封"
    assert coach is not None and coach["coach_badge"] == S.COACH_BADGE
    assert coach["version"] == 1 and coach["claimed_by"] is None


# ---- 1. 教练练习徽扫码闸：必须红灯（标题红测：批面已练习，闸不得仍绿灯） -----
def test_a1_coach_badge_scan_gate_is_red(scn):
    from services import limes_svc

    gate = limes_svc.scan_gate(S.COACH_BADGE, session_id="scan-a1")
    assert gate["green"] is False, "教练练习徽不得点亮现行浸灰扫码闸绿灯"
    assert gate["light"] == "red"
    assert gate["track"] == "coach_archive"
    assert gate["blocked"] is True
    assert "练习" in gate["reason"] or "教练" in gate["reason"]

    st, data = scn.call("POST", "/api/limes/scan",
                        {"code": S.COACH_BADGE, "session_id": "scan-a1-http"},
                        token=scn.disp_token)
    assert st == 200, data
    assert data["green"] is False, "HTTP 扫码闸对教练徽必须回红灯"
    assert data["track"] == "coach_archive"


# ---- 2. 扫离厂批任何锚点：闸红 + 官方写口 denied + 血缘只读集合 ------------
@pytest.mark.parametrize("code", [S.SHIP_NO, S.HIDE_LOT, S.LIME_NO, S.CERT_NO, S.PALLET_NO])
def test_a2_shipped_anchors_scan_red_and_bloodline_frozen(scn, code):
    from services import limes_svc, ship_ledger

    gate = limes_svc.scan_gate(code)
    assert gate["green"] is False, f"离厂锚点 {code} 扫码不得绿灯"
    assert gate["track"] == "shipped_frozen"
    assert gate["actions"]["official_write"] == "denied"

    bl = ship_ledger.bloodline(code)
    assert bl["sealed"] is True
    assert bl["shipment"]["ship_no"] == S.SHIP_NO
    lime_rows = [r for r in bl["rows"]["lime_unhair"] if r["lime_no"] == S.LIME_NO]
    assert len(lime_rows) == 1 and lime_rows[0]["status"] == "已封"
    # 血缘集合只读官方八表 + 离厂册，绝不混入教练包
    flat = str(bl["rows"])
    assert S.COACH_BADGE not in flat
    assert "coach_intent" not in bl["rows"]


# ---- 3. 离厂后回拨教练、重写主浸灰档：同服务写口必须拒（旧骨架此处假绿） ----
def test_a3_post_shipment_official_lime_write_is_rejected(scn):
    from services import limes_svc

    # 3a. 新建一条指向三号离厂皮批的浸灰档（拨练回指）——旧通用写口会直接成功
    with pytest.raises(ValueError) as ei:
        limes_svc.create_item({
            "lime_no": "LIME-REROUTE-03",
            "hide_lot": S.HIDE_LOT,
            "lime_pct": 9.0,
            "status": "试灰",
            "note": "离厂后拨教练档回指三号皮批",
        }, "dispatcher")
    assert "离厂" in str(ei.value) and "封存" in str(ei.value)

    # 3b. 直接把冻结浸灰档改状态也必须被拒（定格不可动）
    with pytest.raises(ValueError):
        limes_svc.update_status(scn.ids["lime_frozen"], "草稿", "dispatcher")

    # 3c. HTTP 写口同样 400，且库里没有落出回指档
    st, data = scn.call("POST", "/api/limes", {
        "lime_no": "LIME-REROUTE-03-HTTP",
        "hide_lot": S.HIDE_LOT,
        "lime_pct": 9.0,
        "status": "试灰",
        "note": "HTTP 回指",
    }, token=scn.disp_token)
    assert st == 400, data
    conn = S.direct_conn()
    try:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM lime_unhair WHERE lime_no LIKE 'LIME-REROUTE%'").fetchone()["c"]
    finally:
        conn.close()
    assert n == 0


# ---- 4. 乙形态：练习心愿入旁路账册 + 双轨意图包；现行读轨不见教练包 ----------
def test_a4_coach_wish_goes_side_ledger_and_not_main_track(scn):
    from services import coach_svc, limes_svc

    res = coach_svc.record_wish({
        "pallet_no": S.PALLET_NO,
        "shipped_ref": S.SHIP_NO,
        "coach_badge": S.COACH_BADGE,
        "process": "limes",
        "wish": "离厂后教练拨练：三号浸灰徽再练一遍（仅练习）",
    }, "dispatcher", session_id="coach-wish-a4")
    assert res["intent"]["coach_badge"] == S.COACH_BADGE
    assert res["package"]["official_rail"]["shipped_ref"] == S.SHIP_NO
    assert res["package"]["coach_rail"]["coach_badge"] == S.COACH_BADGE

    # 主浸灰表不得因练习心愿新增任何教练徽行
    main_rows = limes_svc.list_items()
    assert all(S.COACH_BADGE not in "|".join(str(v) for v in r.values())
               for r in main_rows)
    assert all(r.get("track", "official") != "coach" for r in main_rows)

    # 现行 /api/limes 读轨（页面在仓数据）同样不见教练徽
    st, data = scn.call("GET", "/api/limes", token=scn.disp_token)
    assert st == 200
    assert all(S.COACH_BADGE not in "|".join(str(v) for v in r.values())
               for r in data["items"])

    # 旁路账册与意图包可在只读归档层读到
    st, pkgs = scn.call("GET", "/api/coach/packages", token=scn.observer_token)
    assert st == 200
    badges = [p.get("coach_badge") for p in pkgs["items"]]
    assert S.COACH_BADGE in badges


# ---- 5. 离厂戳不揭：证印封存后状态回退必须被 certs 服务拒 -------------------
def test_a5_seal_stamp_cannot_be_lifted(scn):
    from services import certs_svc

    with pytest.raises(ValueError) as ei:
        certs_svc.update_status(scn.ids["cert"], "草稿", "dispatcher")
    assert "离厂戳" in str(ei.value) or "封存" in str(ei.value)

    st, data = scn.call(
        "POST", f"/api/certs/{scn.ids['cert']}/status",
        {"status": "草稿"}, token=scn.disp_token)
    assert st == 400, data

    cert = certs_svc.get_item(scn.ids["cert"])
    assert cert["status"] == "已签发"


# ---- 6. 对照：未离厂的现行浸灰批扫码仍绿灯（门闩精准，不搞一刀切） ----------
def test_a6_active_unsealed_lime_gate_still_green(scn):
    from services import limes_svc

    item = limes_svc.create_item({
        "lime_no": "LIME-ACTIVE-OK",
        "hide_lot": "HIDE-ACTIVE-OK",
        "lime_pct": 10.5,
        "status": "试灰",
        "note": "现行在制批对照",
    }, "dispatcher")
    gate = limes_svc.scan_gate("LIME-ACTIVE-OK")
    assert gate["green"] is True, gate
    assert gate["track"] == "official"
    assert gate["actions"]["official_write"] == "allowed"
    # 直接按皮批号扫同样放行
    assert limes_svc.scan_gate("HIDE-ACTIVE-OK")["green"] is True
    assert item["lime_no"] == "LIME-ACTIVE-OK"

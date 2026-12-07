# -*- coding: utf-8 -*-
"""LT13 · B 源（acidpeek_b）：浸酸复审抽屉不得误认教练练习档、不得对练习档动酸绿。

任务书三红之二：「失败测乙浸酸复审屏误认练习档可动酸绿」。
守护面（浸酸服务独立救绿，不与 A 的浸灰闸、C 的争用锁共用单点）：
  1. 复审抽屉以离厂批血缘集合为唯一绑定，定格档 PICK-LT13-03 是唯一 frozen 目标；
  2. 混入主酸档的教练练习档 PICK-COACH-03 必须被隔离进 practice 桶且 actionable=False；
  3. 对练习档执行「动酸绿」(review_green) 或通用状态推进，必须被拒且状态不变；
     —— 旧骨架 update_status 无任何轨/封存门闩，练习档会被直接推成「已完成」假绿；
  4. 对离厂定格酸档复审只出 green  attestation，不揭封存、不改定格状态；
  5. 对照：普通在制酸档复审可正常转绿。
"""
from __future__ import annotations

import pytest

import lt13_support as S


@pytest.fixture()
def scn(tmp_path):
    return S.build_scenario(tmp_path)


def test_b0_practice_acid_archive_is_planted(scn):
    from services import pickles_svc

    coach = pickles_svc.get_item(scn.ids["pickle_coach"])
    frozen = pickles_svc.get_item(scn.ids["pickle_frozen"])
    assert coach is not None and coach["pickle_no"] == S.COACH_PICKLE_NO
    assert coach["status"] == "试酸"
    assert str(coach.get("track")) == "coach"
    assert frozen is not None and frozen["pickle_no"] == S.PICKLE_NO
    assert frozen["status"] == "已封"


def test_b1_review_drawer_binds_only_shipped_freeze(scn):
    from services import pickles_svc

    drawer = pickles_svc.review_drawer(S.SHIP_NO)
    assert drawer["ref"] == S.SHIP_NO
    assert drawer["shipment"]["ship_no"] == S.SHIP_NO
    assert drawer["frozen"] is not None
    assert drawer["frozen"]["pickle_no"] == S.PICKLE_NO
    assert drawer["frozen"]["status"] == "已封"
    assert drawer["frozen"]["frozen"] is True
    assert drawer["actionable_item_id"] == scn.ids["pickle_frozen"]

    practice_nos = [p["pickle_no"] for p in drawer["practice"]]
    assert S.COACH_PICKLE_NO in practice_nos
    coach_entry = next(p for p in drawer["practice"] if p["pickle_no"] == S.COACH_PICKLE_NO)
    assert coach_entry["actionable"] is False
    assert coach_entry["track"] == "coach"

    # HTTP 复审抽屉同契约
    st, data = scn.call("GET", f"/api/pickles/review?ref={S.SHIP_NO}",
                        token=scn.disp_token)
    assert st == 200, data
    assert data["frozen"]["pickle_no"] == S.PICKLE_NO
    assert any(p["pickle_no"] == S.COACH_PICKLE_NO and p["actionable"] is False
               for p in data["practice"])


def test_b2_practice_acid_cannot_move_green_legacy_path_red(scn):
    """标题红测：练习档动酸绿必须被拒；旧通用状态口此刻会放行（DID NOT RAISE）。"""
    from services import pickles_svc

    pid = scn.ids["pickle_coach"]
    before = pickles_svc.get_item(pid)["status"]

    # 专用复审绿口
    with pytest.raises(ValueError) as ei:
        pickles_svc.review_green(pid, "dispatcher")
    assert "练习" in str(ei.value)

    # 通用状态推进口同样必须拦（防止绕抽屉直打 /api/pickles/{id}/status）
    with pytest.raises(ValueError):
        pickles_svc.update_status(pid, "已完成", "dispatcher")

    after = pickles_svc.get_item(pid)
    assert after["status"] == before == "试酸", "练习档状态不得被推成酸绿"

    # HTTP 两条写路都必须 4xx，且不产生假绿
    st1, d1 = scn.call("POST", "/api/pickles/review-green",
                       {"item_id": pid}, token=scn.disp_token)
    assert st1 in (400, 409), d1
    st2, d2 = scn.call("POST", f"/api/pickles/{pid}/status",
                       {"status": "已完成"}, token=scn.disp_token)
    assert st2 == 400, d2
    assert pickles_svc.get_item(pid)["status"] == "试酸"


def test_b3_frozen_shipped_acid_review_is_attest_only(scn):
    from services import pickles_svc

    res = pickles_svc.review_green(scn.ids["pickle_frozen"], "dispatcher")
    assert res["green"] is True
    assert res["frozen"] is True
    assert res["changed"] is False
    # 离厂定格不被复审动作揭封/改写
    assert pickles_svc.get_item(scn.ids["pickle_frozen"])["status"] == "已封"

    st, data = scn.call("POST", "/api/pickles/review-green",
                        {"item_id": scn.ids["pickle_frozen"]},
                        token=scn.observer_token)
    # observer 只读：HTTP 层 403（服务层本身不挑人，权限在适配层）
    assert st == 403, data


def test_b4_current_pickle_read_track_quarantines_coach_row(scn):
    """现行浸酸读轨（页面在仓数据 /api/pickles）不得把教练练习档当正式酸档。"""
    from services import pickles_svc

    rows = pickles_svc.list_items()
    assert all(r["pickle_no"] != S.COACH_PICKLE_NO for r in rows)
    st, data = scn.call("GET", "/api/pickles", token=scn.disp_token)
    assert st == 200
    assert all(r["pickle_no"] != S.COACH_PICKLE_NO for r in data["items"])


def test_b5_active_pickle_review_can_turn_green_control(scn):
    from services import pickles_svc

    item = pickles_svc.create_item({
        "pickle_no": "PICK-ACTIVE-OK",
        "hide_lot": "HIDE-ACTIVE-ACID",
        "ph": 3.4,
        "status": "试酸",
        "note": "普通在制浸酸对照",
    }, "dispatcher")
    res = pickles_svc.review_green(item["id"], "dispatcher")
    assert res["green"] is True and res["frozen"] is False and res["changed"] is True
    assert pickles_svc.get_item(item["id"])["status"] == "已完成"

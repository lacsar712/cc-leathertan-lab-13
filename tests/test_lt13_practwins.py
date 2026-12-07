# -*- coding: utf-8 -*-
"""LT13 · C 源（practwins）：同托盘双会话并发抢改教练练习 —— 至多一路得手。

任务书三红之三：「争用失败测同托盘双会话抢改练习」；仓管勾检要求
「同托盘两工艺抢改练习至多一路被挡」，且三红须分服务救绿（本红由
教练旁路账册服务 coach_svc 的原子抢占/CAS 独立救绿，不靠浸灰/浸酸门闩）。

断言：
  1. 服务层两线程 Barrier 齐发 grab_by_slot：恰好一路成功、一路 CoachConflict；
     库内 version 只 +1，claimed_by/心愿 = 得手会话，旁路账册只多一条得手记录；
  2. HTTP 适配层两真实会话（两枚 dispatcher token）并发 POST /api/coach/grab：
     恰好一个 200、另一个 409（争用冲突），最终账实一致；
  3. 失败路不得产生半截写入；归档层对已归档包只读（再改被拒）。
"""
from __future__ import annotations

import threading

import pytest

import lt13_support as S


@pytest.fixture()
def scn(tmp_path):
    return S.build_scenario(tmp_path)


def _grab_worker(results, idx, scn, session_id, wish):
    try:
        from services import coach_svc
        # 齐发：两个线程在屏障处同时进入抢占，最大化真实争用窗口
        scn._barrier.wait(timeout=10)  # type: ignore[attr-defined]
        item = coach_svc.grab_by_slot(
            S.PALLET_NO, S.COACH_BADGE,
            wish=wish, session_id=session_id, actor="dispatcher")
        results[idx] = {"ok": True, "item": item}
    except Exception as e:  # 争用路必须以冲突异常收场，而不是静默双写
        results[idx] = {"ok": False, "exc": e, "type": type(e).__name__}


def test_c1_two_threads_grab_same_practice_one_wins(scn):
    scn._barrier = threading.Barrier(2)  # type: ignore[attr-defined]
    results: list[dict] = [{}, {}]
    t0 = threading.Thread(target=_grab_worker,
                          args=(results, 0, scn, "twins-session-A", "抢改心愿-A-浸灰工艺"))
    t1 = threading.Thread(target=_grab_worker,
                          args=(results, 1, scn, "twins-session-B", "抢改心愿-B-浸酸工艺"))
    t0.start(); t1.start(); t0.join(15); t1.join(15)
    assert not t0.is_alive() and not t1.is_alive(), "抢改线程超时"

    wins = [r for r in results if r.get("ok")]
    loses = [r for r in results if not r.get("ok")]
    assert len(wins) == 1, f"必须恰好一路得手，结果={results}"
    assert len(loses) == 1, f"必须恰好一路被挡，结果={results}"
    from services.coach_svc import CoachConflictError
    assert isinstance(loses[0]["exc"], CoachConflictError), loses[0]

    conn = S.direct_conn()
    try:
        intent = conn.execute(
            "SELECT * FROM coach_intent WHERE id=9001").fetchone()
        ledgers = conn.execute(
            "SELECT COUNT(*) AS c FROM coach_ledger WHERE intent_id=9001").fetchone()["c"]
        grabs = conn.execute(
            "SELECT COUNT(*) AS c FROM coach_ledger WHERE intent_id=9001 "
            "AND entry_no LIKE 'CL-GRAB-%'").fetchone()["c"]
    finally:
        conn.close()
    # 初始 version=1；唯一得手 → version=2，绝不能双写叠加到 3
    assert intent["version"] == 2, dict(intent)
    assert intent["claimed_by"] in ("twins-session-A", "twins-session-B")
    assert intent["wish"] == (
        "抢改心愿-A-浸灰工艺" if intent["claimed_by"] == "twins-session-A"
        else "抢改心愿-B-浸酸工艺")
    assert ledgers == 2 and grabs == 1  # 初始 CL-9001 + 唯一得手抢改条


def test_c2_http_two_sessions_race_grab_one_conflict(scn):
    # 双会话：同一 dispatcher 账号登出两枚 token（两个独立会话）
    from auth import login
    tok_a = login("dispatcher", "leathertan")
    tok_b = login("dispatcher", "leathertan")
    barrier = threading.Barrier(2)
    out: list[dict] = [{}, {}]

    def http_race(idx, token, sid, wish):
        barrier.wait(timeout=10)
        st, data = scn.call("POST", "/api/coach/grab", {
            "pallet_no": S.PALLET_NO,
            "coach_badge": S.COACH_BADGE,
            "session_id": sid,
            "wish": wish,
        }, token=token)
        out[idx] = {"status": st, "data": data}

    ta = threading.Thread(target=http_race,
                          args=(0, tok_a, "http-session-A", "HTTP抢改-A"))
    tb = threading.Thread(target=http_race,
                          args=(1, tok_b, "http-session-B", "HTTP抢改-B"))
    ta.start(); tb.start(); ta.join(15); tb.join(15)
    assert not ta.is_alive() and not tb.is_alive()

    statuses = sorted(r["status"] for r in out)
    assert statuses == [200, 409], f"应一路 200 一路 409，实际 {out}"
    loser = next(r for r in out if r["status"] == 409)
    assert loser["data"].get("conflict") is True or "争" in str(loser["data"].get("error", "")) \
        or "抢" in str(loser["data"].get("error", ""))

    conn = S.direct_conn()
    try:
        intent = conn.execute("SELECT version, claimed_by, wish FROM coach_intent WHERE id=9001").fetchone()
    finally:
        conn.close()
    assert intent["version"] == 2
    assert intent["claimed_by"] in ("http-session-A", "http-session-B")


def test_c3_archived_coach_package_is_read_only(scn):
    from services import coach_svc

    pkg = coach_svc.record_wish({
        "pallet_no": S.PALLET_NO,
        "shipped_ref": S.SHIP_NO,
        "coach_badge": "COACH-LIME-03-ARCH",
        "process": "limes",
        "wish": "待归档练习",
    }, "dispatcher", session_id="arch-flow")
    iid = pkg["intent"]["id"]
    archived = coach_svc.archive_intent(iid, "dispatcher", reason="教练包沉只读归档层")
    assert archived["state"] == "归档"
    with pytest.raises(ValueError):
        coach_svc.modify_practice(iid, wish="归档后还想改", session_id="rogue",
                                  actor="dispatcher", expected_version=archived["version"])
    # 归档层可读
    st, data = scn.call("GET", "/api/coach/packages", token=scn.observer_token)
    assert st == 200
    assert any(p["id"] == iid and p["state"] == "归档" for p in data["items"])

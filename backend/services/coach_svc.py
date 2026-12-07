# -*- coding: utf-8 -*-
"""皮革鞣制台 · leathertan-13 教练练习旁路账册（工程形态乙）。

边界（不可越）：
  * 教练练习心愿只写本模块的 coach_intent（双轨意图包）/ coach_ledger（旁路账册）
    / coach_archive（只读归档层），绝不写 lime_unhair、pickle_bath 等现行主档；
  * 每个意图包都锚定一个已「离厂封存」的 shipped_ref —— 主浸灰档仍绑离厂定格；
  * 教练轨读模型（list_packages/list_ledger/list_archive）独立于 /api/limes、
    /api/pickles 现行读轨，禁止练习意图蹭现行读轨；
  * 同托盘同练习槽的并发抢改由「条件抢占 + version CAS」在单事务内裁决：
    两路双会话恰好一路得手，另一路抛 CoachConflictError（HTTP 映射 409），
    失败路无半截写入。
"""
from __future__ import annotations

import json
import secrets
from typing import Any

from db import audit, connect, now_iso
from services import ship_ledger


class CoachConflictError(ValueError):
    """同托盘练习争用：另一会话已抢占或版本已变化（HTTP 409）。"""


class CoachArchiveError(ValueError):
    """教练包已沉只读归档层，禁止再写。"""


def _package(payload: dict[str, Any], ship: dict[str, Any], now: str) -> dict[str, Any]:
    return {
        "form": "乙·旁路账册+双轨教练意图包",
        "created_at": now,
        "official_rail": {
            "shipped_ref": ship["ship_no"],
            "ship_no": ship["ship_no"],
            "cert_no": ship.get("cert_no"),
            "hide_lot": ship.get("hide_lot"),
            "drum_no": ship.get("drum_no"),
            "pallet_no": ship.get("pallet_no"),
            "freeze": "离厂定格（主浸灰/浸酸档不随教练拨练改指）",
        },
        "coach_rail": {
            "coach_badge": str(payload.get("coach_badge") or ""),
            "process": str(payload.get("process") or "limes"),
            "wish": str(payload.get("wish") or ""),
        },
        "dual_write": ["coach_intent", "coach_ledger"],
        "read_track": "coach_archive_only",
    }


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    """兼容通用列表命名：返回教练意图包（独立读轨）。"""
    return list_packages(limit)


def list_packages(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM coach_intent ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def list_ledger(limit: int = 500) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM coach_ledger ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def list_archive(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM coach_archive ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_intent(intent_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM coach_intent WHERE id=?", (intent_id,)).fetchone()
    return dict(r) if r else None


def find_intent_by_badge(code: str) -> dict[str, Any] | None:
    """扫码闸用：按教练徽号或意图包号反查教练轨包。"""
    code = str(code or "").strip()
    if not code:
        return None
    with connect() as conn:
        r = conn.execute(
            "SELECT * FROM coach_intent WHERE coach_badge=? OR intent_no=? "
            "ORDER BY id DESC LIMIT 1",
            (code, code),
        ).fetchone()
    return dict(r) if r else None


def record_wish(payload: dict[str, Any], actor: str = "dispatcher",
                session_id: str = "") -> dict[str, Any]:
    """练习心愿写入旁路账册并双写两轨教练意图包（单事务）。

    这是形态乙中「离厂后拨教练档」的唯一合法落点：不立项主浸灰档。
    """
    data = dict(payload or {})
    pallet_no = str(data.get("pallet_no") or "").strip()
    shipped_ref = str(data.get("shipped_ref") or data.get("ship_no") or "").strip()
    badge = str(data.get("coach_badge") or "").strip()
    process = str(data.get("process") or "limes").strip() or "limes"
    wish = str(data.get("wish") or "").strip()
    sid = str(session_id or data.get("session_id") or "").strip()
    if not pallet_no:
        raise ValueError("pallet_no（托盘号）不能为空")
    if not shipped_ref:
        raise ValueError("shipped_ref（离厂批锚点）不能为空：教练意图必须绑定离厂定格")
    if not badge:
        raise ValueError("coach_badge（教练练习徽）不能为空")
    ship = ship_ledger.resolve_shipment(shipped_ref)
    if ship is None or ship.get("status") != ship_ledger.SEALED_STATUS:
        raise ValueError(
            f"教练意图锚点 {shipped_ref} 未命中离厂封存册："
            "离厂后练习心愿只能绑定已封存批的血缘定格，禁止蹭现行读轨")

    now = now_iso()
    package = _package(data, ship, now)
    intent_no = f"CI-{secrets.token_hex(6).upper()}"
    conn = connect()
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "INSERT INTO coach_intent(intent_no, pallet_no, shipped_ref, coach_badge, "
            "process, wish, state, version, claimed_by, actor, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (intent_no, pallet_no, ship["ship_no"], badge, process, wish,
             "入册", 1, sid or None, actor or "dispatcher", now, now))
        intent_id = int(cur.lastrowid)
        entry_no = f"CL-{intent_id:06d}-W"
        conn.execute(
            "INSERT INTO coach_ledger(entry_no, intent_id, pallet_no, batch_ref, "
            "coach_badge, process, wish, track, package_json, state, version, "
            "claimed_by, actor, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,'coach',?, '入册',1,?,?,?,?)",
            (entry_no, intent_id, pallet_no, ship["ship_no"], badge, process, wish,
             json.dumps(package, ensure_ascii=False), sid or None,
             actor or "dispatcher", now, now))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    audit("coach_intent", intent_id, "wish",
          f"教练练习心愿入旁路账册 {badge}@ {pallet_no}（锚 {ship['ship_no']}）", actor)
    return {"intent": get_intent(intent_id), "package": package, "ledger_entry": entry_no}


def grab_by_slot(pallet_no: str, coach_badge: str, *,
                  wish: str | None = None, session_id: str = "",
                  actor: str = "dispatcher",
                  expected_version: int | None = None) -> dict[str, Any]:
    """同托盘双会话抢改同一练习槽（争用裁决主入口）。

    单事务 BEGIN IMMEDIATE + 条件抢占：
      * 槽位须处于 意向/入册 开放态；已归档 → CoachConflictError；
      * 显式 expected_version 与库内版本不符 → CoachConflictError（乐观 CAS）；
      * 已被其他 session 抢占（claimed_by 非空且不是本会话）→ CoachConflictError；
      * 条件 UPDATE 带 version CAS，rowcount!=1 → CoachConflictError。
    失败路回滚，无任何写入；成功路 version+1 并追加一条 CL-GRAB 账册流水。
    """
    pallet_no = str(pallet_no or "").strip()
    badge = str(coach_badge or "").strip()
    sid = str(session_id or "").strip()
    if not pallet_no or not badge:
        raise ValueError("pallet_no 与 coach_badge 不能为空")
    now = now_iso()
    conn = connect()
    new_version = 1
    intent_id = -1
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM coach_intent WHERE pallet_no=? AND coach_badge=? "
            "AND state IN ('意向','入册') ORDER BY id LIMIT 1",
            (pallet_no, badge),
        ).fetchone()
        if row is None:
            raise CoachConflictError(
                f"同托盘 {pallet_no} 的练习槽 {badge} 不存在或已归档，抢改被挡")
        intent_id = int(row["id"])
        cur_version = int(row["version"])
        if expected_version is not None and int(expected_version) != cur_version:
            raise CoachConflictError(
                f"练习版本已变更（expected v{expected_version} / current v{cur_version}），"
                "本路抢改被挡")
        if row["claimed_by"] is not None and str(row["claimed_by"]) != sid:
            raise CoachConflictError(
                f"同托盘练习 {badge} 已被会话 {row['claimed_by']} 抢占，"
                f"会话 {sid or '(匿名)'} 这一路被挡")
        new_wish = row["wish"] if wish is None else str(wish)
        new_version = cur_version + 1
        cur = conn.execute(
            "UPDATE coach_intent SET wish=?, claimed_by=?, version=?, updated_at=? "
            "WHERE id=? AND version=? AND state IN ('意向','入册')",
            (new_wish, sid or row["claimed_by"], new_version, now,
             intent_id, cur_version),
        )
        if cur.rowcount != 1:
            raise CoachConflictError("并发抢改冲突：练习槽已被另一路改写（版本 CAS 未命中）")
        entry_no = f"CL-GRAB-{intent_id}-V{new_version}"
        grab_pkg = {"grab": True, "session": sid, "version": new_version,
                    "pallet_no": pallet_no, "coach_badge": badge}
        conn.execute(
            "INSERT INTO coach_ledger(entry_no, intent_id, pallet_no, batch_ref, "
            "coach_badge, process, wish, track, package_json, state, version, "
            "claimed_by, actor, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,'coach',?, '入册',?,?,?,?,?)",
            (entry_no, intent_id, pallet_no, row["shipped_ref"], badge,
             row["process"], new_wish, json.dumps(grab_pkg, ensure_ascii=False),
             new_version, sid or row["claimed_by"], actor or "dispatcher", now, now))
        conn.commit()
    except CoachConflictError:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    audit("coach_intent", intent_id, "grab",
          f"同托盘抢改得手 {badge} @ {pallet_no} 会话={sid or '-'} → v{new_version}", actor)
    item = get_intent(intent_id)
    if item is None:
        raise CoachConflictError("抢改后读取练习包失败")
    return item


def modify_practice(intent_id: int, *, wish: str | None = None,
                    session_id: str = "", actor: str = "dispatcher",
                    expected_version: int | None = None) -> dict[str, Any]:
    """对已存在意图包的常规修改（乐观版本 CAS；归档包只读）。"""
    row = get_intent(intent_id)
    if row is None:
        raise ValueError(f"教练意图包 {intent_id} 不存在")
    if row["state"] == "归档":
        raise CoachArchiveError("教练包已沉只读归档层，禁止再改")
    cur_version = int(row["version"])
    if expected_version is not None and int(expected_version) != cur_version:
        raise CoachConflictError(
            f"练习版本冲突（expected v{expected_version} / current v{cur_version}）")
    now = now_iso()
    new_wish = row["wish"] if wish is None else str(wish)
    conn = connect()
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("BEGIN IMMEDIATE")
        fresh = conn.execute(
            "SELECT version, state FROM coach_intent WHERE id=?", (intent_id,)).fetchone()
        if fresh is None:
            raise CoachConflictError("练习包在修改前消失")
        if fresh["state"] == "归档":
            raise CoachArchiveError("教练包已沉只读归档层，禁止再改")
        fv = int(fresh["version"])
        if expected_version is not None and int(expected_version) != fv:
            raise CoachConflictError("练习版本冲突（CAS 未命中）")
        nv = fv + 1
        cur = conn.execute(
            "UPDATE coach_intent SET wish=?, version=?, updated_at=? "
            "WHERE id=? AND version=? AND state IN ('意向','入册')",
            (new_wish, nv, now, intent_id, fv))
        if cur.rowcount != 1:
            raise CoachConflictError("并发修改冲突：版本 CAS 未命中")
        entry_no = f"CL-MOD-{intent_id}-V{nv}"
        conn.execute(
            "INSERT INTO coach_ledger(entry_no, intent_id, pallet_no, batch_ref, "
            "coach_badge, process, wish, track, package_json, state, version, "
            "claimed_by, actor, created_at, updated_at) "
            "SELECT ?, id, pallet_no, shipped_ref, coach_badge, process, ?, 'coach', "
            "?, '入册', ?, claimed_by, ?, ?, ? FROM coach_intent WHERE id=?",
            (entry_no, new_wish,
             json.dumps({"modify": True, "session": session_id, "version": nv},
                         ensure_ascii=False),
             nv, actor or "dispatcher", now, now, intent_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    audit("coach_intent", intent_id, "modify",
          f"教练练习修改 → v{nv} 会话={session_id or '-'}", actor)
    return get_intent(intent_id)


def archive_intent(intent_id: int, actor: str = "dispatcher",
                   reason: str = "教练包沉只读归档层") -> dict[str, Any]:
    """把教练意图包沉入 coach_archive 只读层；归档后一切修改被拒。"""
    row = get_intent(intent_id)
    if row is None:
        raise ValueError(f"教练意图包 {intent_id} 不存在")
    now = now_iso()
    conn = connect()
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "UPDATE coach_intent SET state='归档', updated_at=? WHERE id=? "
            "AND state NOT IN ('归档')", (now, intent_id))
        if cur.rowcount == 0:
            archived = conn.execute(
                "SELECT * FROM coach_intent WHERE id=?", (intent_id,)).fetchone()
            conn.commit()
            return dict(archived)
        archive_no = f"CA-{intent_id:06d}"
        pkg_json = json.dumps({"intent": dict(row), "reason": reason}, ensure_ascii=False)
        conn.execute(
            "INSERT INTO coach_archive(archive_no, intent_id, intent_no, package_json, "
            "reason, actor, created_at) VALUES (?,?,?,?,?,?,?)",
            (archive_no, intent_id, row["intent_no"], pkg_json, reason,
             actor or "dispatcher", now))
        conn.execute(
            "INSERT INTO coach_ledger(entry_no, intent_id, pallet_no, batch_ref, "
            "coach_badge, process, wish, track, package_json, state, version, "
            "claimed_by, actor, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,'coach',?, '归档',?,?,?,?,?)",
            (f"CL-ARCH-{intent_id}", intent_id, row["pallet_no"], row["shipped_ref"],
             row["coach_badge"], row["process"], row["wish"], pkg_json,
             int(row["version"]), row.get("claimed_by"), actor or "dispatcher", now, now))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    audit("coach_intent", intent_id, "archive", reason, actor)
    return get_intent(intent_id)

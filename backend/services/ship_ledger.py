# -*- coding: utf-8 -*-
"""leathertan-13 · 离厂封存册与离厂批血缘集合（账实联查同源层）。

工程形态择定 **乙**：
  * 装车交接完成即烙「离厂封存」——ship_book 是离厂状态的唯一权威，
    封存由头同时写入证印 tan_cert.note（证印详情）；
  * 主工序八表永久绑定「离厂定格」，追溯核验一律改读本模块的血缘集合；
  * 教练练习意图在 services.coach_svc 旁路账册，绝不进入本血缘集合；
  * 离厂戳只烙不揭：本模块不提供任何解封/改戳函数，状态冻结由各工序服务守。

「离厂戳边与批档跨表账实联查同源」：扫码闸、浸酸复审抽屉、转鼓只读、
鞣革总闸联读都经 resolve_shipment / bloodline 同一套锚点解析。
"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso

SEALED_STATUS = "离厂封存"
STAMP_UNLIFTABLE = "离厂戳·不揭"
FROZEN_STATUSES = {"已封", "已签发"}

# 每张血缘表用于锚定的业务键列（除共同的 hide_lot / drum_no 外）
_MATCH_COLS: dict[str, list[str]] = {
    "raw_hide": ["hide_lot"],
    "lime_unhair": ["lime_no", "hide_lot"],
    "pickle_bath": ["pickle_no", "hide_lot"],
    "tan_drum": ["drum_no", "hide_lot"],
    "neutral_retan": ["neut_no", "drum_no"],
    "dye_fatliquor": ["dye_no", "drum_no"],
    "dry_set": ["dry_no", "drum_no"],
    "tan_cert": ["cert_no", "drum_no"],
}


def _dict(row: Any) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def list_book(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM ship_book ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_shipment(ship_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM ship_book WHERE id=?", (ship_id,)).fetchone()
    return _dict(r)


def find_shipment(ref: str) -> dict[str, Any] | None:
    """按出库条号/证印号/鼓号/皮批号/托盘号任一锚点精确命中离厂册。"""
    ref = str(ref or "").strip()
    if not ref:
        return None
    with connect() as conn:
        r = conn.execute(
            "SELECT * FROM ship_book "
            "WHERE ship_no=? OR cert_no=? OR drum_no=? OR hide_lot=? OR pallet_no=? "
            "ORDER BY id DESC LIMIT 1",
            (ref, ref, ref, ref, ref),
        ).fetchone()
    return _dict(r)


def discover_anchors(ref: str) -> dict[str, str]:
    """从未离厂册的引用键反查八表，还原皮批/鼓/证锚点。"""
    ref = str(ref or "").strip()
    anchors: dict[str, str] = {}
    if not ref:
        return anchors
    queries = [
        ("raw_hide", "SELECT hide_lot FROM raw_hide WHERE hide_lot=? LIMIT 1", (ref,), "hide_lot"),
        ("lime_unhair", "SELECT hide_lot FROM lime_unhair WHERE lime_no=? OR hide_lot=? LIMIT 1", (ref, ref), "hide_lot"),
        ("pickle_bath", "SELECT hide_lot FROM pickle_bath WHERE pickle_no=? OR hide_lot=? LIMIT 1", (ref, ref), "hide_lot"),
        ("tan_drum", "SELECT drum_no, hide_lot FROM tan_drum WHERE drum_no=? OR hide_lot=? LIMIT 1", (ref, ref)),
        ("tan_cert", "SELECT cert_no, drum_no FROM tan_cert WHERE cert_no=? OR drum_no=? LIMIT 1", (ref, ref)),
        ("neutral_retan", "SELECT drum_no FROM neutral_retan WHERE neut_no=? OR drum_no=? LIMIT 1", (ref, ref), "drum_no"),
        ("dye_fatliquor", "SELECT drum_no FROM dye_fatliquor WHERE dye_no=? OR drum_no=? LIMIT 1", (ref, ref), "drum_no"),
        ("dry_set", "SELECT drum_no FROM dry_set WHERE dry_no=? OR drum_no=? LIMIT 1", (ref, ref), "drum_no"),
    ]
    with connect() as conn:
        for spec in queries:
            table, sql, params = spec[0], spec[1], spec[2]
            try:
                r = conn.execute(sql, params).fetchone()
            except Exception:
                continue
            if not r:
                continue
            d = dict(r)
            for k, v in d.items():
                if v:
                    anchors[k] = str(v)
    return anchors


def resolve_shipment(ref: str) -> dict[str, Any] | None:
    """同源解析：先直查离厂册，再经八表锚点反查离厂册。"""
    ship = find_shipment(ref)
    if ship:
        return ship
    anchors = discover_anchors(ref)
    for key in ("ship_no", "cert_no", "hide_lot", "drum_no", "pallet_no"):
        val = anchors.get(key)
        if val:
            ship = find_shipment(val)
            if ship:
                return ship
    return None


def is_sealed_ref(ref: str) -> bool:
    return resolve_shipment(ref) is not None


def is_coach_marker(*values: Any) -> bool:
    """识别教练练习档痕迹：COACH 徽号、教练练习/教练档文案。"""
    for v in values:
        s = str(v or "")
        up = s.upper()
        if "COACH" in up or "教练练习" in s or "教练档" in s or "练习档" in s:
            return True
    return False


def _query_table_by_anchors(conn, table: str, ship: dict[str, Any], ref: str) -> list[dict[str, Any]]:
    h = ship.get("hide_lot")
    d = ship.get("drum_no")
    c = ship.get("cert_no")
    sql = f"SELECT * FROM {table} WHERE "
    clauses: list[str] = []
    params: list[Any] = []
    cols = _MATCH_COLS.get(table, [])
    if "hide_lot" in cols and h:
        clauses.append("hide_lot=?"); params.append(h)
    if "drum_no" in cols and d:
        clauses.append("drum_no=?"); params.append(d)
    if table == "tan_cert" and c:
        clauses.append("cert_no=?"); params.append(c)
    # 原始引用键本身（例如直接扫 LIME-03 业务号）也要落到对应行
    if ref:
        for col in cols:
            if col in ("hide_lot", "drum_no", "cert_no"):
                continue
            clauses.append(f"{col}=?"); params.append(ref)
    if not clauses:
        return []
    rows = conn.execute(sql + " OR ".join(clauses), params).fetchall()
    # 去重（同一行可能被多条件命中）并按 id 倒序
    seen: set[int] = set()
    out = []
    for r in rows:
        dct = dict(r)
        if dct.get("id") in seen:
            continue
        seen.add(dct.get("id"))
        out.append(dct)
    out.sort(key=lambda x: int(x.get("id") or 0), reverse=True)
    return out


def bloodline(ref: str = "") -> dict[str, Any]:
    """离厂批血缘集合：账实跨表联查的唯一读模型。

    返回 shipment（离厂册烙痕）+ anchors + 八表血缘行；教练轨数据永不进入。
    未命中离厂册时退化为按引用键的跨表联查（供总闸通用联读）。
    """
    ref = str(ref or "").strip()
    ship = resolve_shipment(ref)
    anchors = {
        "ship_no": (ship or {}).get("ship_no"),
        "cert_no": (ship or {}).get("cert_no"),
        "drum_no": (ship or {}).get("drum_no"),
        "hide_lot": (ship or {}).get("hide_lot"),
        "pallet_no": (ship or {}).get("pallet_no"),
    }
    rows: dict[str, list[dict[str, Any]]] = {}
    with connect() as conn:
        if ship:
            for table in _MATCH_COLS:
                rows[table] = _query_table_by_anchors(conn, table, ship, ref)
        elif ref:
            for table, cols in _MATCH_COLS.items():
                clauses = " OR ".join(f"{col}=?" for col in cols)
                try:
                    rs = conn.execute(
                        f"SELECT * FROM {table} WHERE {clauses} ORDER BY id DESC LIMIT 50",
                        [ref] * len(cols)).fetchall()
                    rows[table] = [dict(r) for r in rs]
                except Exception:
                    rows[table] = []
        else:
            for table in _MATCH_COLS:
                rows[table] = []
    return {
        "ref": ref,
        "sealed": bool(ship),
        "track": "shipped_bloodline" if ship else "cross_table",
        "shipment": ship,
        "anchors": anchors,
        "rows": rows,
        "note": ("离厂批血缘集合（只读定格）；教练意图包不在本集合内"
                 if ship else "未命中离厂册，按引用键跨表联查"),
    }


def seal_shipment(payload: dict[str, Any], actor: str = "dispatcher") -> dict[str, Any]:
    """烙离厂封存（装车交接完成动作）。

    同一事务内：校验证印存在 → 写 ship_book → 把封存由头写入证印详情。
    幂等：同一 ship_no 重复提交返回既有烙痕；同证印不得二次封条；不提供揭戳。
    """
    data = dict(payload or {})
    ship_no = str(data.get("ship_no") or "").strip()
    cert_no = str(data.get("cert_no") or "").strip()
    reason = str(data.get("seal_reason") or data.get("reason") or data.get("note") or "").strip()
    drum_no = str(data.get("drum_no") or "").strip()
    hide_lot = str(data.get("hide_lot") or "").strip()
    pallet_no = str(data.get("pallet_no") or "").strip()
    if not ship_no:
        raise ValueError("ship_no（出库条号）不能为空")
    if not cert_no:
        raise ValueError("cert_no（证印号）不能为空")
    if not reason:
        raise ValueError("seal_reason（封存由头）不能为空")

    now = now_iso()
    conn = connect()
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("BEGIN IMMEDIATE")
        cert = conn.execute("SELECT * FROM tan_cert WHERE cert_no=?", (cert_no,)).fetchone()
        if cert is None:
            raise ValueError(f"证印册无 {cert_no}，不能烙离厂封存")
        existing = conn.execute(
            "SELECT * FROM ship_book WHERE ship_no=?", (ship_no,)).fetchone()
        if existing is not None:
            if existing["cert_no"] != cert_no:
                raise ValueError(
                    f"出库条 {ship_no} 已绑定证印 {existing['cert_no']}，封存绑定不得改绑")
            ship_row = existing
        else:
            dup_cert = conn.execute(
                "SELECT ship_no FROM ship_book WHERE cert_no=?", (cert_no,)).fetchone()
            if dup_cert is not None:
                raise ValueError(
                    f"证印 {cert_no} 已随出库条 {dup_cert['ship_no']} 离厂封存，离厂戳不揭")
            cur = conn.execute(
                "INSERT INTO ship_book(ship_no, cert_no, drum_no, hide_lot, pallet_no, "
                "stamp, status, seal_reason, sealed_at, actor, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (ship_no, cert_no, drum_no or cert["drum_no"], hide_lot, pallet_no,
                 STAMP_UNLIFTABLE, SEALED_STATUS, reason, now, actor or "dispatcher",
                 now, now))
            ship_id = int(cur.lastrowid)
            ship_row = conn.execute(
                "SELECT * FROM ship_book WHERE id=?", (ship_id,)).fetchone()

        # 封存由头写证印详情（保留原证注），证印态定格为已签发
        old_note = str(cert["note"] or "")
        tag = f"【离厂封存·{ship_no}】{reason}"
        if tag not in old_note:
            new_note = tag if not old_note else f"{tag}；原证注：{old_note}"
        else:
            new_note = old_note
        conn.execute(
            "UPDATE tan_cert SET status='已签发', note=?, updated_at=? WHERE id=?",
            (new_note, now, cert["id"]))
        conn.commit()
        ship = dict(ship_row)
        cert_row = conn.execute(
            "SELECT * FROM tan_cert WHERE id=?", (cert["id"],)).fetchone()
        cert_out = dict(cert_row)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    audit("ship_book", int(ship["id"]), "seal",
          f"烙离厂封存 {ship_no}（托盘 {pallet_no or '-'}）：{reason}", actor)
    audit("tan_cert", int(cert_out["id"]), "ship-seal-detail",
          f"封存由头写入证印详情 {ship_no}", actor)
    return {"shipment": ship, "cert": cert_out}

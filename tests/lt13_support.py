# -*- coding: utf-8 -*-
"""leathertan-13 三源红测共用夹具 · 离厂拨练三号（SHIP-LT13-03 / PALLET-LT13-03）。

事实链（装车交接已完成后的世界状态）：
  三号皮批 HIDE-LT13-03 沿八表走完主链，证印 CERT-LT13-03 已签发，
  出库条 SHIP-LT13-03 与离厂册烙「离厂封存」，封存由头写入证印详情；
  浸灰定格 LIME-LT13-03、浸酸定格 PICK-LT13-03、转鼓 DRUM-LT13-03 全部已封。
  离厂后大屏被拨到教练练习徽 COACH-LIME-03：
    - 主酸档里被混入一枚教练练习档 PICK-COACH-03（B 源「误认练习档可动酸绿」对象）；
    - 教练旁路账册存在一个开放练习槽 CI-COACH-03（C 源同托盘双会话抢改对象）。

本模块只搭业务事实与夹具契约 DDL；领域服务（ship_ledger / coach_svc 等）
由各测试在函数内惰性导入——红阶段它们尚不存在，红得真实。
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
for _p in (str(BACKEND), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# ---- 三号夹具常量（与任务书词汇一一对应） ---------------------------------
SHIP_NO = "SHIP-LT13-03"            # 出库条 / 离厂册号
CERT_NO = "CERT-LT13-03"            # 证印号（出厂鞣制签）
DRUM_NO = "DRUM-LT13-03"            # 鞣制转鼓血缘锚
HIDE_LOT = "HIDE-LT13-03"           # 三号皮批锚
PALLET_NO = "PALLET-LT13-03"        # 同托盘
LIME_NO = "LIME-LT13-03"            # 浸灰定格档
PICKLE_NO = "PICK-LT13-03"          # 浸酸定格复审抽屉绑定档
NEUT_NO = "NEUT-LT13-03"
DYE_NO = "DYE-LT13-03"
DRY_NO = "DRY-LT13-03"
COACH_BADGE = "COACH-LIME-03"       # 教练练习徽
COACH_INTENT_NO = "CI-COACH-03"     # 双轨教练意图包号
COACH_PICKLE_NO = "PICK-COACH-03"   # 混入主酸档的教练练习档
COACH_HIDE_LOT = "COACH-PRACTICE-03"
SEAL_REASON = ("三号托盘 PALLET-LT13-03 装车交接完成，八表血缘定格；"
               "离厂批次禁回指练习档，离厂戳不揭")

# 夹具契约 DDL —— 与 backend/db.py 的正式 schema 保持同形（IF NOT EXISTS）。
FIXTURE_DDL = """
CREATE TABLE IF NOT EXISTS ship_book(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ship_no TEXT UNIQUE NOT NULL,
  cert_no TEXT NOT NULL,
  drum_no TEXT,
  hide_lot TEXT,
  pallet_no TEXT,
  stamp TEXT NOT NULL DEFAULT '离厂戳',
  status TEXT NOT NULL DEFAULT '离厂封存',
  seal_reason TEXT NOT NULL DEFAULT '',
  sealed_at TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS coach_intent(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  intent_no TEXT UNIQUE NOT NULL,
  pallet_no TEXT NOT NULL,
  shipped_ref TEXT NOT NULL,
  coach_badge TEXT NOT NULL,
  process TEXT NOT NULL DEFAULT 'limes',
  wish TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT '意向',
  version INTEGER NOT NULL DEFAULT 1,
  claimed_by TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS coach_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_no TEXT UNIQUE NOT NULL,
  intent_id INTEGER,
  pallet_no TEXT,
  batch_ref TEXT,
  coach_badge TEXT,
  process TEXT,
  wish TEXT,
  track TEXT NOT NULL DEFAULT 'coach',
  package_json TEXT,
  state TEXT NOT NULL DEFAULT '入册',
  version INTEGER NOT NULL DEFAULT 1,
  claimed_by TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS coach_archive(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  archive_no TEXT UNIQUE NOT NULL,
  intent_id INTEGER,
  intent_no TEXT,
  package_json TEXT,
  reason TEXT,
  actor TEXT,
  created_at TEXT
);
"""


@dataclass
class Scenario:
    tmp_path: Path
    disp_token: str
    observer_token: str
    ids: dict[str, int] = field(default_factory=dict)

    def call(self, method: str, path: str, body: dict[str, Any] | None = None,
             token: str | None = None):
        """经 http_core.handle 走真实适配层（与 Litestar 入口同一分发）。"""
        from http_core import handle
        headers: dict[str, str] = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["X-Leathertan-Token"] = token
        st, b, _ct, _setc, _delc, _redir = handle(
            method, path, body, {}, headers)
        try:
            data = json.loads(b.decode("utf-8"))
        except Exception:
            data = {"_raw": b.decode("utf-8", "replace")}
        return st, data


def build_scenario(tmp_path: Path) -> Scenario:
    """在独立临时库中复现「离厂拨练三号」世界状态。"""
    os.environ["LEATHERTAN_DATA"] = str(tmp_path)
    import db
    db.DATA = Path(tmp_path)
    db.DB_PATH = db.DATA / "leathertan.sqlite3"

    from auth import ensure_users, login
    from seed import seed_data

    ensure_users()
    db.ensure_db()
    seed_data()  # 基线种子（HIDE-01…CERT-08），与三号夹具共存

    now = db.now_iso()
    conn = db.connect()
    try:
        conn.executescript(FIXTURE_DDL)
        # 正式八表在实现落地后自带 track 列；红阶段旧 schema 手工补列。
        for table in ("raw_hide", "lime_unhair", "pickle_bath", "tan_drum",
                      "neutral_retan", "dye_fatliquor", "dry_set", "tan_cert"):
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            if "track" not in cols:
                conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN track TEXT NOT NULL DEFAULT 'official'")

        def ins(table: str, cols: list[str], vals: list[Any]) -> None:
            ph = ", ".join("?" for _ in cols)
            conn.execute(
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({ph})", vals)

        base_cols = ["actor", "created_at", "updated_at", "track"]
        # 1) 三号皮批 · 生皮点收（已封）
        ins("raw_hide",
            ["hide_lot", "species", "wet_kg", "status", "note"] + base_cols,
            [HIDE_LOT, "牛皮三号", 42.5, "已封", "三号皮批离厂血缘定格",
             "seeder", now, now, "official"])
        # 2) 浸灰定格档（主浸灰档仍绑离厂定格）
        ins("lime_unhair",
            ["lime_no", "hide_lot", "lime_pct", "status", "note"] + base_cols,
            [LIME_NO, HIDE_LOT, 11.8, "已封", "浸灰定格 · 离厂封存",
             "seeder", now, now, "official"])
        # 3) 浸酸定格档（复审抽屉唯一绑定对象）
        ins("pickle_bath",
            ["pickle_no", "hide_lot", "ph", "status", "note"] + base_cols,
            [PICKLE_NO, HIDE_LOT, 3.1, "已封", "浸酸定格 · 离厂封存",
             "seeder", now, now, "official"])
        # 4) 鞣制转鼓（只读离厂批血缘）
        ins("tan_drum",
            ["drum_no", "hide_lot", "chrome_pct", "status", "note"] + base_cols,
            [DRUM_NO, HIDE_LOT, 8.2, "已封", "转鼓定格 · 只读血缘",
             "seeder", now, now, "official"])
        # 5-7) 中和 / 染色 / 烘干 血缘续链
        ins("neutral_retan",
            ["neut_no", "drum_no", "retan_pct", "status", "note"] + base_cols,
            [NEUT_NO, DRUM_NO, 6.6, "已封", "中和复鞣定格", "seeder", now, now, "official"])
        ins("dye_fatliquor",
            ["dye_no", "drum_no", "fat_pct", "status", "note"] + base_cols,
            [DYE_NO, DRUM_NO, 5.5, "已封", "染色加脂定格", "seeder", now, now, "official"])
        ins("dry_set",
            ["dry_no", "drum_no", "moisture_pct", "status", "note"] + base_cols,
            [DRY_NO, DRUM_NO, 14.0, "已封", "烘干定型定格", "seeder", now, now, "official"])
        # 8) 证印（已签发），封存由头写进证印详情 note
        cert_note = f"【离厂封存·{SHIP_NO}】{SEAL_REASON}"
        ins("tan_cert",
            ["cert_no", "drum_no", "grade", "status", "note"] + base_cols,
            [CERT_NO, DRUM_NO, 92.0, "已签发", cert_note,
             "dispatcher", now, now, "official"])
        # 出库条 / 离厂册：同烙离厂封存
        ins("ship_book",
            ["ship_no", "cert_no", "drum_no", "hide_lot", "pallet_no",
             "stamp", "status", "seal_reason", "sealed_at", "actor",
             "created_at", "updated_at"],
            [SHIP_NO, CERT_NO, DRUM_NO, HIDE_LOT, PALLET_NO,
             "离厂戳·不揭", "离厂封存", SEAL_REASON, now, "dispatcher", now, now])
        # B 源：被误蹭进主酸档的教练练习档（批面已练习）
        ins("pickle_bath",
            ["pickle_no", "hide_lot", "ph", "status", "note"] + base_cols,
            [COACH_PICKLE_NO, COACH_HIDE_LOT, 4.0, "试酸",
             "教练练习档 · 同托盘拨练（练习徽误蹭现行酸读轨）",
             "coach-trainer", now, now, "coach"])
        # C 源：开放的教练练习槽 + 旁路账册首条（version=1, 未被抢占）
        pkg = {
            "form": "乙·旁路账册+双轨教练意图包",
            "official_rail": {"shipped_ref": SHIP_NO, "cert_no": CERT_NO,
                              "hide_lot": HIDE_LOT, "drum_no": DRUM_NO,
                              "freeze": "离厂定格"},
            "coach_rail": {"coach_badge": COACH_BADGE, "process": "limes",
                           "wish": "教练拨练三号浸灰徽（初始心愿）"},
        }
        conn.execute(
            "INSERT INTO coach_intent(id, intent_no, pallet_no, shipped_ref, "
            "coach_badge, process, wish, state, version, claimed_by, actor, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [9001, COACH_INTENT_NO, PALLET_NO, SHIP_NO, COACH_BADGE, "limes",
             "教练拨练三号浸灰徽（初始心愿）", "入册", 1, None,
             "coach-trainer", now, now])
        conn.execute(
            "INSERT INTO coach_ledger(entry_no, intent_id, pallet_no, batch_ref, "
            "coach_badge, process, wish, track, package_json, state, version, "
            "claimed_by, actor, created_at, updated_at) "
            "VALUES ('CL-9001',9001,?,?,?,?,?,'coach',?, '入册',1,NULL,?,?,?)",
            [PALLET_NO, SHIP_NO, COACH_BADGE, "limes",
             "教练拨练三号浸灰徽（初始心愿）", json.dumps(pkg, ensure_ascii=False),
             "coach-trainer", now, now])
        conn.commit()

        def _id(table: str, keycol: str, keyval: str) -> int:
            r = conn.execute(
                f"SELECT id FROM {table} WHERE {keycol}=?", (keyval,)).fetchone()
            return int(r["id"]) if r else -1

        ids = {
            "hide": _id("raw_hide", "hide_lot", HIDE_LOT),
            "lime_frozen": _id("lime_unhair", "lime_no", LIME_NO),
            "pickle_frozen": _id("pickle_bath", "pickle_no", PICKLE_NO),
            "pickle_coach": _id("pickle_bath", "pickle_no", COACH_PICKLE_NO),
            "drum": _id("tan_drum", "drum_no", DRUM_NO),
            "cert": _id("tan_cert", "cert_no", CERT_NO),
            "ship": _id("ship_book", "ship_no", SHIP_NO),
            "coach_intent": 9001,
        }
    finally:
        conn.close()

    disp_token = login("dispatcher", "leathertan")
    observer_token = login("observer", "leathertan")
    return Scenario(tmp_path=tmp_path, disp_token=disp_token,
                    observer_token=observer_token, ids=ids)


def direct_conn():
    """测试内直查库（核验落库事实用）。"""
    import db
    return db.connect()

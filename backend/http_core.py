# -*- coding: utf-8 -*-
"""Framework-agnostic handlers; adapters translate Request/Response."""
from __future__ import annotations

import json
from importlib import import_module
from pathlib import Path
import os

from auth import ensure_users, login, user_of
from db import ensure_db
from seed import seed_data
from session_util import COOKIE, TOKEN_HDR, current_user, require_login, require_write
from services.policy import policy_bundle
from services import GATE_MOD
from services import ship_ledger, coach_svc
from services import limes_svc, pickles_svc

FRONTEND = Path(os.environ.get("LAB_FRONTEND") or str(Path(__file__).resolve().parents[1] / "frontend"))


def boot() -> None:
    ensure_users()
    ensure_db()
    seed_data()


def json_bytes(data, status: int = 200):
    return status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"


def html_bytes(name: str):
    path = FRONTEND / name
    if not path.is_file():
        return 404, b"not found", "text/plain"
    return 200, path.read_text(encoding="utf-8").encode("utf-8"), "text/html; charset=utf-8"


def static_bytes(rel: str):
    base = FRONTEND.resolve()
    fp = (FRONTEND / rel).resolve()
    if not str(fp).startswith(str(base)) or not fp.is_file():
        return 404, b"not found", "text/plain"
    ctype = "application/octet-stream"
    if fp.suffix == ".css":
        ctype = "text/css; charset=utf-8"
    elif fp.suffix == ".js":
        ctype = "application/javascript; charset=utf-8"
    return 200, fp.read_bytes(), ctype


def _deny_login() -> tuple:
    return json_bytes({"error": "未登录"}, 401) + (None, None, None)


def _deny_write(e: PermissionError) -> tuple:
    return json_bytes({"error": str(e)}, 403) + (None, None, None)


def handle(method: str, path: str, body: dict | None, cookies: dict, headers: dict, path_params: dict | None = None):
    """Return (status, body_bytes, content_type, set_cookie|None, del_cookie|None, redirect|None)."""
    class R:
        pass
    req = R()
    req.cookies = cookies or {}
    req.headers = headers or {}
    req.json_body = body or {}
    req.query = {}
    if "?" in path:
        path, qs = path.split("?", 1)
        for part in qs.split("&"):
            if "=" in part:
                k, v = part.split("=", 1)
                req.query[k] = v

    path_params = path_params or {}

    def _user():
        return current_user(req)

    if method == "GET" and path == "/login":
        st, b, ct = html_bytes("login.html")
        return st, b, ct, None, None, None
    if method == "GET" and path in ("/", ""):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        # first page
        from services import FIRST_PAGE
        st, b, ct = html_bytes(f"{FIRST_PAGE}.html")
        return st, b, ct, None, None, None
    if method == "GET" and path.endswith(".html"):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        st, b, ct = html_bytes(path.lstrip("/"))
        return st, b, ct, None, None, None
    if method == "GET" and path.startswith("/static/"):
        st, b, ct = static_bytes(path[len("/static/"):])
        return st, b, ct, None, None, None

    if method == "POST" and path == "/api/login":
        token = login(str((body or {}).get("username") or ""), str((body or {}).get("password") or ""))
        if not token:
            return json_bytes({"error": "用户名或密码错误"}, 401) + (None, None, None)
        st, b, ct = json_bytes({"ok": True, "user": user_of(token), "token": token})
        return st, b, ct, (COOKIE, token), None, None
    if method == "POST" and path == "/api/logout":
        st, b, ct = json_bytes({"ok": True})
        return st, b, ct, None, COOKIE, None
    if method == "GET" and path == "/api/me":
        try:
            u = require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes({"user": u}) + (None, None, None)
    if method == "GET" and path == "/api/policy":
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes(policy_bundle()) + (None, None, None)

    gate = import_module(f"services.{GATE_MOD}")
    if method == "GET" and path.startswith("/api/gate/snapshot"):
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes(gate.snapshot(req.query.get("ref") or req.query.get("batch_no") or "")) + (None, None, None)
    if method == "GET" and path == "/api/gate/triage":
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes(gate.triage()) + (None, None, None)
    if method == "GET" and path == "/api/gate/board":
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes(gate.board()) + (None, None, None)

    # ================= leathertan-13 · 离厂封存 / 教练旁路 专口 =================
    # 证印出库 · 烙离厂封存（封存由头写证印详情）
    if method == "POST" and path == "/api/ship/seal":
        try:
            u = require_write(req)
        except PermissionError as e:
            return _deny_write(e)
        try:
            out = ship_ledger.seal_shipment(body or {}, u["username"])
        except ValueError as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)
        return json_bytes({"item": out}) + (None, None, None)

    # 证印离厂册（出库条台账，只读）
    if method == "GET" and path == "/api/ship/book":
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes({"items": ship_ledger.list_book()}) + (None, None, None)

    # 离厂戳边 ↔ 批档跨表账实联查（同源血缘集合）
    if method == "GET" and path == "/api/ship/bloodline":
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes(ship_ledger.bloodline(req.query.get("ref") or "")) + (None, None, None)

    # 浸灰练习屏 · 扫码闸（绿/红由 limes 服务按离厂血缘+教练轨独立裁决）
    if method == "POST" and path == "/api/limes/scan":
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        b = body or {}
        gate_out = limes_svc.scan_gate(str(b.get("code") or ""),
                                       str(b.get("session_id") or ""))
        return json_bytes(gate_out) + (None, None, None)

    # 浸酸复审抽屉（绑定离厂定格；练习档隔离不可动绿）
    if method == "GET" and path == "/api/pickles/review":
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes(pickles_svc.review_drawer(req.query.get("ref") or "")) + (None, None, None)

    # 浸酸复审 · 动酸绿
    if method == "POST" and path == "/api/pickles/review-green":
        try:
            u = require_write(req)
        except PermissionError as e:
            return _deny_write(e)
        try:
            item_id = int((body or {}).get("item_id"))
            out = pickles_svc.review_green(item_id, u["username"])
        except (ValueError, TypeError) as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)
        return json_bytes({"item": out}) + (None, None, None)

    # 教练意图包 / 旁路账册 / 只读归档层（独立读轨）
    if method == "GET" and path == "/api/coach/packages":
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes({"items": coach_svc.list_packages()}) + (None, None, None)
    if method == "GET" and path == "/api/coach/ledger":
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes({"items": coach_svc.list_ledger()}) + (None, None, None)
    if method == "GET" and path == "/api/coach/archive":
        try:
            require_login(req)
        except PermissionError:
            return _deny_login()
        return json_bytes({"items": coach_svc.list_archive()}) + (None, None, None)

    # 教练练习心愿 → 旁路账册 + 双轨意图包（形态乙唯一合法落点）
    if method == "POST" and path == "/api/coach/wish":
        try:
            u = require_write(req)
        except PermissionError as e:
            return _deny_write(e)
        b = body or {}
        try:
            out = coach_svc.record_wish(b, u["username"], str(b.get("session_id") or ""))
        except ValueError as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)
        return json_bytes({"item": out}) + (None, None, None)

    # 同托盘双会话抢改练习（争用裁决；一路 200 / 一路 409）
    if method == "POST" and path == "/api/coach/grab":
        try:
            u = require_write(req)
        except PermissionError as e:
            return _deny_write(e)
        b = body or {}
        try:
            item = coach_svc.grab_by_slot(
                str(b.get("pallet_no") or ""),
                str(b.get("coach_badge") or ""),
                wish=b.get("wish"),
                session_id=str(b.get("session_id") or ""),
                actor=u["username"],
                expected_version=b.get("expected_version"),
            )
        except coach_svc.CoachConflictError as e:
            return json_bytes({"error": str(e), "conflict": True}, 409) + (None, None, None)
        except ValueError as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)
        return json_bytes({"item": item}) + (None, None, None)

    # 教练包沉只读归档层
    if method == "POST" and path.startswith("/api/coach/") and path.endswith("/archive"):
        try:
            u = require_write(req)
        except PermissionError as e:
            return _deny_write(e)
        parts = path.strip("/").split("/")
        try:
            cid = int(parts[2])
        except Exception:
            return json_bytes({"error": "bad intent id"}, 400) + (None, None, None)
        b = body or {}
        try:
            item = coach_svc.archive_intent(
                cid, u["username"], str(b.get("reason") or "教练包沉只读归档层"))
        except ValueError as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)
        return json_bytes({"item": item}) + (None, None, None)

    from services import API_MAP
    for slug, modname in API_MAP.items():
        base = f"/api/{slug}"
        if path == base and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return _deny_login()
            svc = import_module(f"services.{modname}")
            return json_bytes({"items": svc.list_items()}) + (None, None, None)
        if path == base + "/summary" and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return _deny_login()
            svc = import_module(f"services.{modname}")
            return json_bytes(svc.summarize()) + (None, None, None)
        if path == base and method == "POST":
            try:
                u = require_write(req)
            except PermissionError as e:
                return _deny_write(e)
            svc = import_module(f"services.{modname}")
            try:
                item = svc.create_item(body or {}, u["username"])
            except ValueError as e:
                return json_bytes({"error": str(e)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)
        if path.startswith(base + "/") and path.endswith("/status") and method == "POST":
            try:
                u = require_write(req)
            except PermissionError as e:
                return _deny_write(e)
            parts = path.strip("/").split("/")
            # api/{slug}/{id}/status
            try:
                item_id = int(parts[2])
            except Exception:
                return json_bytes({"error": "bad id"}, 400) + (None, None, None)
            svc = import_module(f"services.{modname}")
            try:
                item = svc.update_status(item_id, str((body or {}).get("status") or ""), u["username"])
            except ValueError as e:
                return json_bytes({"error": str(e)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)

    return 404, b"not found", "text/plain", None, None, None

window.LT = {
  tokenKey: "leathertan_token",
  getToken() { try { return sessionStorage.getItem(this.tokenKey) || ""; } catch (_) { return ""; } },
  setToken(token) {
    try {
      if (token) sessionStorage.setItem(this.tokenKey, token);
      else sessionStorage.removeItem(this.tokenKey);
    } catch (_) {}
  },
  headers(extra) {
    const h = Object.assign({}, extra || {});
    const token = this.getToken();
    if (token) h["X-Leathertan-Token"] = token;
    return h;
  },
  wireChrome() {
    const btn = document.getElementById("btn-logout");
    if (btn && !btn.dataset.bound) {
      btn.dataset.bound = "1";
      btn.onclick = async () => {
        try { await this.post("/api/logout", {}); } catch (_) {}
        this.setToken("");
        location.href = "/login";
      };
    }
  },
  async boot(title) {
    this.wireChrome();
    let me = null;
    try { me = await this.get("/api/me"); } catch (_) { me = null; }
    if (!me || !me.user) { location.href = "/login"; return; }
    const banner = document.getElementById("session-banner");
    if (banner) banner.textContent = me.user.username + " · " + me.user.role + (title ? " · " + title : "");
    LT.role = me.user.role || "observer";
    if (LT.role !== "dispatcher") {
      document.querySelectorAll("[data-write-only]").forEach((el) => {
        el.style.opacity = .5;
        el.querySelectorAll("input,button,select,textarea").forEach(i => i.disabled = true);
      });
    }
    this.renderChainHint();
  },
  role: "",
  esc(v) {
    return String(v === null || v === undefined ? "" : v).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  },
  /** leathertan-13：离厂批血缘集合同源渲染（证印册页 / 转鼓页共用）。 */
  renderBloodline(el, bl) {
    if (!el) return;
    bl = bl || {};
    const a = bl.anchors || {};
    const tables = Object.entries(bl.rows || {});
    const anchorKv = [
      ["出库条 ship_no", a.ship_no], ["证印 cert_no", a.cert_no],
      ["转鼓 drum_no", a.drum_no], ["皮批 hide_lot", a.hide_lot], ["托盘 pallet_no", a.pallet_no]
    ].map(([k, v]) => `<span>${k}：<b>${this.esc(v || "—")}</b></span>`).join("");
    const counts = tables.map(([t, rs]) =>
      `<span class="chip ${rs && rs.length ? "ok" : "warn"}">${this.esc(t)} · ${(rs || []).length} 行</span>`).join(" ");
    el.innerHTML =
      `<div class="kv">${anchorKv}</div>` +
      `<p><span class="chip ${bl.sealed ? "ok" : "warn"}">${bl.sealed ? "已命中离厂封存册" : "未命中离厂册（跨表联查）"}</span> ` +
      `<span class="muted">${this.esc(bl.note || "")}</span></p>` +
      `<div class="bl-counts" style="margin:8px 0;display:flex;flex-wrap:wrap;gap:6px">${counts}</div>` +
      tables.filter(([, rs]) => rs && rs.length).map(([t, rs]) =>
        `<details open style="margin:8px 0"><summary class="section-sub" style="cursor:pointer">${this.esc(t)}（${rs.length} 行 · 只读定格）</summary><div id="bl-table-${this.esc(t)}"></div></details>`
      ).join("");
    tables.forEach(([t, rs]) => {
      if (rs && rs.length) {
        this.renderTable(document.getElementById("bl-table-" + t), rs,
          ["id", "status", "track", "note"]);
      }
    });
  },
  renderChainHint() {
    const box = document.getElementById("triage-hint");
    if (!box) return;
    this.get("/api/gate/triage").then((data) => {
      if (!data.items || !data.items.length) {
        box.innerHTML = '<span class="chip ok">当前无阻断提示</span>';
        return;
      }
      box.innerHTML = `<p class="muted">共 ${data.count} 条</p><ul>` +
        data.items.slice(0, 12).map(i => `<li><span class="chip warn">${i.kind}</span> ${i.ref} · ${i.text}</li>`).join("") +
        "</ul>";
    }).catch((e) => { box.textContent = e.message || String(e); });
  },
  renderReadiness(el, readiness) {
    if (!el || !readiness) return;
    el.innerHTML = `<p>${readiness.summary_zh || ""}</p>` + (readiness.checks || []).map(c =>
      `<div class="chip ${c.ok ? "ok" : "warn"}">${c.title}: ${c.ok ? "可继续" : "阻断"}</div> <span class="muted">${c.detail}</span><br/>`
    ).join("");
  },
  async get(url) {
    const r = await fetch(url, { credentials: "same-origin", headers: this.headers() });
    if (r.status === 401) { this.setToken(""); location.href = "/login"; throw new Error("未登录"); }
    return r.json();
  },
  async post(url, body) {
    const r = await fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(body || {})
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
    return data;
  },
  async api(method, url, body) {
    if (method === "GET") return this.get(url);
    const data = await this.post(url, body);
    if (data.token) this.setToken(data.token);
    return data;
  },
  renderTable(el, rows, prefer) {
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = "<p class=\"muted\">暂无数据</p>"; return; }
    const keys = prefer && prefer.length ? [...new Set([...prefer, ...Object.keys(rows[0])])] : Object.keys(rows[0]);
    el.innerHTML = "<table><thead><tr>" + keys.map(k => `<th>${k}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map(r => "<tr>" + keys.map(k => `<td>${r[k] ?? ""}</td>`).join("") + "</tr>").join("") + "</tbody></table>";
  },
  flash(msg, err) {
    const bar = document.getElementById("flash-bar");
    if (!bar) { alert(msg); return; }
    bar.classList.remove("hidden");
    bar.classList.toggle("err", !!err);
    bar.textContent = String(msg && msg.message ? msg.message : msg);
  }
};
LT.wireChrome();

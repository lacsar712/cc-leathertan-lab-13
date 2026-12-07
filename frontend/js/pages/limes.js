/* 皮革鞣制台 · 浸灰脱毛（leathertan-13：教练扫码闸 + 旁路账册面板） */
(function () {
  const api = "/api/limes";
  const title = "浸灰脱毛";
  const $ = (id) => document.getElementById(id);

  async function refresh() {
    const rows = await LT.get(api);
    LT.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "track", "note"]);
    const sum = await LT.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  /* ---- A 源：浸灰大屏扫码闸 ---- */
  function renderScan(g) {
    const out = $("scan-out");
    const ok = !!g.green;
    const titleLine = ok ? "绿灯放行 · 现行在制官方浸灰批" : "红灯拦截 · 扫码闸不放行回拨";
    let details = "";
    if (g.shipment) {
      const s = g.shipment;
      details +=
        '<div class="kv">' +
        `<span>出库条：<b>${LT.esc(s.ship_no)}</b></span>` +
        `<span>离厂状态：<b>${LT.esc(s.status)}</b></span>` +
        `<span>离厂戳：<span class="stamp-tag">${LT.esc(s.stamp)}</span></span>` +
        `<span>托盘：<b>${LT.esc(s.pallet_no || "—")}</b></span>` +
        `<span>证印：<b>${LT.esc(s.cert_no || "—")}</b></span>` +
        `<span>皮批：<b>${LT.esc(s.hide_lot || "—")}</b></span></div>` +
        `<p class="muted">封存由头：${LT.esc(s.seal_reason || "")}</p>`;
      if (g.lime) {
        details += `<p>绑定定格浸灰档：<b>${LT.esc(g.lime.lime_no)}</b>（状态 ${LT.esc(g.lime.status)}，track=${LT.esc(g.lime.track || "official")}）</p>`;
      }
    }
    if (g.coach) {
      const c = g.coach;
      details +=
        '<div class="kv">' +
        `<span>教练意图包：<b>${LT.esc(c.intent_no)}</b></span>` +
        `<span>包状态：<b>${LT.esc(c.state)}</b> v${LT.esc(c.version)}</span>` +
        `<span>教练徽：<b>${LT.esc(c.coach_badge)}</b></span>` +
        `<span>抢占会话：<b>${LT.esc(c.claimed_by || "未抢占")}</b></span></div>`;
    }
    if (g.lime && !g.shipment && !g.coach) {
      details += `<p>命中浸灰档：<b>${LT.esc(g.lime.lime_no)}</b>（皮批 ${LT.esc(g.lime.hide_lot)}，状态 ${LT.esc(g.lime.status)}）</p>`;
    }
    out.innerHTML =
      `<div class="gate-result ${ok ? "gate-green" : "gate-red"}">` +
      `<div><span class="gate-light ${ok ? "green" : "red"}"></span>` +
      `<span class="gate-title">${titleLine}</span>` +
      `<span class="chip ${ok ? "ok" : "warn"}" style="margin-left:8px">track=${LT.esc(g.track)}</span></div>` +
      `<p style="margin:8px 0 0">${LT.esc(g.reason || "")}</p>${details}</div>`;
  }

  async function scanCode() {
    const code = $("scan-code").value.trim();
    const out = $("scan-out");
    out.innerHTML = '<p class="muted">扫码核验中…</p>';
    try {
      const g = await LT.post("/api/limes/scan", { code: code });
      renderScan(g);
    } catch (e) {
      out.innerHTML = `<div class="gate-result gate-red"><span class="gate-light red"></span>` +
        `<span class="gate-title">核验失败</span><p>${LT.esc(e.message || String(e))}</p></div>`;
    }
  }

  /* ---- 形态乙：教练意图包 + 旁路流水（独立读轨） ---- */
  async function refreshCoach() {
    const [pk, lg] = await Promise.all([
      LT.get("/api/coach/packages"),
      LT.get("/api/coach/ledger")
    ]);
    const el = $("coach-packages-table");
    const rows = pk.items || [];
    if (!rows.length) {
      el.innerHTML = '<p class="muted">暂无教练意图包；离厂后拨教练档的心愿请用上方表单写入旁路账册。</p>';
    } else {
      const writer = LT.role === "dispatcher";
      el.innerHTML =
        "<table><thead><tr>" +
        ["id", "意图包号", "教练徽", "托盘", "锚定离厂批", "工序", "心愿", "状态", "版本", "抢占会话", writer ? "操作" : ""].map((h) => `<th>${h}</th>`).join("") +
        "</tr></thead><tbody>" +
        rows.map((r) => "<tr class=\"" + (r.state === "归档" ? "frozen-row" : "") + "\">" +
          `<td>${r.id}</td>` +
          `<td>${LT.esc(r.intent_no)}</td>` +
          `<td>${LT.esc(r.coach_badge)}</td>` +
          `<td>${LT.esc(r.pallet_no)}</td>` +
          `<td>${LT.esc(r.shipped_ref)}</td>` +
          `<td>${LT.esc(r.process)}</td>` +
          `<td>${LT.esc(r.wish)}</td>` +
          `<td><span class="chip ${r.state === "归档" ? "ok" : "warn"}">${LT.esc(r.state)}</span></td>` +
          `<td>v${LT.esc(r.version)}</td>` +
          `<td>${LT.esc(r.claimed_by || "—")}</td>` +
          (writer
            ? `<td>${r.state !== "归档"
                ? `<button type="button" class="mini-btn" data-archive="${r.id}">沉归档层</button>`
                : '<span class="muted">只读归档</span>'}</td>`
            : "<td><span class=\"muted\">observer 只读</span></td>") +
          "</tr>").join("") + "</tbody></table>";
      el.querySelectorAll("button[data-archive]").forEach((b) => {
        b.onclick = async () => {
          try {
            await LT.post(`/api/coach/${b.dataset.archive}/archive`,
              { reason: "浸灰练习屏操作：教练包沉只读归档层" });
            LT.flash("教练意图包已沉入只读归档层，此后不可再改", false);
            await refreshCoach();
          } catch (e) { LT.flash(e, true); }
        };
      });
    }
    LT.renderTable($("coach-ledger-table"), (lg.items || []).slice(0, 15),
      ["entry_no", "intent_id", "coach_badge", "state", "version", "claimed_by", "created_at"]);
  }

  function bind() {
    LT.wireChrome();
    $("btn-refresh").onclick = () => refresh().catch((e) => LT.flash(e, true));
    $("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await LT.post(api, body);
        LT.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { LT.flash(ex, true); }
    };
    $("btn-cross").onclick = async () => {
      try {
        const ref = $("cross-ref").value.trim();
        const out = await LT.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        $("cross-out").textContent = JSON.stringify(out, null, 2);
        LT.renderReadiness($("readiness-box"), out.readiness);
      } catch (ex) { LT.flash(ex, true); }
    };

    $("btn-scan").onclick = () => scanCode();
    $("scan-code").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); scanCode(); } });
    $("btn-coach-refresh").onclick = () => refreshCoach().catch((e) => LT.flash(e, true));
    $("coach-wish-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        const out = await LT.post("/api/coach/wish", body);
        LT.flash(`练习心愿已入旁路账册：意图包 ${out.item.intent.intent_no} / 流水 ${out.item.ledger_entry}（主浸灰档未立项）`, false);
        e.target.reset();
        await refreshCoach();
      } catch (ex) { LT.flash(ex, true); }
    };
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await LT.boot(title);
        await refresh();
        refreshCoach().catch((e) => LT.flash(e, true));
        scanCode();  // 自动复现「教练徽点亮大屏」的裁决现场
      } catch (e) { LT.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();

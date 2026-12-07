/* 皮革鞣制台 · 软化浸酸（leathertan-13：浸酸复审抽屉 + 练习档隔离桶） */
(function () {
  const api = "/api/pickles";
  const title = "软化浸酸";
  const $ = (id) => document.getElementById(id);

  async function refresh() {
    const rows = await LT.get(api);
    LT.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "track", "note"]);
    const sum = await LT.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  /* ---- B 源：浸酸复审抽屉 ---- */
  function drawerHead(d) {
    if (d.shipment) {
      const s = d.shipment;
      return `<div class="gate-result gate-red">` +
        `<div><span class="gate-light red"></span><span class="gate-title">复审绑定离厂封存批</span> ` +
        `<span class="stamp-tag">${LT.esc(s.stamp)}</span></div>` +
        '<div class="kv" style="margin-top:8px">' +
        `<span>出库条：<b>${LT.esc(s.ship_no)}</b></span>` +
        `<span>状态：<b>${LT.esc(s.status)}</b></span>` +
        `<span>证印：<b>${LT.esc(s.cert_no || "—")}</b></span>` +
        `<span>皮批：<b>${LT.esc(s.hide_lot || "—")}</b></span></div>` +
        `<p class="muted" style="margin-bottom:0">封存由头：${LT.esc(s.seal_reason || "")}</p></div>`;
    }
    return `<div class="gate-result"><div><span class="gate-light red"></span>` +
      `<span class="gate-title">未命中离厂封存册</span> ` +
      `<span class="chip warn">read_track=${LT.esc(d.read_track || "cross_table")}</span></div>` +
      `<p class="muted" style="margin-bottom:0">${LT.esc(d.rule || "请输入离厂批锚点后拉开抽屉")}</p></div>`;
  }

  function renderDrawer(d) {
    const box = $("review-drawer");
    const writer = LT.role === "dispatcher";
    let html = drawerHead(d);

    if (d.frozen) {
      const f = d.frozen;
      html += `<h3 class="section-sub">绑定定格酸档 · 复审只出绿 attestation（状态不改、封条不揭）</h3>` +
        "<table><thead><tr>" +
        ["id", "pickle_no", "hide_lot", "ph", "状态", "备注", "酸绿", "操作"].map((h) => `<th>${h}</th>`).join("") +
        "</tr></thead><tbody><tr class=\"frozen-row\">" +
        `<td>${f.id}</td><td>${LT.esc(f.pickle_no)}</td><td>${LT.esc(f.hide_lot)}</td><td>${LT.esc(f.ph)}</td>` +
        `<td><span class="chip ok">${LT.esc(f.status)}</span></td>` +
        `<td>${LT.esc(f.note || "")}</td>` +
        `<td>${d.green ? '<span class="chip ok">复审确认绿</span>' : '<span class="chip warn">待复审</span>'}</td>` +
        `<td>${writer
          ? `<button type="button" class="mini-btn" id="btn-review-green" data-id="${d.actionable_item_id}">复审确认动酸绿</button>`
          : '<span class="muted">observer 只读（403）</span>'}</td>` +
        "</tr></tbody></table>";
    } else {
      html += '<p class="muted">该锚点的离厂血缘中没有定格酸档。</p>';
    }

    const practice = d.practice || [];
    html += `<h3 class="section-sub">教练练习隔离桶（${practice.length}）· 展示但永不可动酸绿</h3>`;
    if (!practice.length) {
      html += '<p class="muted">无教练练习档混入浸酸主读轨。</p>';
    } else {
      html += "<table><thead><tr>" +
        ["id", "pickle_no", "hide_lot", "ph", "状态", "轨", "隔离原因", "裁决"].map((h) => `<th>${h}</th>`).join("") +
        "</tr></thead><tbody>" +
        practice.map((r) => "<tr class=\"quarantine-row\">" +
          `<td>${r.id}</td><td>${LT.esc(r.pickle_no)}</td><td>${LT.esc(r.hide_lot)}</td><td>${LT.esc(r.ph)}</td>` +
          `<td><span class="chip warn">${LT.esc(r.status)}</span></td>` +
          `<td>${LT.esc(r.track || "coach")}</td>` +
          `<td>${LT.esc(r.quarantine_reason || "教练练习档隔离")}</td>` +
          '<td><span class="chip warn">禁动酸绿</span></td></tr>').join("") +
        "</tbody></table>";
    }

    const pp = d.practice_packages || [];
    if (pp.length) {
      html += `<h3 class="section-sub">教练轨酸工序意图包（旁路只读）</h3><ul>` +
        pp.slice(0, 8).map((p) => `<li><span class="chip warn">${LT.esc(p.state)}</span> ` +
          `${LT.esc(p.intent_no)} · ${LT.esc(p.coach_badge)} · ${LT.esc(p.wish || "")}</li>`).join("") +
        "</ul>";
    }
    html += `<p class="muted" style="margin-top:8px">规则：${LT.esc(d.rule || "")}</p>`;
    box.innerHTML = html;

    const btn = $("btn-review-green");
    if (btn) {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          const r = await LT.post("/api/pickles/review-green", { item_id: Number(btn.dataset.id) });
          const res = r.item || {};
          LT.flash(res.message || "浸酸复审绿已确认", false);
          await loadReview();
          await refresh();
        } catch (e) {
          LT.flash("动酸绿被挡：" + (e.message || String(e)), true);
          btn.disabled = false;
        }
      };
    }
  }

  async function loadReview() {
    const ref = $("review-ref").value.trim();
    const box = $("review-drawer");
    box.innerHTML = '<p class="muted">抽屉拉开中…</p>';
    try {
      const d = await LT.get("/api/pickles/review?ref=" + encodeURIComponent(ref));
      renderDrawer(d);
    } catch (e) {
      box.innerHTML = `<div class="gate-result gate-red">抽屉读取失败：${LT.esc(e.message || String(e))}</div>`;
    }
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
    $("btn-review-load").onclick = () => loadReview();
    $("review-ref").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); loadReview(); } });
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await LT.boot(title);
        await refresh();
        loadReview();  // 默认拉开 SHIP-LT13-03 复审抽屉
      } catch (e) { LT.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();

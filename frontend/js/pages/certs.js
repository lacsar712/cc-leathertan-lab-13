/* 皮革鞣制台 · 出厂鞣制签（leathertan-13：证印离厂册 + 烙封存 + 血缘联查） */
(function () {
  const api = "/api/certs";
  const title = "出厂鞣制签";
  const $ = (id) => document.getElementById(id);

  async function refresh() {
    const rows = await LT.get(api);
    LT.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "cert_no", "status", "note"]);
    const sum = await LT.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  /* ---- 证印离厂册 ---- */
  async function refreshBook() {
    const data = await LT.get("/api/ship/book");
    const rows = data.items || [];
    const el = $("ship-book-table");
    if (!rows.length) {
      el.innerHTML = '<p class="muted">离厂册尚无烙痕：装车交接完成后用下方表单核验证印并烙「离厂封存」。</p>';
      return;
    }
    el.innerHTML =
      "<table><thead><tr>" +
      ["id", "出库条 ship_no", "证印 cert_no", "转鼓", "皮批", "托盘", "离厂戳", "状态", "封存由头", "烙痕时间", "操作人"].map((h) => `<th>${h}</th>`).join("") +
      "</tr></thead><tbody>" +
      rows.map((r) => "<tr class=\"frozen-row\">" +
        `<td>${r.id}</td>` +
        `<td><b>${LT.esc(r.ship_no)}</b></td>` +
        `<td>${LT.esc(r.cert_no)}</td>` +
        `<td>${LT.esc(r.drum_no || "—")}</td>` +
        `<td>${LT.esc(r.hide_lot || "—")}</td>` +
        `<td>${LT.esc(r.pallet_no || "—")}</td>` +
        `<td><span class="stamp-tag">${LT.esc(r.stamp)}</span></td>` +
        `<td><span class="chip seal">${LT.esc(r.status)}</span></td>` +
        `<td>${LT.esc(r.seal_reason || "")}</td>` +
        `<td>${LT.esc(r.sealed_at || r.created_at || "")}</td>` +
        `<td>${LT.esc(r.actor || "")}</td>` +
        "</tr>").join("") + "</tbody></table>";
  }

  /* ---- 离厂戳边 ↔ 批档跨表账实联查 ---- */
  async function loadBloodline() {
    const ref = $("bl-ref").value.trim();
    const box = $("bloodline-out");
    box.innerHTML = '<p class="muted">血缘联查中…</p>';
    try {
      const bl = await LT.get("/api/ship/bloodline?ref=" + encodeURIComponent(ref));
      LT.renderBloodline(box, bl);
    } catch (e) {
      box.innerHTML = `<div class="gate-result gate-red">血缘联查失败：${LT.esc(e.message || String(e))}</div>`;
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

    $("btn-book-refresh").onclick = () => refreshBook().catch((e) => LT.flash(e, true));
    $("btn-bloodline").onclick = () => loadBloodline();
    $("bl-ref").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); loadBloodline(); } });
    $("seal-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        const out = await LT.post("/api/ship/seal", body);
        const sh = out.item && out.item.shipment;
        LT.flash(`已烙离厂封存：${sh ? sh.ship_no : body.ship_no}（戳=${sh ? sh.stamp : "离厂戳·不揭"}）；封存由头已写入证印详情`, false);
        await Promise.all([refreshBook(), refresh()]);
        await loadBloodline();
      } catch (ex) { LT.flash("烙封存被挡：" + (ex.message || String(ex)), true); }
    };
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await LT.boot(title);
        await refresh();
        refreshBook().catch((e) => LT.flash(e, true));
        loadBloodline();
      } catch (e) { LT.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();

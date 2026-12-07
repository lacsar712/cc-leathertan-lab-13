/* 皮革鞣制台 · 鞣制转鼓（leathertan-13：离厂批血缘只读面板） */
(function () {
  const api = "/api/drums";
  const title = "鞣制转鼓";
  const $ = (id) => document.getElementById(id);

  async function refresh() {
    const rows = await LT.get(api);
    LT.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "drum_no", "hide_lot", "status", "track", "note"]);
    const sum = await LT.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  async function loadDrumBlood() {
    const ref = $("drum-bl-ref").value.trim();
    const box = $("drum-bl-out");
    box.innerHTML = '<p class="muted">离厂血缘联查中…</p>';
    try {
      const bl = await LT.get("/api/ship/bloodline?ref=" + encodeURIComponent(ref));
      LT.renderBloodline(box, bl);
      const drums = (bl.rows && bl.rows.tan_drum) || [];
      if (drums.length) {
        const frozen = drums.some((r) => ["已封", "已签发"].includes(String(r.status)));
        const note = document.createElement("p");
        note.className = frozen ? "muted" : "muted";
        note.innerHTML = frozen
          ? '<span class="chip seal">转鼓血缘已随离厂封存定格（只读）</span> 对该鼓的状态改写将被后端拒绝。'
          : '<span class="chip warn">命中的转鼓行尚非定格态</span>';
        box.appendChild(note);
      }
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
    $("btn-drum-bl").onclick = () => loadDrumBlood();
    $("drum-bl-ref").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); loadDrumBlood(); } });
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await LT.boot(title);
        await refresh();
        loadDrumBlood();
      } catch (e) { LT.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();

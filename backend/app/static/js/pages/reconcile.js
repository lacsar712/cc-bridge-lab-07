import { api, badge, esc, mountShell } from "../api.js";

async function refresh() {
  const list = (await api("/api/reconcile")).列表;
  document.getElementById("tb").innerHTML = list.map((r) => `
    <tr>
      <td>${esc(r.编号)}</td>
      <td>${esc(r.走廊编号)}</td>
      <td>${esc(r.业务日)}</td>
      <td>${esc(r.锁定合计)}</td>
      <td>${esc(r.铸入合计)}</td>
      <td>${esc(r.回退合计)}</td>
      <td>${esc(r.差额)}</td>
      <td>${badge(r.结论, window.__状态色)}</td>
      <td>${r.影子铸入笔数 ? `<span class="badge bad">影子 ${esc(r.影子铸入笔数)}</span>` : "—"}</td>
      <td class="mono">${esc(r.警示 || "")}</td>
      <td>${esc(r.生成于)}</td>
    </tr>`).join("") || "<tr><td colspan=11>暂无</td></tr>";
}

async function 刷影子(走廊编号) {
  const 影 = (await api("/api/reconcile/shadow?走廊编号=" + encodeURIComponent(走廊编号))).列表;
  document.getElementById("shadow").innerHTML = 影.map((r) => `
    <tr>
      <td>${esc(r.锁定编号)}</td>
      <td>${esc(r.回退编号)} <span class="mute">(${esc(r.回退状态)})</span></td>
      <td>${esc(r.铸入编号)}</td>
      <td class="mono">${esc(r.目标交易哈希)}</td>
      <td>${esc(r.金额)}</td>
      <td><span class="badge bad">回退后铸影·禁铸违规</span></td>
    </tr>`).join("") || "<tr><td colspan=6>无影子双写</td></tr>";
}

async function main() {
  await mountShell("贯验");
  const corridors = (await api("/api/corridors")).列表;
  document.getElementById("main").innerHTML = `
    <div class="panel">
      <h2>双边贯验</h2>
      <div class="row">
        <label>走廊<select id="走廊">${corridors.map((c) => `<option value="${esc(c.编号)}">${esc(c.编号)} · ${esc(c.名称)}</option>`).join("")}</select></label>
        <button class="次" id="preview">预览</button>
        <button id="run">生成报告</button>
      </div>
      <pre id="prev" class="mono" style="white-space:pre-wrap;color:var(--mute)"></pre>
      <p class="提示" id="msg"></p>
    </div>
    <div class="panel"><h2>影子边同票联查（回退后仍铸入）</h2>
      <table><thead><tr><th>锁定</th><th>回退</th><th>铸入</th><th>目标哈希</th><th>金额</th><th>判定</th></tr></thead><tbody id="shadow"></tbody></table>
    </div>
    <div class="panel"><h2>贯验报告</h2>
      <table><thead><tr><th>编号</th><th>走廊</th><th>业务日</th><th>锁定</th><th>铸入</th><th>回退</th><th>差额</th><th>结论</th><th>影子</th><th>警示</th><th>时间</th></tr></thead><tbody id="tb"></tbody></table>
    </div>`;
  document.getElementById("preview").onclick = async () => {
    const r = await api("/api/reconcile/preview?走廊编号=" + encodeURIComponent(走廊.value));
    prev.textContent = JSON.stringify(r, null, 2);
    await 刷影子(走廊.value);
  };
  document.getElementById("run").onclick = async () => {
    try {
      const r = await api("/api/reconcile/run", { method: "POST", body: { 走廊编号: 走廊.value } });
      msg.textContent = `报告 ${r.编号} · ${r.结论}${r.警示 ? " · " + r.警示 : ""}`;
      await refresh();
      await 刷影子(走廊.value);
    } catch (e) { msg.textContent = e.message; }
  };
  await refresh();
  await 刷影子(走廊.value);
}
main().catch((e) => { document.getElementById("main").textContent = e.message; });

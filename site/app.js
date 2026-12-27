const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const md = (d) => `${+d.slice(5, 7)}/${+d.slice(8, 10)}`;
let INDEX, JOBS, TLABEL = {};

async function getJSON(p) {
  const r = await fetch(p, { cache: "no-cache" });
  if (!r.ok) throw new Error(p + " " + r.status);
  return r.json();
}

function spark(vals) {
  const w = 70, h = 22, max = Math.max(...vals, 1);
  const pts = vals.map((v, i) => `${(i * w) / (vals.length - 1)},${h - 2 - (v / max) * (h - 4)}`).join(" ");
  const last = pts.split(" ").pop().split(",");
  return `<svg width="${w}" height="${h}" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="currentColor" stroke-opacity=".45" stroke-width="1.5"/><circle cx="${last[0]}" cy="${last[1]}" r="2.5" fill="var(--accent)"/></svg>`;
}

function itemLi(it, opts = {}) {
  const meta = [];
  if (opts.src !== false) meta.push(esc(it.src_name));
  meta.push(md(it.date));
  if (it.kind === "paper") meta.push(`${it.score} 赞`);
  if (it.kind === "discussion") meta.push(`${it.score} 分 · <a href="${esc(it.discuss)}" target="_blank" rel="noopener">${it.comments} 条评论</a>`);
  if (it.org) meta.push(esc(it.org));
  if (it.arxiv) meta.push(`<a href="${esc(it.arxiv)}" target="_blank" rel="noopener">arXiv</a>`);
  const tags = (it.topics || []).slice(0, 3).map((t) => TLABEL[t]).filter(Boolean);
  if (tags.length) meta.push(esc(tags.join(" · ")));
  const sum = opts.summary && it.summary ? `<div class="s">${esc(it.summary)}</div>` : "";
  return `<li><a class="t" href="${esc(it.url)}" target="_blank" rel="noopener">${esc(it.title)}</a><div class="m">${meta.join(" · ")}</div>${sum}</li>`;
}

function list(el, rows, opts) {
  $(el).innerHTML = rows && rows.length ? rows.map((r) => itemLi(r, opts)).join("") : `<li class="empty">这周没有</li>`;
}

function renderWeek(w) {
  const meta = INDEX.weeks.find((x) => x.week === w.week);
  $("#range").textContent = `${w.week} · ${md(w.start)}–${md(w.end)}`;
  $("#partial").hidden = !w.partial;
  $("#young").hidden = meta.full_history;
  $("#sumlist").innerHTML = w.summary.map((s) => `<li>${esc(s)}</li>`).join("");

  const max = Math.max(...w.topics.map((t) => t.heat), 1);
  $("#topiclist").innerHTML = w.topics.filter((t) => t.heat > 0 || t.prev_avg > 0).map((t) => {
    const badge = t.status === "rising" ? `<span class="badge up">升温 ×${t.ratio.toFixed(1)}</span>`
      : t.status === "falling" ? `<span class="badge down">降温</span>` : "";
    return `<div class="trow" data-id="${t.id}"><div><b>${esc(t.label)}</b> ${badge}</div>
      <div class="bar" title="热度 ${t.heat}"><i style="width:${(100 * t.heat) / max}%"></i></div>
      ${spark(t.series)}<div class="num">${t.n} 条 · ${t.heat}</div></div>
      <div class="tdetail" id="td-${t.id}" hidden><ul class="items">${t.top.map((x) => itemLi(x)).join("") || '<li class="empty">这周没有</li>'}</ul>
      <div class="m muted">前 4 周平均热度 ${t.prev_avg}</div></div>`;
  }).join("");
  document.querySelectorAll(".trow").forEach((r) => r.addEventListener("click", () => {
    const d = $("#td-" + r.dataset.id); d.hidden = !d.hidden;
  }));

  $("#terms").innerHTML = w.new_terms.length
    ? w.new_terms.map((t) => `<span class="chip">${esc(t.term)} <small>${t.n} 次 · 之前 ${t.before}</small></span>`).join("")
    : `<span class="empty">这周没有明显的新词</span>`;

  for (const k of ["lab", "person", "newsletter", "forum"]) list("#" + k, (w.posts[k] || []).slice(0, 15), { summary: k !== "forum" });
  list("#papers", w.papers, { src: false, summary: true });
  list("#hn", w.hn, { src: false });
}

function renderJobs() {
  if (!JOBS || !JOBS.week) {
    $("#jobsmeta").textContent = "还没有职位数据。";
    return;
  }
  $("#jobsmeta").textContent = `${JOBS.date} 的快照，${JOBS.total} 个标题含 Research Engineer 的职位。` +
    (JOBS.previous ? `“变化”是和 ${JOBS.previous} 的快照比（百分点）。` : "这是第一份快照，下周起才有“变化”。");
  $("#companies").innerHTML = Object.entries(JOBS.companies).map(([co, v]) =>
    `<div class="card"><span class="muted">${esc(co)}</span><b>${v.n}</b>${v.new ? `<span class="new">这周新 ${v.new}</span>` : ""}</div>`).join("");
  const sel = $("#jobco");
  if (sel.options.length === 1) for (const co of Object.keys(JOBS.companies)) sel.add(new Option(co, co));
  drawSkills();
  sel.onchange = drawSkills;
}

function drawSkills() {
  const co = $("#jobco").value;
  const rows = JOBS.skills.map((s) => ({ ...s, v: co ? s.by_company[co] || 0 : s.share })).filter((s) => s.v > 0);
  const groups = {};
  rows.forEach((s) => (groups[s.group] = groups[s.group] || []).push(s));
  const order = Object.keys(groups).sort((a, b) => Math.max(...groups[b].map((s) => s.v)) - Math.max(...groups[a].map((s) => s.v)));
  $("#skills").innerHTML = order.map((g) => `<div class="skgroup">${esc(g)}</div>` + groups[g].sort((a, b) => b.v - a.v).map((s) => {
    const c = !co && s.change != null && s.change !== 0 ? `<span class="chg ${s.change > 0 ? "up" : "down"}">${s.change > 0 ? "+" : ""}${s.change}</span>` : "";
    return `<div class="sk"><span>${esc(s.label)}</span><div class="bar"><i style="width:${s.v}%"></i></div><span class="num">${s.v}%</span><span class="num">${c}</span></div>`;
  }).join("")).join("");
  const posts = JOBS.postings.filter((p) => !co || p.company === co);
  const newSet = new Set(JOBS.new_postings || []);
  $("#postings").innerHTML = posts.map((p) => `<li><a class="t" href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.title)}</a>
    <span class="m"> · ${esc(p.company)}${p.team ? " · " + esc(p.team) : ""}${p.location ? " · " + esc(p.location) : ""} · 首次看到 ${md(p.first_seen)}</span></li>`).join("");
}

function renderAbout() {
  $("#sources tbody").innerHTML = INDEX.sources.map((s) => `<tr><td><a href="${esc(s.home)}" target="_blank" rel="noopener">${esc(s.name)}</a></td>
    <td>${esc(INDEX.kinds[s.kind] || (s.kind === "jobs" ? "职位" : s.kind))}</td>
    <td>${s.ok === true ? '<span class="ok">正常</span>' : s.ok === false ? `<span class="bad">失败</span> <span class="muted">${esc(s.note)}${s.last_ok ? "（上次成功 " + s.last_ok + "）" : ""}</span>` : '<span class="muted">还没跑</span>'}</td>
    <td class="num">${s.kind === "jobs" ? "" : s.items}</td></tr>`).join("");
  $("#manual").innerHTML = INDEX.manual.map((m) => `<li>${m.url ? `<a href="${esc(m.url)}" target="_blank" rel="noopener">${esc(m.name)}</a>` : esc(m.name)} <span class="muted">— ${esc(m.why)}</span></li>`).join("");
  $("#topicre tbody").innerHTML = INDEX.topics.map((t) => `<tr><td>${esc(t.label)}</td><td>${esc(t.re)}</td></tr>`).join("");
  $("#built").textContent = "最后更新：" + INDEX.built;
}

async function showWeek(w) {
  const sel = $("#week");
  sel.value = w;
  const i = INDEX.weeks.findIndex((x) => x.week === w);
  $("#prev").disabled = i <= 0;
  $("#next").disabled = i >= INDEX.weeks.length - 1;
  history.replaceState(null, "", "?w=" + w + location.hash);
  renderWeek(await getJSON(`data/week/${w}.json`));
}

(async () => {
  [INDEX, JOBS] = await Promise.all([getJSON("data/index.json"), getJSON("data/jobs.json").catch(() => null)]);
  INDEX.topics.forEach((t) => (TLABEL[t.id] = t.label));
  const sel = $("#week");
  INDEX.weeks.slice().reverse().forEach((w) => sel.add(new Option(`${w.week}（${md(w.start)}–${md(w.end)}）${w.partial ? " 进行中" : ""}`, w.week)));
  // default: the last finished week, unless the current one already has plenty
  const ws = INDEX.weeks;
  let def = ws[ws.length - 1];
  if (def && def.partial && ws.length > 1) {
    const prev = ws[ws.length - 2];
    if (def.total < prev.total * 0.6) def = prev;
  }
  const want = new URLSearchParams(location.search).get("w");
  sel.onchange = () => showWeek(sel.value);
  $("#prev").onclick = () => showWeek(ws[ws.findIndex((x) => x.week === sel.value) - 1].week);
  $("#next").onclick = () => showWeek(ws[ws.findIndex((x) => x.week === sel.value) + 1].week);
  renderAbout();
  renderJobs();
  if (def) await showWeek(ws.some((x) => x.week === want) ? want : def.week);
})();

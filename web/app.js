const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];

const state = {
  view: "projects",
  nav: "projects",
  projects: [],
  filter: "all",
  search: "",
  job: null,
  editor: null,
  tab: "style",
  selectedCaption: null,
  selectedCut: null,
  capSearch: "",
  capSearchOpen: false,
  playing: false,
  currentTime: 27.2,
  fit: true,
  exportOpen: false,
  exportMode: "burned",
  moreOpen: false,
  sheet: null,
  toast: "",
};

const video = () => $("#preview");

function fmtTime(t, long = false) {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60);
  const s = t % 60;
  if (long) return `${String(m).padStart(2, "0")}:${String(Math.floor(s)).padStart(2, "0")}`;
  return `${m}:${s.toFixed(1).padStart(4, "0")}`;
}
function fmtDur(t) {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60);
  const s = Math.round(t % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}
function fmtClock(t) {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60);
  const s = Math.floor(t % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  const ct = res.headers.get("content-type") || "";
  const data = ct.includes("json") ? await res.json() : await res.text();
  if (!res.ok) throw new Error((data && data.error) || res.statusText);
  return data;
}

function toast(msg) {
  state.toast = msg;
  render();
  setTimeout(() => { if (state.toast === msg) { state.toast = ""; render(); } }, 2400);
}

async function loadProjects() {
  const data = await api("/api/projects");
  state.projects = data.projects || [];
}

async function openJob(id, tab = "style") {
  state.job = id;
  state.tab = tab;
  state.view = "editor";
  state.nav = "projects";
  const payload = await api(`/api/projects/${encodeURIComponent(id)}/editor`);
  state.editor = payload;
  const caps = currentCaptions();
  const t = 25.5;
  state.selectedCaption = (caps.find((c) => c.start <= t && t <= c.end) || caps[0] || {}).id || null;
  const cuts = payload.cuts.cuts || [];
  state.selectedCut = (cuts.find((c) => c.kind === "retake") || cuts[0] || {}).id ?? null;
  render();
  requestAnimationFrame(() => {
    const v = video();
    if (v) {
      state.currentTime = Math.min(25.5, (payload.probe.duration || 55) - 0.1);
      v.currentTime = state.currentTime;
      v.pause();
    }
    drawWave();
    updatePlayhead();
    updateCaptionOverlay();
  });
}

function currentCaptions() {
  const ed = state.editor;
  if (!ed) return [];
  const script = ed.state.script || "romanized";
  return (ed.state.captions && ed.state.captions[script]) || [];
}

function currentStyle() {
  const ed = state.editor;
  const base = { ...(ed.defaults.style || {}), ...(ed.state.style || {}) };
  const sel = currentCaptions().find((c) => c.id === state.selectedCaption);
  if (base.scope === "this" && sel && ed.state.caption_overrides && ed.state.caption_overrides[sel.id]) {
    return { ...base, ...ed.state.caption_overrides[sel.id] };
  }
  return base;
}

async function saveEditor(patch) {
  const next = await api(`/api/projects/${encodeURIComponent(state.job)}/editor`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  state.editor.state = next;
  render();
  requestAnimationFrame(() => { drawWave(); updatePlayhead(); updateCaptionOverlay(); bindVideo(); });
}

function filteredProjects() {
  return state.projects.filter((p) => {
    if (state.search && !(`${p.name} ${p.script_label}`.toLowerCase().includes(state.search.toLowerCase()))) return false;
    if (state.filter === "9:16") return p.aspect === "9:16";
    if (state.filter === "16:9") return p.aspect === "16:9";
    return true;
  });
}

function renderNav() {
  $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.nav === state.nav && (state.view !== "editor" || b.dataset.nav !== "projects" ? true : b.dataset.nav === "projects")));
  $$(".nav-btn").forEach((b) => {
    const on = (state.view === "projects" && b.dataset.nav === (state.nav === "home" ? "home" : "projects") && (state.nav === "home" ? b.dataset.nav === "home" : b.dataset.nav === "projects"))
      || (state.view === "editor" && b.dataset.nav === "projects")
      || (state.sheet && b.dataset.nav === state.sheet);
    b.classList.toggle("active", !!on && (state.sheet ? b.dataset.nav === state.sheet : true) && !(state.sheet && b.dataset.nav !== state.sheet));
  });
  // simpler:
  $$(".nav-btn").forEach((b) => {
    let on = false;
    if (state.sheet) on = b.dataset.nav === state.sheet;
    else if (state.view === "editor") on = b.dataset.nav === "projects";
    else on = b.dataset.nav === (state.nav === "home" ? "home" : "projects");
    b.classList.toggle("active", on);
  });
}

function renderProjects() {
  const items = filteredProjects();
  const ready = state.projects.filter((p) => p.ready).length;
  return `
    <header class="topbar">
      <div class="brand"><h1>Chitram</h1><span class="slash">/</span><span class="crumb">Projects</span></div>
      <div class="top-right">
        <label class="search"><span class="ms sm">search</span><input id="proj-search" placeholder="Search videos" value="${escapeHtml(state.search)}" /></label>
        <button class="primary" id="new-video" type="button"><span class="ms sm" style="color:#faf7f2">add</span> New video</button>
      </div>
    </header>
    ${state.toast ? `<div class="status-banner">${escapeHtml(state.toast)}</div>` : ""}
    <div class="projects-head">
      <div>
        <h2>Recent videos</h2>
        <p>${ready} captioned clip${ready === 1 ? "" : "s"} · Romanized and Devanagari</p>
      </div>
      <div class="filters">
        <button data-filter="all" class="${state.filter === "all" ? "on" : ""}" type="button">All</button>
        <button data-filter="9:16" class="${state.filter === "9:16" ? "on" : ""}" type="button">9:16 Reels</button>
        <button data-filter="16:9" class="${state.filter === "16:9" ? "on" : ""}" type="button">16:9</button>
      </div>
    </div>
    <section class="grid">
      ${items.map((p, i) => projectCard(p, i === 0)).join("")}
      <button class="drop" id="drop-card" type="button">
        <div class="up"><span class="ms">upload</span></div>
        <strong>Drop a video</strong>
        <span>MP4 or MOV · Auto-caption</span>
      </button>
    </section>
  `;
}

function projectCard(p, selected) {
  const words = (p.preview_caption || "").split(" ").filter(Boolean);
  const spoken = p.spoken_word || words[1] || words[0] || "";
  const cap = words.map((w) => w === spoken ? `<span class="spoken">${escapeHtml(w)}</span>` : `<span>${escapeHtml(w)}</span>`).join(" ");
  const thumb = p.has_thumb || p.ready ? `/api/projects/${encodeURIComponent(p.id)}/media/thumb` : "/assets/creator.jpg";
  return `
    <article class="card ${selected ? "selected" : ""}" data-open="${escapeHtml(p.id)}">
      <div class="thumb-wrap">
        <img src="${thumb}" alt="" />
        <div class="dur">${fmtDur(p.duration)}</div>
        <div class="thumb-caption">${cap}</div>
      </div>
      <div class="card-meta">
        <div class="row"><h3>${escapeHtml(p.name)}</h3><span class="badge ${selected ? "gold" : ""}">${escapeHtml(p.aspect)}</span></div>
        <div class="sub">${escapeHtml(p.script_label)} · ${escapeHtml(p.edited)}${p.status && p.status.processing ? " · Processing" : ""}${p.status && p.status.error ? " · Error" : ""}</div>
      </div>
    </article>
  `;
}

function renderEditor() {
  const ed = state.editor;
  const st = ed.state;
  const proj = ed.project;
  const aspect = (st.format && st.format.aspect) || "9:16";
  const cutsTab = state.tab === "cuts";
  return `
    <header class="topbar">
      <div class="brand"><h1>Chitram</h1><span class="slash">/</span><span class="crumb">${escapeHtml(proj.name)}</span></div>
      <div class="script-switch">
        <button data-script="romanized" class="${st.script === "romanized" ? "on" : ""}" type="button">Romanized</button>
        <button data-script="devanagari" class="${st.script === "devanagari" ? "on" : ""}" type="button">Devanagari + English</button>
      </div>
      <div class="top-right">
        <button class="pill" id="aspect-pill" type="button"><span class="ms sm">crop_portrait</span> ${escapeHtml(aspect)}</button>
        <button class="primary" id="open-export" type="button">Export</button>
      </div>
    </header>
    ${st.status && st.status.error ? `<div class="status-banner">${escapeHtml(st.status.error)}</div>` : ""}
    ${state.toast ? `<div class="status-banner">${escapeHtml(state.toast)}</div>` : ""}
    <div class="editor">
      ${cutsTab ? cutsList() : captionsList()}
      ${previewStage(aspect)}
      ${inspector()}
    </div>
    ${timeline(cutsTab)}
    ${state.exportOpen ? exportDialog() : ""}
  `;
}

function captionsList() {
  const caps = currentCaptions().filter((c) => !state.capSearch || (c.text || "").toLowerCase().includes(state.capSearch.toLowerCase()));
  return `
    <section class="panel">
      <div class="panel-h">
        <div><h2 style="display:inline">Captions</h2><span class="count">${currentCaptions().length}</span></div>
        <div style="display:flex;gap:4px">
          <button class="icon-sq" id="cap-search-btn" type="button"><span class="ms sm">search</span></button>
          <button class="icon-sq" id="cap-add-btn" type="button"><span class="ms sm">add</span></button>
        </div>
      </div>
      ${state.capSearchOpen ? `<input id="cap-search" class="search" style="width:auto;margin:0 8px 8px" placeholder="Search captions" value="${escapeHtml(state.capSearch)}" />` : ""}
      <div class="cap-list">
        ${caps.map((c) => captionItem(c)).join("")}
      </div>
    </section>
  `;
}

function captionItem(c) {
  const on = c.id === state.selectedCaption;
  const dur = Math.max(0, (c.end || 0) - (c.start || 0));
  return `
    <button class="cap ${on ? "on" : ""}" data-cap="${escapeHtml(c.id)}" type="button">
      <span class="ms" data-playcap="${escapeHtml(c.id)}">play_circle</span>
      <div class="txt">
        ${on ? `<input class="edit" data-edit="${escapeHtml(c.id)}" value="${escapeHtml(c.text)}" />` : `<b>${escapeHtml(c.text)}</b>`}
        <div class="meta"><span class="wave-mini">${miniWave()}</span>${fmtTime(c.start)} · ${dur.toFixed(1)}s</div>
      </div>
      ${on ? `<span class="ms sm" data-vis="${escapeHtml(c.id)}">${c.visible === false ? "visibility_off" : "visibility"}</span>` : ""}
    </button>
  `;
}

function miniWave() {
  return [6, 8, 5, 9, 7, 6, 8].map((h) => `<i style="height:${h}px"></i>`).join("");
}

function cutsList() {
  const caps = currentCaptions();
  const cuts = (state.editor.cuts.cuts || []).filter((c) => c.active !== false);
  const rows = [];
  caps.forEach((c) => {
    const cut = cuts.find((k) => Math.abs((k._ui_t || 0) - c.start) < 0.01);
    rows.push(captionItem(c));
  });
  // Interleave cut markers by mapping source removals onto the cut timeline via keep ranges is hard;
  // show cut rows from the cut list using new-timeline positions derived from keep_ranges.
  const items = [];
  const mapped = mapCutsToTimeline();
  let ci = 0;
  caps.forEach((c) => {
    while (ci < mapped.length && mapped[ci].t <= c.start + 0.05) {
      items.push(cutRow(mapped[ci]));
      ci += 1;
    }
    items.push(captionItem(c));
  });
  while (ci < mapped.length) { items.push(cutRow(mapped[ci])); ci += 1; }
  return `
    <section class="panel">
      <div class="panel-h">
        <div><h2 style="display:inline">Captions</h2><span class="count">${mapped.length} cuts</span></div>
        <div style="display:flex;gap:4px">
          <button class="icon-sq" id="cap-search-btn" type="button"><span class="ms sm">search</span></button>
          <button class="icon-sq" id="cap-add-btn" type="button"><span class="ms sm">add</span></button>
        </div>
      </div>
      <div class="cap-list">${items.join("")}</div>
    </section>
  `;
}

function mapCutsToTimeline() {
  const cuts = (state.editor.cuts.cuts || []).filter((c) => c.active !== false);
  const ranges = state.editor.cuts.keep_ranges || [];
  return cuts.map((c) => {
    let t = 0;
    for (const r of ranges) {
      if (c.source_start >= r.source_end - 0.02) t = r.new_end;
      else if (c.source_start >= r.source_start) { t = r.new_start + (c.source_start - r.source_start); break; }
    }
    return { ...c, t };
  });
}

function cutRow(c) {
  const on = c.id === state.selectedCut;
  if (c.kind === "pause") {
    return `<button class="pause-row" data-cut="${c.id}" type="button"><span>Pause shortened</span><span>${(c.kept_air || 0.5).toFixed(1)} s</span></button>`;
  }
  return `
    <button class="cut-row ${on ? "on" : ""}" data-cut="${c.id}" type="button">
      <span class="ms sm">content_cut</span>
      <div class="txt"><b>${escapeHtml(c.label)}</b><div class="meta">${fmtTime(c.t)} · -${Number(c.duration || 0).toFixed(1)} s</div></div>
      ${on ? `<span class="ms sm">visibility</span>` : ""}
    </button>
  `;
}

function previewStage(aspect) {
  const cls = aspect === "4:5" ? "r45" : aspect === "16:9" ? "r169" : "";
  const fmt = state.editor.state.format || {};
  const guide = state.tab === "format";
  const face = fmt.keep_face_centered ? "Face centered" : "Manual crop";
  return `
    <section class="stage">
      <div class="frame ${cls}" id="frame">
        <video id="preview" src="/api/projects/${encodeURIComponent(state.job)}/media/preview" playsinline></video>
        ${guide ? `<div class="guide"><div class="tag">${face} · ${escapeHtml(aspect)}</div></div>` : ""}
        <div class="caption-layer" id="caption-layer"></div>
      </div>
      <div class="playbar">
        <button class="icon-sq" id="preview-play" type="button" style="width:36px;height:36px"><span class="ms">play_arrow</span></button>
        <div class="time" id="preview-time">00:00 / ${fmtClock(state.editor.probe.duration)}</div>
        <button class="fit-btn" id="fit-btn" type="button"><span class="ms sm">fit_screen</span> Fit</button>
      </div>
    </section>
  `;
}

function inspector() {
  return `
    <aside class="panel inspector">
      <div class="tabs">
        <button data-tab="style" class="${state.tab === "style" ? "on" : ""}" type="button">Style</button>
        <button data-tab="cuts" class="${state.tab === "cuts" ? "on" : ""}" type="button">Cuts</button>
        <button data-tab="format" class="${state.tab === "format" ? "on" : ""}" type="button">Format</button>
      </div>
      <div class="insp-body">
        ${state.tab === "style" ? styleTab() : state.tab === "cuts" ? cutsTab() : formatTab()}
      </div>
    </aside>
  `;
}

function styleTab() {
  const s = currentStyle();
  const scope = (state.editor.state.style || {}).scope || "all";
  return `
    <div class="seg">
      <button data-scope="all" class="${scope === "all" ? "on" : ""}" type="button">All captions</button>
      <button data-scope="this" class="${scope === "this" ? "on" : ""}" type="button">This caption</button>
    </div>
    <div>
      <h3>Presets</h3>
      <div class="presets">
        <button class="preset ${s.preset === "karaoke" ? "on" : ""}" data-preset="karaoke" type="button"><span class="sample" style="font-family:'Cormorant Garamond',serif;font-style:italic">want</span><span class="lbl">Karaoke</span></button>
        <button class="preset ${s.preset === "word" ? "on" : ""}" data-preset="word" type="button"><span class="sample">word</span><span class="lbl">Active</span></button>
        <button class="preset ${s.preset === "plain" ? "on" : ""}" data-preset="plain" type="button"><span class="sample">clean</span><span class="lbl">Plain</span></button>
      </div>
    </div>
    <div>
      <h3>Type & Color</h3>
      <div class="type-row">
        <div class="grow"><small>Supporting caption</small>
          <select data-style="supporting_font">
            ${["Inter", "Noto Sans Devanagari"].map((f) => `<option ${s.supporting_font === f ? "selected" : ""}>${f}</option>`).join("")}
          </select>
        </div>
        <input class="swatch" type="color" data-style="supporting_color" value="${s.supporting_color || "#A6A6A6"}" />
      </div>
      <div class="type-row">
        <div class="grow"><small>Spoken word</small>
          <select data-style="spoken_font">
            ${["Cormorant Garamond Italic", "Inter"].map((f) => `<option ${s.spoken_font === f ? "selected" : ""}>${f}</option>`).join("")}
          </select>
        </div>
        <input class="swatch" type="color" data-style="spoken_color" value="${(s.spoken_color || "#FCBE11")}" />
      </div>
      <div class="stepper">
        <span class="muted">Size</span>
        <div class="ctrl">
          <button class="icon-sq" data-size="-1" type="button">−</button>
          <span>${s.size_px || 25} px</span>
          <button class="icon-sq" data-size="1" type="button">+</button>
        </div>
      </div>
      <div class="space-row"><span class="muted">Spacing</span><span>${Number(s.spacing_em ?? -0.03).toFixed(2)} em</span></div>
      <input class="range" id="spacing" type="range" min="-0.08" max="0.04" step="0.01" value="${s.spacing_em ?? -0.03}" />
    </div>
    <div>
      <h3>Transitions</h3>
      <div class="seg">
        ${["in", "hold", "out"].map((p) => `<button data-phase="${p}" class="${(s.transition_phase || "in") === p ? "on" : ""}" type="button">${p[0].toUpperCase() + p.slice(1)}</button>`).join("")}
      </div>
      <div class="seg" style="margin-top:8px;background:transparent;border:0;padding:0">
        ${["line", "word", "letter"].map((u) => `<button data-unit="${u}" class="${(s.transition_unit || "word") === u ? "on" : ""}" type="button" style="${(s.transition_unit || "word") === u ? "background:#fbf0ce;border:1px solid #fcbe11;color:#1c1a17" : "background:#fcf9f4;border:1px solid #e2dcd0"}">${u[0].toUpperCase() + u.slice(1)}</button>`).join("")}
      </div>
    </div>
    <div>
      <h3>Layout</h3>
      <div class="layout-row"><span class="muted">Words per caption</span>
        <button class="ghost" id="words-cycle" type="button" style="height:28px">${escapeHtml(s.words_per_caption || "3-4")}</button>
      </div>
      <div class="layout-row"><span class="muted">Position</span>
        <div class="align" id="align">
          ${["top-left","top-center","top-right","middle-left","middle-center","middle-right","bottom-left","bottom-center","bottom-right"].map((p) => `<button data-pos="${p}" class="${(s.position || "bottom-center") === p ? "on" : ""}" type="button"></button>`).join("")}
        </div>
      </div>
    </div>
  `;
}

function cutsTab() {
  const cuts = state.editor.cuts.cuts || [];
  const sel = cuts.find((c) => c.id === state.selectedCut) || cuts.find((c) => c.kind === "retake") || cuts[0];
  const pacing = state.editor.state.pacing || {};
  const mapped = mapCutsToTimeline().find((c) => sel && c.id === sel.id);
  return `
    <div>
      <h3>Selected cut</h3>
      ${sel ? `<div class="cut-card">
        <div class="row"><strong>${escapeHtml(sel.label)}</strong><span>${fmtTime(mapped ? mapped.t : 0)} – ${fmtTime((mapped ? mapped.t : 0) + (sel.kind === "pause" ? 0.5 : 2.4))}</span></div>
        <div class="cut-actions">
          <button class="restore" id="restore-cut" type="button">Restore clip</button>
          <button class="keep" id="keep-cut" type="button">Keep cut</button>
        </div>
      </div>` : `<p class="muted">No cuts yet.</p>`}
    </div>
    <div>
      <h3>Pacing</h3>
      <div class="fmt-row"><span class="muted">Max pause</span>
        <button class="ghost" id="max-pause" type="button" style="height:28px">${Number(pacing.max_pause || 0.5).toFixed(1)} s</button>
      </div>
      <div class="fmt-row"><span class="muted">Remove retakes</span>
        <button class="ghost" id="retakes-toggle" type="button" style="height:28px">${pacing.remove_retakes === false ? "Off" : "On"}</button>
      </div>
      <div class="fmt-row"><span class="muted">Saved time</span><strong>${Number(state.editor.cuts.saved_time || 0).toFixed(1)} s</strong></div>
    </div>
  `;
}

function formatTab() {
  const f = state.editor.state.format || {};
  return `
    <div>
      <h3>Aspect ratio</h3>
      <div class="aspects">
        ${["9:16", "4:5", "16:9"].map((a) => `<button data-aspect="${a}" class="${(f.aspect || "9:16") === a ? "on" : ""}" type="button">${a}</button>`).join("")}
      </div>
    </div>
    <div>
      <h3>Landscape to vertical</h3>
      <div class="fmt-row"><span class="muted">Keep face centered</span><button class="toggle ${f.keep_face_centered !== false ? "on" : ""}" id="face-toggle" type="button"></button></div>
      <div class="fmt-row"><span class="muted">Horizontal pan</span>
        <button class="ghost" id="pan-btn" type="button" style="height:28px">${Number(f.pan_x || 0)} px</button>
      </div>
      <input class="range" id="pan" type="range" min="-240" max="240" step="1" value="${Number(f.pan_x || 0)}" />
      <div class="fmt-row"><span class="muted">Zoom</span>
        <button class="ghost" id="zoom-btn" type="button" style="height:28px">${Number(f.zoom || 100)}%</button>
      </div>
      <input class="range" id="zoom" type="range" min="80" max="160" step="1" value="${Number(f.zoom || 100)}" />
    </div>
  `;
}

function timeline(cutsTab) {
  const dur = state.editor.probe.duration || 1;
  const t = (video() && video().currentTime) || state.currentTime || 0;
  const start = Math.max(0, Math.floor((t - 12) / 5) * 5);
  const ticks = [];
  for (let x = start; x <= start + 25; x += 5) ticks.push(fmtTime(x).replace(".0", ""));
  const caps = currentCaptions();
  const windowStart = Math.max(0, t - 12);
  const windowEnd = windowStart + 28;
  const span = Math.max(1, windowEnd - windowStart);
  const mapped = mapCutsToTimeline();
  return `
    <footer class="timeline" id="timeline">
      <div class="transport">
        <div class="left">
          <button class="tbtn" id="undo" type="button"><span class="ms sm">undo</span></button>
          <button class="tbtn" id="redo" type="button"><span class="ms sm">redo</span></button>
          ${cutsTab ? `<button class="split-btn" id="split" type="button"><span class="ms sm">content_cut</span> Split</button>` : `<button class="tbtn" id="split" type="button"><span class="ms sm">content_cut</span></button>`}
        </div>
        <div class="mid">
          <button class="tbtn" id="back5" type="button"><span class="ms sm">replay_5</span></button>
          <button class="tbtn" id="prev" type="button"><span class="ms sm">skip_previous</span></button>
          <button class="tbtn play" id="tl-play" type="button"><span class="ms sm">play_arrow</span></button>
          <button class="tbtn" id="next" type="button"><span class="ms sm">skip_next</span></button>
          <button class="tbtn" id="fwd5" type="button"><span class="ms sm">forward_5</span></button>
        </div>
        <div class="right">
          <button class="tbtn" id="del" type="button"><span class="ms sm">delete</span></button>
          <button class="tbtn" id="fit-tl" type="button"><span class="ms sm">fit_screen</span></button>
          <button class="tbtn" id="more" type="button"><span class="ms sm">more_horiz</span></button>
        </div>
      </div>
      ${state.moreOpen ? `<div class="menu"><button id="more-srt" type="button">Download SRT</button><button id="more-rebuild" type="button">Rebuild captions</button></div>` : ""}
      <div class="ruler"><div class="lab" id="ruler-now">${fmtClock(t)}</div><div class="ticks">${ticks.map((x) => `<span>${x}</span>`).join("")}</div></div>
      <div class="lanes" id="lanes" data-window-start="${windowStart}" data-span="${span}">
        <div class="lane caps"><div class="name"><span class="ms sm">subtitles</span>Captions</div>
          <div class="track" id="cap-track">
            ${caps.filter((c) => c.end >= windowStart && c.start <= windowEnd).map((c) => {
              const left = ((c.start - windowStart) / span) * 100;
              const width = Math.max(4, ((c.end - c.start) / span) * 100);
              return `<div class="clip-cap ${c.id === state.selectedCaption ? "on" : ""}" data-cap="${c.id}" style="left:${left}%;width:${width}%">${escapeHtml((c.words || []).slice(0, 3).join(" "))}</div>`;
            }).join("")}
          </div>
        </div>
        <div class="lane video"><div class="name"><span class="ms sm">videocam</span>Video</div>
          <div class="track" id="vid-track">
            <div class="trim l"></div>
            <div class="thumbs">${(state.editor.thumbs || []).map((th) => `<img src="/api/projects/${encodeURIComponent(state.job)}/media/${th.file}" alt="" />`).join("")}</div>
            <div class="trim r"></div>
            ${cutsTab ? mapped.filter((c) => c.kind === "retake").map((c) => {
              const left = ((c.t - windowStart) / span) * 100;
              return `<div class="gap-label" style="left:${left}%">Retake -${Number(c.duration || 0).toFixed(1)} s</div>`;
            }).join("") : ""}
          </div>
        </div>
        <div class="lane audio"><div class="name"><span class="ms sm">graphic_eq</span>Audio</div>
          <div class="track"><canvas class="wave" id="wave"></canvas></div>
        </div>
        <div class="playhead" id="playhead"></div>
      </div>
    </footer>
  `;
}

function exportDialog() {
  const p = state.editor.project;
  const f = state.editor.state.format || {};
  const aspect = f.aspect || "9:16";
  const res = aspect === "16:9" ? "1920 × 1080" : aspect === "4:5" ? "1080 × 1350" : "1080 × 1920";
  const script = state.editor.state.script === "devanagari" ? "Devanagari + English" : "Romanized Nepali";
  return `
    <div class="overlay" id="export-overlay">
      <div class="dialog">
        <div style="display:flex;justify-content:space-between;align-items:flex-start">
          <div><h1>Export video</h1><div class="sub">${escapeHtml(p.name)}.mp4 · ${fmtClock(p.duration)}</div></div>
          <button class="icon-sq close" id="export-close" type="button"><span class="ms sm">close</span></button>
        </div>
        <div>
          <div class="kv"><span>Format</span><strong>MP4 (H.264)</strong></div>
          <div class="kv"><span>Resolution</span><strong>${res}</strong></div>
          <div class="kv"><span>Script</span><strong>${script}</strong></div>
        </div>
        <div>
          <h3 style="margin:0 0 8px;font-size:14px">Captions</h3>
          <div class="export-opts">
            <button data-export-mode="burned" class="${state.exportMode === "burned" ? "on" : ""}" type="button"><strong>Burned into video</strong><small>Ready for Reels</small></button>
            <button data-export-mode="srt" class="${state.exportMode === "srt" ? "on" : ""}" type="button"><strong>Separate SRT</strong><small>Subtitle file</small></button>
          </div>
        </div>
        <div class="dialog-actions">
          <button class="ghost" id="export-cancel" type="button">Cancel</button>
          <button class="primary" id="export-go" type="button">${state.exportMode === "srt" ? "Export SRT" : "Export MP4"}</button>
        </div>
      </div>
    </div>
  `;
}

function renderSheet() {
  if (state.sheet === "settings") {
    return `<div class="sheet"><h2>Settings</h2><p class="muted">Jobs stay on this machine under data/jobs. Caption defaults stay locked: 25 px, spoken #FCBE11, unspoken #A6A6A6, 3–4 words, Inter + Cormorant Garamond Italic. Pause rule: cut only pauses longer than 1.5 s and keep 0.5 s of air.</p><p><a href="/api/health">Backend health</a></p></div>`;
  }
  if (state.sheet === "help") {
    return `<div class="sheet"><h2>Help</h2><p>Drop an MP4 or MOV talking-head clip. Chitram copies it, transcribes Nepali + English, shortens long pauses, removes discarded retakes, and builds romanized and Devanagari karaoke captions.</p><p>Romanized spellings stay kinaki, gardaichhu, tar. Captions never include full stops or purnabiram.</p></div>`;
  }
  return "";
}

function render() {
  const vNow = video();
  if (vNow && !Number.isNaN(vNow.currentTime)) state.currentTime = vNow.currentTime;
  renderNav();
  const ws = $("#workspace");
  if (state.sheet) {
    ws.innerHTML = (state.view === "editor" && state.editor ? renderEditor() : renderProjects()) + renderSheet();
  } else if (state.view === "editor" && state.editor) {
    ws.innerHTML = renderEditor();
  } else {
    ws.innerHTML = renderProjects();
  }
  $("#app").classList.toggle("dim", !!state.exportOpen);
  bind();
  if (state.view === "editor") {
    bindVideo();
    applyPreviewTransform();
    updateCaptionOverlay();
    drawWave();
    updatePlayhead();
  }
}

function bind() {
  $$(".nav-btn").forEach((b) => b.onclick = () => {
    const n = b.dataset.nav;
    if (n === "settings" || n === "help") { state.sheet = n; state.nav = n; render(); return; }
    state.sheet = null;
    state.nav = n;
    state.view = "projects";
    state.exportOpen = false;
    render();
  });
  const search = $("#proj-search");
  if (search) search.oninput = (e) => { state.search = e.target.value; render(); $("#proj-search").focus(); };
  $$("[data-filter]").forEach((b) => b.onclick = () => { state.filter = b.dataset.filter; render(); });
  $$("[data-open]").forEach((c) => c.onclick = () => openJob(c.dataset.open));
  const neu = $("#new-video"); if (neu) neu.onclick = () => $("#file-input").click();
  const drop = $("#drop-card");
  if (drop) {
    drop.onclick = () => $("#file-input").click();
    drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("drag"); };
    drop.ondragleave = () => drop.classList.remove("drag");
    drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("drag"); if (e.dataTransfer.files[0]) uploadFile(e.dataTransfer.files[0]); };
  }
  $$("[data-script]").forEach((b) => b.onclick = () => saveEditor({ script: b.dataset.script }));
  $$("[data-tab]").forEach((b) => b.onclick = () => { state.tab = b.dataset.tab; render(); });
  $$("[data-cap]").forEach((b) => b.onclick = (e) => {
    if (e.target.dataset.vis || e.target.dataset.playcap) return;
    state.selectedCaption = b.dataset.cap;
    const cap = currentCaptions().find((c) => c.id === b.dataset.cap);
    if (cap && video()) video().currentTime = cap.start + 0.05;
    render();
  });
  $$("[data-playcap]").forEach((b) => b.onclick = (e) => {
    e.stopPropagation();
    const cap = currentCaptions().find((c) => c.id === b.dataset.playcap);
    if (cap && video()) { video().currentTime = cap.start; video().play(); }
  });
  $$("[data-edit]").forEach((inp) => {
    inp.onclick = (e) => e.stopPropagation();
    inp.onchange = () => {
      const caps = currentCaptions().map((c) => c.id === inp.dataset.edit ? { ...c, text: inp.value.replace(/[.\u0964]/g, ""), words: inp.value.replace(/[.\u0964]/g, "").split(/\s+/).filter(Boolean) } : c);
      const captions = { ...state.editor.state.captions, [state.editor.state.script]: caps };
      saveEditor({ captions });
    };
  });
  $$("[data-vis]").forEach((b) => b.onclick = (e) => {
    e.stopPropagation();
    const caps = currentCaptions().map((c) => c.id === b.dataset.vis ? { ...c, visible: c.visible === false } : c);
    saveEditor({ captions: { ...state.editor.state.captions, [state.editor.state.script]: caps } });
  });
  const capSearchBtn = $("#cap-search-btn"); if (capSearchBtn) capSearchBtn.onclick = () => { state.capSearchOpen = !state.capSearchOpen; render(); };
  const capSearch = $("#cap-search"); if (capSearch) capSearch.oninput = (e) => { state.capSearch = e.target.value; render(); $("#cap-search").focus(); };
  const addBtn = $("#cap-add-btn"); if (addBtn) addBtn.onclick = async () => {
    const t = video() ? video().currentTime : 0;
    const payload = await api(`/api/projects/${encodeURIComponent(state.job)}/captions`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: "new caption", start: t, end: t + 1.2 }) });
    state.editor.state = payload; render();
  };
  $$("[data-scope]").forEach((b) => b.onclick = () => saveEditor({ style: { ...state.editor.state.style, scope: b.dataset.scope } }));
  $$("[data-preset]").forEach((b) => b.onclick = () => updateStyle({ preset: b.dataset.preset }));
  $$("[data-style]").forEach((el) => el.onchange = () => updateStyle({ [el.dataset.style]: el.value }));
  $$("[data-size]").forEach((b) => b.onclick = () => updateStyle({ size_px: Math.max(12, Math.min(64, (currentStyle().size_px || 25) + Number(b.dataset.size))) }));
  const spacing = $("#spacing"); if (spacing) spacing.onchange = () => updateStyle({ spacing_em: Number(spacing.value) });
  $$("[data-phase]").forEach((b) => b.onclick = () => updateStyle({ transition_phase: b.dataset.phase }));
  $$("[data-unit]").forEach((b) => b.onclick = () => updateStyle({ transition_unit: b.dataset.unit }));
  const words = $("#words-cycle"); if (words) words.onclick = () => {
    const order = ["3-4", "3", "4", "2", "5"];
    const cur = currentStyle().words_per_caption || "3-4";
    updateStyle({ words_per_caption: order[(order.indexOf(cur) + 1) % order.length] });
  };
  $$("[data-pos]").forEach((b) => b.onclick = () => updateStyle({ position: b.dataset.pos, caption_y: b.dataset.pos.startsWith("top") ? 0.18 : b.dataset.pos.startsWith("middle") ? 0.5 : 0.62 }));
  $$("[data-cut]").forEach((b) => b.onclick = () => { state.selectedCut = Number(b.dataset.cut); state.tab = "cuts"; render(); });
  const restore = $("#restore-cut"); if (restore) restore.onclick = async () => {
    const payload = await api(`/api/projects/${encodeURIComponent(state.job)}/cuts/${state.selectedCut}/restore`, { method: "POST" });
    await openJob(state.job, "cuts");
  };
  const keep = $("#keep-cut"); if (keep) keep.onclick = async () => {
    await api(`/api/projects/${encodeURIComponent(state.job)}/cuts/${state.selectedCut}/keep`, { method: "POST" });
    toast("Cut kept");
  };
  const maxPause = $("#max-pause"); if (maxPause) maxPause.onclick = async () => {
    const cur = Number((state.editor.state.pacing || {}).max_pause || 0.5);
    const next = cur >= 1 ? 0.5 : +(cur + 0.1).toFixed(1);
    await api(`/api/projects/${encodeURIComponent(state.job)}/pacing`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...(state.editor.state.pacing || {}), max_pause: next }) });
    await openJob(state.job, "cuts");
  };
  const retog = $("#retakes-toggle"); if (retog) retog.onclick = async () => {
    const on = (state.editor.state.pacing || {}).remove_retakes !== false;
    await api(`/api/projects/${encodeURIComponent(state.job)}/pacing`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...(state.editor.state.pacing || {}), remove_retakes: !on }) });
    await openJob(state.job, "cuts");
  };
  $$("[data-aspect]").forEach((b) => b.onclick = () => saveEditor({ format: { ...state.editor.state.format, aspect: b.dataset.aspect } }));
  const face = $("#face-toggle"); if (face) face.onclick = () => saveEditor({ format: { ...state.editor.state.format, keep_face_centered: !(state.editor.state.format.keep_face_centered !== false) } });
  const pan = $("#pan"); if (pan) pan.onchange = () => saveEditor({ format: { ...state.editor.state.format, pan_x: Number(pan.value) } });
  const zoom = $("#zoom"); if (zoom) zoom.onchange = () => saveEditor({ format: { ...state.editor.state.format, zoom: Number(zoom.value) } });
  const panBtn = $("#pan-btn"); if (panBtn) panBtn.onclick = () => saveEditor({ format: { ...state.editor.state.format, pan_x: 0 } });
  const zoomBtn = $("#zoom-btn"); if (zoomBtn) zoomBtn.onclick = () => saveEditor({ format: { ...state.editor.state.format, zoom: 100 } });
  const aspectPill = $("#aspect-pill"); if (aspectPill) aspectPill.onclick = () => { state.tab = "format"; render(); };
  $("#open-export") && ($("#open-export").onclick = () => { state.exportOpen = true; render(); });
  $("#export-close") && ($("#export-close").onclick = $("#export-cancel").onclick = () => { state.exportOpen = false; render(); });
  $$("[data-export-mode]").forEach((b) => b.onclick = () => { state.exportMode = b.dataset.exportMode; render(); });
  $("#export-go") && ($("#export-go").onclick = doExport);
  $("#preview-play") && ($("#preview-play").onclick = togglePlay);
  $("#tl-play") && ($("#tl-play").onclick = togglePlay);
  $("#fit-btn") && ($("#fit-btn").onclick = () => { state.fit = !state.fit; applyPreviewTransform(); });
  $("#undo") && ($("#undo").onclick = async () => { state.editor.state = await api(`/api/projects/${state.job}/undo`, { method: "POST" }); render(); });
  $("#redo") && ($("#redo").onclick = async () => { state.editor.state = await api(`/api/projects/${state.job}/redo`, { method: "POST" }); render(); });
  $("#split") && ($("#split").onclick = async () => {
    const t = video() ? video().currentTime : 0;
    state.editor.state = await api(`/api/projects/${state.job}/split`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ t }) });
    toast("Clip split");
  });
  $("#back5") && ($("#back5").onclick = () => seekBy(-5));
  $("#fwd5") && ($("#fwd5").onclick = () => seekBy(5));
  $("#prev") && ($("#prev").onclick = () => jumpClip(-1));
  $("#next") && ($("#next").onclick = () => jumpClip(1));
  $("#del") && ($("#del").onclick = async () => { state.editor.state = await api(`/api/projects/${state.job}/delete`, { method: "POST" }); render(); });
  $("#fit-tl") && ($("#fit-tl").onclick = () => { if (video()) video().currentTime = 0; });
  $("#more") && ($("#more").onclick = () => { state.moreOpen = !state.moreOpen; render(); });
  $("#more-srt") && ($("#more-srt").onclick = () => { window.location = `/api/projects/${state.job}/srt`; });
  $("#more-rebuild") && ($("#more-rebuild").onclick = async () => { await api(`/api/projects/${state.job}/process`, { method: "POST" }); toast("Processing started"); });
  const layer = $("#caption-layer");
  if (layer) {
    layer.onpointerdown = (e) => {
      layer.classList.add("dragging");
      const frame = $("#frame").getBoundingClientRect();
      const move = (ev) => {
        const x = Math.min(0.9, Math.max(0.1, (ev.clientX - frame.left) / frame.width));
        const y = Math.min(0.9, Math.max(0.1, (ev.clientY - frame.top) / frame.height));
        updateStyle({ caption_x: x, caption_y: y }, false);
        layer.style.left = `${x * 100}%`;
        layer.style.top = `${y * 100}%`;
      };
      const up = (ev) => {
        layer.classList.remove("dragging");
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
        const x = Math.min(0.9, Math.max(0.1, (ev.clientX - frame.left) / frame.width));
        const y = Math.min(0.9, Math.max(0.1, (ev.clientY - frame.top) / frame.height));
        updateStyle({ caption_x: x, caption_y: y });
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    };
  }
  const lanes = $("#lanes");
  if (lanes) lanes.onclick = (e) => {
    if (e.target.closest(".clip-cap") || e.target.closest(".gap-label")) return;
    const track = $("#cap-track").getBoundingClientRect();
    const v = video(); if (!v) return;
    const t = v.currentTime || 0;
    const windowStart = Math.max(0, t - 12);
    const span = 28;
    const x = (e.clientX - track.left) / track.width;
    v.currentTime = Math.max(0, windowStart + x * span);
  };
}

function updateStyle(patch, persist = true) {
  const style = { ...state.editor.state.style, ...patch };
  const scope = style.scope || "all";
  if (scope === "this" && state.selectedCaption) {
    const overrides = { ...(state.editor.state.caption_overrides || {}) };
    overrides[state.selectedCaption] = { ...(overrides[state.selectedCaption] || {}), ...patch };
    if (persist) saveEditor({ style, caption_overrides: overrides });
    else { state.editor.state.style = style; state.editor.state.caption_overrides = overrides; updateCaptionOverlay(); }
  } else if (persist) saveEditor({ style });
  else { state.editor.state.style = style; updateCaptionOverlay(); }
}

function bindVideo() {
  const v = video();
  if (!v) return;
  v.ontimeupdate = () => { state.currentTime = v.currentTime; updatePlayhead(); updateCaptionOverlay(); const t = $("#preview-time"); if (t) t.textContent = `${fmtClock(v.currentTime)} / ${fmtClock(v.duration || state.editor.probe.duration)}`; const r = $("#ruler-now"); if (r) r.textContent = fmtClock(v.currentTime); };
  const restore = () => {
    if (Math.abs((v.currentTime || 0) - (state.currentTime || 0)) > 0.05) v.currentTime = state.currentTime || 0;
    updatePlayhead();
    updateCaptionOverlay();
    const t = $("#preview-time");
    if (t) t.textContent = `${fmtClock(v.currentTime)} / ${fmtClock(v.duration || state.editor.probe.duration)}`;
  };
  if (v.readyState >= 1) restore();
  else v.onloadedmetadata = restore;
  requestAnimationFrame(() => { updatePlayhead(); updateCaptionOverlay(); });
  v.onplay = () => { state.playing = true; };
  v.onpause = () => { state.playing = false; };
}

function togglePlay() {
  const v = video(); if (!v) return;
  if (v.paused) v.play(); else v.pause();
}
function seekBy(dt) { const v = video(); if (v) v.currentTime = Math.max(0, Math.min((v.duration || 0), v.currentTime + dt)); }
function jumpClip(dir) {
  const clips = state.editor.state.clips || [];
  const t = video() ? video().currentTime : 0;
  const i = clips.findIndex((c) => c.start <= t && t <= c.end);
  const n = clips[i + dir];
  if (n && video()) video().currentTime = n.start + 0.01;
}

function applyPreviewTransform() {
  const v = video(); if (!v || !state.editor) return;
  const f = state.editor.state.format || {};
  const zoom = (f.zoom || 100) / 100;
  const pan = f.pan_x || 0;
  const face = state.editor.face || { x: 0.5 };
  const cx = (f.keep_face_centered !== false ? face.x : 0.5) * 100;
  v.style.objectFit = state.fit ? "cover" : "contain";
  v.style.objectPosition = `${cx + pan / 8}% 40%`;
  v.style.transform = `scale(${zoom})`;
}

function updateCaptionOverlay() {
  const layer = $("#caption-layer");
  const v = video();
  if (!layer || !v || !state.editor) return;
  const t = v.currentTime || 0;
  const caps = currentCaptions().filter((c) => c.visible !== false);
  const g = caps.find((c) => c.start <= t && t <= c.end);
  const s = currentStyle();
  layer.style.left = `${(s.caption_x || 0.5) * 100}%`;
  layer.style.top = `${(s.caption_y || 0.62) * 100}%`;
  if (!g) { layer.innerHTML = ""; return; }
  const words = g.words || (g.text || "").split(/\s+/);
  const starts = g.word_starts || [];
  const unit = s.transition_unit || "word";
  const html = words.map((w, i) => {
    const ws = starts[i] != null ? starts[i] : g.start;
    const we = starts[i + 1] != null ? starts[i + 1] : g.end;
    let spoken = false;
    if (s.preset === "plain") spoken = false;
    else if (s.preset === "word") spoken = t >= ws && t < we;
    else spoken = t >= ws; // karaoke hold
    if (s.transition_phase === "out" && t > we) spoken = false;
    const deva = /[\u0900-\u097F]/.test(w);
    const cls = ["caption-word", spoken && s.preset !== "plain" ? "spoken" : "", deva ? "deva" : ""].join(" ");
    const color = spoken && s.preset !== "plain" ? (s.spoken_color || "#FCBE11") : (s.supporting_color || "#A6A6A6");
    const size = s.size_px || 25;
    const spacing = s.spacing_em ?? -0.03;
    let content = escapeHtml(w);
    if (unit === "letter") content = [...w].map((ch) => `<span>${escapeHtml(ch)}</span>`).join("");
    return `<span class="${cls}" style="color:${color};font-size:${size}px;letter-spacing:${spacing}em">${content}</span>`;
  }).join("");
  layer.innerHTML = `<div class="caption-line">${html}</div><div class="drag-hint"><span class="ms sm">drag_indicator</span> Drag to position</div>`;
}

function updatePlayhead() {
  const v = video();
  const head = $("#playhead");
  const track = $("#cap-track");
  if (!v || !head || !track) return;
  const t = v.currentTime || 0;
  const lanesEl = $("#lanes");
  const windowStart = Number(lanesEl.dataset.windowStart || Math.max(0, t - 12));
  const span = Number(lanesEl.dataset.span || 28);
  const lanes = lanesEl.getBoundingClientRect();
  const tr = track.getBoundingClientRect();
  const x = tr.left - lanes.left + ((t - windowStart) / span) * tr.width;
  head.style.left = `${x}px`;
}

function drawWave() {
  const canvas = $("#wave");
  if (!canvas || !state.editor) return;
  const peaks = (state.editor.waveform && state.editor.waveform.peaks) || [];
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth || 600;
  const h = canvas.clientHeight || 36;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "#65615a";
  const n = peaks.length || 1;
  for (let i = 0; i < n; i++) {
    const ph = Math.max(2, peaks[i] * (h - 6));
    const x = (i / n) * w;
    ctx.fillRect(x, (h - ph) / 2, Math.max(1, w / n - 0.5), ph);
  }
}

async function doExport() {
  try {
    toast("Exporting…");
    const result = await api(`/api/projects/${encodeURIComponent(state.job)}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ captions: state.exportMode, script: state.editor.state.script }),
    });
    state.exportOpen = false;
    window.location = result.download;
    toast("Export ready");
  } catch (e) {
    toast(e.message);
  }
}

async function uploadFile(file) {
  const fd = new FormData();
  fd.append("file", file, file.name);
  toast("Uploading " + file.name);
  const card = await api("/api/projects", { method: "POST", body: fd });
  await loadProjects();
  toast("Processing " + card.name);
  pollJob(card.id);
  render();
}

async function pollJob(id) {
  for (let i = 0; i < 120; i++) {
    await new Promise((r) => setTimeout(r, 2000));
    const st = await api(`/api/projects/${encodeURIComponent(id)}/status`);
    if (st.ready) { await loadProjects(); render(); toast("Captions ready"); return; }
    if (st.error) { await loadProjects(); render(); toast(st.error); return; }
  }
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

$("#file-input").onchange = (e) => { if (e.target.files[0]) uploadFile(e.target.files[0]); e.target.value = ""; };

async function boot() {
  try {
    await loadProjects();
    if (!state.projects.length) {
      await api("/api/seed-demo", { method: "POST" });
      await loadProjects();
    }
  } catch (e) {
    state.toast = e.message;
  }
  const hash = location.hash.replace("#", "");
  if (hash.startsWith("edit/")) {
    const [, id, tab] = hash.split("/");
    await openJob(id, tab || "style");
    if (hash.endsWith("/export")) { state.exportOpen = true; render(); }
    return;
  }
  render();
}
boot();
window.addEventListener("hashchange", () => location.reload());

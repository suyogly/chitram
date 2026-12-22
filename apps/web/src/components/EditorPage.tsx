import { useNavigate, useParams, useSearch } from "@tanstack/react-router";
import gsap from "gsap";
import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { api } from "../api/client";
import type { Caption, CaptionStyle, CutItem, EditorPayload, InspectorTab } from "../api/types";
import { fmtClock, fmtTime, stripStops } from "../lib/format";

export function EditorPage() {
  const { jobId } = useParams({ from: "/projects/$jobId" });
  const search = useSearch({ from: "/projects/$jobId" });
  const navigate = useNavigate();
  const tab = (search.tab || "style") as InspectorTab;
  const [payload, setPayload] = useState<EditorPayload | null>(null);
  const [selectedCaption, setSelectedCaption] = useState<string | null>(null);
  const [selectedCut, setSelectedCut] = useState<number | null>(null);
  const [capSearch, setCapSearch] = useState("");
  const [capSearchOpen, setCapSearchOpen] = useState(false);
  const [exportMode, setExportMode] = useState<"burned" | "srt">("burned");
  const [toast, setToast] = useState("");
  const [time, setTime] = useState(25.5);
  const videoRef = useRef<HTMLVideoElement>(null);
  const waveRef = useRef<HTMLCanvasElement>(null);
  const captionRef = useRef<HTMLDivElement>(null);

  async function reload() {
    const next = await api.editor(jobId);
    setPayload(next);
    return next;
  }

  useEffect(() => {
    reload().then((next) => {
      const caps = next.state.captions[next.state.script] || [];
      const hit = caps.find((c) => c.start <= 25.5 && 25.5 <= c.end) || caps[0];
      setSelectedCaption(hit?.id || null);
      const cut = next.cuts.cuts.find((c) => c.kind === "retake") || next.cuts.cuts[0];
      setSelectedCut(cut?.id ?? null);
      requestAnimationFrame(() => {
        if (videoRef.current) videoRef.current.currentTime = Math.min(25.5, (next.probe.duration || 55) - 0.1);
      });
    }).catch((err: Error) => setToast(err.message));
  }, [jobId]);

  const captions = useMemo(() => {
    if (!payload) return [];
    return payload.state.captions[payload.state.script] || [];
  }, [payload]);

  const style = useMemo(() => {
    if (!payload) return null;
    const base = payload.state.style;
    const over = selectedCaption ? payload.state.caption_overrides?.[selectedCaption] : undefined;
    return base.scope === "this" && over ? { ...base, ...over } : base;
  }, [payload, selectedCaption]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    const onTime = () => setTime(video.currentTime || 0);
    video.addEventListener("timeupdate", onTime);
    return () => video.removeEventListener("timeupdate", onTime);
  }, [payload]);

  useEffect(() => {
    drawWave(waveRef.current, payload?.waveform.peaks || []);
  }, [payload, tab]);

  useEffect(() => {
    const layer = captionRef.current;
    if (!layer || !style) return;
    const words = layer.querySelectorAll<HTMLElement>(".caption-word");
    words.forEach((el) => {
      const spoken = el.dataset.spoken === "1";
      gsap.to(el, {
        color: spoken ? style.spoken_color : style.supporting_color,
        duration: 0.1,
        ease: "none",
      });
    });
  }, [time, style, captions]);

  if (!payload || !style) return <div className="status-banner">{toast || "Loading editor…"}</div>;

  const aspect = payload.state.format.aspect || "9:16";
  const frameClass = aspect === "4:5" ? "r45" : aspect === "16:9" ? "r169" : "";
  const active = captions.find((c) => c.visible !== false && c.start <= time && time <= c.end);
  const mappedCuts = mapCuts(payload);

  async function save(patch: Record<string, unknown>) {
    await api.patch(jobId, patch as never);
    await reload();
  }

  function setTab(next: InspectorTab) {
    navigate({ to: "/projects/$jobId", params: { jobId }, search: { tab: next, export: false } });
  }

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <h1>Chitram</h1><span className="slash">/</span><span className="crumb">{payload.project.name}</span>
        </div>
        <div className="script-switch">
          <button type="button" className={payload.state.script === "romanized" ? "on" : ""} onClick={() => save({ script: "romanized" })}>Romanized</button>
          <button type="button" className={payload.state.script === "devanagari" ? "on" : ""} onClick={() => save({ script: "devanagari" })}>Devanagari + English</button>
        </div>
        <div className="top-right">
          <button className="pill" type="button" onClick={() => setTab("format")}><span className="ms sm">crop_portrait</span> {aspect}</button>
          <button className="primary" type="button" onClick={() => navigate({ to: "/projects/$jobId", params: { jobId }, search: { tab, export: true } })}>Export</button>
        </div>
      </header>
      {toast ? <div className="status-banner">{toast}</div> : null}
      <div className="editor">
        <CaptionPanel
          tab={tab}
          captions={captions}
          cuts={mappedCuts}
          selectedCaption={selectedCaption}
          selectedCut={selectedCut}
          search={capSearch}
          searchOpen={capSearchOpen}
          onSearchOpen={() => setCapSearchOpen((v) => !v)}
          onSearch={setCapSearch}
          onSelect={(id) => {
            setSelectedCaption(id);
            const cap = captions.find((c) => c.id === id);
            if (cap && videoRef.current) videoRef.current.currentTime = cap.start + 0.05;
          }}
          onPlay={(cap) => { if (videoRef.current) { videoRef.current.currentTime = cap.start; videoRef.current.play(); } }}
          onEdit={async (id, text) => {
            const next = captions.map((c) => c.id === id ? { ...c, text: stripStops(text), words: stripStops(text).split(/\s+/).filter(Boolean) } : c);
            await save({ captions: { ...payload.state.captions, [payload.state.script]: next } });
          }}
          onToggle={async (id) => {
            const next = captions.map((c) => c.id === id ? { ...c, visible: c.visible === false } : c);
            await save({ captions: { ...payload.state.captions, [payload.state.script]: next } });
          }}
          onAdd={async () => {
            await api.addCaption(jobId, { text: "new caption", start: time, end: time + 1.2 });
            await reload();
          }}
          onCut={(id) => { setSelectedCut(id); setTab("cuts"); }}
        />
        <section className="stage">
          <div className={`frame ${frameClass}`}>
            <video
              ref={videoRef}
              src={`/api/projects/${encodeURIComponent(jobId)}/media/preview`}
              playsInline
              onLoadedMetadata={(e) => {
                const video = e.currentTarget;
                video.currentTime = Math.min(25.5, Math.max(0, (video.duration || 55) - 0.1));
                setTime(video.currentTime);
              }}
              style={{
                objectFit: "cover",
                objectPosition: `${((payload.state.format.keep_face_centered ? payload.face.x : 0.5) * 100) + (payload.state.format.pan_x || 0) / 8}% 40%`,
                transform: `scale(${(payload.state.format.zoom || 100) / 100})`,
              }}
            />
            {tab === "format" ? <div className="guide"><div className="tag">{payload.state.format.keep_face_centered ? "Face centered" : "Manual crop"} · {aspect}</div></div> : null}
            <div
              className="caption-layer"
              ref={captionRef}
              style={{ left: `${(style.caption_x || 0.5) * 100}%`, top: `${(style.caption_y || 0.62) * 100}%` }}
              onPointerDown={(e) => {
                const frame = (e.currentTarget.parentElement as HTMLElement).getBoundingClientRect();
                const move = (ev: PointerEvent) => {
                  const x = Math.min(0.9, Math.max(0.1, (ev.clientX - frame.left) / frame.width));
                  const y = Math.min(0.9, Math.max(0.1, (ev.clientY - frame.top) / frame.height));
                  e.currentTarget.style.left = `${x * 100}%`;
                  e.currentTarget.style.top = `${y * 100}%`;
                };
                const up = async (ev: PointerEvent) => {
                  window.removeEventListener("pointermove", move);
                  window.removeEventListener("pointerup", up);
                  const x = Math.min(0.9, Math.max(0.1, (ev.clientX - frame.left) / frame.width));
                  const y = Math.min(0.9, Math.max(0.1, (ev.clientY - frame.top) / frame.height));
                  await save({ style: { ...payload.state.style, caption_x: x, caption_y: y } });
                };
                window.addEventListener("pointermove", move);
                window.addEventListener("pointerup", up);
              }}
            >
              {active ? (
                <>
                  <div className="caption-line">
                    {(active.words || active.text.split(/\s+/)).map((word, i) => {
                      const start = active.word_starts?.[i] ?? active.start;
                      const spoken = style.preset !== "plain" && (style.preset === "word" ? time >= start && time < (active.word_starts?.[i + 1] ?? active.end) : time >= start);
                      const deva = /[\u0900-\u097F]/.test(word);
                      return (
                        <span
                          key={`${word}-${i}`}
                          className={`caption-word ${spoken ? "spoken" : ""} ${deva ? "deva" : ""}`}
                          data-spoken={spoken ? "1" : "0"}
                          style={{ fontSize: style.size_px, letterSpacing: `${style.spacing_em}em`, color: spoken ? style.spoken_color : style.supporting_color }}
                        >
                          {style.transition_unit === "letter" ? [...word].map((ch, j) => <span key={j}>{ch}</span>) : word}
                        </span>
                      );
                    })}
                  </div>
                  <div className="drag-hint"><span className="ms sm">drag_indicator</span> Drag to position</div>
                </>
              ) : null}
            </div>
          </div>
          <div className="playbar">
            <button className="icon-sq" type="button" style={{ width: 36, height: 36 }} onClick={() => toggle(videoRef.current)}><span className="ms">play_arrow</span></button>
            <div className="time">{fmtClock(time)} / {fmtClock(payload.probe.duration)}</div>
            <button className="fit-btn" type="button"><span className="ms sm">fit_screen</span> Fit</button>
          </div>
        </section>
        <Inspector
          tab={tab}
          style={style}
          payload={payload}
          selectedCut={selectedCut}
          onTab={setTab}
          onStyle={(patch) => save({ style: { ...payload.state.style, ...patch } })}
          onFormat={(patch) => save({ format: { ...payload.state.format, ...patch } })}
          onRestore={async () => { if (selectedCut != null) { await api.restoreCut(jobId, selectedCut); await reload(); } }}
          onKeep={async () => { if (selectedCut != null) { await api.keepCut(jobId, selectedCut); setToast("Cut kept"); } }}
          onPacing={async (patch) => { await api.pacing(jobId, { ...payload.state.pacing, ...patch }); await reload(); }}
        />
      </div>
      <Timeline
        payload={payload}
        captions={captions}
        cuts={mappedCuts}
        time={time}
        tab={tab}
        selectedCaption={selectedCaption}
        video={videoRef.current}
        waveRef={waveRef}
        onUndo={async () => { await api.undo(jobId); await reload(); }}
        onRedo={async () => { await api.redo(jobId); await reload(); }}
        onSplit={async () => { await api.split(jobId, time); setToast("Clip split"); await reload(); }}
        onDelete={async () => { await api.remove(jobId); await reload(); }}
        onSeek={(t) => { if (videoRef.current) videoRef.current.currentTime = t; }}
        onSelectCaption={setSelectedCaption}
      />
      {search.export ? (
        <ExportDialog
          payload={payload}
          mode={exportMode}
          onMode={setExportMode}
          onClose={() => navigate({ to: "/projects/$jobId", params: { jobId }, search: { tab, export: false } })}
          onExport={async () => {
            const result = await api.exportJob(jobId, exportMode, payload.state.script);
            window.location.href = result.download;
          }}
        />
      ) : null}
    </>
  );
}

function toggle(video: HTMLVideoElement | null) {
  if (!video) return;
  if (video.paused) video.play();
  else video.pause();
}

function mapCuts(payload: EditorPayload) {
  return payload.cuts.cuts.filter((c) => c.active !== false).map((c) => {
    let t = 0;
    for (const r of payload.cuts.keep_ranges || []) {
      if (c.source_start >= r.source_end - 0.02) t = r.new_end;
      else if (c.source_start >= r.source_start) { t = r.new_start + (c.source_start - r.source_start); break; }
    }
    return { ...c, t };
  });
}

function drawWave(canvas: HTMLCanvasElement | null, peaks: number[]) {
  if (!canvas) return;
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth || 600;
  const h = canvas.clientHeight || 36;
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "#65615a";
  const n = peaks.length || 1;
  for (let i = 0; i < n; i++) {
    const ph = Math.max(2, peaks[i] * (h - 6));
    ctx.fillRect((i / n) * w, (h - ph) / 2, Math.max(1, w / n - 0.5), ph);
  }
}

function CaptionPanel(props: {
  tab: InspectorTab;
  captions: Caption[];
  cuts: Array<CutItem & { t: number }>;
  selectedCaption: string | null;
  selectedCut: number | null;
  search: string;
  searchOpen: boolean;
  onSearchOpen: () => void;
  onSearch: (v: string) => void;
  onSelect: (id: string) => void;
  onPlay: (cap: Caption) => void;
  onEdit: (id: string, text: string) => void;
  onToggle: (id: string) => void;
  onAdd: () => void;
  onCut: (id: number) => void;
}) {
  const caps = props.captions.filter((c) => !props.search || c.text.toLowerCase().includes(props.search.toLowerCase()));
  return (
    <section className="panel">
      <div className="panel-h">
        <div><h2 style={{ display: "inline" }}>Captions</h2><span className="count">{props.tab === "cuts" ? `${props.cuts.length} cuts` : props.captions.length}</span></div>
        <div style={{ display: "flex", gap: 4 }}>
          <button className="icon-sq" type="button" onClick={props.onSearchOpen}><span className="ms sm">search</span></button>
          <button className="icon-sq" type="button" onClick={props.onAdd}><span className="ms sm">add</span></button>
        </div>
      </div>
      {props.searchOpen ? <input className="search" style={{ width: "auto", margin: "0 8px 8px" }} placeholder="Search captions" value={props.search} onChange={(e) => props.onSearch(e.target.value)} /> : null}
      <div className="cap-list">
        {props.tab === "cuts" ? props.cuts.map((c) => (
          c.kind === "pause"
            ? <button key={`cut-${c.id}`} className="pause-row" type="button" onClick={() => props.onCut(c.id)}><span>Pause shortened</span><span>{(c.kept_air || 0.5).toFixed(1)} s</span></button>
            : <button key={`cut-${c.id}`} className="cut-row" type="button" onClick={() => props.onCut(c.id)}><span className="ms sm">content_cut</span><div className="txt"><b>{c.label}</b><div className="meta">{fmtTime(c.t)} · -{Number(c.duration || 0).toFixed(1)} s</div></div></button>
        )) : null}
        {caps.map((c) => {
          const on = c.id === props.selectedCaption;
          return (
            <button key={c.id} className={`cap ${on ? "on" : ""}`} type="button" onClick={() => props.onSelect(c.id)}>
              <span className="ms" onClick={(e) => { e.stopPropagation(); props.onPlay(c); }}>play_circle</span>
              <div className="txt">
                {on ? <input className="edit" defaultValue={c.text} onClick={(e) => e.stopPropagation()} onBlur={(e) => props.onEdit(c.id, e.target.value)} /> : <b>{c.text}</b>}
                <div className="meta">{fmtTime(c.start)} · {Math.max(0, c.end - c.start).toFixed(1)}s</div>
              </div>
              {on ? <span className="ms sm" onClick={(e) => { e.stopPropagation(); props.onToggle(c.id); }}>{c.visible === false ? "visibility_off" : "visibility"}</span> : null}
            </button>
          );
        })}
      </div>
    </section>
  );
}

function Inspector(props: {
  tab: InspectorTab;
  style: CaptionStyle;
  payload: EditorPayload;
  selectedCut: number | null;
  onTab: (tab: InspectorTab) => void;
  onStyle: (patch: Partial<CaptionStyle>) => void;
  onFormat: (patch: Record<string, unknown>) => void;
  onRestore: () => void;
  onKeep: () => void;
  onPacing: (patch: Record<string, unknown>) => void;
}) {
  const s = props.style;
  const f = props.payload.state.format;
  const pacing = props.payload.state.pacing;
  const sel = props.payload.cuts.cuts.find((c) => c.id === props.selectedCut) || props.payload.cuts.cuts[0];
  return (
    <aside className="panel inspector">
      <div className="tabs">
        {(["style", "cuts", "format"] as InspectorTab[]).map((tab) => (
          <button key={tab} type="button" className={props.tab === tab ? "on" : ""} onClick={() => props.onTab(tab)}>{tab[0].toUpperCase() + tab.slice(1)}</button>
        ))}
      </div>
      <div className="insp-body">
        {props.tab === "style" ? (
          <>
            <div className="seg">
              <button type="button" className={s.scope === "all" ? "on" : ""} onClick={() => props.onStyle({ scope: "all" })}>All captions</button>
              <button type="button" className={s.scope === "this" ? "on" : ""} onClick={() => props.onStyle({ scope: "this" })}>This caption</button>
            </div>
            <div>
              <h3>Presets</h3>
              <div className="presets">
                <button type="button" className={`preset ${s.preset === "karaoke" ? "on" : ""}`} onClick={() => props.onStyle({ preset: "karaoke" })}><span className="sample" style={{ fontFamily: "Cormorant Garamond, serif", fontStyle: "italic" }}>want</span><span className="lbl">Karaoke</span></button>
                <button type="button" className={`preset ${s.preset === "word" ? "on" : ""}`} onClick={() => props.onStyle({ preset: "word" })}><span className="sample">word</span><span className="lbl">Active</span></button>
                <button type="button" className={`preset ${s.preset === "plain" ? "on" : ""}`} onClick={() => props.onStyle({ preset: "plain" })}><span className="sample">clean</span><span className="lbl">Plain</span></button>
              </div>
            </div>
            <div>
              <h3>Type & Color</h3>
              <div className="type-row"><div className="grow"><small>Supporting caption</small>
                <select value={s.supporting_font} onChange={(e) => props.onStyle({ supporting_font: e.target.value })}><option>Inter</option><option>Noto Sans Devanagari</option></select>
              </div><input className="swatch" type="color" value={s.supporting_color} onChange={(e) => props.onStyle({ supporting_color: e.target.value })} /></div>
              <div className="type-row"><div className="grow"><small>Spoken word</small>
                <select value={s.spoken_font} onChange={(e) => props.onStyle({ spoken_font: e.target.value })}><option>Cormorant Garamond Italic</option><option>Inter</option></select>
              </div><input className="swatch" type="color" value={s.spoken_color} onChange={(e) => props.onStyle({ spoken_color: e.target.value })} /></div>
              <div className="stepper"><span className="muted">Size</span><div className="ctrl">
                <button className="icon-sq" type="button" onClick={() => props.onStyle({ size_px: Math.max(12, s.size_px - 1) })}>−</button>
                <span>{s.size_px} px</span>
                <button className="icon-sq" type="button" onClick={() => props.onStyle({ size_px: Math.min(64, s.size_px + 1) })}>+</button>
              </div></div>
              <div className="space-row"><span className="muted">Spacing</span><span>{Number(s.spacing_em).toFixed(2)} em</span></div>
              <input className="range" type="range" min={-0.08} max={0.04} step={0.01} value={s.spacing_em} onChange={(e) => props.onStyle({ spacing_em: Number(e.target.value) })} />
            </div>
            <div>
              <h3>Transitions</h3>
              <div className="seg">{["in", "hold", "out"].map((p) => <button key={p} type="button" className={s.transition_phase === p ? "on" : ""} onClick={() => props.onStyle({ transition_phase: p })}>{p[0].toUpperCase() + p.slice(1)}</button>)}</div>
              <div className="seg" style={{ marginTop: 8 }}>{["line", "word", "letter"].map((u) => <button key={u} type="button" className={s.transition_unit === u ? "on" : ""} onClick={() => props.onStyle({ transition_unit: u })}>{u[0].toUpperCase() + u.slice(1)}</button>)}</div>
            </div>
            <div>
              <h3>Layout</h3>
              <div className="layout-row"><span className="muted">Words per caption</span><button className="ghost" type="button" style={{ height: 28 }} onClick={() => {
                const order = ["3-4", "3", "4", "2", "5"];
                props.onStyle({ words_per_caption: order[(order.indexOf(s.words_per_caption) + 1) % order.length] });
              }}>{s.words_per_caption}</button></div>
              <div className="layout-row"><span className="muted">Position</span>
                <div className="align">{["top-left","top-center","top-right","middle-left","middle-center","middle-right","bottom-left","bottom-center","bottom-right"].map((p) => (
                  <button key={p} type="button" className={s.position === p ? "on" : ""} onClick={() => props.onStyle({ position: p, caption_y: p.startsWith("top") ? 0.18 : p.startsWith("middle") ? 0.5 : 0.62 })} />
                ))}</div>
              </div>
            </div>
          </>
        ) : null}
        {props.tab === "cuts" ? (
          <>
            <div><h3>Selected cut</h3>
              {sel ? <div className="cut-card"><div className="row"><strong>{sel.label}</strong><span>{fmtTime(0)} – {fmtTime(sel.duration || 0)}</span></div>
                <div className="cut-actions"><button className="restore" type="button" onClick={props.onRestore}>Restore clip</button><button className="keep" type="button" onClick={props.onKeep}>Keep cut</button></div>
              </div> : <p className="muted">No cuts yet.</p>}
            </div>
            <div><h3>Pacing</h3>
              <div className="fmt-row"><span className="muted">Max pause</span><button className="ghost" type="button" style={{ height: 28 }} onClick={() => props.onPacing({ max_pause: pacing.max_pause >= 1 ? 0.5 : Number((pacing.max_pause + 0.1).toFixed(1)) })}>{Number(pacing.max_pause || 0.5).toFixed(1)} s</button></div>
              <div className="fmt-row"><span className="muted">Remove retakes</span><button className="ghost" type="button" style={{ height: 28 }} onClick={() => props.onPacing({ remove_retakes: pacing.remove_retakes === false })}>{pacing.remove_retakes === false ? "Off" : "On"}</button></div>
              <div className="fmt-row"><span className="muted">Saved time</span><strong>{Number(props.payload.cuts.saved_time || 0).toFixed(1)} s</strong></div>
            </div>
          </>
        ) : null}
        {props.tab === "format" ? (
          <>
            <div><h3>Aspect ratio</h3><div className="aspects">{(["9:16", "4:5", "16:9"] as const).map((a) => <button key={a} type="button" className={f.aspect === a ? "on" : ""} onClick={() => props.onFormat({ aspect: a })}>{a}</button>)}</div></div>
            <div><h3>Landscape to vertical</h3>
              <div className="fmt-row"><span className="muted">Keep face centered</span><button className={`toggle ${f.keep_face_centered ? "on" : ""}`} type="button" onClick={() => props.onFormat({ keep_face_centered: !f.keep_face_centered })} /></div>
              <div className="fmt-row"><span className="muted">Horizontal pan</span><span>{f.pan_x || 0} px</span></div>
              <input className="range" type="range" min={-240} max={240} value={f.pan_x || 0} onChange={(e) => props.onFormat({ pan_x: Number(e.target.value) })} />
              <div className="fmt-row"><span className="muted">Zoom</span><span>{f.zoom || 100}%</span></div>
              <input className="range" type="range" min={80} max={160} value={f.zoom || 100} onChange={(e) => props.onFormat({ zoom: Number(e.target.value) })} />
            </div>
          </>
        ) : null}
      </div>
    </aside>
  );
}

function Timeline(props: {
  payload: EditorPayload;
  captions: Caption[];
  cuts: Array<CutItem & { t: number }>;
  time: number;
  tab: InspectorTab;
  selectedCaption: string | null;
  video: HTMLVideoElement | null;
  waveRef: RefObject<HTMLCanvasElement | null>;
  onUndo: () => void;
  onRedo: () => void;
  onSplit: () => void;
  onDelete: () => void;
  onSeek: (t: number) => void;
  onSelectCaption: (id: string) => void;
}) {
  const windowStart = Math.max(0, props.time - 12);
  const span = 28;
  const ticks = [];
  const start = Math.max(0, Math.floor((props.time - 12) / 5) * 5);
  for (let x = start; x <= start + 25; x += 5) ticks.push(fmtTime(x).replace(".0", ""));
  const left = `${((props.time - windowStart) / span) * 100}%`;
  return (
    <footer className="timeline">
      <div className="transport">
        <div className="left">
          <button className="tbtn" type="button" onClick={props.onUndo}><span className="ms sm">undo</span></button>
          <button className="tbtn" type="button" onClick={props.onRedo}><span className="ms sm">redo</span></button>
          {props.tab === "cuts" ? <button className="split-btn" type="button" onClick={props.onSplit}><span className="ms sm">content_cut</span> Split</button> : <button className="tbtn" type="button" onClick={props.onSplit}><span className="ms sm">content_cut</span></button>}
        </div>
        <div className="mid">
          <button className="tbtn" type="button" onClick={() => props.onSeek(Math.max(0, props.time - 5))}><span className="ms sm">replay_5</span></button>
          <button className="tbtn" type="button" onClick={() => props.onSeek(Math.max(0, props.time - 1))}><span className="ms sm">skip_previous</span></button>
          <button className="tbtn play" type="button" onClick={() => toggle(props.video)}><span className="ms sm">play_arrow</span></button>
          <button className="tbtn" type="button" onClick={() => props.onSeek(props.time + 1)}><span className="ms sm">skip_next</span></button>
          <button className="tbtn" type="button" onClick={() => props.onSeek(props.time + 5)}><span className="ms sm">forward_5</span></button>
        </div>
        <div className="right">
          <button className="tbtn" type="button" onClick={props.onDelete}><span className="ms sm">delete</span></button>
          <button className="tbtn" type="button" onClick={() => props.onSeek(0)}><span className="ms sm">fit_screen</span></button>
          <button className="tbtn" type="button"><span className="ms sm">more_horiz</span></button>
        </div>
      </div>
      <div className="ruler"><div className="lab">{fmtClock(props.time)}</div><div className="ticks">{ticks.map((x) => <span key={x}>{x}</span>)}</div></div>
      <div className="lanes">
        <div className="lane caps"><div className="name"><span className="ms sm">subtitles</span>Captions</div>
          <div className="track">
            {props.captions.filter((c) => c.end >= windowStart && c.start <= windowStart + span).map((c) => (
              <div key={c.id} className={`clip-cap ${c.id === props.selectedCaption ? "on" : ""}`} style={{ left: `${((c.start - windowStart) / span) * 100}%`, width: `${Math.max(4, ((c.end - c.start) / span) * 100)}%` }} onClick={() => props.onSelectCaption(c.id)}>{(c.words || []).slice(0, 3).join(" ")}</div>
            ))}
          </div>
        </div>
        <div className="lane video"><div className="name"><span className="ms sm">videocam</span>Video</div>
          <div className="track">
            <div className="trim l" /><div className="thumbs">{props.payload.thumbs.map((th) => <img key={th.file} src={`/api/projects/${encodeURIComponent(props.payload.project.id)}/media/${th.file}`} alt="" />)}</div><div className="trim r" />
            {props.tab === "cuts" ? props.cuts.filter((c) => c.kind === "retake").map((c) => <div key={c.id} className="gap-label" style={{ left: `${((c.t - windowStart) / span) * 100}%` }}>Retake -{Number(c.duration || 0).toFixed(1)} s</div>) : null}
          </div>
        </div>
        <div className="lane audio"><div className="name"><span className="ms sm">graphic_eq</span>Audio</div><div className="track"><canvas className="wave" ref={props.waveRef} /></div></div>
        <div className="playhead" style={{ left: `calc(104px + ${left})` }} />
      </div>
    </footer>
  );
}

function ExportDialog(props: {
  payload: EditorPayload;
  mode: "burned" | "srt";
  onMode: (mode: "burned" | "srt") => void;
  onClose: () => void;
  onExport: () => void;
}) {
  const aspect = props.payload.state.format.aspect || "9:16";
  const res = aspect === "16:9" ? "1920 × 1080" : aspect === "4:5" ? "1080 × 1350" : "1080 × 1920";
  const script = props.payload.state.script === "devanagari" ? "Devanagari + English" : "Romanized Nepali";
  return (
    <div className="overlay">
      <div className="dialog">
        <div style={{ display: "flex", justifyContent: "space-between" }}>
          <div><h1>Export video</h1><div className="sub">{props.payload.project.name}.mp4 · {fmtClock(props.payload.project.duration)}</div></div>
          <button className="icon-sq close" type="button" onClick={props.onClose}><span className="ms sm">close</span></button>
        </div>
        <div>
          <div className="kv"><span>Format</span><strong>MP4 (H.264)</strong></div>
          <div className="kv"><span>Resolution</span><strong>{res}</strong></div>
          <div className="kv"><span>Script</span><strong>{script}</strong></div>
        </div>
        <div>
          <h3 style={{ margin: "0 0 8px", fontSize: 14 }}>Captions</h3>
          <div className="export-opts">
            <button type="button" className={props.mode === "burned" ? "on" : ""} onClick={() => props.onMode("burned")}><strong>Burned into video</strong><small>Ready for Reels</small></button>
            <button type="button" className={props.mode === "srt" ? "on" : ""} onClick={() => props.onMode("srt")}><strong>Separate SRT</strong><small>Subtitle file</small></button>
          </div>
        </div>
        <div className="dialog-actions">
          <button className="ghost" type="button" onClick={props.onClose}>Cancel</button>
          <button className="primary" type="button" onClick={props.onExport}>{props.mode === "srt" ? "Export SRT" : "Export MP4"}</button>
        </div>
      </div>
    </div>
  );
}
